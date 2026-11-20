# -*- coding: utf-8 -*-
"""Spec sheets for the fabricator: one printable file per design.

Selected railing pieces: just those railings. Nothing selected: every
railing in the model."""
__title__ = "Export\nSpecs"
__doc__ = ("Dimensioned sections, plate and bolt details, elevation and the parts list "
           "from the model, one file per design. Opens in your browser: print to PDF.")

import io
import os

from pyrevit import revit, script

from handrail import revit_build, spec, design as dsn, path

doc = revit.doc
selected = set()
for el in revit.get_selection().elements:
    rid = revit_build.railing_id(el)
    if rid:
        selected.add(rid)
records = [r for _, r in revit_build.railings(doc) if not selected or r["id"] in selected]
records = [r for r in records if revit_build.pieces(doc, r["id"])]
out = script.get_output()
if not records:
    out.print_md(u"No HandrailTools railings in this model yet. Use **Place Railing** first.")
    script.exit()

by_design = {}
for r in records:
    by_design.setdefault(r["design"].get("name", u"Design"), []).append(r)

try:
    project = doc.ProjectInformation.Name or doc.Title
except Exception:
    project = doc.Title
folder = os.path.join(os.path.expanduser("~"), "Documents", "HandrailTools Specs",
                      dsn.slug(project))
if not os.path.isdir(folder):
    os.makedirs(folder)

for name, recs in sorted(by_design.items()):
    rows = []
    for r in recs:
        rows.extend(revit_build.model_rows(doc, r["id"]))
    rows = path.combine(rows)
    note = u"{} railing(s) in the model: {}.".format(len(recs), u", ".join(r["id"] for r in recs))
    html = spec.html(recs[0]["design"], rows=rows, project=project, note=note)
    p = os.path.join(folder, dsn.slug(name) + u"-spec.html")
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(html)
    out.print_md(u"### {}\n- {} railing(s), {} rows in the parts list\n- `{}`".format(
        name, len(recs), len(rows), p))
    os.startfile(p)
out.print_md(u"Opened in your browser. Print to PDF (A3 landscape) for the fabricator.")
