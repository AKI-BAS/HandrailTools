# -*- coding: utf-8 -*-
"""Lay out a railing along a path: rails, balusters, posts, plates, brackets.

Pure Python (no Revit imports), millimetres, z up.

Input is a "run":
  points : the TOP OF RAIL line, [(x, y, z), ...] (z already = nosing + height)
  side   : +1 when "away from the stair" (outward) is to the LEFT of the
           walking direction, -1 when it is to the right. Wall brackets point
           outward to the wall; side plates sit inward against the stair.
  ends   : (start, end) - put the end treatment on that end?

layout(design, run) returns plain data that revit_build turns into solids
and that the designer preview and spec sheets draw.
"""
from __future__ import division

import math

from handrail import design as dsn
from handrail import shapes

UP = (0.0, 0.0, 1.0)


# --------------------------------------------------------------------------
# vectors
# --------------------------------------------------------------------------
def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a):
    return math.sqrt(dot(a, a))


def unit(a):
    l = length(a)
    return mul(a, 1.0 / l) if l > 1e-9 else (0.0, 0.0, 0.0)


def plan(a):
    return (a[0], a[1], 0.0)


def plan_len(a):
    return math.hypot(a[0], a[1])


def lerp(a, b, t):
    return add(a, mul(sub(b, a), t))


# --------------------------------------------------------------------------
# polylines
# --------------------------------------------------------------------------
def clean(points, tol=1.0):
    """Drop repeated points and points in the middle of straight lines."""
    pts = []
    for p in points:
        p = (float(p[0]), float(p[1]), float(p[2]))
        if not pts or length(sub(p, pts[-1])) > tol:
            pts.append(p)
    out = pts[:1]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        if length(cross(unit(sub(b, a)), unit(sub(c, b)))) > 1e-4 or dot(sub(b, a), sub(c, b)) < 0:
            out.append(b)
    if len(pts) > 1:
        out.append(pts[-1])
    return out


def outward_at(points, i, side):
    """Horizontal unit vector away from the stair at point i."""
    n = len(points)
    j0, j1 = (i, i + 1) if i < n - 1 else (i - 1, i)
    d = unit(plan(sub(points[j1], points[j0])))
    if plan_len(d) < 1e-6:          # vertical piece: use a neighbour
        for k in range(n - 1):
            d = unit(plan(sub(points[k + 1], points[k])))
            if plan_len(d) > 1e-6:
                break
    left = (-d[1], d[0], 0.0)
    return mul(left, side)


