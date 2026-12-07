# -*- coding: utf-8 -*-
"""The designer window: draw profiles, plates and bolt heads, pick finishes,
see the railing on a typical flight.

  win = DesignerWindow(initial=None, mode="design")   # design | place | edit
  win.ShowDialog()
  win.result -> the design dict, or None when closed
"""
import math
import os
import tempfile

from pyrevit import forms

import System.Windows.Media as Media
import System.Windows.Shapes as Shapes
from System.Windows import (
    Thickness, Point, Visibility, VerticalAlignment, HorizontalAlignment, TextWrapping,
)
from System.Windows.Controls import (
    Canvas, TextBox, TextBlock, ComboBox, CheckBox, DockPanel, Button, Border,
    Dock,
)

from handrail import design as dsn
from handrail import shapes, path, spec, welcome
from handrail.designer_text import HINTS

HERE = os.path.dirname(os.path.abspath(__file__))
XAML = os.path.join(HERE, "designer.xaml")

INK = "#111214"
MUTED = "#7D838A"
ACCENT = "#E0623A"
ACCENT_FILL = "#F6C3AE"
GRID = "#E1E3E6"
GRID_MAJOR = "#CDD1D5"
SNAPS = (1.0, 2.0, 5.0, 10.0)

_BRUSHES = {}


def brush(hexcol, alpha=None):
    key = (hexcol, alpha)
    if key not in _BRUSHES:
        c = Media.ColorConverter.ConvertFromString(hexcol)
        if alpha is not None:
            c = Media.Color.FromArgb(alpha, c.R, c.G, c.B)
        b = Media.SolidColorBrush(c)
        b.Freeze()
        _BRUSHES[key] = b
    return _BRUSHES[key]


def num(text):
    return float(u"{}".format(text).replace(u",", u".").strip())


