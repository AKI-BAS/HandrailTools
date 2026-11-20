# -*- coding: utf-8 -*-
"""2D shapes for HandrailTools: rail profiles, plates and bolt heads.

Pure Python (no Revit imports) so it runs in pyRevit's IronPython and can be
tested outside Revit. All values are millimetres, centred on (0, 0).

A shape is a dict:
  {"type": "circle", "d": 42}                      round (tube or bar)
  {"type": "rect", "w": 45, "h": 60, "r": 4}       rectangle, corner radius r
  {"type": "pill", "w": 60, "h": 160}              rectangle with round ends
  {"type": "oval", "w": 60, "h": 40}               ellipse
  {"type": "poly", "points": [[x, y], ...], "r": 2}  drawn shape, corners rounded by r

Optional on profiles: "wall" = tube wall thickness (hollow, for weight only;
the model stays solid so it sweeps reliably).

Profiles: x = across the rail (positive = away from the stair), y = up.
Plates:   x = along the rail, y = up.
"""
from __future__ import division

import math

TYPES = ("circle", "rect", "pill", "oval", "poly")


# --------------------------------------------------------------------------
# Presets (what the shape buttons in the designer make)
# --------------------------------------------------------------------------
PROFILE_PRESETS = [
    ("Round tube", {"type": "circle", "d": 42, "wall": 2.5}),
    ("Round bar", {"type": "circle", "d": 16}),
    ("Square tube", {"type": "rect", "w": 40, "h": 40, "r": 3, "wall": 2.5}),
    ("Oak chamfered", {"type": "poly", "r": 2, "points": [
        [-22, -14], [22, -14], [22, 18], [14, 26], [-14, 26], [-22, 18]]}),
    ("Oak D-shape", {"type": "poly", "r": 0, "points": [
        [-25, -15], [25, -15], [25, 5], [21, 15], [12, 22], [0, 25], [-12, 22],
        [-21, 15], [-25, 5]]}),
    ("Flat bar", {"type": "rect", "w": 8, "h": 50, "r": 0}),
    ("Oval", {"type": "oval", "w": 60, "h": 40}),
    ("Pill", {"type": "pill", "w": 30, "h": 60}),
    ("T-section", {"type": "poly", "r": 1, "points": [
        [-25, 15], [-4, 15], [-4, -25], [4, -25], [4, 15], [25, 15], [25, 22], [-25, 22]]}),
    ("Triangle", {"type": "poly", "r": 3, "points": [[-22, -16], [22, -16], [0, 22]]}),
]

PLATE_PRESETS = [
    ("Round", {"type": "circle", "d": 70}),
    ("Pill", {"type": "pill", "w": 60, "h": 160}),
    ("Square", {"type": "rect", "w": 80, "h": 80, "r": 6}),
    ("Tall", {"type": "rect", "w": 50, "h": 180, "r": 4}),
    ("Diamond", {"type": "poly", "r": 6, "points": [[0, -60], [45, 0], [0, 60], [-45, 0]]}),
    ("Shield", {"type": "poly", "r": 5, "points": [
        [-35, 50], [35, 50], [35, -10], [0, -55], [-35, -10]]}),
    ("Hexagon", {"type": "poly", "r": 3, "points": [
        [math.cos(math.radians(a)) * 45, math.sin(math.radians(a)) * 45]
        for a in range(30, 390, 60)]}),
]

# Bolt heads seen from the front. "kind" also decides the 3D shape.
BOLT_HEADS = [
    ("Hex", "hex"),
    ("Dome", "dome"),
    ("Countersunk", "countersunk"),
    ("Star", "star"),
    ("Flower", "flower"),
    ("Square", "square"),
]


def copy(shape):
    out = dict(shape)
    if "points" in out:
        out["points"] = [list(p) for p in out["points"]]
    return out


# --------------------------------------------------------------------------
# Outline as segments (lines and arcs) - used for Revit geometry
# --------------------------------------------------------------------------
def _f(shape, key, default):
    try:
        v = float(shape.get(key, default))
    except (TypeError, ValueError):
        v = default
    return v


def segments(shape):
    """Closed outline as [("L", p0, p1)] and [("A", p0, p1, mid)] pieces,
    counter-clockwise. Points are (x, y) tuples in mm."""
    t = shape.get("type", "circle")
    if t == "circle":
        r = _f(shape, "d", 42) / 2.0
        return [("A", (r, 0.0), (-r, 0.0), (0.0, r)),
                ("A", (-r, 0.0), (r, 0.0), (0.0, -r))]
    if t == "oval":
        pts = _ellipse(_f(shape, "w", 60) / 2.0, _f(shape, "h", 40) / 2.0, 48)
        return _poly_segments(pts, 0)
    if t in ("rect", "pill"):
        w, h = _f(shape, "w", 40), _f(shape, "h", 40)
        r = min(w, h) / 2.0 if t == "pill" else _f(shape, "r", 0)
        x, y = w / 2.0, h / 2.0
        return _poly_segments([(-x, -y), (x, -y), (x, y), (-x, y)], r)
    pts = [(float(p[0]), float(p[1])) for p in shape.get("points", [])]
    pts = _clean(pts)
    if len(pts) < 3:
        raise ValueError("A drawn shape needs at least 3 points.")
    if signed_area(pts) < 0:
        pts.reverse()
    return _poly_segments(pts, _f(shape, "r", 0))