def fillet(points, radius):
    """Polyline -> [("L", a, b) | ("A", a, b, mid)] with every corner bent
    by radius (smaller where the straight pieces are short)."""
    pts = clean(points)
    if len(pts) < 2:
        return []
    if radius <= 0.5 or len(pts) == 2:
        return [("L", pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    cuts = [(pts[0], pts[0], None)]
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        u1, u2 = unit(sub(b, a)), unit(sub(c, b))
        cos_t = max(-1.0, min(1.0, dot(u1, u2)))
        theta = math.acos(cos_t)
        if theta < 1e-3 or theta > math.pi - 1e-3:
            cuts.append((b, b, None))
            continue
        tan_half = math.tan(theta / 2.0)
        t = radius * tan_half
        # share each straight piece between the two bends at its ends
        lim = min(length(sub(b, a)) * (0.5 if i > 1 else 1.0),
                  length(sub(c, b)) * (0.5 if i < len(pts) - 2 else 1.0))
        t = min(t, lim)
        r = t / tan_half
        p1 = add(b, mul(u1, -t))
        p2 = add(b, mul(u2, t))
        n = unit(sub(u2, mul(u1, dot(u1, u2))))
        centre = add(p1, mul(n, r))
        mid = add(centre, mul(unit(sub(b, centre)), r))
        cuts.append((p1, p2, mid))
    cuts.append((pts[-1], pts[-1], None))
    out = []
    for i in range(len(cuts)):
        p1, p2, mid = cuts[i]
        if mid is not None:
            if out and out[-1][0] == "L":          # join exactly, no slivers
                out[-1] = ("L", out[-1][1], p1)
            elif out:
                p1 = out[-1][2]
            out.append(("A", p1, p2, mid))
        if i < len(cuts) - 1:
            nxt = cuts[i + 1][0]
            if length(sub(nxt, p2)) > 2.0:      # Revit refuses very short curves
                out.append(("L", p2, nxt))
    return out


def seg_length(s):
    if s[0] == "L":
        return length(sub(s[2], s[1]))
    a, b, m = s[1], s[2], s[3]
    chord = length(sub(b, a))
    # radius from the three points
    ab, am, mb = length(sub(b, a)), length(sub(m, a)), length(sub(b, m))
    area2 = length(cross(sub(m, a), sub(b, a)))
    if area2 < 1e-9:
        return chord
    r = ab * am * mb / (2.0 * area2)
    ang = 2.0 * math.asin(min(1.0, chord / (2.0 * r)))
    # mid on the far side -> more than a half circle (never happens for fillets)
    return r * ang


def segs_length(segs):
    return sum(seg_length(s) for s in segs)


def seg_points(s, steps=8):
    """Points along a segment (for drawing)."""
    if s[0] == "L":
        return [s[1], s[2]]
    a, b, m = s[1], s[2], s[3]
    # arc in its own plane: use a 2D frame
    n = unit(cross(sub(m, a), sub(b, a)))
    ex = unit(sub(b, a))
    ey = cross(n, ex)

    def to2(p):
        d = sub(p, a)
        return (dot(d, ex), dot(d, ey))
    pts2 = shapes.arc_points(to2(a), to2(b), to2(m), steps)
    return [add(a, add(mul(ex, x), mul(ey, y))) for x, y in pts2]


def simplify(points, min_len=150.0):
    """Remove short jogs Revit puts in a rail path at landings (goosenecks,
    little vertical steps): a short piece between two longer ones is
    replaced by the point where those two meet. End pieces are kept."""
    pts = clean(points)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(1, len(pts) - 2):
            a, b, c, e = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
            if length(sub(c, b)) >= min_len:
                continue
            if length(sub(b, a)) < min_len or length(sub(e, c)) < min_len:
                continue
            x = _meet(a, b, c, e)
            if x is None:
                continue
            pts = pts[:i] + [x] + pts[i + 2:]
            changed = True
            break
    return clean(pts)


def _meet(a, b, c, e):
    """Point halfway between the closest points of lines a-b and c-e, if the
    lines aren't parallel and the point is near b and c."""
    u, v = sub(b, a), sub(e, c)
    w = sub(a, c)
    A, B, C = dot(u, u), dot(u, v), dot(v, v)
    D, E = dot(u, w), dot(v, w)
    den = A * C - B * B
    if den < 1e-9 * A * C:
        return None
    s_ = (B * E - C * D) / den
    t_ = (A * E - B * D) / den
    p = lerp(add(a, mul(u, s_)), add(c, mul(v, t_)), 0.5)
    if length(sub(p, b)) > 400 or length(sub(p, c)) > 400:
        return None
    return p


def offset_plan(points, side, dist, up=0.0):
    """Move the line sideways (dist mm away from the stair) and up. Corners
    in plan stay sharp (offset lines meet), vertical pieces follow."""
    if abs(dist) < 1e-6 and abs(up) < 1e-6:
        return list(points)
    n = len(points)
    seg_out = []
    for i in range(n - 1):
        d = plan(sub(points[i + 1], points[i]))
        if plan_len(d) > 1e-6:
            u = unit(d)
            seg_out.append(mul((-u[1], u[0], 0.0), side))
        else:
            seg_out.append(None)
    # vertical pieces borrow a neighbour's direction
    for i in range(len(seg_out)):
        if seg_out[i] is None:
            for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(seg_out))):
                if seg_out[j] is not None:
                    seg_out[i] = seg_out[j]
                    break
    out = []
    for i, p in enumerate(points):
        a = seg_out[i - 1] if i > 0 else None
        b = seg_out[i] if i < n - 1 else None
        if a is None:
            m = b
        elif b is None:
            m = a
        else:
            s_ = add(a, b)
            if plan_len(s_) < 1e-6:
                m = a
            else:
                s_ = unit(s_)
                c = dot(s_, a)
                m = mul(s_, 1.0 / max(c, 0.2))
        m = m or (0.0, 0.0, 0.0)
        out.append((p[0] + m[0] * dist, p[1] + m[1] * dist, p[2] + up))
    return out


