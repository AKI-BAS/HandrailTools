# -*- coding: utf-8 -*-
"""Where a railing goes: runs from a stair, a Revit railing or model lines.

A run is {"points": [[x, y, z] mm, ...] top of rail, walking up,
          "side": +1 / -1 (outward = left / right of walking up),
          "ends": [true, true]}.

Stairs: HandrailTools lets Revit place a temporary railing on the stair
(Railing.Create), reads the 3D path of its top rail, and deletes it again,
so landings, winders and turns follow whatever Revit does for that stair.
"""
import math
import uuid

import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import (
    ElementId, FilteredElementCollector, ModelCurve, CurveElement,
)
from Autodesk.Revit.DB.Architecture import (
    Railing, RailingType, Stairs, RailingPlacementPosition,
)

from handrail import path

MM = 304.8


def _mm(p):
    return (p.X * MM, p.Y * MM, p.Z * MM)


def curve_points(c):
    pts = [_mm(p) for p in c.Tessellate()]
    return pts


def chain(curves, tol=2.0):
    """Join curves (any order or direction) into polylines (mm)."""
    pieces = [curve_points(c) for c in curves]
    chains = []
    while pieces:
        cur = pieces.pop(0)
        grown = True
        while grown:
            grown = False
            for i, p in enumerate(pieces):
                if path.length(path.sub(p[0], cur[-1])) < tol:
                    cur = cur + p[1:]
                elif path.length(path.sub(p[-1], cur[-1])) < tol:
                    cur = cur + list(reversed(p))[1:]
                elif path.length(path.sub(p[-1], cur[0])) < tol:
                    cur = p[:-1] + cur
                elif path.length(path.sub(p[0], cur[0])) < tol:
                    cur = list(reversed(p))[:-1] + cur
                else:
                    continue
                pieces.pop(i)
                grown = True
                break
        chains.append(path.clean(cur))
    return chains


def walking_up(pts):
    return pts if pts[-1][2] >= pts[0][2] - 1 else list(reversed(pts))


def side_from_centre(pts, centre):
    """+1 when the stair centre is to the RIGHT (outward = left)."""
    a, b = pts[0], pts[-1]
    mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    # first piece that moves in plan
    d = None
    for p, q in zip(pts, pts[1:]):
        v = path.plan(path.sub(q, p))
        if path.plan_len(v) > 1:
            d = path.unit(v)
            break
    if d is None:
        return 1
    left = (-d[1], d[0])
    # use the point nearest the centre along the run
    best = min(pts, key=lambda p: math.hypot(p[0] - centre[0], p[1] - centre[1]))
    to_c = (centre[0] - best[0], centre[1] - best[1])
    if abs(to_c[0]) + abs(to_c[1]) < 1:
        to_c = (centre[0] - mid[0], centre[1] - mid[1])
    return -1 if left[0] * to_c[0] + left[1] * to_c[1] > 0 else 1


def element_centre(el):
    bb = el.get_BoundingBox(None)
    if bb is None:
        return None
    c = (bb.Min + bb.Max).Multiply(0.5)
    return (c.X * MM, c.Y * MM)


def _top_rail_curves(doc, railing):
    tr_id = railing.TopRail
    if tr_id is None or tr_id == ElementId.InvalidElementId:
        return None
    tr = doc.GetElement(tr_id)
    try:
        return list(tr.GetPath())
    except Exception:
        return None


def _type_height(doc, railing):
    """Top rail height of the railing's type in mm (None if unknown)."""
    try:
        rt = doc.GetElement(railing.GetTypeId())
        return rt.TopRailHeight * MM
    except Exception:
        return None


