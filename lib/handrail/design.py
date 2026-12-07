# -*- coding: utf-8 -*-
"""A railing design: what the designer window edits and what Revit builds.

Pure Python (no Revit imports). Lengths in mm.

A design is a plain dict (saved as library/designs/<name>.json):

  name, height                     top of rail above the stair nosing / floor
  top      : profile, material, finish
  infill   : type (balusters | bars | none), profile, max_gap, bars, gap_bottom,
             material, finish
  bottom   : on, profile, height (centre above nosing), material, finish
  posts    : on, profile, spacing, mount (side | top), drop, plate, plate_t,
             bolts [[x, y], ...] on the plate, material, finish
  brackets : on, spacing, offset (wall face to rail centre), drop (rail underside
             to arm centre), arm_d, rosette, rosette_t, bolts, finish
  bolts    : head (hex | dome | countersunk | star | flower | square | custom),
             size (M), shape (drawn head, for custom), finish
  ends     : type (wall_return | drop | straight), extension, radius,
             corners (bend | mitre)
  place    : out (mm away from the stair, negative = in), up (mm), clear_edge
             (side-fixed posts: also move out by plate + half the post, so the
             plate sits on the stair edge instead of inside it)
"""
from __future__ import division

import io
import json
import os

from handrail import shapes

# --------------------------------------------------------------------------
# Materials and finishes
# --------------------------------------------------------------------------
# key: (label, density kg/m3)
MATERIALS = [
    ("steel", u"Steel", 7850),
    ("stainless", u"Stainless steel", 8000),
    ("aluminium", u"Aluminium", 2700),
    ("oak", u"Oak", 700),
    ("ash", u"Ash", 680),
    ("brass", u"Brass", 8500),
]
MATERIAL_LABEL = dict((k, l) for k, l, _ in MATERIALS)
DENSITY = dict((k, d) for k, _, d in MATERIALS)

# name, hex, which materials it suits ("*" = all metals)
FINISHES = [
    (u"RAL 9016 Traffic white", "#F1F0EA", "metal"),
    (u"RAL 9010 Pure white", "#F1ECE1", "metal"),
    (u"RAL 7035 Light grey", "#C5C7C4", "metal"),
    (u"RAL 7016 Anthracite", "#383E42", "metal"),
    (u"RAL 9005 Jet black", "#0E0E10", "metal"),
    (u"RAL 6000 Patina green", "#3C7460", "metal"),
    (u"RAL 6011 Reseda green", "#6C7C59", "metal"),
    (u"RAL 6005 Moss green", "#114232", "metal"),
    (u"RAL 2004 Pure orange", "#E25A1C", "metal"),
    (u"RAL 2001 Red orange", "#C1502E", "metal"),
    (u"RAL 3020 Traffic red", "#C1121C", "metal"),
    (u"RAL 1023 Traffic yellow", "#F0CA00", "metal"),
    (u"RAL 5002 Ultramarine", "#20307A", "metal"),
    (u"RAL 4005 Blue lilac", "#6C6A9E", "metal"),
    (u"Hot-dip galvanized", "#A9AEAE", "metal"),
    (u"Brushed stainless", "#BCC0C3", "metal"),
    (u"Weathering steel", "#8B4A2B", "metal"),
    (u"Polished brass", "#C9A54A", "metal"),
    (u"Oak, natural oil", "#C89D6B", "wood"),
    (u"Oak, white oil", "#DCC6A6", "wood"),
    (u"Oak, smoked", "#7A5A3C", "wood"),
    (u"Ash, natural", "#E3CFA8", "wood"),
]
FINISH_HEX = dict((n, h) for n, h, _ in FINISHES)


def finish_hex(name):
    return FINISH_HEX.get(name, "#9AA0A6")


def is_wood(material):
    return material in ("oak", "ash")


# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------
DEFAULT = {
    "name": u"Patina tube",
    "version": 1,
    "height": 900,
    "top": {"profile": {"type": "circle", "d": 42, "wall": 2.5},
            "material": "steel", "finish": u"RAL 6000 Patina green"},
    "infill": {"type": "balusters", "profile": {"type": "circle", "d": 12},
               "max_gap": 100, "bars": 4, "gap_bottom": 50,
               "material": "steel", "finish": u"RAL 9016 Traffic white"},
    "bottom": {"on": True, "profile": {"type": "rect", "w": 8, "h": 50, "r": 0},
               "height": 100, "material": "steel", "finish": u"RAL 9016 Traffic white"},
    "posts": {"on": True, "profile": {"type": "circle", "d": 42, "wall": 2.5},
              "spacing": 1500, "mount": "side", "drop": 200, "drop_flight": 200,
              "top_offset": 0, "corners": "setback", "setback": 150, "on_flights": "treads",
              "plate": {"type": "rect", "w": 100, "h": 160, "r": 8}, "plate_t": 8,
              "bolts": [[-34, -55], [34, -55], [-34, 55], [34, 55]],
              "material": "steel", "finish": u"RAL 6000 Patina green"},
    "brackets": {"on": False, "spacing": 900, "offset": 70, "drop": 80, "arm_d": 16,
                 "rosette": {"type": "circle", "d": 70}, "rosette_t": 6,
                 "bolts": [[0, 20], [0, -20]],
                 "material": "steel", "finish": u"RAL 6000 Patina green"},
    "bolts": {"head": "hex", "size": 8, "shape": None, "material": "stainless",
              "finish": u"Brushed stainless"},
    "ends": {"type": "wall_return", "extension": 300, "radius": 100, "corners": "bend"},
    "place": {"out": 0, "up": 0, "clear_edge": True, "start": 0, "end": 0},
}

PART_KEYS = ("top", "infill", "bottom", "posts", "brackets", "bolts", "ends", "place")

PART_LABELS = [
    ("top", u"Top rail"),
    ("infill", u"Infill"),
    ("bottom", u"Bottom rail"),
    ("posts", u"Posts & plates"),
    ("brackets", u"Wall brackets"),
    ("bolts", u"Bolts"),
    ("ends", u"Ends & bends"),
    ("place", u"Position"),
]