def mitre_pieces(points):
    """Straight pieces of a polyline with the cut plane at each inner corner:
    [(a, b, start_cut, end_cut)], a cut being (point, normal) with the normal
    pointing INTO the piece (keep that side), or None at the free ends."""
    pts = clean(points)
    out = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        start = end = None
        if i > 0:
            u1, u2 = unit(sub(pts[i], pts[i - 1])), unit(sub(b, a))
            n = unit(add(u1, u2))
            start = (a, n)
        if i < len(pts) - 2:
            u1, u2 = unit(sub(b, a)), unit(sub(pts[i + 2], b))
            n = unit(add(u1, u2))
            end = (b, mul(n, -1.0))
        out.append((a, b, start, end))
    return out


def offset_z(points, dz):
    return [(p[0], p[1], p[2] + dz) for p in points]


def stations(points):
    """Cumulative plan length at each point."""
    out = [0.0]
    for i in range(1, len(points)):
        out.append(out[-1] + plan_len(sub(points[i], points[i - 1])))
    return out


def point_at(points, st, s):
    """(point, segment index) at plan distance s along the polyline."""
    for i in range(1, len(points)):
        if s <= st[i] + 1e-6 or i == len(points) - 1:
            seg = st[i] - st[i - 1]
            t = 0.0 if seg < 1e-9 else (s - st[i - 1]) / seg
            return lerp(points[i - 1], points[i], max(0.0, min(1.0, t))), i - 1
    return points[-1], len(points) - 2


def even(_unused, length_, spacing):
    """Number of equal spaces so none is longer than spacing."""
    return max(1, int(math.ceil(length_ / float(spacing) - 1e-6)))


# --------------------------------------------------------------------------
# the layout
# --------------------------------------------------------------------------
def _ends(points, d, side, starts=True, ends=True):
    """Add horizontal extensions and end treatments to the top-of-rail line."""
    e = d["ends"]
    ext = float(e["extension"])
    kind = e["type"]
    wall = float(d["brackets"]["offset"]) if d["brackets"]["on"] else 70.0
    drop = max(100.0, float(e["radius"]) * 1.2)
    pts = list(points)

    def treat(p_end, p_prev, out_dir_sign):
        # direction continuing past the end, in plan
        dirp = unit(plan(sub(p_end, p_prev)))
        extra = []
        q = p_end
        if ext > 0.5 and plan_len(dirp) > 1e-6:
            q = add(p_end, mul(dirp, ext))
            extra.append(q)
        if kind == "wall_return":
            o = outward_at([p_prev, p_end], 1, side)
            extra.append(add(q, mul(o, wall)))
        elif kind == "drop":
            extra.append(add(q, (0.0, 0.0, -drop)))
        return extra

    if ends:
        pts = pts + treat(pts[-1], pts[-2], 1)
    if starts:
        pre = treat(points[0], points[1], -1)
        pts = list(reversed(pre)) + pts
    return pts


def is_flight(points, i, slope=0.1):
    """Is piece i of the line sloping (a flight) rather than level (a landing)?"""
    a, b = points[i], points[i + 1]
    h = plan_len(sub(b, a))
    return h > 1e-6 and abs(b[2] - a[2]) / h > slope


def project_station(points, st, xy):
    """Plan distance along the line of the point nearest to xy (plan)."""
    best, best_s = None, 0.0
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        d = (b[0] - a[0], b[1] - a[1])
        L2 = d[0] * d[0] + d[1] * d[1]
        if L2 < 1e-9:
            continue
        t = max(0.0, min(1.0, ((xy[0] - a[0]) * d[0] + (xy[1] - a[1]) * d[1]) / L2))
        q = (a[0] + d[0] * t, a[1] + d[1] * t)
        dist = math.hypot(xy[0] - q[0], xy[1] - q[1])
        if best is None or dist < best:
            best, best_s = dist, st[i] + (st[i + 1] - st[i]) * t
    return best_s, best


