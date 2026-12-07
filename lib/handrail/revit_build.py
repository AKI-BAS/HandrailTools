# -*- coding: utf-8 -*-
"""Build a railing in Revit: one DirectShape (Generic Model) per piece.

A railing is stored as a record on a DataStorage element:
  {"kind": "railing", "id": "HR-1a2b3c", "design": {...},
   "runs": [{"points": [[x, y, z] mm, ...], "side": 1, "ends": [true, true]}],
   "source": "stairs 12345" / "railing 678" / "model lines"}
so Edit Railing and Flip Side can rebuild it from the same path.

Every piece gets ApplicationId "HandrailTools" and ApplicationDataId = the
railing id, a type per part/section/finish and the HR_ parameters.
"""
import math
import uuid

import clr
clr.AddReference("RevitAPI")
from System import Guid, String
from System.Collections.Generic import List
from Autodesk.Revit.DB import (
    XYZ, Line, Arc, CurveLoop, GeometryCreationUtilities, SolidOptions, Frame,
    DirectShape, DirectShapeType, Element, ElementId, BuiltInCategory, BuiltInParameter,
    GeometryObject, FilteredElementCollector, Material, Color, Plane, BooleanOperationsUtils,
)
from Autodesk.Revit.DB.ExtensibleStorage import (
    Schema, SchemaBuilder, Entity, AccessLevel, DataStorage,
)

from handrail import design as dsn
from handrail import path, shapes, params, revit_params

FT = 1.0 / 304.8
APP_ID = "HandrailTools"
SCHEMA_GUID = Guid("c154391b-d1a1-4e09-b4ff-76501dfbd48a")


def xyz(p):
    return XYZ(p[0] * FT, p[1] * FT, p[2] * FT)


def vec(v):
    return XYZ(v[0], v[1], v[2])


def new_id():
    return "HR-" + uuid.uuid4().hex[:6]


# --------------------------------------------------------------------------
# materials and types
# --------------------------------------------------------------------------
def material_name(material, finish):
    return u"HR - {} - {}".format(dsn.MATERIAL_LABEL.get(material, material), finish)


def material_id(doc, material, finish, cache):
    name = material_name(material, finish)
    if name in cache:
        return cache[name]
    found = None
    for m in FilteredElementCollector(doc).OfClass(Material):
        if m.Name == name:
            found = m
            break
    if found is None:
        found = doc.GetElement(Material.Create(doc, name))
        h = dsn.finish_hex(finish).lstrip("#")
        found.Color = Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        try:
            found.MaterialClass = u"Wood" if dsn.is_wood(material) else u"Metal"
            found.Shininess = 20 if dsn.is_wood(material) else 70
            found.Smoothness = 50
        except Exception:
            pass
    cache[name] = found.Id
    return found.Id


def element_name(el):
    try:
        return Element.Name.__get__(el)
    except Exception:
        p = el.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        return p.AsString() if p else u""


def piece_type(doc, part, section, finish, cache):
    name = u"Handrail - {} - {} - {}".format(part, section, finish)
    if name in cache:
        return cache[name]
    found = None
    for t in FilteredElementCollector(doc).OfClass(DirectShapeType):
        if element_name(t) == name:
            found = t
            break
    if found is None:
        found = DirectShapeType.Create(doc, name, ElementId(BuiltInCategory.OST_GenericModel))
    cache[name] = found
    return found


# --------------------------------------------------------------------------
# geometry
# --------------------------------------------------------------------------
def _curve(seg):
    if seg[0] == "L":
        return Line.CreateBound(xyz(seg[1]), xyz(seg[2]))
    return Arc.Create(xyz(seg[1]), xyz(seg[2]), xyz(seg[3]))


def _map(origin, ex, ey):
    """mm shape coords -> XYZ in the plane origin + ex*x + ey*y."""
    def f(p):
        return origin + ex.Multiply(p[0] * FT) + ey.Multiply(p[1] * FT)
    return f


def shape_loop(shape, origin, ex, ey):
    f = _map(origin, ex, ey)
    loop = CurveLoop()
    for s in shapes.segments(shape):
        if s[0] == "L":
            loop.Append(Line.CreateBound(f(s[1]), f(s[2])))
        else:
            loop.Append(Arc.Create(f(s[1]), f(s[2]), f(s[3])))
    return loop


def points_loop(pts, origin, ex, ey):
    f = _map(origin, ex, ey)
    loop = CurveLoop()
    for a, b in zip(pts, pts[1:] + pts[:1]):
        if math.hypot(b[0] - a[0], b[1] - a[1]) > 1.0:
            loop.Append(Line.CreateBound(f(a), f(b)))
    return loop