# Fields shown on the right of the designer, per part.
# (key, label, kind, extra)  kind: num (extra = (min, max)), choice (extra =
# [(value, label)]), bool, material, finish
FIELDS = {
    "top": [
        ("height", u"Height, nosing to top of rail (mm)", "num_root", (600, 1400)),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "infill": [
        ("type", u"Infill", "choice", [("balusters", u"Vertical balusters"),
                                         ("bars", u"Horizontal bars"),
                                         ("none", u"None (handrail only)")]),
        ("max_gap", u"Max clear gap (mm)", "num", (40, 300)),
        ("bars", u"Number of bars", "num", (1, 12)),
        ("gap_bottom", u"Gap above nosing (mm)", "num", (0, 300)),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "bottom": [
        ("on", u"Bottom rail", "bool", None),
        ("height", u"Height, nosing to centre (mm)", "num", (20, 600)),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "posts": [
        ("on", u"Posts", "bool", None),
        ("spacing", u"Max spacing (mm)", "num", (300, 4000)),
        ("mount", u"Fixing", "choice", [("side", u"Side plate on stair stringer"),
                                         ("top", u"Base plate on tread / floor")]),
        ("corners", u"At corners", "choice", [("setback", u"Set back from the corner"),
                                               ("corner", u"On the corner"),
                                               ("none", u"No post at corners")]),
        ("setback", u"Set back from corners (mm)", "num", (0, 1000)),
        ("on_flights", u"On flights", "choice", [("treads", u"Centred on a tread"),
                                                  ("spacing", u"Even spacing only")]),
        ("drop", u"Side: post below the landing / slab (mm)", "num", (0, 800)),
        ("drop_flight", u"Side: post below the nosing on flights (mm)", "num", (0, 800)),
        ("top_offset", u"Top: base below nosing line (mm)", "num", (0, 400)),
        ("plate_t", u"Plate thickness (mm)", "num", (2, 40)),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "brackets": [
        ("on", u"Wall brackets", "bool", None),
        ("spacing", u"Max spacing (mm)", "num", (300, 2000)),
        ("offset", u"Wall face to rail centre (mm)", "num", (40, 200)),
        ("drop", u"Rail underside to arm (mm)", "num", (20, 200)),
        ("arm_d", u"Arm Ø (mm)", "num", (8, 40)),
        ("rosette_t", u"Rosette thickness (mm)", "num", (2, 30)),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "bolts": [
        ("size", u"Thread size (M)", "choice", [(6, u"M6"), (8, u"M8"), (10, u"M10"),
                                                 (12, u"M12"), (16, u"M16")]),
        ("material", u"Material", "material", None),
        ("finish", u"Finish", "finish", None),
    ],
    "ends": [
        ("type", u"Rail ends", "choice", [("wall_return", u"Return to wall"),
                                           ("drop", u"Bend down"),
                                           ("straight", u"Straight, capped")]),
        ("extension", u"Horizontal extension (mm)", "num", (0, 1000)),
        ("corners", u"Corners", "choice", [("bend", u"Bent (radius below)"),
                                            ("mitre", u"Mitred (welded, sharp)")]),
        ("radius", u"Bend radius (mm)", "num", (0, 400)),
    ],
    "place": [
        ("out", u"Move out from the stair (mm, − = in)", "num", (-500, 500)),
        ("up", u"Raise the whole railing (mm, − = lower)", "num", (-500, 500)),
        ("clear_edge", u"Side posts clear the stair edge (adds plate + half post)", "bool",
         None),
        ("start", u"Start: extend (mm, − = trim)", "num", (-5000, 2000)),
        ("end", u"End: extend (mm, − = trim)", "num", (-5000, 2000)),
    ],
}

# What the drawing canvas edits for each part: (label, key in part, kind)
CANVAS = {
    "top": [(u"Profile", "profile", "profile")],
    "infill": [(u"Profile", "profile", "profile")],
    "bottom": [(u"Profile", "profile", "profile")],
    "posts": [(u"Plate & bolts", "plate", "plate"), (u"Post profile", "profile", "profile")],
    "brackets": [(u"Rosette & bolts", "rosette", "plate")],
    "bolts": [(u"Bolt head", "shape", "head")],
    "ends": [],
    "place": [],
}


def default():
    return deep_copy(DEFAULT)


def deep_copy(obj):
    return json.loads(json.dumps(obj))


def merged(d):
    """The design with every missing value filled from DEFAULT."""
    out = default()
    for k, v in (d or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(deep_copy(v))
        else:
            out[k] = deep_copy(v) if isinstance(v, (dict, list)) else v
    return out


def get(d, part, key):
    if part is None:
        return d.get(key)
    return d[part].get(key)


def set_value(d, part, key, value):
    if part is None:
        d[key] = value
    else:
        d[part][key] = value


def validate(d):
    """List of problems (empty = buildable)."""
    problems = []
    d = merged(d)

    def chk(shape, label):
        try:
            shapes.validate(shape, label)
        except ValueError as ex:
            problems.append(u"{}".format(ex))

    if not (300 <= float(d["height"]) <= 2000):
        problems.append(u"Height must be between 300 and 2000 mm.")
    chk(d["top"]["profile"], u"Top rail")
    if d["infill"]["type"] != "none":
        chk(d["infill"]["profile"], u"Infill")
    if d["bottom"]["on"]:
        chk(d["bottom"]["profile"], u"Bottom rail")
        if float(d["bottom"]["height"]) >= float(d["height"]) - 50:
            problems.append(u"Bottom rail is too close to the top rail.")
    if d["posts"]["on"]:
        chk(d["posts"]["profile"], u"Post")
        chk(d["posts"]["plate"], u"Post plate")
        for b in d["posts"]["bolts"]:
            if not shapes.contains(d["posts"]["plate"], b[0], b[1]):
                problems.append(u"A post plate bolt is outside the plate.")
                break
    if d["brackets"]["on"]:
        chk(d["brackets"]["rosette"], u"Rosette")
        for b in d["brackets"]["bolts"]:
            if not shapes.contains(d["brackets"]["rosette"], b[0], b[1]):
                problems.append(u"A rosette bolt is outside the rosette.")
                break
    if d["bolts"]["head"] == "custom":
        if not d["bolts"].get("shape"):
            problems.append(u"Draw the custom bolt head, or pick a head type.")
        else:
            chk(d["bolts"]["shape"], u"Bolt head")
    if not d["posts"]["on"] and not d["brackets"]["on"]:
        problems.append(u"Nothing holds the rail up: turn on posts or wall brackets.")
    return problems


def placement_offset(d):
    """(sideways mm away from the stair, vertical mm) applied to the path."""
    d = merged(d)
    out = float(d["place"]["out"])
    if d["place"].get("clear_edge") and d["posts"]["on"] and d["posts"]["mount"] == "side":
        out += float(d["posts"]["plate_t"]) + shapes.size(d["posts"]["profile"])[0] / 2.0
    return out, float(d["place"]["up"])


def summary(d):
    """One line describing the design, for lists and the output window."""
    d = merged(d)
    bits = [u"{} {}".format(shapes.describe(d["top"]["profile"]), d["top"]["finish"])]
    if d["infill"]["type"] == "balusters":
        bits.append(u"balusters {}".format(shapes.describe(d["infill"]["profile"])))
    elif d["infill"]["type"] == "bars":
        bits.append(u"{} bars".format(int(d["infill"]["bars"])))
    if d["posts"]["on"]:
        bits.append(u"{} posts".format(d["posts"]["mount"]))
    if d["brackets"]["on"]:
        bits.append(u"wall brackets")
    return u", ".join(bits)


# --------------------------------------------------------------------------
# JSON that survives non-ASCII text in IronPython (same trick as CladdingTools)
# --------------------------------------------------------------------------
_TOKEN = "@@HT{:04x}@@"

try:
    _STR = (basestring,)  # noqa: F821
except NameError:
    _STR = (str,)


def _text(s):
    try:
        return unicode(s)  # noqa: F821
    except NameError:
        return s
    except UnicodeDecodeError:
        return s.decode("utf-8")


def _protect(obj):
    if isinstance(obj, dict):
        return dict((_protect(k), _protect(v)) for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return [_protect(v) for v in obj]
    if isinstance(obj, _STR):
        return u"".join(c if ord(c) < 128 else _TOKEN.format(ord(c)) for c in _text(obj))
    return obj


def dumps(obj, **kw):
    text = json.dumps(_protect(obj), **kw)
    i = text.find("@@HT")
    while i >= 0:
        text = text[:i] + "\\u" + text[i + 4:i + 8] + text[i + 10:]
        i = text.find("@@HT", i)
    return str(text)


def loads(text):
    return json.loads(text)


def read_json(path):
    with io.open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def write_json(path, obj):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"" + dumps(obj, indent=2))


# --------------------------------------------------------------------------
# Library
# --------------------------------------------------------------------------
def library_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "library", "designs"))


def load_library(folder=None):
    folder = folder or library_dir()
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(".json"):
            continue
        path = os.path.join(folder, name)
        try:
            d = merged(read_json(path))
            d["_file"] = path
            out.append(d)
        except Exception as ex:
            print(u"Skipped design {}: {}".format(name, ex))
    return out


def slug(name):
    s = "".join(c if (c.isalnum() and ord(c) < 128) else "-"
                for c in (name or u"design").lower())
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-") or "design"


def save(d, folder=None):
    folder = folder or library_dir()
    if not os.path.isdir(folder):
        os.makedirs(folder)
    path = os.path.join(folder, slug(d.get("name")) + ".json")
    clean = dict((k, v) for k, v in d.items() if not k.startswith("_"))
    write_json(path, clean)
    return path


def clean(d):
    return dict((k, v) for k, v in merged(d).items() if not k.startswith("_"))