def post_stations(d, line, st, treads=None):
    """Where posts go, as plan distances along the line.

    Fixed posts first: near each end, and at every corner (a turn in plan or
    a change of slope, e.g. flight to landing) as the design says: on the
    corner, set back along both sides, or none. Between fixed posts, equal
    spaces no longer than the max spacing. On flights, posts then move to
    the middle of the nearest tread when the stair's treads are known, so
    the side plates land on solid stair, not on a step corner."""
    pp = d["posts"]
    total = st[-1]
    spacing = float(pp["spacing"])
    post_w = shapes.size(pp["profile"])[0]
    inset = max(50.0, post_w)
    fixed = [min(inset, total / 2.0), max(total - inset, total / 2.0)]
    mode = pp.get("corners", "setback")
    sb = float(pp.get("setback", 150))
    for i in range(1, len(line) - 1):
        s0 = st[i]
        if mode == "corner":
            fixed.append(s0)
        elif mode == "setback":
            before = s0 - min(sb, (s0 - st[i - 1]) / 2.0)
            after = s0 + min(sb, (st[i + 1] - s0) / 2.0)
            fixed.extend([before, after])
    fixed = sorted(f for f in fixed if 0.0 <= f <= total)
    out = []
    for a, b in zip(fixed, fixed[1:]):
        n = even(None, b - a, spacing) if b - a > 1.0 else 0
        out.append(a)
        for k in range(1, n):
            out.append(a + (b - a) * k / float(n))
    out.append(fixed[-1])
    # snap posts on flights to tread centres
    if treads and pp.get("on_flights", "treads") == "treads":
        centres = []
        for xy in treads:
            s_, dist = project_station(line, st, xy)
            if dist is not None and dist < 3000:
                centres.append(s_)
        centres.sort()
        snapped = []
        for s_ in out:
            p, i = point_at(line, st, s_)
            on_corner = any(abs(s_ - c_) < 1.0 for c_ in st[1:-1])
            if centres and is_flight(line, i) and not on_corner:
                c = min(centres, key=lambda c_: abs(c_ - s_))
                # only within the same flight
                pc, ic = point_at(line, st, c)
                if ic == i and abs(c - s_) < spacing / 2.0:
                    s_ = c
            snapped.append(s_)
        out = snapped
    # drop posts that ended up on top of each other
    clean_ = []
    for s_ in sorted(out):
        if not clean_ or s_ - clean_[-1] > max(post_w * 1.5, 60.0):
            clean_.append(s_)
    return clean_


def trim_ends(points, start, end):
    """Extend (+) or trim (−) the line at its start and end, along the first
    and last pieces."""
    pts = list(points)

    def at_start(pts, mm):
        if mm >= 0:
            u = unit(sub(pts[0], pts[1]))
            return [add(pts[0], mul(u, mm))] + pts[1:]
        mm = -mm
        while len(pts) > 2 and length(sub(pts[1], pts[0])) <= mm:
            mm -= length(sub(pts[1], pts[0]))
            pts = pts[1:]
        L = length(sub(pts[1], pts[0]))
        return [lerp(pts[0], pts[1], min(mm / L, 0.95))] + pts[1:]

    if abs(start) > 0.01:
        pts = at_start(pts, float(start))
    if abs(end) > 0.01:
        pts = list(reversed(at_start(list(reversed(pts)), float(end))))
    return pts


