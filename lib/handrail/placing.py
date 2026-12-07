# -*- coding: utf-8 -*-
"""Shared by the buttons: picking things in Revit, placing, reporting."""
from pyrevit import revit, forms, script
from System.Collections.Generic import List
from Autodesk.Revit.DB import ElementId
from Autodesk.Revit.UI.Selection import ObjectType, ISelectionFilter
from Autodesk.Revit.Exceptions import OperationCanceledException

from handrail import revit_path, revit_build, design as dsn, revit_params


def alert(msg):
    forms.alert(msg)


class _Filter(ISelectionFilter):
    def __init__(self, test):
        self.test = test

    def AllowElement(self, el):
        try:
            return bool(self.test(el))
        except Exception:
            return False

    def AllowReference(self, ref, pt):
        return False


def _pick_one(test, prompt):
    try:
        ref = revit.uidoc.Selection.PickObject(ObjectType.Element, _Filter(test), prompt)
    except OperationCanceledException:
        return None
    return revit.doc.GetElement(ref.ElementId)


def _pick_many(test, prompt):
    try:
        refs = revit.uidoc.Selection.PickObjects(ObjectType.Element, _Filter(test), prompt)
    except OperationCanceledException:
        return []
    return [revit.doc.GetElement(r.ElementId) for r in refs]


def picked_railings(prompt):
    """Railing ids of the selected pieces, or of one piece picked now."""
    rids = []
    for el in revit.get_selection().elements:
        rid = revit_build.railing_id(el)
        if rid and rid not in rids:
            rids.append(rid)
    if rids:
        return rids
    el = _pick_one(lambda e: revit_build.railing_id(e) is not None, prompt)
    rid = revit_build.railing_id(el) if el is not None else None
    return [rid] if rid else []


def _sources():
    """(kind, elements) from the selection, or picked now."""
    sel = revit.get_selection().elements
    stairs = [e for e in sel if revit_path.is_stairs(e)]
    rails = [e for e in sel if revit_path.is_railing(e)]
    lines = [e for e in sel if revit_path.is_model_line(e)]
    if stairs:
        return "stairs", stairs
    if rails:
        return "railing", rails
    if lines:
        return "lines", lines
    choice = forms.CommandSwitchWindow.show(
        ["Pick a stair", "Pick a Revit railing", "Pick model lines"],
        message="Where does the railing go?")
    if choice == "Pick a stair":
        el = _pick_one(revit_path.is_stairs, "Pick a stair")
        return ("stairs", [el]) if el else (None, [])
    if choice == "Pick a Revit railing":
        els = _pick_many(revit_path.is_railing, "Pick Revit railings, then Finish")
        return ("railing", els) if els else (None, [])
    if choice == "Pick model lines":
        els = _pick_many(revit_path.is_model_line,
                         "Pick the model lines along the rail, then Finish")
        return ("lines", els) if els else (None, [])
    return None, []


