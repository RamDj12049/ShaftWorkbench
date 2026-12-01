# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the drawing planner. Run:  python tests/test_drawing_plan.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench.drawing_plan import choose_scale, notes_text_size, plan_drawing, scale_text, wrap_notes

P502 = {
    "diameters": [45, 50, 50, 60, 50, 47.5, 35, 38.1],
    "lengths": [140, 15, 44, 136.4, 30, 157.2, 5, 15.4],
    "fillets": [0, 1, 0, 2, 2, 0.5, 0, 0],
    "tolerances": ["k6", "", "h6", "", "h6", "", "", ""],
    "threads": {2: {"label": "M50x1.5", "minor": 48.16}, 8: {"label": '1 1/2"-12 UNF-2A', "minor": 36.0}},
    "keyways": [{"step": 1, "width": 10, "depth": 5.5, "length": 100, "start": 0, "ends": 1, "angle": 0}],
    "holes": [{"end": 1, "diameter": 25.4, "depth": 14.5, "tip": 0, "label": '1"-14 UNS-2B',
               "thread_depth": 12, "drill": 22.7}],
}


def test_scale():
    assert choose_scale(543, 60) == 1
    assert choose_scale(1500, 80) == 0.2
    assert choose_scale(100, 30) == 5
    assert choose_scale(20000, 300) == 0.02
    assert choose_scale(200000, 300) == 0.01   # nothing fits: smallest scale
    assert scale_text(1) == "1 : 1" and scale_text(0.5) == "1 : 2" and scale_text(5) == "5 : 1"


def test_chain_and_overall():
    plan = plan_drawing(P502, 1.0)
    names = [x["name"] for x in plan["dims"]]
    assert names.count("Overall length") == 1
    chain = [x for x in plan["dims"] if x["name"].startswith("Length step")]
    assert len(chain) == 8
    assert [x["format"] for x in chain].count("(%.2w)") == 1 and chain[-1]["format"] == "(%.2w)"
    over = [x for x in plan["dims"] if x["name"] == "Overall length"][0]
    assert over["y"] < 0 and all(c["y"] > 0 for c in chain)
    # chain dims stay above the part, i.e. above the largest radius
    assert all(c["y"] > 30 for c in chain)


def test_reference_step_choice():
    plan = plan_drawing(P502, 1.0, reference_step=4)
    chain = [x for x in plan["dims"] if x["name"].startswith("Length step")]
    assert chain[3]["format"] == "(%.2w)" and chain[7]["format"] == "%.2w"


def test_diameters():
    plan = plan_drawing(P502, 1.0)
    dia = {x["name"]: x for x in plan["dims"] if x["name"].startswith("Diameter")}
    assert dia["Diameter step 1"]["format"] == "\u00d8%.2w k6"
    assert dia["Diameter step 2"]["format"] == "M50x1.5" and dia["Diameter step 2"]["arbitrary"]
    assert dia["Diameter step 3"]["format"] == "\u00d8%.2w h6"      # plain 50 after thread keeps its own
    assert dia["Diameter step 8"]["format"] == '1 1/2"-12 UNF-2A'
    a, b = plan["anchors"][dia["Diameter step 1"]["a"]], plan["anchors"][dia["Diameter step 1"]["b"]]
    assert a[0] == b[0] and a[1] == 22.5 and b[1] == -22.5


def test_equal_diameters_not_repeated():
    data = dict(P502, threads={}, tolerances=["", "h6", "h6", "", "", "", "", ""])
    plan = plan_drawing(data, 1.0)
    names = [x["name"] for x in plan["dims"]]
    assert "Diameter step 2" in names and "Diameter step 3" not in names   # same size, same fit


def test_lines():
    plan = plan_drawing(P502, 0.5)
    lines = plan["lines"]
    centre = lines[0]
    assert centre["style"] == 4 and centre["p1"][0] < -271.5 and centre["p2"][0] > 271.5
    thread_lines = [x for x in lines if x["name"].startswith("Thread 2")]
    # two minor-diameter lines plus one limit line at the boundary with the equal-diameter step 3
    assert len([x for x in thread_lines if x["name"].endswith("minor")]) == 2
    limits = [x for x in thread_lines if x["name"].endswith("limit")]
    assert len(limits) == 1 and abs(limits[0]["p1"][0] - (155 - 271.5)) < 1e-9


def test_narrow_steps_are_stacked():
    plan = plan_drawing(P502, 1.0)
    chain = {x["name"]: x for x in plan["dims"] if x["name"].startswith("Length step")}
    rows = sorted({round(x["y"], 3) for x in chain.values()})
    assert len(rows) >= 2                                   # the 5 mm and 15.4 mm steps collide
    assert chain["Length step 7"]["y"] != chain["Length step 8"]["y"]
    wide = chain["Length step 1"]["y"]
    assert wide == min(x["y"] for x in chain.values())      # wide ones stay on the first row
    # texts on one row never overlap
    by_row = {}
    for name, x in chain.items():
        by_row.setdefault(x["y"], []).append(x["x"])
    for row in by_row.values():
        row.sort()
        assert all(b - a > 8 for a, b in zip(row, row[1:]))


