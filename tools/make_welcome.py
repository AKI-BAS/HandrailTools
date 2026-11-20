# -*- coding: utf-8 -*-
"""Draw the 'how it works' exploded isometric railing once, as SVG and XAML.

Run with any Python 3:  python tools/make_welcome.py
Writes lib/handrail/welcome_art.xaml (used by the Revit window) and
tools/welcome_art.svg (used by preview.html).
"""
import math
import os

BG = "#E8E9EB"
ACC = "#E0623A"
ACC_LIGHT = "#F2A688"
INK = "#111214"
W, H = 700, 620
C30, S30 = math.cos(math.radians(30)), math.sin(math.radians(30))
# drawn in raw iso units first, then fitted into the art box
FIT = {"k": 1.0, "dx": 0.0, "dy": 0.0}
ART = (175, 30, 525, 600)          # x0, y0, x1, y1 of the drawing area


def iso(p):
    x, y, z = p
    X, Y = (x - y) * C30, (x + y) * S30 - z
    return (FIT["dx"] + X * FIT["k"], FIT["dy"] + Y * FIT["k"])


VIEW = (1 / math.sqrt(3),) * 3


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def unit(a):
    l = math.sqrt(dot(a, a))
    return mul(a, 1 / l)


def hull(pts):
    pts = sorted(set((round(x, 2), round(y, 2)) for x, y in pts))
    if len(pts) < 3:
        return pts

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


items = []      # (depth, kind, data)


def M(p):
    """World of the drawing -> view: the rail runs along -y so it climbs
    steeply on screen; 'across' becomes +x (towards the viewer)."""
    return (p[1], -p[0], p[2])


def ring(c, axis, r, n=28, rot=0.0):
    a = unit(axis)
    ref = (0, 0, 1) if abs(a[2]) < 0.9 else (1, 0, 0)
    u = unit(cross(a, ref))
    v = cross(a, u)
    return [add(c, add(mul(u, r * math.cos(rot + 2 * math.pi * i / n)),
                       mul(v, r * math.sin(rot + 2 * math.pi * i / n)))) for i in range(n)]


def cylinder(a, b, r, fill=BG, cap=BG, n=28, rot=0.0, sw=1.3):
    a, b = M(a), M(b)
    ra, rb = ring(a, sub(b, a), r, n, rot), ring(b, sub(b, a), r, n, rot)
    body = hull([iso(p) for p in ra + rb])
    near = b if dot(sub(b, a), VIEW) > 0 else a
    ring_near = rb if near is b else ra
    depth = dot(mul(add(a, b), 0.5), VIEW)
    items.append((depth, "poly", (body, fill, ACC, sw, None)))
    items.append((depth + 0.01, "poly", ([iso(p) for p in ring_near], cap, ACC, sw, None)))


def flatbar(a, b, w, h, fill=BG, sw=1.3):
    """Rectangular bar from a to b: w across (y), h up (in the vertical plane)."""
    a, b = M(a), M(b)
    ax = unit(sub(b, a))
    u = unit(cross(ax, (0, 0, 1)))          # horizontal across
    v = cross(u, ax)                        # up-ish
    def rect(c):
        return [add(c, add(mul(u, su * w / 2), mul(v, sv * h / 2)))
                for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    ra, rb = rect(a), rect(b)
    depth = dot(mul(add(a, b), 0.5), VIEW)
    items.append((depth, "poly", (hull([iso(p) for p in ra + rb]), fill, ACC, sw, None)))
    near = rb if dot(ax, VIEW) > 0 else ra
    items.append((depth + 0.01, "poly", ([iso(p) for p in near], fill, ACC, sw, None)))
    # the top face edge, so the bar reads as a bar
    top = [add(a, mul(v, h / 2)), add(b, mul(v, h / 2))]
    items.append((depth + 0.02, "line", (iso(add(top[0], mul(u, w / 2))),
                                         iso(add(top[1], mul(u, w / 2))), ACC, 0.8, "")))


def box(c, size, fill=BG, sw=1.3):
    c = M(c)
    size = (size[1], size[0], size[2])
    sx, sy, sz = [s / 2 for s in size]
    faces = [((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
             ((0, 1, 0), [(-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1)]),
             ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)])]
    depth = dot(c, VIEW)
    for n, quad in faces:
        pts = [iso((c[0] + q[0] * sx, c[1] + q[1] * sy, c[2] + q[2] * sz)) for q in quad]
        items.append((depth + dot(n, VIEW) * 0.001, "poly", (pts, fill, ACC, sw, None)))