def layout(d, run):
    """Everything to build for one run of railing. See module doc."""
    d = dsn.merged(d)
    side = run.get("side", 1)
    out_mm, up_mm = dsn.placement_offset(d)
    top_line = offset_plan(simplify(run["points"]), side, out_mm, up_mm)
    top_line = clean(trim_ends(top_line, float(d["place"].get("start", 0)),
                               float(d["place"].get("end", 0))))
    if len(top_line) < 2:
        raise ValueError("The path needs at least two points.")
    H = float(d["height"])
    nosing = offset_z(top_line, -H)
    st = stations(top_line)
    total = st[-1]
    radius = float(d["ends"]["radius"])

    top_prof = d["top"]["profile"]
    tx0, ty0, tx1, ty1 = shapes.bbox(top_prof)
    # the profile's origin runs along this line; its top touches the top line
    top_centre = offset_z(top_line, -ty1)

    ends = run.get("ends", (True, True))
    with_ends = _ends(top_centre, d, side, ends[0], ends[1])
    mitre = d["ends"].get("corners") == "mitre"
    if mitre:
        radius = 0.0
    out = {
        "side": side,
        "mitre": mitre,
        "top_line": top_line,
        "top_points": clean(with_ends),
        "nosing": nosing,
        "top": fillet(with_ends, radius),
        "bottom": None,
        "bars": [],
        "balusters": [],
        "posts": [],
        "brackets": [],
        "warnings": [],
    }

    # -- what the infill stands on
    floor_dz = float(d["infill"]["gap_bottom"])      # above nosing
    if d["bottom"]["on"]:
        bh = float(d["bottom"]["height"])
        b_line = offset_z(nosing, bh)
        out["bottom"] = fillet(b_line, radius)
        out["bottom_points"] = clean(b_line)
        bx0, by0, bx1, by1 = shapes.bbox(d["bottom"]["profile"])
        floor_dz = bh + by1

    # -- stations for posts (plan distance along the run)
    post_w = shapes.size(d["posts"]["profile"])[0] if d["posts"]["on"] else 0.0
    post_s = []
    if d["posts"]["on"]:
        post_s = post_stations(d, top_line, st, run.get("treads"))

    # -- infill
    kind = d["infill"]["type"]
    if kind == "balusters":
        bw = shapes.size(d["infill"]["profile"])[0]
        pitch = float(d["infill"]["max_gap"]) + bw
        bounds = post_s if post_s else [0.0, total]
        if not post_s:
            bounds = [0.0] + [s for s in st[1:-1]] + [total]
        gap = float(d["infill"]["max_gap"])
        for a, b in zip(bounds, bounds[1:]):
            # clear span between the post faces (or corners) at each end;
            # n balusters leave n + 1 equal gaps, none wider than max_gap
            ia = post_w / 2.0 if post_s else 0.0
            span = (b - a) - (post_w if post_s else 0.0)
            if span <= gap:
                continue
            n = int(math.ceil((span - gap) / pitch - 1e-6))
            g = (span - n * bw) / (n + 1)
            for k in range(n):
                s = a + ia + g + bw / 2.0 + k * (g + bw)
                p_top, _ = point_at(top_line, st, s)
                p_nos, _ = point_at(nosing, st, s)
                top = add(p_top, (0.0, 0.0, -(ty1 - ty0)))
                base = add(p_nos, (0.0, 0.0, floor_dz))
                if top[2] - base[2] > 20:
                    out["balusters"].append((base, top))
        if not d["bottom"]["on"] and not d["posts"]["on"]:
            out["warnings"].append(u"Balusters have nothing at the bottom to fix to.")
    elif kind == "bars":
        n = max(1, int(d["infill"]["bars"]))
        top_dz = -(ty1 - ty0)                              # rail underside
        low = -H + floor_dz
        space = (top_dz - low) / (n + 1)
        for k in range(1, n + 1):
            line = offset_z(top_line, top_dz - space * k)
            out["bars"].append(fillet(line, radius))
            out.setdefault("bars_points", []).append(clean(line))

    # -- posts and their plates
    if d["posts"]["on"]:
        pp = d["posts"]
        pw, pd_ = shapes.size(pp["profile"])
        t = float(pp["plate_t"])
        plw, plh = shapes.size(pp["plate"])
        for s in post_s:
            p_top, i = point_at(top_line, st, s)
            p_nos, _ = point_at(nosing, st, s)
            o = outward_at(top_line, i, side)
            tang = unit(plan(sub(top_line[i + 1], top_line[i])))
            top = add(p_top, (0.0, 0.0, -(ty1 - ty0) * 0.5))   # into the rail
            if pp["mount"] == "side":
                drop = float(pp["drop_flight"]) if is_flight(top_line, i) else float(pp["drop"])
                base = add(p_nos, (0.0, 0.0, -drop))
                # plate between the post and the stair, facing outward
                c = add(add(base, mul(o, -(pw / 2.0 + t / 2.0))), (0.0, 0.0, plh / 2.0))
                plate = {"centre": c, "x": tang, "y": UP, "n": o, "t": t,
                         "face": add(c, mul(o, t / 2.0))}
            else:
                base = add(p_nos, (0.0, 0.0, -float(pp["top_offset"])))
                c = add(base, (0.0, 0.0, t / 2.0))
                plate = {"centre": c, "x": tang, "y": o, "n": UP, "t": t,
                         "face": add(c, (0.0, 0.0, t / 2.0))}
                base = add(base, (0.0, 0.0, t))
            out["posts"].append({"base": base, "top": top, "plate": plate, "s": s})

    # -- wall brackets
    if d["brackets"]["on"]:
        bk = d["brackets"]
        edge = min(150.0, total / 4.0)
        span = total - 2 * edge
        n = even(None, span, float(bk["spacing"])) if span > 1 else 0
        ss = [edge + span * k / n for k in range(n + 1)] if n else [total / 2.0]
        rt = float(bk["rosette_t"])
        for s in ss:
            p_top, i = point_at(top_line, st, s)
            o = outward_at(top_line, i, side)
            tang = unit(plan(sub(top_line[i + 1], top_line[i])))
            saddle = add(p_top, (0.0, 0.0, -(ty1 - ty0)))
            # the rail centre is "offset" from the wall face
            centre_xy_shift = -(tx0 + tx1) / 2.0
            elbow = add(saddle, (0.0, 0.0, -float(bk["drop"])))
            wall = add(elbow, mul(o, float(bk["offset"]) + centre_xy_shift))
            rosette = add(wall, mul(o, -rt / 2.0))
            out["brackets"].append({
                "saddle": saddle, "elbow": elbow, "arm_end": add(wall, mul(o, -rt)),
                "wall": wall, "plate": {"centre": rosette, "x": tang, "y": UP,
                                        "n": mul(o, -1.0), "t": rt,
                                        "face": add(rosette, mul(o, -rt / 2.0))},
                "s": s})
    return out


