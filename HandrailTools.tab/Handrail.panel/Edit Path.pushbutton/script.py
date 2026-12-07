# -*- coding: utf-8 -*-
"""Change where a railing runs and ends by editing model lines.

First click (railing piece selected): the railing's path appears as model
lines. Drag their ends, trim them, delete pieces or draw new lines joined to
them (in any view). Second click (a piece of the railing or one of the path
lines selected): the railing is rebuilt along the lines and they're deleted.
Shift+Click: throw the lines away without changing the railing."""
__title__ = "Edit\nPath"
__doc__ = ("Show a railing's path as model lines you can drag, trim or extend; click "
           "again to rebuild the railing along them. Shift+Click: discard the lines.")

from System.Collections.Generic import List
from Autodesk.Revit.DB import ElementId, BuiltInParameter
from pyrevit import revit, script, forms

from handrail import placing, revit_build, revit_path

doc = revit.doc
out = script.get_output()

# a selected path line also identifies the railing
rids = []
extra = []
for el in revit.get_selection().elements:
    if revit_path.is_model_line(el):
        c = el.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        txt = c.AsString() if c is not None else None
        if txt and txt.startswith(revit_path.PATH_TAG):
            rid = txt[len(revit_path.PATH_TAG):].split(u" ")[0]
            if rid not in rids:
                rids.append(rid)
        else:
            extra.append(el)          # a new line the user drew
if not rids:
    rids = placing.picked_railings("Pick a piece of the railing whose path to edit")
if not rids:
    script.exit()
rid = rids[0]
record = revit_build.load(doc, rid)
if record is None:
    forms.alert(u"No stored data for railing {}.".format(rid))
    script.exit()

lines = revit_path.find_path_lines(doc, rid)
if __shiftclick__ and lines:  # noqa: F821
    with revit.Transaction("Discard railing path lines"):
        doc.Delete(List[ElementId]([l.Id for l in lines]))
    out.print_md(u"Path lines of `{}` discarded; the railing is unchanged.".format(rid))
    script.exit()

if not lines:
    with revit.Transaction("Edit railing path"):
        ids = revit_path.make_path_lines(doc, record)
    revit.uidoc.Selection.SetElementIds(List[ElementId](ids))
    out.print_md(
        u"### Path of `{}` is now {} model lines (selected)\n"
        u"- They are the path as placed: the **top of the rail** before Position offsets.\n"
        u"- Drag ends to move where the rail starts and ends, trim or split them, delete "
        u"pieces, or draw new lines joined to them (Shift+select new lines too when you "
        u"click again).\n"
        u"- Lines sit on vertical planes: an elevation, section or 3D view is easiest.\n"
        u"- Click **Edit Path** again to rebuild the railing along them "
        u"(Shift+Click throws them away).".format(rid, len(ids)))
    script.exit()

runs = revit_path.runs_from_lines(record, lines + extra)
if not runs:
    forms.alert(u"The path lines don't make a path (they need to join end to end).")
    script.exit()
with revit.Transaction("Rebuild railing along path"):
    record["runs"] = runs
    placing.refresh_treads(doc, record)
    summary = revit_build.build(doc, record)
    doc.Delete(List[ElementId]([l.Id for l in lines + extra]))
placing.report(record, summary, verb=u"rebuilt along the edited path")
