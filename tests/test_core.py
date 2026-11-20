# -*- coding: utf-8 -*-
"""Run with: python -m pytest tests  (CPython, no Revit needed)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

from handrail import design as dsn, path, shapes, spec  # noqa: E402


def test_presets_valid():
    for name, s in shapes.PROFILE_PRESETS + shapes.PLATE_PRESETS:
        shapes.validate(s, name)
        assert shapes.area(s) > 0


def test_library_designs_build():
    lib = dsn.load_library()
    assert len(lib) >= 5
    for d in lib:
        assert dsn.validate(d) == [], d["name"]
        lay = path.layout(d, path.sample_run(d))
        assert lay["top"]
        rows = path.quantities(d, [lay])
        assert sum(r["kg"] for r in rows) > 0
        assert u"PARTS LIST" in spec.html(d)


def test_rail_is_continuous_and_has_no_slivers():
    d = dsn.default()
    for kind in ("wall_return", "drop", "straight"):
        d["ends"]["type"] = kind
        segs = path.layout(d, path.sample_run(d))["top"]
        for a, b in zip(segs, segs[1:]):
            assert path.length(path.sub(a[2], b[1])) < 1e-6
        assert min(path.seg_length(s) for s in segs) > 2.0


def test_baluster_gaps_respect_max_gap():
    d = dsn.default()
    lay = path.layout(d, path.sample_run(d))
    bw = shapes.size(d["infill"]["profile"])[0]
    pw = shapes.size(d["posts"]["profile"])[0]
    items = sorted([(b[0][0], bw) for b in lay["balusters"]] +
                   [(p["base"][0], pw) for p in lay["posts"]])
    gaps = [xb - xa - (wa + wb) / 2.0 for (xa, wa), (xb, wb) in zip(items, items[1:])]
    # plan gaps; on the slope the gap along the rail is the same in plan
    assert gaps and max(gaps) <= d["infill"]["max_gap"] + 0.01


def test_bad_designs_are_reported():
    d = dsn.default()
    d["posts"]["on"] = False
    assert any("Nothing holds" in p for p in dsn.validate(d))
    d = dsn.default()
    d["posts"]["bolts"].append([500, 500])
    assert any("outside" in p for p in dsn.validate(d))
    d = dsn.default()
    d["top"]["profile"] = {"type": "poly", "points": [[0, 0], [10, 10], [10, 0], [0, 10]]}
    assert any("crosses" in p or "no area" in p for p in dsn.validate(d))
    d["top"]["profile"] = {"type": "poly", "points": [[0, 0], [30, 30], [30, 0], [0, 10]]}
    assert any("crosses" in p for p in dsn.validate(d))