def guide(a, b):
    a, b = M(a), M(b)
    items.append((-1e9, "line", (iso(a), iso(b), ACC, 0.9, "4 3")))


# ---------------------------------------------------------------- the parts
L = 900
SL = 0.75                               # stair slope


def z_at(x, base):
    return base + x * SL


# top rail (filled, like the floppy's magnetic disk), with a level end and a bend
top0, top1 = (0, 0, z_at(0, 620)), (L, 0, z_at(L, 620))
cylinder(top0, top1, 24, fill=ACC, cap=ACC_LIGHT)
cylinder(top1, add(top1, (170, 0, 0)), 24, fill=ACC, cap=ACC_LIGHT)
# balusters
for x in (150, 280, 410, 540, 670, 800):
    b0, b1 = (x, 0, z_at(x, 230)), (x, 0, z_at(x, 470))
    cylinder(b0, b1, 8, n=16)
    guide(b1, (x, 0, z_at(x, 594)))
    guide((x, 0, z_at(x, 140)), b0)
# bottom rail: sloped flat bar
flatbar((0, 0, z_at(0, 110)), (L, 0, z_at(L, 110)), 10, 46)
# post at the bottom end (exploded down)
cylinder((40, 0, -260), (40, 0, 40), 22)
guide((40, 0, 40), (40, 0, z_at(40, 110) - 26))
guide((40, 0, z_at(40, 136)), (40, 0, z_at(40, 596)))
# side plate + bolts, exploded towards the viewer
box((40, 170, -190), (150, 12, 240))
guide((40, 20, -190), (40, 163, -190))
for bx, bz in ((-15, -270), (95, -270), (-15, -110), (95, -110)):
    cylinder((bx, 330, bz), (bx, 362, bz), 18, n=6, rot=0.3)
    guide((bx, 177, bz), (bx, 328, bz))
# wall bracket under the level end, exploded down
bx_ = L + 110
bz_ = z_at(L, 620)
cylinder((bx_, 0, bz_ - 190), (bx_, 0, bz_ - 90), 8, n=16)
cylinder((bx_, -5, bz_ - 190), (bx_, -120, bz_ - 190), 8, n=16)
cylinder((bx_, -120, bz_ - 190), (bx_, -134, bz_ - 190), 34)
guide((bx_, 0, bz_ - 90), (bx_, 0, bz_ - 26))

items.sort(key=lambda it: it[0])


def _fit():
    xs, ys = [], []
    for _, kind, data in items:
        pts = data[0] if kind == "poly" else [data[0], data[1]]
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    k = min((ART[2] - ART[0]) / (x1 - x0), (ART[3] - ART[1]) / (y1 - y0))
    dx = ART[0] + ((ART[2] - ART[0]) - (x1 - x0) * k) / 2 - x0 * k
    dy = ART[1] + ((ART[3] - ART[1]) - (y1 - y0) * k) / 2 - y0 * k

    def t(p):
        return (dx + p[0] * k, dy + p[1] * k)
    for i, (dep, kind, data) in enumerate(items):
        if kind == "poly":
            items[i] = (dep, kind, ([t(p) for p in data[0]],) + tuple(data[1:]))
        else:
            items[i] = (dep, kind, (t(data[0]), t(data[1])) + tuple(data[2:]))
    FIT.update(k=k, dx=dx, dy=dy)


_fit()

LABELS = [
    # text, anchor point (3D), side
    ("01 TOP RAIL PROFILE", (L * 0.55, 0, z_at(L * 0.55, 644)), "R"),
    ("02 INFILL", (670, 0, z_at(670, 350)), "R"),
    ("03 BOTTOM RAIL", (L * 0.8, 0, z_at(L * 0.8, 110)), "R"),
    ("WALL BRACKET", (bx_, -134, bz_ - 160), "R"),
    ("BEND + EXTENSION", (L + 150, 0, bz_ + 24), "R"),
    ("04 POST", (40, 0, -60), "L"),
    ("05 SIDE PLATE", (-35, 170, -190), "L"),
    ("06 BOLT HEADS", (-15, 362, -270), "L"),
    ("TOP RAIL END", (0, 0, z_at(0, 644)), "L"),
]


def label_items():
    out = []
    for side in ("L", "R"):
        rows = sorted([(iso(M(p3)), text) for text, p3, sd in LABELS if sd == side],
                      key=lambda r: r[0][1])
        last = -1e9
        for (x, y), text in rows:
            ly = max(y + 4, last + 30)
            last = ly
            if side == "R":
                out.append((text, (x, y), (W - 165, ly), "start"))
            else:
                out.append((text, (x, y), (150, ly), "end"))
    return out