def plate_point(plate, x, y):
    """A point on a plate's front face from plate coordinates (mm)."""
    return add(plate["face"], add(mul(plate["x"], x), mul(plate["y"], y)))


# --------------------------------------------------------------------------
# quantities
# --------------------------------------------------------------------------
def kg(shape, length_mm, material):
    return shapes.area(shape) * length_mm * dsn.DENSITY.get(material, 7850) * 1e-9


def plate_kg(shape, t, material):
    return abs(shapes.signed_area(shapes.points(shape, 16))) * t * \
        dsn.DENSITY.get(material, 7850) * 1e-9


def quantities(d, layouts):
    """Parts list rows: {part, profile, finish, material, qty, length, kg}."""
    d = dsn.merged(d)
    rows = []

    def row(part, prof, key, qty, length_mm, weight):
        rows.append({"part": part, "profile": prof, "material": d[key]["material"],
                     "finish": d[key]["finish"], "qty": qty,
                     "length": round(length_mm), "kg": weight})

    for lay in layouts:
        L = segs_length(lay["top"])
        row(u"Top rail", shapes.describe(d["top"]["profile"]), "top", 1, L,
            kg(d["top"]["profile"], L, d["top"]["material"]))
        if lay["bottom"]:
            L = segs_length(lay["bottom"])
            row(u"Bottom rail", shapes.describe(d["bottom"]["profile"]), "bottom", 1, L,
                kg(d["bottom"]["profile"], L, d["bottom"]["material"]))
        for bar in lay["bars"]:
            L = segs_length(bar)
            row(u"Infill bar", shapes.describe(d["infill"]["profile"]), "infill", 1, L,
                kg(d["infill"]["profile"], L, d["infill"]["material"]))
        for base, top in lay["balusters"]:
            L = top[2] - base[2]
            row(u"Baluster", shapes.describe(d["infill"]["profile"]), "infill", 1, L,
                kg(d["infill"]["profile"], L, d["infill"]["material"]))
        for p in lay["posts"]:
            L = p["top"][2] - p["base"][2]
            row(u"Post", shapes.describe(d["posts"]["profile"]), "posts", 1, L,
                kg(d["posts"]["profile"], L, d["posts"]["material"]))
            row(u"Post plate", u"{} t{:g}".format(shapes.describe(d["posts"]["plate"]),
                                                  float(d["posts"]["plate_t"])), "posts", 1, 0,
                plate_kg(d["posts"]["plate"], float(d["posts"]["plate_t"]),
                         d["posts"]["material"]))
        for b in lay["brackets"]:
            arm = float(d["brackets"]["drop"]) + float(d["brackets"]["offset"])
            ad = float(d["brackets"]["arm_d"])
            w = kg({"type": "circle", "d": ad}, arm, d["brackets"]["material"]) + \
                plate_kg(d["brackets"]["rosette"], float(d["brackets"]["rosette_t"]),
                         d["brackets"]["material"])
            row(u"Wall bracket", u"Ø{:g} arm, {}".format(ad, shapes.describe(
                d["brackets"]["rosette"])), "brackets", 1, 0, w)
    n_bolts = sum(len(lay["posts"]) for lay in layouts) * len(d["posts"]["bolts"]) + \
        sum(len(lay["brackets"]) for lay in layouts) * len(d["brackets"]["bolts"])
    if n_bolts:
        rows.append({"part": u"Bolt", "profile": u"M{} {}".format(
            int(d["bolts"]["size"]), d["bolts"]["head"]), "material": d["bolts"]["material"],
            "finish": d["bolts"]["finish"], "qty": n_bolts, "length": 0, "kg": 0.0})
    return combine(rows)


