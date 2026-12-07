# -*- coding: utf-8 -*-
"""Spec sheets: dimensioned drawings and parts list as one printable HTML file.

Pure Python (no Revit imports). Open the file in a browser and print to PDF
(A3 landscape). Every drawing is SVG, so it stays sharp at any zoom.

  html(design, rows=None, project=None) -> unicode
    rows: parts list from path.quantities (the real model when exported from
    Revit); without rows a typical flight is used and labelled as such.
"""
from __future__ import division

import datetime
import math

from handrail import design as dsn
from handrail import path, shapes

INK = "#16181B"
MUTED = "#8A9097"
ACCENT = "#E0623A"
LINE = "#C9CDD2"


def esc(s):
    s = u"{}".format(s)
    return (s.replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")
            .replace(u'"', u"&quot;"))


def fmt(v):
    v = round(float(v), 1)
    return u"{:g}".format(v)


# --------------------------------------------------------------------------
# a tiny SVG canvas in mm with y up
# --------------------------------------------------------------------------
class Svg(object):
    def __init__(self, w, h, bounds, pad=40, max_scale=None):
        """bounds: (x0, y0, x1, y1) in mm, fitted into w × h px."""
        self.w, self.h = w, h
        x0, y0, x1, y1 = bounds
        bw, bh = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
        self.k = min((w - 2 * pad) / bw, (h - 2 * pad) / bh)
        if max_scale:
            self.k = min(self.k, max_scale)
        self.ox = (w - bw * self.k) / 2.0 - x0 * self.k
        self.oy = (h + bh * self.k) / 2.0 + y0 * self.k
        self.parts = []

    def p(self, x, y):
        return (float(self.ox + x * self.k), float(self.oy - y * self.k))

    def poly(self, pts, fill="none", stroke=INK, sw=1.2, closed=True, dash=None, extra=""):
        d = u" ".join(u"{:.2f},{:.2f}".format(*self.p(x, y)) for x, y in pts)
        tag = "polygon" if closed else "polyline"
        da = u' stroke-dasharray="{}"'.format(dash) if dash else u""
        self.parts.append(u'<{} points="{}" fill="{}" stroke="{}" stroke-width="{}"{} '
                          u'stroke-linejoin="round" {}/>'.format(tag, d, fill, stroke, sw, da, extra))

    def line(self, a, b, stroke=INK, sw=1.0, dash=None):
        self.poly([a, b], stroke=stroke, sw=sw, closed=False, dash=dash)

    def circle(self, c, r, fill="none", stroke=INK, sw=1.0):
        x, y = self.p(*c)
        r = float(r)
        self.parts.append(u'<circle cx="{:.2f}" cy="{:.2f}" r="{:.2f}" fill="{}" stroke="{}" '
                          u'stroke-width="{}"/>'.format(x, y, r * self.k, fill, stroke, sw))

    def text(self, at, s, size=11, anchor="middle", color=INK, weight=400, rotate=0, px=None):
        x, y = px if px else self.p(*at)
        x, y = float(x), float(y)      # IronPython ints refuse "{:.2f}"
        rot = u' transform="rotate({} {:.2f} {:.2f})"'.format(rotate, x, y) if rotate else u""
        self.parts.append(u'<text x="{:.2f}" y="{:.2f}" font-size="{}" text-anchor="{}" '
                          u'fill="{}" font-weight="{}"{}>{}</text>'.format(
                              x, y, size, anchor, color, weight, rot, esc(s)))

    def dim(self, a, b, off, label=None, size=10):
        """Dimension between a and b (mm), offset 'off' px to the left of a->b."""
        (ax, ay), (bx, by) = self.p(*a), self.p(*b)
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return
        # screen y points down: left of a->b is (dy, -dx)
        nx, ny = dy / L * off, -dx / L * off
        a2, b2 = (ax + nx, ay + ny), (bx + nx, by + ny)
        ext = 4 if off > 0 else -4
        ex, ey = dy / L * ext, -dx / L * ext
        out = []
        for (px_, py_), (qx, qy) in (((ax, ay), a2), ((bx, by), b2)):
            out.append(u'<line x1="{:.2f}" y1="{:.2f}" x2="{:.2f}" y2="{:.2f}"/>'.format(
                px_ + nx * 0.15, py_ + ny * 0.15, qx + ex, qy + ey))
        out.append(u'<line x1="{:.2f}" y1="{:.2f}" x2="{:.2f}" y2="{:.2f}"/>'.format(
            a2[0], a2[1], b2[0], b2[1]))
        # architectural ticks
        tx, ty = (dx / L + -dy / L) * 4, (dy / L + dx / L) * 4
        for q in (a2, b2):
            out.append(u'<line x1="{:.2f}" y1="{:.2f}" x2="{:.2f}" y2="{:.2f}" '
                       u'stroke-width="1.4"/>'.format(q[0] - tx, q[1] - ty, q[0] + tx, q[1] + ty))
        mx, my = (a2[0] + b2[0]) / 2.0, (a2[1] + b2[1]) / 2.0
        ang = math.degrees(math.atan2(dy, dx))
        if ang > 90 or ang < -90:
            ang += 180
        sg = 1 if off >= 0 else -1
        sx, sy = dy / L * 8 * sg, -dx / L * 8 * sg
        if label is None:
            label = fmt(path.length((b[0] - a[0], b[1] - a[1], 0)))
        self.parts.append(u'<g stroke="{}" stroke-width="0.7" fill="none">{}</g>'.format(
            INK, u"".join(out)))
        self.parts.append(u'<text x="{:.2f}" y="{:.2f}" font-size="{}" text-anchor="middle" '
                          u'fill="{}" transform="rotate({:.1f} {:.2f} {:.2f})" '
                          u'dominant-baseline="central">{}</text>'.format(
                              mx + sx, my + sy, size, INK, ang, mx + sx, my + sy, esc(label)))

    def leader(self, at, label, to_px, anchor="start"):
        x, y = self.p(*at)
        tx, ty = float(to_px[0]), float(to_px[1])      # IronPython ints refuse "{:.1f}"
        self.parts.append(u'<circle cx="{:.1f}" cy="{:.1f}" r="2.2" fill="{}"/>'.format(x, y, INK))
        self.parts.append(u'<polyline points="{:.1f},{:.1f} {:.1f},{:.1f} {:.1f},{:.1f}" '
                          u'fill="none" stroke="{}" stroke-width="0.6" stroke-dasharray="2 2"/>'
                          .format(x, y, tx, ty, tx + (60 if anchor == "start" else -60), ty, INK))
        self.parts.append(u'<text x="{:.1f}" y="{:.1f}" font-size="11" text-anchor="{}" '
                          u'fill="{}">{}</text>'.format(tx + (64 if anchor == "start" else -64),
                                                        ty + 4, anchor, INK, esc(label)))

    def raw(self, s):
        self.parts.append(s)

    def svg(self):
        return (u'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" '
                u'height="{h}" style="max-width:100%;height:auto" font-family="Helvetica Neue, Arial, sans-serif">{body}</svg>'
                .format(w=self.w, h=self.h, body=u"".join(self.parts)))


