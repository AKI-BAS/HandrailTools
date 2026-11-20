# -*- coding: utf-8 -*-
"""Create (or open) a schedule of every HandrailTools piece.
Shift+Click: one row per piece."""
__title__ = "Railing\nSchedule"
__doc__ = ("Schedule of all railing pieces: mark, part, section, finish, length, count, "
           "bolts and weight. Shift+Click for one row per piece.")

from pyrevit import revit, forms

from handrail import revit_schedule

doc = revit.doc
itemized = __shiftclick__  # noqa: F821
name = revit_schedule.NAME + (u" (every piece)" if itemized else u"")
view = revit_schedule.find(doc, name)
if view is None:
    with revit.Transaction("Railing schedule"):
        view, missing = revit_schedule.create(doc, itemized)
    if missing:
        forms.alert(u"Not in the project yet: {}. Place a railing first.".format(
            u", ".join(missing)))
revit.uidoc.ActiveView = view
