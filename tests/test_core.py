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


def test_landing_jog_is_straightened():
    pts = [(0, 0, 900), (1000, 0, 1600), (1000, 0, 1650), (1060, 0, 1650), (2000, 0, 1650)]
    out = path.simplify(pts)
    assert len(out) == 3
    assert abs(out[1][2] - 1650) < 1e-6


def test_offset_moves_away_from_stair_and_keeps_corners():
    pts = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 0)]
    out = path.offset_plan(pts, 1, 50, 10)
    assert out[0] == (0, 50, 10)
    assert abs(out[1][0] - 950) < 1e-6 and abs(out[1][1] - 50) < 1e-6


def test_side_posts_clear_the_edge():
    d = dsn.default()
    out, up = dsn.placement_offset(d)
    assert out == d["posts"]["plate_t"] + 21          # Ø42 post
    d["place"]["clear_edge"] = False
    d["place"]["out"] = -10
    assert dsn.placement_offset(d) == (-10, 0)


def test_mitre_cuts_face_into_each_piece():
    pieces = path.mitre_pieces([(0, 0, 0), (1000, 0, 0), (2000, 0, 700)])
    (a, b, s0, e0), (c, d_, s1, e1) = pieces
    assert s0 is None and e1 is None
    # a point inside each piece is on the kept side of its cut
    assert path.dot(path.sub((500, 0, 0), e0[0]), e0[1]) > 0
    assert path.dot(path.sub((1500, 0, 350), s1[0]), s1[1]) > 0


def test_corner_posts_and_tread_snapping():
    d = dsn.default()
    run = path.sample_run(d)
    line = path.clean(run["points"])
    st = path.stations(line)
    corners = st[1:-1]
    for mode in ("setback", "corner", "none"):
        d["posts"]["corners"] = mode
        s = path.post_stations(d, line, st, run["treads"])
        on = [any(abs(x - c) < 1 for x in s) for c in corners]
        assert all(on) if mode == "corner" else not any(on)
    d["posts"]["corners"] = "setback"
    s = path.post_stations(d, line, st, run["treads"])
    centres = [t[0] for t in run["treads"]]
    flight = [x for x in s if st[1] < x < st[2]]
    assert flight and all(any(abs(x - c) < 1e-6 for c in centres) for x in flight)


def test_trim_and_extend_ends():
    pts = [(0, 0, 0), (1000, 0, 0), (1000, 1000, 0)]
    out = path.trim_ends(pts, 200, -300)
    assert out[0] == (-200, 0, 0)
    assert abs(out[-1][1] - 700) < 1e-6
