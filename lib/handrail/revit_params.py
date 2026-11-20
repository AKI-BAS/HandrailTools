# -*- coding: utf-8 -*-
"""Create the HR_ shared parameters on Generic Models and write them.

Same approach as CladdingTools: on first use the parameters are made from a
temporary shared parameter file with fixed GUIDs; the user's own shared
parameter file setting is put back afterwards.
"""
import os
import tempfile

import clr
clr.AddReference("RevitAPI")
from System import Guid
from Autodesk.Revit.DB import (
    BuiltInCategory, Category, ExternalDefinitionCreationOptions, StorageType,
)

from handrail import params

MM = 1.0 / 304.8
GROUP_NAME = "HandrailTools"


def _spec(kind):
    from Autodesk.Revit.DB import SpecTypeId
    return {
        "text": SpecTypeId.String.Text,
        "length": SpecTypeId.Length,
        "number": SpecTypeId.Number,
        "material": SpecTypeId.Reference.Material,
    }[kind]


def _group(name):
    from Autodesk.Revit.DB import GroupTypeId
    if params.KINDS.get(name) == "material":
        return GroupTypeId.Materials
    return GroupTypeId.Data


def _bindings(doc):
    out = {}
    it = doc.ParameterBindings.ForwardIterator()
    while it.MoveNext():
        out[it.Key.Name] = it.Key
    return out


def ensure_parameters(doc):
    """Add any missing HR_ parameter. Call inside a transaction.
    Returns {"added": [...], "problems": [...]}."""
    report = {"added": [], "problems": []}
    have = _bindings(doc)
    missing = [p for p in params.ALL if p[0] not in have]
    if not missing:
        return report
    app = doc.Application
    original = app.SharedParametersFilename
    path = os.path.join(tempfile.gettempdir(), "HandrailTools_SharedParameters_v1.txt")
    if not os.path.exists(path):
        open(path, "w").close()
    try:
        app.SharedParametersFilename = path
        sp = app.OpenSharedParameterFile()
        if sp is None:
            raise RuntimeError("Couldn't open a shared parameter file at " + path)
        grp = sp.Groups.get_Item(GROUP_NAME) or sp.Groups.Create(GROUP_NAME)
        cats = app.Create.NewCategorySet()
        cats.Insert(Category.GetCategory(doc, BuiltInCategory.OST_GenericModel))
        binding = app.Create.NewInstanceBinding(cats)
        for name, kind, guid, desc in missing:
            definition = grp.Definitions.get_Item(name)
            if definition is None:
                opts = ExternalDefinitionCreationOptions(name, _spec(kind))
                opts.GUID = Guid(guid)
                opts.Description = desc
                definition = grp.Definitions.Create(opts)
            try:
                ok = doc.ParameterBindings.Insert(definition, binding, _group(name))
            except Exception:
                ok = doc.ParameterBindings.Insert(definition, binding)
            if ok:
                report["added"].append(name)
            else:
                report["problems"].append(u"{}: Revit refused to add it".format(name))
    finally:
        try:
            app.SharedParametersFilename = original or ""
        except Exception:
            pass
    return report


def describe(report):
    lines = []
    if report.get("added"):
        lines.append(u"Parameters added: " + u", ".join(report["added"]))
    for p in report.get("problems", []):
        lines.append(u"**Parameter problem:** " + p)
    return lines


def set_values(el, values):
    """values: {name: mm / number / text / material ElementId}. Skips missing
    parameters and writes only what changed."""
    for name, v in values.items():
        p = el.LookupParameter(name)
        if p is None or p.IsReadOnly or v is None:
            continue
        kind = params.KINDS.get(name, "text")
        try:
            if p.StorageType == StorageType.ElementId:
                if p.AsElementId() != v:
                    p.Set(v)
            elif p.StorageType == StorageType.String:
                new = u"{}".format(v)
                if (p.AsString() or u"") != new:
                    p.Set(new)
            else:
                new = float(v) * MM if kind == "length" else float(v)
                if not p.HasValue or abs(p.AsDouble() - new) > 1e-9:
                    p.Set(new)
        except Exception as ex:
            print(u"Couldn't set {}: {}".format(name, ex))


def get_text(el, name):
    p = el.LookupParameter(name)
    if p is None or not p.HasValue:
        return None
    if p.StorageType == StorageType.String:
        return p.AsString()
    if p.StorageType == StorageType.Double:
        return p.AsDouble() / MM if params.KINDS.get(name) == "length" else p.AsDouble()
    return None