def test_dashed_features():
    plan = plan_drawing(P502, 1.0)
    dashes = [x for x in plan["lines"] if x["style"] == 2]
    names = [x["name"] for x in dashes]
    # keyway (open at the left end): one bottom line and one closed end only
    assert names.count("Keyway 1 bottom") == 1 and names.count("Keyway 1 end") == 1
    kb = [x for x in dashes if x["name"] == "Keyway 1 bottom"][0]
    assert abs(kb["p1"][0] - (-271.5)) < 1e-9 and abs(kb["p2"][0] - (-171.5)) < 1e-9
    assert abs(kb["p1"][1] - (22.5 - 5.5)) < 1e-9
    # threaded bore in the right end: two walls, a flat bottom, two thin thread lines
    assert names.count("Hole 1 wall") == 2 and names.count("Hole 1 bottom") == 1
    assert names.count("Hole 1 thread") == 2
    wall = [x for x in dashes if x["name"] == "Hole 1 wall"][0]
    assert abs(wall["p1"][0] - 271.5) < 1e-9 and abs(wall["p2"][0] - (271.5 - 14.5)) < 1e-9


def test_drill_point_and_side_keyway():
    data = dict(P502, holes=[{"end": 0, "diameter": 20, "depth": 30, "tip": 118, "label": "",
                              "thread_depth": 0, "drill": 20}],
                keyways=[{"step": 1, "width": 10, "depth": 5.5, "length": 50, "start": 10,
                          "ends": 0, "angle": 90}])
    plan = plan_drawing(data, 1.0)
    names = [x["name"] for x in plan["lines"]]
    assert names.count("Hole 1 point") == 2 and "Hole 1 bottom" not in names
    assert not any(n.startswith("Keyway") for n in names)   # side keyway not drawn in this view


def test_notes():
    notes = plan_drawing(P502, 1.0)["notes"]
    text = "\n".join(notes)
    assert "ALL DIMENSIONS IN mm" in text
    assert "R1 AT STEP 2" in text and "R2 AT STEP 4, 5" in text and "R0.5 AT STEP 6" in text
    assert "KEYWAY 1 ON STEP 1" in text and "OPEN AT LEFT END OF STEP" in text
    assert "HOLE 1 IN RIGHT END" in text and '1"-14 UNS-2B' in text
    assert "M50x1.5" in text and "TOLERANCE LIMITS" in text
    assert "STEP 1  \u00d845 k6 : +0.018 / +0.002" in text
    assert "STEP 3  \u00d850 h6 : 0 / -0.016" in text


def test_wrapping_and_text_size():
    long = "3. KEYWAY 1 ON STEP 1 (\u00d845): 10 W x 5.5 D x 100 L, ROUNDED BOTH ENDS, 0 FROM LEFT END OF STEP."
    out = wrap_notes(["NOTES:", long, "short"], width=60)
    assert out[0] == "NOTES:" and out[-1] == "short" and len(out) == 4
    assert all(len(x) <= 62 for x in out)
    assert out[2].startswith("   ")
    assert " ".join(x.strip() for x in out[1:3]) == long
    assert notes_text_size(10) == 10.0 and notes_text_size(13) == 10.0
    assert 6 < notes_text_size(20) < 8 and notes_text_size(100) == 4.0


def test_step_names():
    names = ["Drive end", "Thread", "Bearing seat", "Impeller seat", "", "", "", "End"]
    plan = plan_drawing(dict(P502, names=names), 1.0)
    text = "\n".join(plan["notes"])
    assert "KEYWAY 1 ON STEP 1 (DRIVE END, \u00d845)" in text
    assert "STEP 2 (THREAD): M50x1.5" in text
    assert "STEP 3 (BEARING SEAT)  \u00d850 h6 : 0 / -0.016" in text
    assert "STEPS (FROM LEFT END):" in text and "3  BEARING SEAT  \u00d850 x 44 LONG" in text
    assert "5  -  \u00d850 x 30 LONG" in text            # unnamed steps show a dash
    labels = [x["name"] for x in plan["dims"]]
    assert "Diameter step 3 (BEARING SEAT)" in labels and "Length step 1 (DRIVE END)" in labels
    # without names nothing changes: no step list
    assert "STEPS (FROM LEFT END)" not in "\n".join(plan_drawing(P502, 1.0)["notes"])


def test_balloons():
    plan = plan_drawing(P502, 1.0)
    b = plan["balloons"]
    assert [x["text"] for x in b] == [str(i) for i in range(1, 9)]
    top_dim = max(x["y"] for x in plan["dims"])
    assert all(x["by"] > top_dim for x in b)                  # above every dimension row
    assert b[0]["ox"] == (-271.5 + 70.0) and b[0]["oy"] == 22.5     # on the top of step 1
    # bubbles on the same row are far enough apart
    rows = {}
    for x in b:
        rows.setdefault(round(x["by"], 3), []).append(x["bx"])
    for xs_ in rows.values():
        xs_.sort()
        assert all(q - p >= 10.99 for p, q in zip(xs_, xs_[1:]))
    assert len(rows) >= 2                                      # the 5 mm step forces a second row


def test_single_step():
    plan = plan_drawing({"diameters": [30], "lengths": [100], "fillets": [0], "tolerances": [""]}, 2.0)
    assert [x["name"] for x in plan["dims"]] == ["Overall length", "Diameter step 1"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