def _loops(*loops):
    out = List[CurveLoop]()
    for l in loops:
        out.Add(l)
    return out


def extrude(loop, direction, depth_mm, opts):
    return GeometryCreationUtilities.CreateExtrusionGeometry(
        _loops(loop), direction, depth_mm * FT, opts)


def _frame(t, outward, before=None, after=None):
    """Profile axes at a path point: ey ~ up, ex ~ outward, both ⊥ t.

    On a vertical piece 'up' is undefined; the profile is turned the way a
    bend would carry it: going up into a horizontal 'after' -> ey = -after,
    coming down out of a horizontal 'before' -> ey = before."""
    z = XYZ.BasisZ
    if abs(t.DotProduct(z)) > 0.999:
        if t.Z > 0 and after is not None:
            ey = after.Negate()
        elif t.Z < 0 and before is not None:
            ey = before
        else:
            ey = outward
        ey = XYZ(ey.X, ey.Y, 0).Normalize()
    else:
        ey = (z - t.Multiply(t.DotProduct(z))).Normalize()
    ex = ey.CrossProduct(t).Normalize()
    if ex.DotProduct(outward) < 0:
        ex = ex.Negate()
    return ex, ey


def _plan_dirs(segs):
    """For each segment: (last plan direction before it, next one after it)."""
    dirs = []
    for s in segs:
        d = path.plan(path.sub(s[2], s[1]))
        dirs.append(vec(path.unit(d)) if path.plan_len(d) > 1 else None)
    out = []
    for i in range(len(segs)):
        before = next((dirs[j] for j in range(i - 1, -1, -1) if dirs[j] is not None), None)
        after = next((dirs[j] for j in range(i + 1, len(segs)) if dirs[j] is not None), None)
        out.append((before, after))
    return out


def _tangent(curve):
    return curve.ComputeDerivatives(curve.GetEndParameter(0), False).BasisX.Normalize()


def sweep(segs, shape, outward, opts):
    """Solids for a profile swept along tangent-continuous segments.
    One sweep when Revit accepts it, otherwise one per segment."""
    curves = [_curve(s) for s in segs]
    out_v = vec(outward)
    dirs = _plan_dirs(segs)
    try:
        loop = CurveLoop()
        for c in curves:
            loop.Append(c)
        t = _tangent(curves[0])
        ex, ey = _frame(t, out_v, dirs[0][0], dirs[0][1])
        start = curves[0].GetEndPoint(0)
        prof = shape_loop(shape, start, ex, ey)
        return [GeometryCreationUtilities.CreateSweptGeometry(
            loop, 0, curves[0].GetEndParameter(0), _loops(prof), opts)]
    except Exception:
        pass
    solids = []
    for i, c in enumerate(curves):
        t = _tangent(c)
        ex, ey = _frame(t, out_v, dirs[i][0], dirs[i][1])
        loop = CurveLoop()
        loop.Append(c)
        prof = shape_loop(shape, c.GetEndPoint(0), ex, ey)
        try:
            solids.append(GeometryCreationUtilities.CreateSweptGeometry(
                loop, 0, c.GetEndParameter(0), _loops(prof), opts))
        except Exception as ex_:
            print(u"A rail piece couldn't be swept ({}), skipped".format(ex_))
    return solids


def straight(shape, a, b, outward, opts):
    """Profile extruded from a to b (posts, balusters, arms)."""
    pa, pb = xyz(a), xyz(b)
    axis = (pb - pa)
    L = axis.GetLength()
    t = axis.Normalize()
    ex, ey = _frame(t, vec(outward))
    if abs(t.Z) > 0.999:          # vertical: profile x outward, y along the rail
        ex = XYZ(outward[0], outward[1], 0).Normalize()
        ey = t.CrossProduct(ex)
    loop = shape_loop(shape, pa, ex, ey)
    return GeometryCreationUtilities.CreateExtrusionGeometry(_loops(loop), t, L, opts)


def mitred(points, shape, outward, opts):
    """Straight pieces with sharp welded corners: each piece runs past the
    corner and is cut on the plane halfway between the two directions."""
    w, h = shapes.size(shape)
    margin = 2.0 * max(w, h) + 10.0
    solids = []
    for a, b, start, end in path.mitre_pieces(points):
        u = path.unit(path.sub(b, a))
        a2 = path.add(a, path.mul(u, -margin)) if start else a
        b2 = path.add(b, path.mul(u, margin)) if end else b
        try:
            sol = straight(shape, a2, b2, outward, opts)
            for cut in (start, end):
                if cut is None:
                    continue
                plane = Plane.CreateByNormalAndOrigin(vec(cut[1]), xyz(cut[0]))
                sol = BooleanOperationsUtils.CutWithHalfSpace(sol, plane)
            if sol is not None:
                solids.append(sol)
        except Exception as ex:
            print(u"A mitred rail piece couldn't be built ({}), skipped".format(ex))
    return solids


