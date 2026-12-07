# -*- coding: utf-8 -*-
"""Turn plates and wall brackets to the other side of the rail."""
__title__ = "Flip\nSide"
__doc__ = ("Plates and wall brackets on the wrong side? Select a piece of the railing "
           "and click: they move to the other side and the railing is rebuilt.")

from pyrevit import revit, script

from handrail import placing, revit_build

doc = revit.doc
rids = placing.picked_railings("Pick a piece of the railing to flip")
if not rids:
    script.exit()
with revit.Transaction("Flip railing side"):
    out = []
    for rid in rids:
        rec = revit_build.load(doc, rid)
        if rec is None:
            continue
        for run in rec["runs"]:
            run["side"] = -int(run.get("side", 1))
        placing.refresh_treads(doc, rec)
        out.append((rec, revit_build.build(doc, rec)))
for rec, summary in out:
    placing.report(rec, summary, verb=u"flipped")
