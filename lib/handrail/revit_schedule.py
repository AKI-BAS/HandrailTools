# -*- coding: utf-8 -*-
"""The HandrailTools schedule: an ordinary Generic Model schedule built from
the HR_ parameters, so it updates by itself and can go on sheets."""
import clr
clr.AddReference("RevitAPI")
from Autodesk.Revit.DB import (
    ViewSchedule, ElementId, BuiltInCategory, ScheduleFieldType, ScheduleFilter,
    ScheduleFilterType, ScheduleSortGroupField, FilteredElementCollector,
    ScheduleFieldDisplayType,
)

NAME = u"HandrailTools - Railing pieces"

# (parameter, heading, total?)
FIELDS = [
    ("HR_Mark", u"Mark", False),
    ("HR_Part", u"Part", False),
    ("HR_Section", u"Section", False),
    ("HR_Finish", u"Finish", False),
    ("HR_Length", u"Length", False),
    ("#count", u"Count", False),
    ("HR_BoltType", u"Bolts", False),
    ("HR_Bolts", u"Bolt qty", True),
    ("HR_Weight", u"Weight (kg)", True),
]
ITEMIZED_EXTRA = [("HR_Railing", u"Railing", False)]


def find(doc, name):
    for v in FilteredElementCollector(doc).OfClass(ViewSchedule):
        if v.Name == name:
            return v
    return None


def create(doc, itemized=False):
    """Make the schedule (inside a transaction). Returns (view, missing params)."""
    vs = ViewSchedule.CreateSchedule(doc, ElementId(BuiltInCategory.OST_GenericModel))
    vs.Name = NAME + (u" (every piece)" if itemized else u"")
    d = vs.Definition
    available, count_field = {}, None
    for sf in d.GetSchedulableFields():
        if sf.FieldType == ScheduleFieldType.Count:
            count_field = sf
        elif sf.FieldType == ScheduleFieldType.Instance:
            available[sf.GetName(doc)] = sf
    fields = list(FIELDS)
    if itemized:
        fields = ITEMIZED_EXTRA + [f for f in fields if f[0] != "#count"]
    added, missing = {}, []
    for pname, heading, total in fields:
        sf = count_field if pname == "#count" else available.get(pname)
        if sf is None:
            missing.append(pname)
            continue
        f = d.AddField(sf)
        f.ColumnHeading = heading
        if total:
            try:
                f.DisplayType = ScheduleFieldDisplayType.Totals
            except Exception:
                pass
        added[pname] = f
    if "HR_Part" in added:
        try:
            d.AddFilter(ScheduleFilter(added["HR_Part"].FieldId, ScheduleFilterType.HasValue))
        except Exception:
            pass
    used = 0
    for pname in ("HR_Mark", "HR_Part", "HR_Section", "HR_Length"):
        if used < 4 and pname in added:
            d.AddSortGroupField(ScheduleSortGroupField(added[pname].FieldId))
            used += 1
    d.IsItemized = bool(itemized)
    d.ShowGrandTotal = True
    try:
        d.ShowGrandTotalCount = True
        d.ShowGrandTotalTitle = True
        d.GrandTotalTitle = u"Total"
    except Exception:
        pass
    return vs, missing