def tread_centres(doc, stairs):
    """Plan points (mm) in the middle of every tread, from the stair's runs
    (their walk line starts at the first riser). Empty if Revit won't say."""
    out = []
    try:
        going = stairs.ActualTreadDepth * MM
    except Exception:
        return out
    try:
        run_ids = list(stairs.GetStairsRuns())
    except Exception:
        return out
    for rid in run_ids:
        run = doc.GetElement(rid)
        try:
            curves = list(run.GetStairsPath())
            n = int(run.ActualTreadsNumber)
        except Exception:
            continue
        pts = []
        for c in curves:
            seg = curve_points(c)
            pts.extend(seg if not pts else seg[1:])
        if len(pts) < 2:
            continue
        st = [0.0]
        for a, b in zip(pts, pts[1:]):
            st.append(st[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        for k in range(1, n + 1):
            s = (k - 0.5) * going
            if s > st[-1]:
                break
            for i in range(1, len(pts)):
                if s <= st[i] or i == len(pts) - 1:
                    seg = st[i] - st[i - 1]
                    t = 0.0 if seg < 1e-9 else (s - st[i - 1]) / seg
                    out.append([pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * t,
                                pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * t])
                    break
    return out


def from_railing(doc, railing, height):
    """Runs from an existing Revit railing (its top rail path), moved so the
    top of rail is at 'height' above where the railing's own top rail is
    measured from."""
    curves = _top_rail_curves(doc, railing)
    if not curves:
        raise ValueError(u"This railing has no top rail. Give its type a top rail "
                         u"(Type Properties > Top Rail) and try again.")
    th = _type_height(doc, railing)
    dz = (float(height) - th) if th else 0.0
    host = None
    try:
        if railing.HasHost:
            host = doc.GetElement(railing.HostId)
    except Exception:
        host = None
    centre = element_centre(host) if host is not None else None
    treads = tread_centres(doc, host) if host is not None and is_stairs(host) else []
    runs = []
    for pts in chain(curves):
        pts = walking_up(path.offset_z(pts, dz))
        side = side_from_centre(pts, centre) if centre else 1
        runs.append({"points": [list(p) for p in pts], "side": side, "ends": [True, True],
                     "treads": treads})
    return runs


def railing_type_with_top_rail(doc):
    best = None
    for rt in FilteredElementCollector(doc).OfClass(RailingType):
        try:
            if rt.TopRailType != ElementId.InvalidElementId:
                if best is None or abs(rt.TopRailHeight * MM - 900) < abs(
                        best.TopRailHeight * MM - 900):
                    best = rt
        except Exception:
            continue
    return best


def _temp_type(doc, height):
    """A copy of a railing type with a top rail, set to the design height, so
    the path Revit gives is already at that height whatever types the
    project has. Deleted again after use."""
    base = railing_type_with_top_rail(doc)
    if base is None:
        return None, None
    try:
        tmp = base.Duplicate(u"HandrailTools temp {}".format(uuid.uuid4().hex[:6]))
        tmp.TopRailHeight = float(height) / MM
        return tmp, tmp.Id
    except Exception:
        return base, None


def from_stairs(doc, stairs, height, which="both"):
    """Runs along a stair. Call inside a transaction (a temporary railing is
    made and deleted). which: both / left / right (walking up)."""
    rt, tmp_id = _temp_type(doc, height)
    if rt is None:
        raise ValueError(u"No railing type with a top rail in this project. Load or make "
                         u"one (any will do, it is only used to find the path).")
    ids = Railing.Create(doc, stairs.Id, rt.Id, RailingPlacementPosition.Treads)
    doc.Regenerate()
    centre = element_centre(stairs)
    treads = tread_centres(doc, stairs)
    runs = []
    try:
        for rid in ids:
            r = doc.GetElement(rid)
            curves = _top_rail_curves(doc, r)
            if not curves:
                continue
            dz = float(height) - rt.TopRailHeight * MM
            for pts in chain(curves):
                pts = walking_up(path.offset_z(pts, dz))
                side = side_from_centre(pts, centre) if centre else 1
                if which == "left" and side != 1:
                    continue
                if which == "right" and side != -1:
                    continue
                runs.append({"points": [list(p) for p in pts], "side": side,
                             "ends": [True, True], "treads": treads})
    finally:
        for rid in ids:
            try:
                doc.Delete(rid)
            except Exception:
                pass
        if tmp_id is not None:
            try:
                doc.Delete(tmp_id)
            except Exception:
                pass
    if not runs:
        raise ValueError(u"Revit didn't give a railing path for this stair.")
    return runs


def from_model_lines(curves, is_nosing, height, side):
    """Runs from model lines. is_nosing: lines are the nosing line (height is
    added); otherwise they are the top of the rail."""
    runs = []
    for pts in chain(curves):
        pts = walking_up(pts)
        if is_nosing:
            pts = path.offset_z(pts, float(height))
        if len(pts) >= 2:
            runs.append({"points": [list(p) for p in pts], "side": side,
                         "ends": [True, True]})
    return runs


def is_stairs(el):
    return isinstance(el, Stairs)


def is_railing(el):
    return isinstance(el, Railing)


def is_model_line(el):
    return isinstance(el, ModelCurve)


# --------------------------------------------------------------------------
# Edit Path: the railing's path as model lines the user can change
# --------------------------------------------------------------------------
PATH_TAG = u"HandrailTools path "


def make_path_lines(doc, record):
    """Model lines along each run's path (as placed, before Position
    offsets), tagged with the railing id in Comments. Inside a transaction."""
    from Autodesk.Revit.DB import Line, Plane, SketchPlane, XYZ, BuiltInParameter
    ids = []
    for r_i, run in enumerate(record["runs"]):
        pts = path.clean(run["points"])
        for a, b in zip(pts, pts[1:]):
            pa = XYZ(a[0] / MM, a[1] / MM, a[2] / MM)
            pb = XYZ(b[0] / MM, b[1] / MM, b[2] / MM)
            d = (pb - pa).Normalize()
            if abs(d.Z) > 0.999:
                third = pa + XYZ(1, 0, 0)
            else:
                third = pa + XYZ(0, 0, 1)
            sp = SketchPlane.Create(doc, Plane.CreateByThreePoints(pa, pb, third))
            mc = doc.Create.NewModelCurve(Line.CreateBound(pa, pb), sp)
            c = mc.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if c is not None:
                c.Set(u"{}{} run {}".format(PATH_TAG, record["id"], r_i))
            ids.append(mc.Id)
    return ids


def find_path_lines(doc, rid):
    from Autodesk.Revit.DB import BuiltInParameter
    out = []
    # Revit can't filter by ModelCurve directly: collect CurveElements, keep model lines
    for mc in FilteredElementCollector(doc).OfClass(CurveElement):
        if not isinstance(mc, ModelCurve):
            continue
        c = mc.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        txt = c.AsString() if c is not None else None
        if txt and txt.startswith(u"{}{} ".format(PATH_TAG, rid)):
            out.append(mc)
    return out


def runs_from_lines(record, lines):
    """New runs from the (edited) model lines, keeping each old run's side,
    end settings and treads (matched by nearest old run)."""
    old = record["runs"]
    runs = []
    for pts in chain([l.GeometryCurve for l in lines]):
        pts = walking_up(pts)
        if len(pts) < 2:
            continue
        mid = pts[len(pts) // 2]

        def dist(run):
            return min(path.length(path.sub(mid, tuple(p))) for p in run["points"])
        ref = min(old, key=dist) if old else {"side": 1}
        runs.append({"points": [list(p) for p in pts], "side": ref.get("side", 1),
                     "ends": ref.get("ends", [True, True]), "treads": ref.get("treads", [])})
    return runs
