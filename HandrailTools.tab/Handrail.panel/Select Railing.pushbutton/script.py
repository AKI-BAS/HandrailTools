# -*- coding: utf-8 -*-
"""Select one piece, click: every piece of that railing is selected."""
__title__ = "Select\nRailing"
__doc__ = "Select a piece of a railing; every piece of the railing gets selected."

from System.Collections.Generic import List
from Autodesk.Revit.DB import ElementId
from pyrevit import revit, script

from handrail import placing, revit_build

doc = revit.doc
rids = placing.picked_railings("Pick a piece of the railing")
if not rids:
    script.exit()
ids = List[ElementId]()
for rid in rids:
    for p in revit_build.pieces(doc, rid):
        ids.Add(p.Id)
revit.uidoc.Selection.SetElementIds(ids)