def _hatch_def(id_="h"):
    return (u'<defs><pattern id="{}" width="6" height="6" patternUnits="userSpaceOnUse" '
            u'patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" stroke="{}" '
            u'stroke-width="0.6"/></pattern></defs>'.format(id_, MUTED))


def _light(hexcol, k=0.55):
    h = hexcol.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = [int(v + (255 - v) * k) for v in (r, g, b)]
    return u"#{:02X}{:02X}{:02X}".format(r, g, b)


# --------------------------------------------------------------------------
# drawings
# --------------------------------------------------------------------------
def profile_svg(shape, finish, w=240, h=220):
    x0, y0, x1, y1 = shapes.bbox(shape)
    span = max(x1 - x0, y1 - y0, 20)
    s = Svg(w, h, (x0 - span * 0.35, y0 - span * 0.35, x1 + span * 0.35, y1 + span * 0.35), pad=34)
    col = dsn.finish_hex(finish)
    pts = shapes.points(shape, 10)
    s.poly(pts, fill=_light(col, 0.35), stroke=INK, sw=1.4)
    wall = float(shape.get("wall", 0) or 0)
    if wall > 0 and shape.get("type") == "circle":
        s.circle((0, 0), float(shape["d"]) / 2.0 - wall, fill="#FFFFFF", stroke=INK, sw=1)
    elif wall > 0 and shape.get("type") == "rect":
        inner = {"type": "rect", "w": float(shape["w"]) - 2 * wall,
                 "h": float(shape["h"]) - 2 * wall, "r": max(0, float(shape.get("r", 0)) - wall)}
        if inner["w"] > 1 and inner["h"] > 1:
            s.poly(shapes.points(inner, 8), fill="#FFFFFF", stroke=INK, sw=1)
    # centre lines
    s.line((x0 - span * 0.2, (y0 + y1) / 2), (x1 + span * 0.2, (y0 + y1) / 2), stroke=MUTED,
           sw=0.5, dash="8 3 2 3")
    s.line(((x0 + x1) / 2, y0 - span * 0.2), ((x0 + x1) / 2, y1 + span * 0.2), stroke=MUTED,
           sw=0.5, dash="8 3 2 3")
    if shape.get("type") == "circle":
        d = float(shape["d"])
        s.dim((-d / 2, y1), (d / 2, y1), 22, u"Ø{}".format(fmt(d)))
    else:
        s.dim((x0, y0), (x1, y0), -20)
        s.dim((x1, y0), (x1, y1), -20)
        r = float(shape.get("r", 0) or 0)
        if r > 0 and shape.get("type") != "pill":
            s.text((x1, y1), u"R{}".format(fmt(r)), size=10, anchor="start",
                   px=(s.p(x1, y1)[0] + 6, s.p(x1, y1)[1] - 6))
    if wall > 0:
        s.text(None, u"wall t = {}".format(fmt(wall)), size=10, color=MUTED, px=(w / 2, h - 6))
    return s.svg()


