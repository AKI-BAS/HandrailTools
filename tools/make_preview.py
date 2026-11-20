# -*- coding: utf-8 -*-
"""Build preview.html (browser mock-up of the designer) from the library,
the design schema and the welcome drawing. Run: python tools/make_preview.py"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "lib"))

from handrail import design as dsn, shapes  # noqa: E402
from handrail.designer_text import HINTS  # noqa: E402

data = {
    "designs": [dsn.clean(d) for d in dsn.load_library()],
    "finishes": dsn.FINISHES,
    "materials": dsn.MATERIALS,
    "parts": dsn.PART_LABELS,
    "fields": dsn.FIELDS,
    "canvas": dsn.CANVAS,
    "profile_presets": shapes.PROFILE_PRESETS,
    "plate_presets": shapes.PLATE_PRESETS,
    "heads": shapes.BOLT_HEADS,
    "hints": HINTS,
}
# patina first, like the Revit designer
data["designs"].sort(key=lambda d: (d["name"] != dsn.DEFAULT["name"], d["name"]))
with io.open(os.path.join(HERE, "preview_template.html"), encoding="utf-8") as f:
    html = f.read()
with io.open(os.path.join(HERE, "welcome_art.svg"), encoding="utf-8") as f:
    svg = f.read()
html = html.replace("__WELCOME_SVG__", svg).replace("__DATA__", json.dumps(data))
with io.open(os.path.join(ROOT, "preview.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("preview.html written")