def rail(lay, key_segs, key_points, shape, outward, opts, index=None):
    """Solids of one rail: bent (swept) or mitred, as the design says."""
    if lay.get("mitre"):
        pts = lay[key_points] if index is None else lay[key_points][index]
        return mitred(pts, shape, outward, opts)
    segs = lay[key_segs] if index is None else lay[key_segs][index]
    return sweep(segs, shape, outward, opts)


def plate_solid(shape, plate, opts):
    ex, ey, n = vec(plate["x"]), vec(plate["y"]), vec(plate["n"])
    back = xyz(plate["centre"]) - n.Multiply(plate["t"] / 2.0 * FT)
    return extrude(shape_loop(shape, back, ex, ey), n, plate["t"], opts)


def bolt_solids(d, plate, positions, opts):
    b = d["bolts"]
    size = float(b["size"])
    kind = b["head"]
    hh = max(shapes.bolt_head_height(kind, size), 1.0)
    ex, ey, n = vec(plate["x"]), vec(plate["y"]), vec(plate["n"])
    out = []
    for bx, by in positions:
        c = xyz(path.plate_point(plate, bx, by))
        if kind == "dome":
            r = size * 0.95
            prof = [(0.0, 0.0), (r, 0.0)] + [
                (r * math.cos(a), hh * math.sin(a))
                for a in [math.pi / 2 * k / 6 for k in range(1, 7)]]
            loop = CurveLoop()
            f = lambda p: c + ex.Multiply(p[0] * FT) + n.Multiply(p[1] * FT)  # noqa: E731
            pts = prof + [(0.0, 0.0)]
            for p0, p1 in zip(pts, pts[1:]):
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 0.5:
                    loop.Append(Line.CreateBound(f(p0), f(p1)))
            try:
                fr = Frame(c, ex, n.CrossProduct(ex), n)
                out.append(GeometryCreationUtilities.CreateRevolvedGeometry(
                    fr, _loops(loop), 0, 2 * math.pi, opts))
                continue
            except Exception:
                pass                       # fall back to a flat round head
        if kind == "custom" and b.get("shape"):
            loop = shape_loop(b["shape"], c, ex, ey)
        else:
            loop = points_loop(shapes.bolt_head_points(kind, size), c, ex, ey)
        try:
            out.append(extrude(loop, n, hh, opts))
        except Exception as e:
            print(u"Bolt head skipped: {}".format(e))
    return out


# --------------------------------------------------------------------------
# stored data
# --------------------------------------------------------------------------
def _schema():
    s = Schema.Lookup(SCHEMA_GUID)
    if s:
        return s
    b = SchemaBuilder(SCHEMA_GUID)
    b.SetSchemaName("HandrailToolsRailing")
    b.SetReadAccessLevel(AccessLevel.Public)
    b.SetWriteAccessLevel(AccessLevel.Public)
    b.AddSimpleField("Data", String)
    return b.Finish()


def _store(el, data):
    s = _schema()
    e = Entity(s)
    e.Set[String](s.GetField("Data"), dsn.dumps(data))
    el.SetEntity(e)


def _read(el):
    s = Schema.Lookup(SCHEMA_GUID)
    if not s:
        return None
    e = el.GetEntity(s)
    if not e.IsValid():
        return None
    return dsn.loads(e.Get[String](s.GetField("Data")))


def railings(doc):
    """[(DataStorage, record)] for every railing in the project."""
    out = []
    for ds in FilteredElementCollector(doc).OfClass(DataStorage):
        try:
            r = _read(ds)
        except Exception:
            continue
        if r and r.get("kind") == "railing":
            out.append((ds, r))
    return out


def load(doc, rid):
    for _, r in railings(doc):
        if r["id"] == rid:
            return r
    return None


def save(doc, record):
    for ds, r in railings(doc):
        if r["id"] == record["id"]:
            _store(ds, record)
            return
    _store(DataStorage.Create(doc), record)


def railing_id(el):
    try:
        if el.ApplicationId == APP_ID:
            return el.ApplicationDataId
    except Exception:
        pass
    return None


def pieces(doc, rid=None):
    return [ds for ds in FilteredElementCollector(doc).OfClass(DirectShape)
            if ds.ApplicationId == APP_ID and (rid is None or ds.ApplicationDataId == rid)]