def plate_svg(shape, bolts, t, d, w=300, h=300):
    x0, y0, x1, y1 = shapes.bbox(shape)
    span = max(x1 - x0, y1 - y0)
    s = Svg(w, h, (x0 - span * 0.3, y0 - span * 0.12, x1 + span * 0.12, y1 + span * 0.3),
            pad=30)
    s.poly(shapes.points(shape, 10), fill="#FFFFFF", stroke=INK, sw=1.4)
    size = float(d["bolts"]["size"])
    for bx, by in bolts:
        s.circle((bx, by), size / 2.0 + 1, stroke=INK, sw=1)
        s.circle((bx, by), size * 0.85, stroke=MUTED, sw=0.6)
        s.line((bx - size, by), (bx + size, by), stroke=MUTED, sw=0.4)
        s.line((bx, by - size), (bx, by + size), stroke=MUTED, sw=0.4)
    # chain dimensions like a workshop drawing: left side (y) and top (x)
    ys = sorted(set([round(y0, 1), round(y1, 1)] + [round(b[1], 1) for b in bolts]))
    xs = sorted(set([round(x0, 1), round(x1, 1)] + [round(b[0], 1) for b in bolts]))
    for a, b in zip(ys, ys[1:]):
        if b - a > 0.5:
            s.dim((x0, a), (x0, b), 22)
    if len(ys) > 2:
        s.dim((x0, y0), (x0, y1), 52)
    for a, b in zip(xs, xs[1:]):
        if b - a > 0.5:
            s.dim((a, y1), (b, y1), 22)
    if len(xs) > 2:
        s.dim((x0, y1), (x1, y1), 52)
    r = float(shape.get("r", 0) or 0)
    if shape.get("type") == "pill":
        r = min(shapes.size(shape)) / 2.0
    if shape.get("type") == "circle":
        s.text(None, u"Ø{}".format(fmt(shape["d"])), size=10, anchor="start",
               px=(s.p(x1, y0)[0] - 10, s.p(x1, y0)[1] + 14))
    elif r > 0:
        s.text(None, u"R{}".format(fmt(r)), size=10, anchor="start",
               px=(s.p(x1, y1)[0] + 4, s.p(x1, y1)[1] + 2))
    s.text(None, u"t = {} · {} × M{} {}".format(fmt(t), len(bolts), int(size), d["bolts"]["head"]),
           size=10, color=MUTED, px=(w / 2, h - 6))
    return s.svg()


def bolt_svg(d, w=200, h=150):
    b = d["bolts"]
    size = float(b["size"])
    if b["head"] == "custom" and b.get("shape"):
        pts = shapes.points(b["shape"], 8)
    else:
        pts = shapes.bolt_head_points(b["head"], size)
    hh = shapes.bolt_head_height(b["head"], size)
    rx = max(abs(p[0]) for p in pts)
    s = Svg(w, h, (-rx * 1.3, -rx * 1.6, rx * 2.2 + hh + size * 3.5, rx * 1.6), pad=18)
    col = _light(dsn.finish_hex(b["finish"]), 0.3)
    s.poly(pts, fill=col, stroke=INK, sw=1.2)
    if b["head"] in ("dome", "countersunk", "star", "flower") or b["head"] == "custom":
        # drive recess
        s.poly([(size * 0.3 * math.cos(a * math.pi / 3), size * 0.3 * math.sin(a * math.pi / 3))
                for a in range(6)], stroke=INK, sw=0.8)
    # side view: head + shank
    sx = rx * 2.0
    taper = 0.6 if b["head"] == "dome" else 1
    s.poly([(sx, -rx * taper), (sx + hh, -rx), (sx + hh, rx), (sx, rx * taper)], fill=col, sw=1)
    s.poly([(sx + hh, -size / 2), (sx + hh + size * 3.2, -size / 2),
            (sx + hh + size * 3.2, size / 2), (sx + hh, size / 2)], fill="url(#h)", sw=0.8)
    s.raw(_hatch_def())
    s.text(None, u"M{} · {}".format(int(size), b["head"]), size=10, color=MUTED,
           px=(w / 2, h - 4))
    return s.svg()