def place(design):
    """Full place flow. design None: the designer opens after picking."""
    from handrail.designer import open_designer
    doc = revit.doc
    kind, els = _sources()
    if not kind:
        script.exit()

    options = {}
    if kind == "stairs":
        c = forms.CommandSwitchWindow.show(
            ["Both sides", "Left side (walking up)", "Right side (walking up)"],
            message="Which side of the stair?")
        if not c:
            script.exit()
        options["which"] = {"Both sides": "both", "Left side (walking up)": "left",
                            "Right side (walking up)": "right"}[c]
    elif kind == "railing":
        c = forms.CommandSwitchWindow.show(
            ["Hide the Revit railing", "Delete the Revit railing", "Keep it as it is"],
            message="The new railing follows the top rail of the Revit railing. "
                    "What happens to the Revit railing?")
        if not c:
            script.exit()
        options["old"] = {"Hide the Revit railing": "hide",
                          "Delete the Revit railing": "delete"}.get(c, "keep")
    else:
        c = forms.CommandSwitchWindow.show(
            ["Nosing line (rail height is added)", "Top of the rail"],
            message="The model lines are the...")
        if not c:
            script.exit()
        options["nosing"] = c.startswith("Nosing")
        c = forms.CommandSwitchWindow.show(
            ["Stair is to the right (walking up)", "Stair is to the left (walking up)"],
            message="Plates and wall brackets go on the side away from the stair. "
                    "Where is the stair?")
        if not c:
            script.exit()
        options["side"] = 1 if "right" in c else -1

    if design is None:
        design = open_designer(mode="place", title_note=u"{} × {}".format(len(els), kind))
        if not design:
            script.exit()

    results = []
    problems = []
    with revit.Transaction("Place railing"):
        for el in els:
            try:
                if kind == "stairs":
                    runs = revit_path.from_stairs(doc, el, design["height"], options["which"])
                    source = u"stairs {}".format(el.Id.IntegerValue)
                elif kind == "railing":
                    runs = revit_path.from_railing(doc, el, design["height"])
                    source = u"railing {}".format(el.Id.IntegerValue)
                else:
                    runs = None
                    source = u"model lines"
            except Exception as ex:
                problems.append(u"{}: {}".format(el.Id.IntegerValue, ex))
                continue
            if runs is not None:
                rec = {"kind": "railing", "id": revit_build.new_id(), "design": design,
                       "runs": runs, "source": source}
                results.append((rec, revit_build.build(doc, rec)))
                if kind == "railing" and options.get("old") == "delete":
                    doc.Delete(el.Id)
                elif kind == "railing" and options.get("old") == "hide":
                    try:
                        doc.ActiveView.HideElements(List[ElementId]([el.Id]))
                    except Exception as ex:
                        problems.append(u"Couldn't hide the Revit railing in this view: "
                                        u"{}".format(ex))
        if kind == "lines":
            curves = [e.GeometryCurve for e in els]
            runs = revit_path.from_model_lines(curves, options["nosing"], design["height"],
                                               options["side"])
            if runs:
                rec = {"kind": "railing", "id": revit_build.new_id(), "design": design,
                       "runs": runs, "source": u"model lines"}
                results.append((rec, revit_build.build(doc, rec)))
            else:
                problems.append(u"The model lines didn't make a path.")
    for rec, summary in results:
        report(rec, summary)
    out = script.get_output()
    for p in problems:
        out.print_md(u"- **Skipped** {}".format(p))
    if results:
        out.print_md(u"Select any piece and use **Edit Railing** to change the design, "
                     u"**Flip Side** if plates or brackets face the wrong way, "
                     u"**Export Specs** for the spec sheets.")


def report(rec, summary, verb=u"placed"):
    out = script.get_output()
    d = dsn.merged(rec["design"])
    out.print_md(u"### Railing `{}` {} · {}".format(rec["id"], verb, d["name"]))
    out.print_md(u"- {} pieces along {} run(s) ({})".format(
        summary["pieces"], len(rec["runs"]), rec.get("source", u"")))
    kg = sum((float(r["kg"]) for r in summary["rows"]), 0.0)
    out.print_md(u"- About {:.0f} kg of {}".format(kg, dsn.summary(d)))
    for w in sorted(set(summary["warnings"])):
        out.print_md(u"- **Note:** " + w)
    for f in summary["failed"]:
        out.print_md(u"- **Not built:** " + f)
    for line in revit_params.describe(summary.get("params", {})):
        out.print_md(u"- " + line)


def refresh_treads(doc, rec):
    """Railings placed before tread snapping existed: read the treads from
    the stair they were placed on (source 'stairs <id>' / 'railing <id>')."""
    if any(r.get("treads") for r in rec.get("runs", [])):
        return
    src = rec.get("source", u"")
    try:
        kind, num = src.split(u" ")
        el = doc.GetElement(ElementId(int(num)))
    except Exception:
        return
    if el is not None and kind == u"railing":
        try:
            el = doc.GetElement(el.HostId) if el.HasHost else None
        except Exception:
            el = None
    if el is None or not revit_path.is_stairs(el):
        return
    treads = revit_path.tread_centres(doc, el)
    for r in rec["runs"]:
        r["treads"] = treads