# ---------------------------------------------------------------- writers
def f(v):
    return "{:.1f}".format(v)


def to_svg():
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {} {}" '
             'font-family="Consolas, \'JetBrains Mono\', Menlo, monospace">'.format(W, H)]
    for _, kind, data in items:
        if kind == "poly":
            pts, fill, stroke, sw, dash = data
            parts.append('<polygon points="{}" fill="{}" stroke="{}" stroke-width="{}" '
                         'stroke-linejoin="round"/>'.format(
                             " ".join(f(x) + "," + f(y) for x, y in pts), fill, stroke, sw))
        else:
            a, b, stroke, sw, dash = data
            parts.append('<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="{}" stroke-width="{}" '
                         'stroke-dasharray="{}"/>'.format(f(a[0]), f(a[1]), f(b[0]), f(b[1]),
                                                          stroke, sw, dash))
    for text, (x, y), (lx, ly), align in label_items():
        ex = lx - 6 if align == "start" else lx + 6
        parts.append('<line x1="{}" y1="{}" x2="{}" y2="{}" stroke="{}" stroke-width="0.9"/>'
                     .format(f(ex), f(ly - 4), f(x), f(y), INK))
        parts.append('<circle cx="{}" cy="{}" r="2.4" fill="{}"/>'.format(f(x), f(y), INK))
        parts.append('<text x="{}" y="{}" font-size="12" letter-spacing="1" fill="{}" '
                     'text-anchor="{}">{}</text>'.format(f(lx), f(ly), INK, align, text))
    parts.append('<text x="{}" y="{}" font-size="10" fill="{}" letter-spacing="2" '
                 'transform="rotate(90 {} {})">[ HT-01 · EXPLODED RAILING ]</text>'.format(
                     W - 6, 20, INK, W - 6, 20))
    parts.append("</svg>")
    return "\n".join(parts)


def to_xaml():
    out = ['<Canvas xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" '
           'Width="{}" Height="{}">'.format(W, H)]
    for _, kind, data in items:
        if kind == "poly":
            pts, fill, stroke, sw, dash = data
            out.append('<Polygon Points="{}" Fill="{}" Stroke="{}" StrokeThickness="{}" '
                       'StrokeLineJoin="Round"/>'.format(
                           " ".join(f(x) + "," + f(y) for x, y in pts), fill, stroke, sw))
        else:
            a, b, stroke, sw, dash = data
            out.append('<Line X1="{}" Y1="{}" X2="{}" Y2="{}" Stroke="{}" StrokeThickness="{}" '
                       'StrokeDashArray="{}"/>'.format(f(a[0]), f(a[1]), f(b[0]), f(b[1]),
                                                       stroke, sw, dash.replace(" ", ",")))
    for text, (x, y), (lx, ly), align in label_items():
        ex = lx - 6 if align == "start" else lx + 6
        out.append('<Line X1="{}" Y1="{}" X2="{}" Y2="{}" Stroke="{}" StrokeThickness="0.9"/>'
                   .format(f(ex), f(ly - 4), f(x), f(y), INK))
        out.append('<Ellipse Canvas.Left="{}" Canvas.Top="{}" Width="5" Height="5" Fill="{}"/>'
                   .format(f(x - 2.5), f(y - 2.5), INK))
        if align == "start":
            out.append('<TextBlock Canvas.Left="{}" Canvas.Top="{}" Text="{}" FontSize="12" '
                       'FontFamily="Consolas" Foreground="{}"/>'.format(f(lx), f(ly - 13), text,
                                                                       INK))
        else:
            out.append('<TextBlock Canvas.Left="{}" Canvas.Top="{}" Width="160" '
                       'TextAlignment="Right" Text="{}" FontSize="12" FontFamily="Consolas" '
                       'Foreground="{}"/>'.format(f(lx - 160), f(ly - 13), text, INK))
    out.append('<TextBlock Canvas.Left="{}" Canvas.Top="14" Text="[ HT-01 · EXPLODED RAILING ]" '
               'FontSize="10" FontFamily="Consolas" Foreground="{}">'
               '<TextBlock.LayoutTransform><RotateTransform Angle="90"/>'
               '</TextBlock.LayoutTransform></TextBlock>'.format(W - 18, INK))
    out.append("</Canvas>")
    return "\n".join(out)


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    with open(os.path.join(root, "lib", "handrail", "welcome_art.xaml"), "w") as fh:
        fh.write(to_xaml())
    with open(os.path.join(here, "welcome_art.svg"), "w") as fh:
        fh.write(to_svg())
    print("written")