def bracket_svg(d, w=300, h=260):
    bk, top = d["brackets"], d["top"]["profile"]
    x0, y0, x1, y1 = shapes.bbox(top)
    off, drop, ad, rt = (float(bk["offset"]), float(bk["drop"]), float(bk["arm_d"]),
                         float(bk["rosette_t"]))
    rw, rh = shapes.size(bk["rosette"])
    under = y0
    elbow_y = under - drop
    wall_x = off
    s = Svg(w, h, (x0 - 40, elbow_y - rh / 2 - 30, wall_x + 60, y1 + 40), pad=26)
    s.raw(_hatch_def())
    # wall
    s.poly([(wall_x, elbow_y - rh), (wall_x + 40, elbow_y - rh), (wall_x + 40, y1 + 30),
            (wall_x, y1 + 30)], fill="url(#h)", stroke=INK, sw=1)
    col = _light(dsn.finish_hex(bk["finish"]), 0.4)
    s.poly([(wall_x - rt, elbow_y - rh / 2), (wall_x, elbow_y - rh / 2),
            (wall_x, elbow_y + rh / 2), (wall_x - rt, elbow_y + rh / 2)], fill=col, sw=1.2)
    r = ad / 2.0
    s.poly([(-r, under), (r, under), (r, elbow_y + r), (wall_x - rt, elbow_y + r),
            (wall_x - rt, elbow_y - r), (-r, elbow_y - r)], fill=col, sw=1.2)
    s.poly(shapes.points(top, 10), fill=_light(dsn.finish_hex(d["top"]["finish"]), 0.35),
           sw=1.4)
    s.dim((0, y1), (wall_x, y1), 22, fmt(off))
    s.dim((-r, under), (-r, elbow_y), 28, fmt(drop))
    s.text(None, u"Wall bracket Ø{} arm · rosette {} t{}".format(
        fmt(ad), shapes.describe(bk["rosette"]), fmt(rt)), size=10, color=MUTED,
        px=(w / 2, h - 6))
    return s.svg()


def fixing_svg(d, w=300, h=300):
    """Side fixing of a post to the stair stringer, in section."""
    pp = d["posts"]
    pw, pd_ = shapes.size(pp["profile"])
    t = float(pp["plate_t"])
    plw, plh = shapes.size(pp["plate"])
    drop = float(pp["drop"])
    size = float(d["bolts"]["size"])
    s = Svg(w, h, (-160, -drop - 110, pd_ + t + 110, 140), pad=26)
    s.raw(_hatch_def())
    # stair (concrete) to the left of x = 0, top at nosing 0
    if pp["mount"] == "side":
        s.poly([(-150, -drop - 60), (0, -drop - 60), (0, 0), (-150, 0)], fill="url(#h)", sw=1)
        col = _light(dsn.finish_hex(pp["finish"]), 0.4)
        base = -drop
        s.poly([(0, base), (t, base), (t, base + plh), (0, base + plh)], fill=col, sw=1.2)
        s.poly([(t, base), (t + pd_, base), (t + pd_, 130), (t, 130)], fill=col, sw=1.2)
        ys = sorted(set(b[1] for b in pp["bolts"]))
        for by in ys:
            yy = base + plh / 2.0 + by
            s.poly([(-size * 6, yy - size / 2), (0, yy - size / 2), (0, yy + size / 2),
                    (-size * 6, yy + size / 2)], fill="#FFFFFF", sw=0.8)
        s.line((-150, 0), (pd_ + t + 60, 0), stroke=MUTED, sw=0.6, dash="6 3")
        s.text((pd_ + t + 62, 0), u"nosing line", size=9, anchor="start", color=MUTED)
        s.dim((t + pd_, 0), (t + pd_, base), 26, fmt(drop))
        s.dim((-150, base), (-150, base + plh), 18, fmt(plh))
        label = u"Side fixing · plate t{} · M{} anchors".format(fmt(t), int(size))
    else:
        s.poly([(-150, -80), (pd_ + 150, -80), (pd_ + 150, 0), (-150, 0)], fill="url(#h)", sw=1)
        col = _light(dsn.finish_hex(pp["finish"]), 0.4)
        s.poly([(-plw / 2, 0), (plw / 2, 0), (plw / 2, t), (-plw / 2, t)], fill=col, sw=1.2)
        s.poly([(-pw / 2, t), (pw / 2, t), (pw / 2, 130), (-pw / 2, 130)], fill=col, sw=1.2)
        for bx in sorted(set(b[0] for b in pp["bolts"])):
            s.poly([(bx - size / 2, -size * 6), (bx + size / 2, -size * 6),
                    (bx + size / 2, t), (bx - size / 2, t)], fill="#FFFFFF", sw=0.8)
        s.dim((-plw / 2, t), (plw / 2, t), 40, fmt(plw))
        label = u"Base plate t{} on tread · M{} anchors".format(fmt(t), int(size))
    s.text(None, label, size=10, color=MUTED, px=(w / 2, h - 6))
    return s.svg()