class DesignerWindow(forms.WPFWindow):
    _ready = False

    def __init__(self, initial=None, mode="design", title_note=None):
        forms.WPFWindow.__init__(self, XAML)
        self.result = None
        self.mode_name = mode
        self.library = dsn.load_library()
        self.d = dsn.merged(initial) if initial else (
            dsn.merged(self.library[0]) if self.library else dsn.default())
        self.d.pop("_file", None)
        self.part = "top"
        self.target = 0
        self.edit_mode = "outline"
        self.drag = None
        self.view = None

        self.LibraryList.ItemsSource = [l["name"] for l in self.library]
        self.PartList.ItemsSource = [u"{:02d}  {}".format(i + 1, label.upper())
                                     for i, (_, label) in enumerate(dsn.PART_LABELS)]
        labels = {"design": (u"HT-01 · DESIGNER", u"Place in Revit  ▶"),
                  "place": (u"HT-01 · PLACE RAILING", u"Build railing  ▶"),
                  "edit": (u"HT-01 · EDIT RAILING", u"Update railing  ▶")}
        top, button = labels.get(mode, labels["design"])
        self.ModeText.Text = top + (u" · " + title_note if title_note else u"")
        self.PrimaryButton.Content = button
        self.NameBox.Text = self.d["name"]

        c = self.DrawCanvas
        c.MouseLeftButtonDown += self.canvas_down
        c.MouseMove += self.canvas_move
        c.MouseLeftButtonUp += self.canvas_up
        c.MouseRightButtonDown += self.canvas_right
        c.SizeChanged += lambda s, e: self.draw_canvas(refit=True)
        self.ElevCanvas.SizeChanged += lambda s, e: self.draw_elevation()

        self._ready = True
        self.PartList.SelectedIndex = 0         # builds the part view

    # ================================================================ parts
    def part_changed(self, sender, args):
        if not self._ready or self.PartList.SelectedIndex < 0:
            return
        self.part = dsn.PART_LABELS[self.PartList.SelectedIndex][0]
        self.target = 0
        self.edit_mode = "outline"
        self.OutlineMode.IsChecked = True
        self.build_part()

    def targets(self):
        return dsn.CANVAS.get(self.part, [])

    def current(self):
        """(label, key, kind) of what the canvas edits, or None."""
        t = self.targets()
        return t[self.target] if t else None

    def build_part(self):
        label = dict(dsn.PART_LABELS)[self.part]
        self.PartTitle.Text = label
        cur = self.current()
        self.PartHint.Text = HINTS.get(cur[2] if cur else self.part, u"")
        # target tabs (e.g. Plate & bolts | Post profile)
        self.TargetTabs.Children.Clear()
        if len(self.targets()) > 1:
            for i, (tl, _, _) in enumerate(self.targets()):
                b = Button()
                b.Content = tl
                b.Padding = Thickness(12, 6, 12, 6)
                b.Margin = Thickness(6, 0, 0, 0)
                b.BorderThickness = Thickness(1)
                b.BorderBrush = brush(INK)
                b.Background = brush(ACCENT) if i == self.target else brush("#E8E9EB")
                b.Click += (lambda idx: lambda s, e: self.set_target(idx))(i)
                self.TargetTabs.Children.Add(b)
        is_plate = bool(cur and cur[2] == "plate")
        self.ModePanel.Visibility = Visibility.Visible if is_plate else Visibility.Collapsed
        if not is_plate:
            self.edit_mode = "outline"
        self.build_presets()
        self.build_fields()
        self.refresh(refit=True)

    def set_target(self, i):
        self.target = i
        self.edit_mode = "outline"
        self.OutlineMode.IsChecked = True
        self.build_part()

    def mode_changed(self, sender, args):
        if not self._ready:
            return
        self.edit_mode = "bolts" if self.BoltMode.IsChecked else "outline"
        self.draw_canvas()

    def snap_changed(self, sender, args):
        pass

    def snap(self):
        i = self.SnapBox.SelectedIndex
        return SNAPS[i] if 0 <= i < len(SNAPS) else 1.0

    # ================================================================ shape access
    def get_shape(self):
        cur = self.current()
        if not cur:
            return None
        _, key, kind = cur
        if kind == "head":
            b = self.d["bolts"]
            if b["head"] == "custom" and b.get("shape"):
                return b["shape"]
            pts = shapes.bolt_head_points(b["head"], float(b["size"]))
            return {"type": "poly", "r": 0, "points": [[round(x, 2), round(y, 2)] for x, y in pts],
                    "_preview": True}
        return self.d[self.part][key]

    def set_shape(self, shape):
        cur = self.current()
        _, key, kind = cur
        shape = dict(shape)
        shape.pop("_preview", None)
        if kind == "head":
            self.d["bolts"]["head"] = "custom"
            self.d["bolts"]["shape"] = shape
        else:
            self.d[self.part][key] = shape

    def bolts(self):
        if self.part == "posts":
            return self.d["posts"]["bolts"]
        if self.part == "brackets":
            return self.d["brackets"]["bolts"]
        return None

    # ================================================================ presets
    def build_presets(self):
        p = self.PresetPanel
        p.Children.Clear()
        cur = self.current()
        if not cur:
            return
        kind = cur[2]

        def chip(text, on_click, active=False):
            b = Button()
            b.Content = text
            b.Padding = Thickness(10, 5, 10, 5)
            b.Margin = Thickness(0, 0, 6, 6)
            b.BorderThickness = Thickness(1)
            b.BorderBrush = brush(INK)
            b.Background = brush(ACCENT) if active else brush("#E8E9EB")
            b.FontFamily = Media.FontFamily("Consolas")
            b.Click += lambda s, e: on_click()
            p.Children.Add(b)

        if kind == "head":
            for label, hk in shapes.BOLT_HEADS:
                chip(label, (lambda k: lambda: self.pick_head(k))(hk),
                     self.d["bolts"]["head"] == hk)
            chip(u"✎ Draw custom", self.custom_head, self.d["bolts"]["head"] == "custom")
            return
        presets = shapes.PROFILE_PRESETS if kind == "profile" else shapes.PLATE_PRESETS
        for label, shape in presets:
            chip(label, (lambda s_: lambda: self.pick_preset(s_))(shape))
        chip(u"✎ Draw custom", self.to_custom)

    def pick_preset(self, shape):
        self.set_shape(shapes.copy(shape))
        if self.current()[2] == "plate":
            self._fit_bolts()
        self.build_fields()
        self.refresh(refit=True)

    def pick_head(self, kind):
        self.d["bolts"]["head"] = kind
        self.build_presets()
        self.refresh(refit=True)

    def custom_head(self):
        sh = self.get_shape()
        self.set_shape({"type": "poly", "r": 0, "points": [list(p) for p in sh["points"]]}
                       if sh.get("type") == "poly" else shapes.to_poly(sh))
        self.build_presets()
        self.build_fields()
        self.refresh(refit=True)

    def to_custom(self):
        self.set_shape(shapes.to_poly(self.get_shape()))
        self.build_fields()
        self.refresh(refit=True)

    def _fit_bolts(self):
        """Move bolts that ended up outside a new plate shape to sensible spots."""
        bl = self.bolts()
        cur = self.current()
        if bl is None or cur[2] != "plate":
            return
        shape = self.get_shape()
        if all(shapes.contains(shape, b[0], b[1]) for b in bl):
            return
        w, h = shapes.size(shape)
        cx, cy = shapes.centre_offset(shape)
        if h >= w:
            new = [[cx, cy - h * 0.32], [cx, cy + h * 0.32]]
        else:
            new = [[cx - w * 0.32, cy], [cx + w * 0.32, cy]]
        new = [b for b in new if shapes.contains(shape, b[0], b[1])] or [[cx, cy]]
        del bl[:]
        bl.extend(new)

    # ================================================================ fields
    def build_fields(self):
        fp = self.FieldsPanel
        fp.Children.Clear()
        self.ShapeFields.Children.Clear()
        part = self.part
        for key, label, kind, extra in dsn.FIELDS.get(part, []):
            target_part = None if kind == "num_root" else part
            value = dsn.get(self.d, target_part, key)
            if kind == "finish":
                continue
            row = DockPanel()
            row.Margin = Thickness(0, 5, 0, 5)
            if kind == "bool":
                cb = CheckBox()
                cb.Content = label
                cb.IsChecked = bool(value)
                cb.Checked += (lambda k: lambda s, e: self.set_field(part, k, True))(key)
                cb.Unchecked += (lambda k: lambda s, e: self.set_field(part, k, False))(key)
                row.Children.Add(cb)
                fp.Children.Add(row)
                continue
            tb = TextBlock()
            tb.Text = label
            tb.TextWrapping = TextWrapping.Wrap
            tb.VerticalAlignment = VerticalAlignment.Center
            if kind in ("num", "num_root"):
                box = TextBox()
                box.Width = 70
                box.HorizontalContentAlignment = HorizontalAlignment.Right
                box.Text = u"{:g}".format(float(value))
                box.TextChanged += (lambda k, tp, lim: lambda s, e: self.num_field(
                    s, tp, k, lim))(key, target_part, extra)
            else:
                box = ComboBox()
                box.Width = 170
                if kind == "material":
                    options = [(k, l) for k, l, _ in dsn.MATERIALS]
                else:
                    options = extra
                box.ItemsSource = [l for _, l in options]
                vals = [v for v, _ in options]
                box.SelectedIndex = vals.index(value) if value in vals else 0
                box.SelectionChanged += (lambda k, vs: lambda s, e: self.set_field(
                    part, k, vs[s.SelectedIndex]) if s.SelectedIndex >= 0 else None)(key, vals)
            DockPanel.SetDock(box, Dock.Right)
            row.Children.Add(box)
            row.Children.Add(tb)
            fp.Children.Add(row)
        self.build_swatches()
        self.build_shape_fields()

    def num_field(self, box, part, key, lim):
        try:
            v = num(box.Text)
        except ValueError:
            box.Foreground = brush("#B3261E")
            return
        lo, hi = lim if lim else (-1e9, 1e9)
        if v < lo or v > hi:
            box.Foreground = brush("#B3261E")
            self.StatusText.Text = u"{} must be between {:g} and {:g}.".format(key, float(lo), float(hi))
            return
        box.Foreground = brush(INK)
        if key in ("bars", "size"):
            v = int(round(v))
        dsn.set_value(self.d, part, key, v)
        self.refresh()

    def set_field(self, part, key, value):
        if not self._ready:
            return
        dsn.set_value(self.d, part, key, value)
        if key == "material":
            self.build_swatches()
        if key == "size":
            self.refresh(refit=True)
            return
        self.refresh()

    def build_swatches(self):
        sp = self.SwatchPanel
        sp.Children.Clear()
        part = self.d.get(self.part, {})
        if "finish" not in part:
            self.SwatchLabel.Visibility = Visibility.Collapsed
            return
        self.SwatchLabel.Visibility = Visibility.Visible
        self.SwatchLabel.Text = u"[ FINISH · {} ]".format(part["finish"].upper())
        wood = dsn.is_wood(part.get("material"))
        for name, hexcol, kind in dsn.FINISHES:
            if (kind == "wood") != wood:
                continue
            b = Border()
            b.Width = 34
            b.Height = 34
            b.Margin = Thickness(0, 0, 6, 6)
            b.Background = brush(hexcol)
            b.BorderBrush = brush(ACCENT if name == part["finish"] else INK)
            b.BorderThickness = Thickness(3 if name == part["finish"] else 1)
            b.ToolTip = name
            b.Cursor = System_Cursor_Hand()
            b.MouseLeftButtonDown += (lambda n: lambda s, e: self.pick_finish(n))(name)
            sp.Children.Add(b)

    def pick_finish(self, name):
        self.d[self.part]["finish"] = name
        self.build_swatches()
        self.refresh()

    def build_shape_fields(self):
        """Exact sizes of the shape on the canvas, above the grid."""
        sf = self.ShapeFields
        sf.Children.Clear()
        cur = self.current()
        if not cur:
            return
        shape = self.get_shape()
        if shape.get("_preview"):
            return
        t = shape.get("type")
        keys = {"circle": [("d", u"Ø")], "rect": [("w", u"W"), ("h", u"H"), ("r", u"R")],
                "pill": [("w", u"W"), ("h", u"H")], "oval": [("w", u"W"), ("h", u"H")],
                "poly": [("r", u"Corner R")]}.get(t, [])
        if cur[2] == "profile":
            keys = keys + [("wall", u"Tube wall")]
        for k, label in keys:
            tb = TextBlock()
            tb.Text = label
            tb.Margin = Thickness(0, 0, 4, 0)
            tb.VerticalAlignment = VerticalAlignment.Center
            tb.FontFamily = Media.FontFamily("Consolas")
            box = TextBox()
            box.Width = 46
            box.Margin = Thickness(0, 0, 12, 0)
            v = shape.get(k)
            box.Text = u"" if v in (None, 0) and k == "wall" else u"{:g}".format(float(v or 0))
            box.TextChanged += (lambda key: lambda s, e: self.shape_field(s, key))(k)
            sf.Children.Add(tb)
            sf.Children.Add(box)

    def shape_field(self, box, key):
        try:
            v = num(box.Text) if box.Text.strip() else 0.0
        except ValueError:
            box.Foreground = brush("#B3261E")
            return
        box.Foreground = brush(INK)
        shape = dict(self.get_shape())
        if key == "wall" and v <= 0:
            shape.pop("wall", None)
        else:
            shape[key] = v
        try:
            shapes.points(shape)
        except Exception:
            return
        self.set_shape(shape)
        self.refresh(refit=True)

    # ================================================================ canvas mapping
    def fit_view(self):
        c = self.DrawCanvas
        W, H = c.ActualWidth, c.ActualHeight
        shape = self.get_shape()
        if shape is None or W < 20 or H < 20:
            self.view = None
            return
        try:
            x0, y0, x1, y1 = shapes.bbox(shape)
        except Exception:
            pts = shape.get("points") or [[0, 0]]
            x0 = min(p[0] for p in pts)
            x1 = max(p[0] for p in pts)
            y0 = min(p[1] for p in pts)
            y1 = max(p[1] for p in pts)
        ext = max(abs(x0), abs(x1), abs(y0), abs(y1), 15.0) * 2.0 * 1.45
        k = min(W, H) / ext
        self.view = (k, W / 2.0, H / 2.0)

    def to_px(self, x, y):
        k, cx, cy = self.view
        return cx + x * k, cy - y * k

    def to_mm(self, px, py):
        k, cx, cy = self.view
        return (px - cx) / k, (cy - py) / k

    def snapped(self, px, py):
        x, y = self.to_mm(px, py)
        s = self.snap()
        return round(x / s) * s, round(y / s) * s

    # ================================================================ canvas drawing
    def draw_canvas(self, refit=False):
        c = self.DrawCanvas
        c.Children.Clear()
        cur = self.current()
        self.HelpText.Visibility = Visibility.Visible if cur else Visibility.Collapsed
        if not cur:
            if self.part == "place":
                self.draw_place_diagram()
            else:
                self.draw_ends_diagram()
            return
        if refit or self.view is None:
            self.fit_view()
        if self.view is None:
            return
        W, H = c.ActualWidth, c.ActualHeight
        k = self.view[0]
        # grid
        step = 1.0
        for s_ in (1.0, 2.0, 5.0, 10.0, 20.0, 50.0):
            step = s_
            if s_ * k >= 10:
                break
        x0, y1 = self.to_mm(0, 0)
        x1, y0 = self.to_mm(W, H)
        i = int(math.floor(x0 / step))
        while i * step <= x1:
            px, _ = self.to_px(i * step, 0)
            self._line(px, 0, px, H, GRID_MAJOR if i % 5 == 0 else GRID,
                       1.0 if i != 0 else 1.4)
            i += 1
        i = int(math.floor(y0 / step))
        while i * step <= y1:
            _, py = self.to_px(0, i * step)
            self._line(0, py, W, py, GRID_MAJOR if i % 5 == 0 else GRID, 1.0 if i != 0 else 1.4)
            i += 1
        ox, oy = self.to_px(0, 0)
        self._text(ox + 6, 6, u"↑ up", MUTED)
        self._text(W - 110, oy - 18, u"outward →" if cur[2] == "profile" else u"along rail →",
                   MUTED)
        self._text(10, H - 22, u"grid {:g} mm".format(step), MUTED)

        shape = self.get_shape()
        try:
            pts = shapes.points(shape, 10)
            ok = True
        except Exception:
            pts = [tuple(p) for p in shape.get("points", [])]
            ok = False
        poly = Shapes.Polygon()
        pc = Media.PointCollection()
        for x, y in pts:
            pc.Add(Point(*self.to_px(x, y)))
        poly.Points = pc
        part = self.d.get(self.part, {})
        fill = dsn.finish_hex(part.get("finish", u"")) if "finish" in part else ACCENT_FILL
        poly.Fill = brush(fill, 150) if ok else brush("#B3261E", 40)
        poly.Stroke = brush(ACCENT if ok else "#B3261E")
        poly.StrokeThickness = 2
        poly.StrokeLineJoin = Media.PenLineJoin.Round
        c.Children.Add(poly)
        wall = float(shape.get("wall") or 0)
        if wall > 0 and shape.get("type") == "circle":
            r = (float(shape["d"]) / 2.0 - wall) * k
            e = Shapes.Ellipse()
            e.Width = e.Height = max(r * 2, 0)
            e.Fill = brush("#F4F4F5")
            e.Stroke = brush(ACCENT)
            e.StrokeThickness = 1
            Canvas.SetLeft(e, ox - r)
            Canvas.SetTop(e, oy - r)
            c.Children.Add(e)

        # handles
        if shape.get("type") == "poly" and not shape.get("_preview") and \
                self.edit_mode == "outline":
            for i, (x, y) in enumerate(shape["points"]):
                px, py = self.to_px(x, y)
                self._handle(px, py, square=True, active=(self.drag == ("vertex", i)))
        elif not shape.get("_preview") and self.edit_mode == "outline":
            for name, x, y in self._param_handles(shape):
                px, py = self.to_px(x, y)
                self._handle(px, py, square=False, active=(self.drag == ("param", name)))
        # bolts
        bl = self.bolts()
        if bl is not None and cur[2] == "plate":
            b = self.d["bolts"]
            if b["head"] == "custom" and b.get("shape"):
                try:
                    hp = shapes.points(b["shape"], 6)
                except Exception:
                    hp = shapes.bolt_head_points("hex", float(b["size"]))
            else:
                hp = shapes.bolt_head_points(b["head"], float(b["size"]))
            for i, (bx, by) in enumerate(bl):
                head = Shapes.Polygon()
                pc = Media.PointCollection()
                for x, y in hp:
                    pc.Add(Point(*self.to_px(bx + x, by + y)))
                head.Points = pc
                head.Fill = brush(dsn.finish_hex(b["finish"]))
                head.Stroke = brush(ACCENT if self.drag == ("bolt", i) else INK)
                head.StrokeThickness = 2 if self.drag == ("bolt", i) else 1.2
                c.Children.Add(head)
                px, py = self.to_px(bx, by)
                self._line(px - 4, py, px + 4, py, INK, 1)
                self._line(px, py - 4, px, py + 4, INK, 1)
        self.show_canvas_info(shape, ok)

    def _param_handles(self, shape):
        t = shape.get("type")
        if t == "circle":
            return [("d", float(shape["d"]) / 2.0, 0.0)]
        if t in ("rect", "pill", "oval"):
            return [("wh", float(shape["w"]) / 2.0, float(shape["h"]) / 2.0)]
        return []

    def _line(self, x1, y1, x2, y2, col, w):
        l = Shapes.Line()
        l.X1, l.Y1, l.X2, l.Y2 = x1, y1, x2, y2
        l.Stroke = brush(col)
        l.StrokeThickness = w
        self.DrawCanvas.Children.Add(l)

    def _text(self, x, y, s, col, canvas=None, size=11):
        t = TextBlock()
        t.Text = s
        t.Foreground = brush(col)
        t.FontFamily = Media.FontFamily("Consolas")
        t.FontSize = size
        Canvas.SetLeft(t, x)
        Canvas.SetTop(t, y)
        (canvas or self.DrawCanvas).Children.Add(t)

    def _handle(self, px, py, square, active):
        s = 9 if active else 8
        h = Shapes.Rectangle() if square else Shapes.Ellipse()
        h.Width = h.Height = s
        h.Fill = brush(ACCENT if active else INK)
        h.Stroke = brush("#FFFFFF")
        h.StrokeThickness = 1
        Canvas.SetLeft(h, px - s / 2.0)
        Canvas.SetTop(h, py - s / 2.0)
        self.DrawCanvas.Children.Add(h)

    def show_canvas_info(self, shape, ok):
        if not ok:
            self.CanvasInfo.Text = u"outline not valid yet"
            return
        w, h = shapes.size(shape)
        cur = self.current()
        txt = u"{:g} × {:g} mm".format(round(w, 1), round(h, 1))
        if cur[2] == "profile":
            part = self.d[self.part]
            txt += u"   {:.0f} mm²   {:.2f} kg/m".format(
                shapes.area(shape), path.kg(shape, 1000, part["material"]))
        elif cur[2] == "plate" and self.bolts() is not None:
            txt += u"   {} bolts".format(len(self.bolts()))
        self.CanvasInfo.Text = txt

    def draw_ends_diagram(self):
        c = self.DrawCanvas
        self.CanvasInfo.Text = u""
        W, H = c.ActualWidth, c.ActualHeight
        if W < 50:
            return
        e = self.d["ends"]
        # plan view of the end of the rail at the top of a flight
        k = min(W / 1400.0, H / 700.0)
        ox, oy = W * 0.12, H * 0.62
        wall = float(self.d["brackets"]["offset"]) if self.d["brackets"]["on"] else 70.0
        pts = [(0, 0), (500, 0), (500 + float(e["extension"]), 0)]
        if e["type"] == "wall_return":
            pts.append((pts[-1][0], -wall))
        run = [(x, 0.0, -y) for x, y in pts]
        segs = path.fillet(run, float(e["radius"]))
        line = []
        for s_ in segs:
            for p in path.seg_points(s_, 10):
                line.append((ox + p[0] * k, oy + p[2] * k))
        pl = Shapes.Polyline()
        pc = Media.PointCollection()
        for x, y in line:
            pc.Add(Point(x, y))
        pl.Points = pc
        pl.Stroke = brush(dsn.finish_hex(self.d["top"]["finish"]))
        pl.StrokeThickness = max(shapes.size(self.d["top"]["profile"])[0] * k, 3)
        pl.StrokeStartLineCap = pl.StrokeEndLineCap = Media.PenLineCap.Round
        c.Children.Add(pl)
        self._line(0, oy - wall * k - 2, W, oy - wall * k - 2, INK, 1.5)
        self._text(10, oy - wall * k - 22, u"WALL (plan)", MUTED)
        self._line(ox + 500 * k, oy + 40, ox + 500 * k, oy + 80, MUTED, 1)
        self._text(ox + 500 * k + 6, oy + 60, u"last nosing", MUTED)
        if e["type"] == "drop":
            self._text(ox + (500 + float(e["extension"])) * k + 10, oy - 8,
                       u"bends down {:g} mm".format(max(100.0, float(e["radius"]) * 1.2)), INK)
        self._text(10, 10, u"PLAN · end of the rail", INK)

    def draw_place_diagram(self):
        """Two zoomed sections across the stair edge, at the rail and at the
        fixing, so the offset is readable."""
        c = self.DrawCanvas
        self.CanvasInfo.Text = u""
        W, H = c.ActualWidth, c.ActualHeight
        if W < 50:
            return
        d = self.d
        out, up = dsn.placement_offset(d)
        Hr = float(d["height"]) + up
        tx0, ty0, tx1, ty1 = shapes.bbox(d["top"]["profile"])
        side = d["posts"]["on"] and d["posts"]["mount"] == "side"
        drop = float(d["posts"]["drop"]) if side else 0.0
        xa, xb = -170.0, max(out, 0.0) + 170.0
        panels = [(u"AT THE RAIL", Hr - 150.0, Hr + 80.0),
                  (u"AT THE FIXING", min(-drop, 0.0) - 60.0 + up, 120.0 + up)]
        span = max(zb - za for _, za, zb in panels)
        k = min((W / 2.0 - 20) / (xb - xa), (H - 40) / span)
        for i, (label, za, zb) in enumerate(panels):
            top = 26.0
            oy = top + zb * k
            ox = i * W / 2.0 + (W / 2.0 - (xb - xa) * k) / 2.0 - xa * k
            clip = Media.RectangleGeometry(System_Rect(i * W / 2.0, top, W / 2.0, H - top))

            def P(x, z, oy=oy, ox=ox):
                return Point(ox + x * k, oy - z * k)

            def poly(pts, fill, w=1.2, clip=clip, P=P):
                pg = Shapes.Polygon()
                pc = Media.PointCollection()
                for x, z in pts:
                    pc.Add(P(x, z))
                pg.Points = pc
                pg.Fill = brush(fill) if fill else None
                pg.Stroke = brush(INK)
                pg.StrokeThickness = w
                pg.Clip = clip
                c.Children.Add(pg)

            def line(x0, z0, x1, z1, col, w=1.0, clip=clip, P=P):
                a_, b_ = P(x0, z0), P(x1, z1)
                l = Shapes.Line()
                l.X1, l.Y1, l.X2, l.Y2 = a_.X, a_.Y, b_.X, b_.Y
                l.Stroke = brush(col)
                l.StrokeThickness = w
                l.Clip = clip
                c.Children.Add(l)

            poly([(-170, -1000), (0, -1000), (0, 0), (-170, 0)], "#DADDE0")
            line(0, za - 50, 0, zb + 50, ACCENT, 1)
            line(-170, 0, xb, 0, MUTED, 0.8)
            if d["posts"]["on"]:
                pw = shapes.size(d["posts"]["profile"])[0]
                t = float(d["posts"]["plate_t"])
                plh = shapes.size(d["posts"]["plate"])[1]
                col = dsn.finish_hex(d["posts"]["finish"])
                if side:
                    base = -drop + up
                    poly([(out - pw / 2 - t, base), (out - pw / 2, base),
                          (out - pw / 2, base + plh), (out - pw / 2 - t, base + plh)], col)
                else:
                    base = -float(d["posts"]["top_offset"]) + up
                    poly([(out - 60, base), (out + 60, base), (out + 60, base + t),
                          (out - 60, base + t)], col)
                    base += t
                poly([(out - pw / 2, base), (out + pw / 2, base),
                      (out + pw / 2, Hr - (ty1 - ty0) / 2), (out - pw / 2, Hr - (ty1 - ty0) / 2)],
                     col)
            poly([(out + x, Hr - ty1 + y) for x, y in shapes.points(d["top"]["profile"], 8)],
                 dsn.finish_hex(d["top"]["finish"]), 1.4)
            self._text(i * W / 2.0 + 10, 6, label, INK)
            if i == 0:
                a_, b_ = P(0, Hr + 45), P(out, Hr + 45)
                self._line(a_.X, a_.Y, b_.X, b_.Y, INK, 1.4)
                for q in (a_, b_):
                    self._line(q.X, q.Y - 5, q.X, q.Y + 5, INK, 1)
                self._text(max(a_.X, b_.X) + 6, a_.Y - 9,
                           u"out {:+g} mm".format(round(out, 1)), INK, size=12)
            else:
                self._text(P(-170, 0).X + 4, P(0, 0).Y - 18, u"nosing / slab top", MUTED)
        self._line(W / 2.0, 0, W / 2.0, H, GRID_MAJOR, 1)
        self._text(W / 2.0 - 280, H - 22, u"orange line = stair edge (Revit path)", ACCENT)

    # ================================================================ canvas mouse
    def _pos(self, args):
        p = args.GetPosition(self.DrawCanvas)
        return p.X, p.Y

    def _near_vertex(self, px, py, pts, r=9):
        best, bi = r, None
        for i, (x, y) in enumerate(pts):
            qx, qy = self.to_px(x, y)
            d = math.hypot(qx - px, qy - py)
            if d <= best:
                best, bi = d, i
        return bi

    def canvas_down(self, sender, args):
        cur = self.current()
        if not cur or self.view is None:
            return
        px, py = self._pos(args)
        shape = self.get_shape()
        if self.edit_mode == "bolts":
            bl = self.bolts()
            i = self._near_vertex(px, py, bl, 12)
            if i is not None:
                self.drag = ("bolt", i)
            else:
                x, y = self.snapped(px, py)
                if shapes.contains(shape, x, y):
                    bl.append([x, y])
                    self.drag = ("bolt", len(bl) - 1)
                else:
                    self.StatusText.Text = u"Bolts go inside the plate."
            self.DrawCanvas.CaptureMouse()
            self.draw_canvas()
            return
        if shape.get("type") == "poly" and not shape.get("_preview"):
            i = self._near_vertex(px, py, shape["points"])
            if i is not None:
                self.drag = ("vertex", i)
            else:
                x, y = self.snapped(px, py)
                pts = shape["points"]
                best, at = None, len(pts)
                for j in range(len(pts)):
                    a, b = pts[j], pts[(j + 1) % len(pts)]
                    cost = math.hypot(x - a[0], y - a[1]) + math.hypot(b[0] - x, b[1] - y) - \
                        math.hypot(b[0] - a[0], b[1] - a[1])
                    if best is None or cost < best:
                        best, at = cost, j + 1
                pts.insert(at, [x, y])
                self.drag = ("vertex", at)
            self.DrawCanvas.CaptureMouse()
            self.draw_canvas()
            return
        # parametric shape: drag its handle, or click elsewhere to start drawing
        for name, x, y in self._param_handles(shape):
            qx, qy = self.to_px(x, y)
            if math.hypot(qx - px, qy - py) < 11:
                self.drag = ("param", name)
                self.DrawCanvas.CaptureMouse()
                self.draw_canvas()
                return
        self.set_shape(shapes.to_poly(shape))
        self.build_shape_fields()
        self.canvas_down(sender, args)

    def canvas_move(self, sender, args):
        if not self.drag:
            return
        px, py = self._pos(args)
        x, y = self.snapped(px, py)
        kind, ref = self.drag
        shape = self.get_shape()
        if kind == "vertex":
            shape["points"][ref] = [x, y]
        elif kind == "bolt":
            if shapes.contains(shape, x, y):
                self.bolts()[ref] = [x, y]
        elif kind == "param":
            s = max(self.snap(), 1.0)
            if ref == "d":
                shape["d"] = max(2 * s, round(2 * math.hypot(x, y) / s) * s)
            else:
                shape["w"] = max(2 * s, abs(x) * 2)
                shape["h"] = max(2 * s, abs(y) * 2)
        self.draw_canvas()

    def canvas_up(self, sender, args):
        if not self.drag:
            return
        self.drag = None
        self.DrawCanvas.ReleaseMouseCapture()
        self.build_shape_fields()
        self.refresh(refit=False)

    def canvas_right(self, sender, args):
        cur = self.current()
        if not cur or self.view is None:
            return
        px, py = self._pos(args)
        shape = self.get_shape()
        if self.edit_mode == "bolts":
            bl = self.bolts()
            i = self._near_vertex(px, py, bl, 12)
            if i is not None:
                bl.pop(i)
        elif shape.get("type") == "poly" and not shape.get("_preview"):
            i = self._near_vertex(px, py, shape["points"])
            if i is not None and len(shape["points"]) > 3:
                shape["points"].pop(i)
        self.refresh()

    # ================================================================ elevation
    def draw_elevation(self):
        c = self.ElevCanvas
        c.Children.Clear()
        W, H = c.ActualWidth, c.ActualHeight
        if W < 50 or H < 50:
            return
        d = self.d
        try:
            run = path.sample_run(d)
            lay = path.layout(d, run)
        except Exception as ex:
            self._text(10, 10, u"Preview: {}".format(ex), "#B3261E", c)
            return
        steps = run["steps"]
        xs = [p[0] for p in steps]
        zs = [p[1] for p in steps]
        x0, x1 = min(xs) - 380, max(xs) + 200
        z0, z1 = min(zs) - 260, max(zs) + float(d["height"]) + 120
        k = min(W / (x1 - x0), H / (z1 - z0))
        ox = (W - (x1 - x0) * k) / 2.0 - x0 * k
        oy = (H + (z1 - z0) * k) / 2.0 + z0 * k

        def P(x, z):
            return Point(ox + x * k, oy - z * k)

        st = Shapes.Polygon()
        pc = Media.PointCollection()
        for x, z in steps + [(steps[-1][0], -150), (steps[0][0], -150)]:
            pc.Add(P(x, z))
        st.Points = pc
        st.Fill = brush("#DADDE0")
        st.Stroke = brush(INK)
        st.StrokeThickness = 1
        c.Children.Add(st)

        def poly(pts, col, w):
            pl = Shapes.Polyline()
            pc_ = Media.PointCollection()
            for x, z in pts:
                pc_.Add(P(x, z))
            pl.Points = pc_
            pl.Stroke = brush(col)
            pl.StrokeThickness = max(w, 1.2)
            pl.StrokeLineJoin = Media.PenLineJoin.Round
            c.Children.Add(pl)

        def rail(segs, key, shape):
            yb0, yb1 = shapes.bbox(shape)[1], shapes.bbox(shape)[3]
            pts = []
            for sg in segs:
                pp = path.seg_points(sg, 8)
                pts.extend(pp if not pts else pp[1:])
            line = [(p[0], p[2] + (yb0 + yb1) / 2.0) for p in pts]
            poly(line, INK, (yb1 - yb0) * k + 1.6)
            poly(line, dsn.finish_hex(d[key]["finish"]), (yb1 - yb0) * k)

        bw = shapes.size(d["infill"]["profile"])[0]
        for b, t in lay["balusters"]:
            poly([(b[0], b[2]), (t[0], t[2])], dsn.finish_hex(d["infill"]["finish"]), bw * k)
        for bar in lay["bars"]:
            rail(bar, "infill", d["infill"]["profile"])
        if lay["bottom"]:
            rail(lay["bottom"], "bottom", d["bottom"]["profile"])
        pw = shapes.size(d["posts"]["profile"])[0]
        for p in lay["posts"]:
            poly([(p["base"][0], p["base"][2]), (p["top"][0], p["top"][2])], INK, pw * k + 1.6)
            poly([(p["base"][0], p["base"][2]), (p["top"][0], p["top"][2])],
                 dsn.finish_hex(d["posts"]["finish"]), pw * k)
            pl = p["plate"]
            if d["posts"]["mount"] == "side":
                pts = [(pl["centre"][0] + x, pl["centre"][2] + y)
                       for x, y in shapes.points(d["posts"]["plate"], 6)]
                poly(pts + pts[:1], INK, 1)
        rail(lay["top"], "top", d["top"]["profile"])
        for b in lay["brackets"]:
            poly([(b["saddle"][0], b["saddle"][2]), (b["elbow"][0], b["elbow"][2])], INK, 2)
            pts = [(b["plate"]["centre"][0] + x, b["plate"]["centre"][2] + y)
                   for x, y in shapes.points(d["brackets"]["rosette"], 6)]
            poly(pts + pts[:1], INK, 1.2)
        q = path.quantities(d, [lay])
        kg = sum((float(r["kg"]) for r in q), 0.0)
        n_pieces = sum(r["qty"] for r in q if r["part"] != u"Bolt")
        self.ElevLabel.Text = u"[ ELEVATION · TYPICAL FLIGHT · {} PIECES · {:.0f} KG ]".format(
            n_pieces, kg)

    # ================================================================ refresh
    def refresh(self, refit=False):
        if not self._ready:
            return
        self.draw_canvas(refit=refit)
        self.draw_elevation()
        problems = dsn.validate(self.d)
        self.StatusText.Text = u"\n".join(problems[:3])
        self.PrimaryButton.IsEnabled = not problems
        self.SummaryText.Text = dsn.summary(self.d)
        self.show_info()

    def show_info(self):
        cur = self.current()
        if not cur and self.part == "place":
            out, up = dsn.placement_offset(self.d)
            self.InfoText.Text = u"Out    {:+g} mm\nUp     {:+g} mm".format(round(out, 1), up)
            return
        if not cur:
            e = self.d["ends"]
            self.InfoText.Text = u"Ends   {}\nCorner {}\nExt.   {:g} mm\nBends  R{:g}".format(
                e["type"], e.get("corners", "bend"), float(e["extension"]), float(e["radius"]))
            return
        shape = self.get_shape()
        try:
            w, h = shapes.size(shape)
        except Exception:
            self.InfoText.Text = u""
            return
        lines = [u"{}".format(shapes.describe(shape) if not shape.get("_preview")
                              else self.d["bolts"]["head"]),
                 u"W × H   {:g} × {:g} mm".format(round(w, 1), round(h, 1))]
        if cur[2] == "profile":
            part = self.d[self.part]
            lines.append(u"Area    {:.0f} mm²".format(shapes.area(shape)))
            lines.append(u"Weight  {:.2f} kg/m ({})".format(
                path.kg(shape, 1000, part["material"]),
                dsn.MATERIAL_LABEL.get(part["material"], u"")))
        elif cur[2] == "plate":
            t = float(self.d[self.part]["plate_t" if self.part == "posts" else "rosette_t"])
            lines.append(u"Plate   t{:g}, {:.2f} kg".format(
                t, path.plate_kg(shape, t, self.d[self.part]["material"])))
            lines.append(u"Bolts   {} × M{}".format(len(self.bolts()),
                                                    int(self.d["bolts"]["size"])))
        self.InfoText.Text = u"\n".join(lines)

    # ================================================================ header
    def name_changed(self, sender, args):
        if self._ready:
            self.d["name"] = self.NameBox.Text.strip() or u"Untitled"

    def library_changed(self, sender, args):
        if not self._ready or self.LibraryList.SelectedIndex < 0:
            return
        self.d = dsn.merged(self.library[self.LibraryList.SelectedIndex])
        self.d.pop("_file", None)
        self._ready = False
        self.NameBox.Text = self.d["name"]
        self._ready = True
        self.build_part()

    def help_click(self, sender, args):
        welcome.show(force=True)

    def save_click(self, sender, args):
        name = self.d["name"]
        existing = [l for l in self.library if dsn.slug(l["name"]) == dsn.slug(name)]
        if existing and not forms.alert(u"Replace the saved design '{}'?".format(name),
                                        yes=True, no=True):
            return
        try:
            p = dsn.save(dsn.clean(self.d))
        except Exception as ex:
            forms.alert(u"Couldn't save: {}".format(ex))
            return
        self.library = dsn.load_library()
        self._ready = False
        self.LibraryList.ItemsSource = [l["name"] for l in self.library]
        names = [dsn.slug(l["name"]) for l in self.library]
        self.LibraryList.SelectedIndex = names.index(dsn.slug(name)) if dsn.slug(name) in names \
            else -1
        self._ready = True
        self.StatusText.Text = u""
        self.CanvasInfo.Text = u"Saved to {}".format(p)

    def spec_click(self, sender, args):
        folder = os.path.join(tempfile.gettempdir(), "HandrailTools")
        if not os.path.isdir(folder):
            os.makedirs(folder)
        p = os.path.join(folder, dsn.slug(self.d["name"]) + "-spec.html")
        import io
        with io.open(p, "w", encoding="utf-8") as f:
            f.write(spec.html(self.d, note=u"Design only, not placed in a model yet."))
        os.startfile(p)

    def primary_click(self, sender, args):
        problems = dsn.validate(self.d)
        if problems:
            self.StatusText.Text = u"\n".join(problems)
            return
        self.result = dsn.clean(self.d)
        self.Close()


def System_Rect(x, y, w, h):
    from System.Windows import Rect
    return Rect(x, y, max(w, 0), max(h, 0))


def System_Cursor_Hand():
    from System.Windows.Input import Cursors
    return Cursors.Hand


def open_designer(initial=None, mode="design", title_note=None):
    """Welcome screen (unless turned off), then the designer. Returns the
    design or None."""
    welcome.show()
    win = DesignerWindow(initial=initial, mode=mode, title_note=title_note)
    win.ShowDialog()
    return win.result