def combine(rows, step=1):
    """Identical rows (part, profile, finish, length) become one with a qty."""
    out = {}
    order = []
    for r in rows:
        key = (r["part"], r["profile"], r["finish"], int(round(r["length"] / step)) * step)
        if key not in out:
            out[key] = dict(r)
            out[key]["length"] = key[3]
            order.append(key)
        else:
            out[key]["qty"] += r["qty"]
            out[key]["kg"] += r["kg"]
    return [out[k] for k in order]


# --------------------------------------------------------------------------
# a sample stair, for previews and the spec sheet elevation
# --------------------------------------------------------------------------
SAMPLE = {"risers": 8, "rise": 175.0, "going": 250.0, "landing": 900.0}


def sample_run(d, stair=None):
    """A straight stair with a landing at each end, rail on its outward side."""
    s = dict(SAMPLE)
    s.update(stair or {})
    H = float(dsn.merged(d)["height"])
    n, r, g, L = s["risers"], s["rise"], s["going"], s["landing"]
    x_first = L                         # first riser
    slope = r / g
    x_top = x_first + (n - 1) * g       # top landing nosing
    # nosing line meets the floor at x_first - g and the top landing at x_top
    pts = [(0.0, 0.0, H), (x_first - g, 0.0, H), (x_top, 0.0, n * r + H),
           (x_top + L, 0.0, n * r + H)]
    steps = [(0.0, 0.0)]
    for k in range(1, n):
        steps.append((x_first + (k - 1) * g, (k - 1) * r))
        steps.append((x_first + (k - 1) * g, k * r))
    steps.append((x_top, (n - 1) * r))
    steps.append((x_top, n * r))
    steps.append((x_top + L, n * r))
    _ = slope
    treads = [[x_first + (k - 1) * g + g / 2.0, 0.0] for k in range(1, n)]
    return {"points": pts, "side": -1, "ends": (True, True), "steps": steps, "treads": treads}