def elevation_svg(d, w=900, h=520, labels=True):
    run = path.sample_run(d)
    lay = path.layout(d, run)
    xs = [p[0] for p in run["steps"]]
    zs = [p[1] for p in run["steps"]]
    H = float(d["height"])
    right = max(xs) + 1500 if labels else max(xs) + 150
    s = Svg(w, h, (min(xs) - 420, min(zs) - 260, right, max(zs) + H + 160), pad=20)
    s.raw(_hatch_def())
    steps = run["steps"]
    s.poly(steps + [(steps[-1][0], -200), (steps[0][0], -200)], fill="#EDEEF0", stroke=INK, sw=1)

    def col(key):
        return dsn.finish_hex(d[key]["finish"])

    def draw_segs(segs, shape, key):
        x0, y0, x1, y1 = shapes.bbox(shape)
        th = max((y1 - y0) * s.k, 1.6)
        pts = []
        for sg in segs:
            pp = path.seg_points(sg, 8)
            pts.extend(pp if not pts else pp[1:])
        s.poly([(p[0], p[2] + (y0 + y1) / 2.0) for p in pts], closed=False, stroke=INK,
               sw=th + 1.6)
        s.poly([(p[0], p[2] + (y0 + y1) / 2.0) for p in pts], closed=False, stroke=col(key),
               sw=th)

    for b, t in lay["balusters"]:
        bw = shapes.size(d["infill"]["profile"])[0]
        s.line((b[0], b[2]), (t[0], t[2]), stroke=INK, sw=bw * s.k + 1.4)
        s.line((b[0], b[2]), (t[0], t[2]), stroke=col("infill"), sw=max(bw * s.k, 0.8))
    for bar in lay["bars"]:
        draw_segs(bar, d["infill"]["profile"], "infill")
    if lay["bottom"]:
        draw_segs(lay["bottom"], d["bottom"]["profile"], "bottom")
    for p in lay["posts"]:
        pw = shapes.size(d["posts"]["profile"])[0]
        s.line((p["base"][0], p["base"][2]), (p["top"][0], p["top"][2]), stroke=INK,
               sw=pw * s.k + 1.6)
        s.line((p["base"][0], p["base"][2]), (p["top"][0], p["top"][2]), stroke=col("posts"),
               sw=pw * s.k)
        pl = p["plate"]
        plw, plh = shapes.size(d["posts"]["plate"])
        if d["posts"]["mount"] == "side":
            pts = [(pl["centre"][0] + x, pl["centre"][2] + y)
                   for x, y in shapes.points(d["posts"]["plate"], 6)]
        else:
            tt = float(d["posts"]["plate_t"])
            pts = [(pl["centre"][0] - plw / 2, pl["centre"][2] - tt / 2),
                   (pl["centre"][0] + plw / 2, pl["centre"][2] - tt / 2),
                   (pl["centre"][0] + plw / 2, pl["centre"][2] + tt / 2),
                   (pl["centre"][0] - plw / 2, pl["centre"][2] + tt / 2)]
        s.poly(pts, fill=_light(col("posts"), 0.25), sw=1)
    draw_segs(lay["top"], d["top"]["profile"], "top")
    for b in lay["brackets"]:
        s.line((b["saddle"][0], b["saddle"][2]), (b["elbow"][0], b["elbow"][2]), sw=2.5)
        s.poly([(b["plate"]["centre"][0] + x, b["plate"]["centre"][2] + y)
                for x, y in shapes.points(d["brackets"]["rosette"], 6)],
               fill=_light(col("brackets"), 0.3), sw=1)

    # dimensions at the middle of the flight
    top = lay["top_line"]
    mid_x = (top[1][0] + top[2][0]) / 2.0
    st = path.stations(top)
    p_top, _ = path.point_at(top, st, mid_x)
    p_nos = (p_top[0], p_top[1], p_top[2] - H)
    s.line((p_nos[0] - 150, p_nos[2]), (p_nos[0] + 150, p_nos[2]), stroke=ACCENT, sw=0.8,
           dash="6 3")
    s.dim((p_nos[0] + 60, p_nos[2]), (p_nos[0] + 60, p_top[2]), -40, fmt(H))
    if d["bottom"]["on"]:
        bh = float(d["bottom"]["height"])
        s.dim((p_nos[0] - 60, p_nos[2]), (p_nos[0] - 60, p_nos[2] + bh), 30, fmt(bh))
    land = lay["top_line"][-1]
    s.dim((land[0] - 300, land[2] - H), (land[0] - 300, land[2]), -30, fmt(H))
    if lay["posts"]:
        ps = lay["posts"]
        if len(ps) > 2:
            a, b = ps[1], ps[2]
            zt = max(a["top"][2], b["top"][2]) + 120
            s.dim((a["base"][0], zt), (b["base"][0], zt), 0.1,
                  u"posts {} (max {})".format(fmt(path.plan_len(path.sub(b["base"], a["base"]))),
                                              fmt(d["posts"]["spacing"])))
    if lay["balusters"] and d["infill"]["type"] == "balusters":
        b0, b1 = lay["balusters"][len(lay["balusters"]) // 2][0], \
            lay["balusters"][len(lay["balusters"]) // 2 + 1][0]
        bw = shapes.size(d["infill"]["profile"])[0]
        gap = path.plan_len(path.sub(b1, b0)) - bw
        s.text(((b0[0] + b1[0]) / 2, b1[2] + 180), u"gap {}".format(fmt(gap)), size=9,
               color=INK, rotate=0)
    if labels:
        R = min(s.p(max(xs) + 120, 0)[0] + 100, w - 250)
        items = [((top[2][0] + top[3][0]) / 2, top[2][2] - shapes.size(d["top"]["profile"])[1] / 2,
                  u"Top rail {}".format(shapes.describe(d["top"]["profile"])))]
        if lay["balusters"]:
            b, t = lay["balusters"][-3]
            items.append((b[0], (b[2] + t[2]) / 2, u"Baluster {}".format(
                shapes.describe(d["infill"]["profile"]))))
        if lay["bars"]:
            sg = lay["bars"][0][-1]
            items.append((sg[1][0], sg[1][2], u"Bars {} × {}".format(
                len(lay["bars"]), shapes.describe(d["infill"]["profile"]))))
        if lay["bottom"]:
            sg = lay["bottom"][-1]
            items.append(((sg[1][0] + sg[2][0]) / 2, sg[1][2], u"Bottom rail {}".format(
                shapes.describe(d["bottom"]["profile"]))))
        if lay["posts"]:
            p = lay["posts"][-1]
            items.append((p["plate"]["centre"][0], p["plate"]["centre"][2], u"{} plate {}".format(
                u"Side" if d["posts"]["mount"] == "side" else u"Base",
                shapes.describe(d["posts"]["plate"]))))
        if lay["brackets"]:
            b = lay["brackets"][-1]
            items.append((b["plate"]["centre"][0], b["plate"]["centre"][2], u"Wall bracket"))
        items.sort(key=lambda it: -it[1])
        for i, (x, z, label) in enumerate(items):
            s.leader((x, z), label, (R, 40 + i * 34), anchor="start")
    return s.svg()


# --------------------------------------------------------------------------
# the document
# --------------------------------------------------------------------------
CSS = u"""
@page { size: A3 landscape; margin: 12mm; }
* { box-sizing: border-box; }
body { margin: 0; background: #E6E8EB; color: #16181B;
       font-family: "Helvetica Neue", Arial, sans-serif; }
.sheet { width: 400mm; min-height: 273mm; margin: 10mm auto; background: #fff;
         padding: 14mm 16mm; position: relative; page-break-after: always; }
@media print { body { background: #fff; } .sheet { margin: 0; } }
h1 { font-weight: 300; letter-spacing: .06em; font-size: 30px; margin: 0; }
.sub { letter-spacing: .18em; font-size: 11px; color: #555; margin-top: 4px; }
.rule { width: 50px; height: 3px; background: #E0623A; margin: 12px 0 18px; }
h2 { font-size: 12px; letter-spacing: .14em; font-weight: 600; margin: 18px 0 8px;
     padding-bottom: 6px; border-bottom: 1px solid #C9CDD2; }
.grid { display: grid; gap: 18px; }
.g2 { grid-template-columns: 2.1fr 1fr; }
.g4 { grid-template-columns: repeat(4, 1fr); }
.g3 { grid-template-columns: repeat(3, 1fr); }
.card .cap { font-size: 11px; margin-top: 4px; }
.card .cap b { display: block; letter-spacing: .1em; font-size: 10px; }
.muted { color: #8A9097; }
p { font-size: 12px; line-height: 1.5; margin: 0 0 6px; }
table { width: 100%; border-collapse: collapse; font-size: 11.5px; }
th { text-align: left; font-weight: 600; letter-spacing: .08em; font-size: 10px;
     border-bottom: 1.5px solid #16181B; padding: 6px 6px; }
td { border-bottom: 1px solid #E1E3E6; padding: 6px; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
tr.total td { border-top: 1.5px solid #16181B; font-weight: 600; }
.sw { display: inline-block; width: 14px; height: 14px; vertical-align: -3px;
      margin-right: 6px; border: 1px solid #16181B; }
.chip { display: flex; gap: 10px; align-items: center; font-size: 11px; margin: 4px 0; }
.chip i { width: 46px; height: 30px; border: 1px solid #16181B; display: inline-block; }
.foot { position: absolute; left: 16mm; right: 16mm; bottom: 8mm; font-size: 9.5px;
        color: #8A9097; display: flex; justify-content: space-between;
        border-top: 1px solid #C9CDD2; padding-top: 5px; }
.tag { position: absolute; right: 16mm; top: 14mm; font-size: 11px; font-weight: 600;
       background: #E0623A; color: #16181B; padding: 6px 10px; letter-spacing: .1em; }
"""


def _foot(d, project, page, pages):
    return (u'<div class="foot"><span>HANDRAILTOOLS · {} · {}</span><span>{}</span>'
            u'<span>Sheet {} / {}</span></div>'.format(
                esc(d["name"]), esc(project or u"Project"),
                datetime.date.today().isoformat(), page, pages))


def _finishes(d):
    seen, out = set(), []
    for key, label in dsn.PART_LABELS:
        part = d.get(key, {})
        if "finish" not in part:
            continue
        if key == "bottom" and not part.get("on"):
            continue
        if key in ("posts", "brackets") and not part.get("on"):
            continue
        if key == "infill" and part.get("type") == "none":
            continue
        k = (part["finish"], part.get("material"))
        if k in seen:
            continue
        seen.add(k)
        out.append(u'<div class="chip"><i style="background:{}"></i><div><b>{}</b><br>'
                   u'<span class="muted">{}</span></div></div>'.format(
                       dsn.finish_hex(part["finish"]), esc(part["finish"]),
                       esc(dsn.MATERIAL_LABEL.get(part.get("material"), u""))))
    return u"".join(out)


def parts_table(rows):
    body = []
    total_kg = 0.0
    for r in rows:
        total_kg += r["kg"]
        body.append(u'<tr><td>{}</td><td>{}</td><td><span class="sw" style="background:{}">'
                    u'</span>{}</td><td>{}</td><td class="n">{}</td><td class="n">{}</td>'
                    u'<td class="n">{}</td></tr>'.format(
                        esc(r["part"]), esc(r["profile"]), dsn.finish_hex(r["finish"]),
                        esc(r["finish"]), esc(dsn.MATERIAL_LABEL.get(r["material"], r["material"])),
                        int(r["qty"]), fmt(r["length"]) if r["length"] else u"–",
                        u"{:.1f}".format(float(r["kg"])) if r["kg"] else u"–"))
    body.append(u'<tr class="total"><td colspan="4">Total</td><td class="n">{}</td><td></td>'
                u'<td class="n">{:.1f}</td></tr>'.format(
                    int(sum(r["qty"] for r in rows if r["part"] != u"Bolt")), total_kg))
    return (u'<table><tr><th>PART</th><th>SECTION</th><th>FINISH</th><th>MATERIAL</th>'
            u'<th class="n">QTY</th><th class="n">LENGTH (mm)</th><th class="n">WEIGHT (kg)</th>'
            u'</tr>{}</table>'.format(u"".join(body)))


def html(d, rows=None, project=None, note=None):
    d = dsn.merged(d)
    typical = rows is None
    if typical:
        rows = path.quantities(d, [path.layout(d, path.sample_run(d))])
    pages = 3

    out_mm, up_mm = dsn.placement_offset(d)
    concept = (u"{} · height {} mm above the nosing line. {}. Rail centre {} mm out from the "
               u"stair edge{}; corners {}.".format(
                   esc(d["name"]), fmt(d["height"]), esc(dsn.summary(d)), fmt(out_mm),
                   u", raised {} mm".format(fmt(up_mm)) if up_mm else u"",
                   u"mitred" if d["ends"].get("corners") == "mitre" else
                   u"bent R{}".format(fmt(d["ends"]["radius"]))))
    s1 = (u'<section class="sheet"><div class="tag">01 · SYSTEM</div>'
          u'<h1>{}</h1><div class="sub">STAIR RAILING SYSTEM · DESIGN DEVELOPMENT & TECHNICAL '
          u'DETAILS</div><div class="rule"></div>'
          u'<div class="grid g2"><div><h2>ELEVATION, TYPICAL FLIGHT</h2>{}'
          u'<p class="muted">Typical straight flight (8 risers 175/250) for reading the design. '
          u'Actual lengths are in the parts list.</p></div>'
          u'<div><h2>DESIGN CONCEPT</h2><p>{}</p>{}<h2>FINISHES</h2>{}</div></div>{}</section>'
          .format(esc(d["name"].upper()), elevation_svg(d), concept,
                  u"<p>{}</p>".format(esc(note)) if note else u"", _finishes(d),
                  _foot(d, project, 1, pages)))

    cards = [(u"TOP RAIL", profile_svg(d["top"]["profile"], d["top"]["finish"]),
              d["top"])]
    if d["infill"]["type"] != "none":
        cards.append((u"INFILL", profile_svg(d["infill"]["profile"], d["infill"]["finish"]),
                      d["infill"]))
    if d["bottom"]["on"]:
        cards.append((u"BOTTOM RAIL", profile_svg(d["bottom"]["profile"],
                                                  d["bottom"]["finish"]), d["bottom"]))
    if d["posts"]["on"]:
        cards.append((u"POST", profile_svg(d["posts"]["profile"], d["posts"]["finish"]),
                      d["posts"]))

    def card(title, svg, part):
        kgm = path.kg(part["profile"], 1000, part["material"])
        return (u'<div class="card">{}<div class="cap"><b>{}</b>{} · {:.2f} kg/m · '
                u'{} mm²</div></div>'.format(svg, title, esc(shapes.describe(part["profile"])),
                                            kgm, int(round(shapes.area(part["profile"])))))
    details = []
    if d["posts"]["on"]:
        details.append((u"CONNECTION DETAIL (A) · POST PLATE",
                        plate_svg(d["posts"]["plate"], d["posts"]["bolts"],
                                  float(d["posts"]["plate_t"]), d)))
        details.append((u"SECTION DETAIL (B) · FIXING", fixing_svg(d)))
    if d["brackets"]["on"]:
        details.append((u"WALL BRACKET", bracket_svg(d)))
        details.append((u"ROSETTE", plate_svg(d["brackets"]["rosette"], d["brackets"]["bolts"],
                                              float(d["brackets"]["rosette_t"]), d)))
    details.append((u"BOLT", bolt_svg(d)))
    s2 = (u'<section class="sheet"><div class="tag">02 · DETAILS</div>'
          u'<h1>MAIN DIMENSIONS</h1><div class="sub">SECTIONS · PLATES · FIXINGS · mm</div>'
          u'<div class="rule"></div><h2>SECTIONS</h2><div class="grid g4">{}</div>'
          u'<h2>DETAILS</h2><div class="grid g3">{}</div>{}</section>').format(
        u"".join(card(*c) for c in cards),
        u"".join(u'<div class="card">{}<div class="cap"><b>{}</b></div></div>'.format(svg, t)
                 for t, svg in details),
        _foot(d, project, 2, pages))

    s3 = (u'<section class="sheet"><div class="tag">03 · PARTS</div>'
          u'<h1>PARTS LIST</h1><div class="sub">{}</div><div class="rule"></div>{}'
          u'<h2>NOTES</h2><p>Lengths are centreline lengths, bends included. Weights use '
          u'the section area (tube wall where given) and density: steel 7850, stainless 8000, '
          u'aluminium 2700, oak 700 kg/m³. Bolt lengths and anchor type to be confirmed by '
          u'the structural engineer for the substrate.</p><p>Check heights, gaps and loads '
          u'against the building regulations that apply to the project.</p>{}</section>').format(
        u"TYPICAL FLIGHT (NOT FROM THE MODEL)" if typical else u"FROM THE REVIT MODEL",
        parts_table(rows), _foot(d, project, 3, pages))

    return (u'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{} · spec</title>'
            u'<style>{}</style></head><body>{}{}{}</body></html>'.format(
                esc(d["name"]), CSS, s1, s2, s3))