def _ellipse(a, b, n):
    return [(a * math.cos(2 * math.pi * i / n), b * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _clean(pts, tol=0.01):
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > tol or abs(p[1] - out[-1][1]) > tol:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) <= tol and abs(out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def _poly_segments(pts, radius):
    """Closed polygon with every corner rounded by radius (limited so the
    arcs fit on the edges)."""
    n = len(pts)
    if radius <= 0.01:
        return [("L", pts[i], pts[(i + 1) % n]) for i in range(n)]
    corners = []
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        u1 = _unit(_sub(b, a))
        u2 = _unit(_sub(c, b))
        cos_t = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
        theta = math.acos(cos_t)                       # turning angle
        if theta < 1e-4 or abs(theta - math.pi) < 1e-4:
            corners.append((b, b, None))
            continue
        tan_half = math.tan(theta / 2.0)
        t = radius * tan_half
        limit = 0.5 * min(_len(_sub(b, a)), _len(_sub(c, b)))
        if t > limit:
            t = limit
        r = t / tan_half
        p1 = _add(b, _mul(u1, -t))
        p2 = _add(b, _mul(u2, t))
        # centre is on the inside of the turn
        cross = u1[0] * u2[1] - u1[1] * u2[0]
        nrm = (-u1[1], u1[0]) if cross > 0 else (u1[1], -u1[0])
        centre = _add(p1, _mul(nrm, r))
        mid = _add(centre, _mul(_unit(_sub(b, centre)), r))
        corners.append((p1, p2, mid))
    out = []
    for i in range(n):
        p1, p2, mid = corners[i]
        if mid is not None:
            out.append(("A", p1, p2, mid))
        nxt = corners[(i + 1) % n][0]
        if _len(_sub(nxt, p2)) > 0.05:
            out.append(("L", p2, nxt))
    return out


# --------------------------------------------------------------------------
# Outline as points - used for drawing, area and the spec sheets
# --------------------------------------------------------------------------
def points(shape, arc_steps=8):
    """Closed outline as a list of (x, y), counter-clockwise."""
    out = []
    for s in segments(shape):
        if s[0] == "L":
            out.append(s[1])
        else:
            out.extend(arc_points(s[1], s[2], s[3], arc_steps if shape.get("type") != "circle"
                                  else 24)[:-1])
    return out


def arc_points(p0, p1, mid, steps):
    c = circle_centre(p0, mid, p1)
    if c is None:
        return [p0, p1]
    r = _len(_sub(p0, c))
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    am = math.atan2(mid[1] - c[1], mid[0] - c[0])
    a1 = math.atan2(p1[1] - c[1], p1[0] - c[0])
    # go from a0 to a1 through am
    def norm(a):
        while a < 0:
            a += 2 * math.pi
        while a >= 2 * math.pi:
            a -= 2 * math.pi
        return a
    sweep = norm(a1 - a0)
    if norm(am - a0) > sweep:
        sweep = sweep - 2 * math.pi
    return [(c[0] + r * math.cos(a0 + sweep * i / steps),
             c[1] + r * math.sin(a0 + sweep * i / steps)) for i in range(steps + 1)]


def circle_centre(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    ux = ((a[0] ** 2 + a[1] ** 2) * (b[1] - c[1]) + (b[0] ** 2 + b[1] ** 2) * (c[1] - a[1]) +
          (c[0] ** 2 + c[1] ** 2) * (a[1] - b[1])) / d
    uy = ((a[0] ** 2 + a[1] ** 2) * (c[0] - b[0]) + (b[0] ** 2 + b[1] ** 2) * (a[0] - c[0]) +
          (c[0] ** 2 + c[1] ** 2) * (b[0] - a[0])) / d
    return (ux, uy)


def signed_area(pts):
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def bbox(shape):
    pts = points(shape)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def size(shape):
    x0, y0, x1, y1 = bbox(shape)
    return x1 - x0, y1 - y0


def perimeter(shape):
    pts = points(shape, 16)
    return sum(_len(_sub(pts[i], pts[i - 1])) for i in range(len(pts)))


def area(shape):
    """Cross-section area in mm². Hollow ('wall') tubes count only the wall."""
    full = abs(signed_area(points(shape, 16)))
    wall = _f(shape, "wall", 0)
    if wall <= 0:
        return full
    if shape.get("type") == "circle":
        r = _f(shape, "d", 42) / 2.0
        ri = max(0.0, r - wall)
        return math.pi * (r * r - ri * ri)
    # thin wall approximation for other hollow shapes
    return min(full, perimeter(shape) * wall - 4 * wall * wall)


def centre_offset(shape):
    """Centre of the bounding box (shapes are drawn around it)."""
    x0, y0, x1, y1 = bbox(shape)
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0


def describe(shape):
    """Short text for schedules: 'Ø42×2.5', '40×40 R3', 'Custom 44×40'."""
    t = shape.get("type")
    wall = _f(shape, "wall", 0)
    tail = u"×{:g}".format(wall) if wall > 0 else u""
    if t == "circle":
        return u"Ø{:g}{}".format(_f(shape, "d", 42), tail)
    w, h = size(shape)
    if t == "rect":
        r = _f(shape, "r", 0)
        return u"{:g}×{:g}{}{}".format(round(w, 1), round(h, 1), tail,
                                         u" R{:g}".format(r) if r > 0 else u"")
    if t == "pill":
        return u"{:g}×{:g} round ends".format(round(w, 1), round(h, 1))
    if t == "oval":
        return u"Oval {:g}×{:g}".format(round(w, 1), round(h, 1))
    return u"Custom {:g}×{:g}".format(round(w, 1), round(h, 1))


def to_poly(shape, arc_steps=6):
    """Any shape as an editable drawn shape (for 'Draw custom')."""
    if shape.get("type") == "poly":
        return copy(shape)
    t = shape.get("type")
    if t in ("rect", "pill"):
        w, h = _f(shape, "w", 40) / 2.0, _f(shape, "h", 40) / 2.0
        r = min(w, h) if t == "pill" else _f(shape, "r", 0)
        return {"type": "poly", "r": r,
                "points": [[-w, -h], [w, -h], [w, h], [-w, h]]}
    pts = points(shape, arc_steps)
    if len(pts) > 16:
        step = int(math.ceil(len(pts) / 16.0))
        pts = pts[::step]
    out = {"type": "poly", "r": 0, "points": [[round(x, 1), round(y, 1)] for x, y in pts]}
    if "wall" in shape:
        out["wall"] = shape["wall"]
    return out


def contains(shape, x, y):
    pts = points(shape, 8)
    inside = False
    j = len(pts) - 1
    for i in range(len(pts)):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def validate(shape, label="Shape"):
    """Raise ValueError with a plain message if the shape can't be built."""
    t = shape.get("type")
    if t not in TYPES:
        raise ValueError(u"{}: unknown shape type '{}'.".format(label, t))
    if t == "poly":
        pts = _clean([(float(p[0]), float(p[1])) for p in shape.get("points", [])])
        if len(pts) < 3:
            raise ValueError(u"{}: draw at least 3 points.".format(label))
        if abs(signed_area(pts)) < 1.0:
            raise ValueError(u"{}: the drawn shape has no area.".format(label))
        if _self_intersects(pts):
            raise ValueError(u"{}: the outline crosses itself.".format(label))
    else:
        for k in ("d",) if t == "circle" else ("w", "h"):
            if _f(shape, k, 0) < 2:
                raise ValueError(u"{}: {} must be at least 2 mm.".format(label, k))
    w, h = size(shape)
    if w > 400 or h > 400:
        raise ValueError(u"{}: bigger than 400 mm, check the units (mm).".format(label))


def _self_intersects(pts):
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _cross(segs[i][0], segs[i][1], segs[j][0], segs[j][1]):
                return True
    return False


def _cross(p1, p2, p3, p4):
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)
    return (orient(p1, p2, p3) * orient(p1, p2, p4) < 0 and
            orient(p3, p4, p1) * orient(p3, p4, p2) < 0)


# --------------------------------------------------------------------------
# Bolt heads
# --------------------------------------------------------------------------
def bolt_head_points(kind, size_m):
    """Front outline of a bolt head of thread size M (e.g. 8) in mm."""
    s = float(size_m)
    if kind == "hex":
        r = s * 0.8 / math.cos(math.radians(30))
        return [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a)))
                for a in range(0, 360, 60)]
    if kind == "square":
        r = s * 0.8
        return [(-r, -r), (r, -r), (r, r), (-r, r)]
    if kind == "star":
        out = []
        for i in range(12):
            r = s * 1.05 if i % 2 == 0 else s * 0.55
            a = math.pi / 2 + i * math.pi / 6
            out.append((r * math.cos(a), r * math.sin(a)))
        return out
    if kind == "flower":
        out = []
        for i in range(60):
            a = 2 * math.pi * i / 60
            r = s * (0.8 + 0.25 * math.cos(6 * a))
            out.append((r * math.cos(a), r * math.sin(a)))
        return out
    # dome / countersunk / round
    r = s * (0.95 if kind == "dome" else 1.0)
    return _ellipse(r, r, 32)


def bolt_head_height(kind, size_m):
    s = float(size_m)
    return {"countersunk": 0.6, "dome": s * 0.55, "hex": s * 0.65,
            "square": s * 0.6, "star": s * 0.6, "flower": s * 0.5}.get(kind, s * 0.6)


# --------------------------------------------------------------------------
# tiny vector helpers
# --------------------------------------------------------------------------
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _mul(a, k):
    return (a[0] * k, a[1] * k)


def _len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1])


def _unit(a):
    l = _len(a)
    return (a[0] / l, a[1] / l) if l > 1e-12 else (0.0, 0.0)