def delete(doc, rid, keep_record=False):
    ids = List[ElementId]([p.Id for p in pieces(doc, rid)])
    if not keep_record:
        for ds, r in railings(doc):
            if r["id"] == rid:
                ids.Add(ds.Id)
    if ids.Count:
        doc.Delete(ids)


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------
def build(doc, record):
    """(Re)build every piece of one railing. Call inside a transaction.
    Returns a summary dict."""
    d = dsn.merged(record["design"])
    record["design"] = dsn.clean(d)
    rid = record["id"]
    report = revit_params.ensure_parameters(doc)
    delete(doc, rid, keep_record=True)

    mats, types = {}, {}
    summary = {"pieces": 0, "failed": [], "warnings": [], "params": report, "rows": []}
    layouts = []
    for run in record["runs"]:
        run = dict(run)
        run["ends"] = tuple(run.get("ends", (True, True)))
        try:
            layouts.append(path.layout(d, run))
        except Exception as ex:
            summary["failed"].append(u"Run skipped: {}".format(ex))
    bolt_label = u"M{} {}".format(int(d["bolts"]["size"]), d["bolts"]["head"])

    def opts_for(key):
        return SolidOptions(material_id(doc, d[key]["material"], d[key]["finish"], mats),
                            ElementId.InvalidElementId)

    bolt_opts = SolidOptions(material_id(doc, d["bolts"]["material"], d["bolts"]["finish"],
                                         mats), ElementId.InvalidElementId)

    def make(part, key, section, length_mm, kg, solids, n_bolts=0):
        solids = [s for s in solids if s is not None]
        if not solids:
            summary["failed"].append(part)
            return
        ds = DirectShape.CreateElement(doc, ElementId(BuiltInCategory.OST_GenericModel))
        ds.ApplicationId = APP_ID
        ds.ApplicationDataId = rid
        geo = List[GeometryObject]()
        for s in solids:
            geo.Add(s)
        ds.SetShape(geo)
        try:
            ds.SetName(u"{} {}".format(part, section))
        except Exception:
            pass
        t = piece_type(doc, part, section, d[key]["finish"], types)
        if ds.GetTypeId() != t.Id:
            ds.SetTypeId(t.Id)
        revit_params.set_values(ds, {
            "HR_Railing": rid, "HR_Design": d["name"], "HR_Part": part,
            "HR_Section": section, "HR_Finish": d[key]["finish"],
            "HR_Material": material_id(doc, d[key]["material"], d[key]["finish"], mats),
            "HR_Length": round(length_mm, 1), "HR_Bolts": n_bolts,
            "HR_BoltType": bolt_label if n_bolts else u"", "HR_Weight": round(kg, 2)})
        c = ds.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        if c is not None and not c.IsReadOnly:
            c.Set(u"HandrailTools {} · {}".format(rid, d["name"]))
        summary["pieces"] += 1

    for lay in layouts:
        o = path.outward_at(lay["top_line"], 0, lay["side"])
        summary["warnings"].extend(lay["warnings"])
        # rails
        L = path.segs_length(lay["top"])
        make(u"Top rail", "top", shapes.describe(d["top"]["profile"]), L,
             path.kg(d["top"]["profile"], L, d["top"]["material"]),
             rail(lay, "top", "top_points", d["top"]["profile"], o, opts_for("top")))
        if lay["bottom"]:
            L = path.segs_length(lay["bottom"])
            make(u"Bottom rail", "bottom", shapes.describe(d["bottom"]["profile"]), L,
                 path.kg(d["bottom"]["profile"], L, d["bottom"]["material"]),
                 rail(lay, "bottom", "bottom_points", d["bottom"]["profile"], o,
                      opts_for("bottom")))
        for i, bar in enumerate(lay["bars"]):
            L = path.segs_length(bar)
            make(u"Infill bar", "infill", shapes.describe(d["infill"]["profile"]), L,
                 path.kg(d["infill"]["profile"], L, d["infill"]["material"]),
                 rail(lay, "bars", "bars_points", d["infill"]["profile"], o, opts_for("infill"),
                      i))
        # balusters
        io = opts_for("infill")
        sec = shapes.describe(d["infill"]["profile"])
        for base, top in lay["balusters"]:
            L = top[2] - base[2]
            try:
                s = straight(d["infill"]["profile"], base, top, o, io)
            except Exception as ex:
                summary["failed"].append(u"Baluster ({})".format(ex))
                continue
            make(u"Baluster", "infill", sec, L,
                 path.kg(d["infill"]["profile"], L, d["infill"]["material"]), [s])
        # posts and plates
        po = opts_for("posts")
        pp = d["posts"]
        psec = shapes.describe(pp["profile"])
        plsec = u"{} t{:g}".format(shapes.describe(pp["plate"]), float(pp["plate_t"]))
        for p in lay["posts"]:
            L = p["top"][2] - p["base"][2]
            try:
                make(u"Post", "posts", psec, L, path.kg(pp["profile"], L, pp["material"]),
                     [straight(pp["profile"], p["base"], p["top"], o, po)])
                solids = [plate_solid(pp["plate"], p["plate"], po)]
                solids += bolt_solids(d, p["plate"], pp["bolts"], bolt_opts)
                make(u"Post plate", "posts", plsec, 0,
                     path.plate_kg(pp["plate"], float(pp["plate_t"]), pp["material"]),
                     solids, len(pp["bolts"]))
            except Exception as ex:
                summary["failed"].append(u"Post ({})".format(ex))
        # wall brackets
        bk = d["brackets"]
        bo = opts_for("brackets")
        ad = float(bk["arm_d"])
        arm = {"type": "circle", "d": ad}
        bsec = u"Ø{:g} arm, {}".format(ad, shapes.describe(bk["rosette"]))
        for b in lay["brackets"]:
            ow = path.mul(path.unit(path.sub(b["wall"], b["elbow"])), 1.0)
            try:
                low = path.add(b["elbow"], (0.0, 0.0, -ad / 2.0))
                stem = straight(arm, low, path.add(b["saddle"], (0.0, 0.0, 3.0)), ow, bo)
                start = path.add(b["elbow"], path.mul(ow, -ad / 2.0))
                horiz = straight(arm, start, b["arm_end"], (0.0, 0.0, 1.0), bo)
                solids = [stem, horiz, plate_solid(bk["rosette"], b["plate"], bo)]
                solids += bolt_solids(d, b["plate"], bk["bolts"], bolt_opts)
                kg = path.kg(arm, float(bk["drop"]) + float(bk["offset"]), bk["material"]) + \
                    path.plate_kg(bk["rosette"], float(bk["rosette_t"]), bk["material"])
                make(u"Wall bracket", "brackets", bsec, 0, kg, solids, len(bk["bolts"]))
            except Exception as ex:
                summary["failed"].append(u"Wall bracket ({})".format(ex))

    summary["rows"] = path.quantities(d, layouts)
    save(doc, record)
    number_pieces(doc)
    return summary


