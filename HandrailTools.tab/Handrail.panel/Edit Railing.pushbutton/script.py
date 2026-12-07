# -*- coding: utf-8 -*-
"""Select any piece of a railing, change its design, rebuild."""
__title__ = "Edit\nRailing"
__doc__ = "Select a piece of a railing and reopen its design. The railing is rebuilt."

from pyrevit import revit, script

from handrail import placing, revit_build
from handrail.designer import open_designer

doc = revit.doc
rids = placing.picked_railings("Pick a piece of the railing to edit")
if not rids:
    script.exit()
record = revit_build.load(doc, rids[0])
if record is None:
    placing.alert(u"This piece has no stored railing data (was the railing's data deleted?).")
    script.exit()
design = open_designer(record["design"], mode="edit", title_note=record["id"])
if not design:
    script.exit()
with revit.Transaction("Edit railing"):
    out = []
    for rid in rids:
        rec = revit_build.load(doc, rid)
        if rec is None:
            continue
        rec["design"] = design
        placing.refresh_treads(doc, rec)
        out.append((rec, revit_build.build(doc, rec)))
for rec, summary in out:
    placing.report(rec, summary, verb=u"updated")