def number_pieces(doc):
    """HR_Mark: identical pieces (part, section, finish, length) share a mark
    across the project: TR01, BA01, BA02..."""
    groups = {}
    for ds in pieces(doc):
        part = revit_params.get_text(ds, "HR_Part") or u"Piece"
        key = (part, revit_params.get_text(ds, "HR_Section") or u"",
               revit_params.get_text(ds, "HR_Finish") or u"",
               int(round(revit_params.get_text(ds, "HR_Length") or 0)))
        groups.setdefault(key, []).append(ds)
    count = {}
    for key in sorted(groups):
        pre = params.PREFIX.get(key[0], u"HR")
        count[pre] = count.get(pre, 0) + 1
        mark = u"{}{:02d}".format(pre, count[pre])
        for ds in groups[key]:
            revit_params.set_values(ds, {"HR_Mark": mark})


def model_rows(doc, rid=None):
    """Parts list rows from the pieces in the model (for the spec sheets)."""
    rows = []
    bolts = {}
    for ds in pieces(doc, rid):
        g = lambda n: revit_params.get_text(ds, n)  # noqa: E731
        part = g("HR_Part") or u"Piece"
        mat = doc.GetElement(ds.LookupParameter("HR_Material").AsElementId()) \
            if ds.LookupParameter("HR_Material") else None
        rows.append({"part": part, "profile": g("HR_Section") or u"",
                     "finish": g("HR_Finish") or u"",
                     "material": (mat.Name.split(u" - ")[1] if mat and u" - " in mat.Name
                                  else u""),
                     "qty": 1, "length": round(g("HR_Length") or 0), "kg": g("HR_Weight") or 0.0,
                     "mark": g("HR_Mark") or u""})
        n = int(g("HR_Bolts") or 0)
        if n:
            k = g("HR_BoltType") or u"Bolt"
            bolts[k] = bolts.get(k, 0) + n
    rows = path.combine(rows)
    for k, n in sorted(bolts.items()):
        rows.append({"part": u"Bolt", "profile": k, "finish": u"", "material": u"",
                     "qty": n, "length": 0, "kg": 0.0})
    return rows
