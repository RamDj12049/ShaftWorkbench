# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the pure-Python parts. Run:  python tests/test_pure.py"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench import standards
from freecad.shaft_workbench.profile import build_profile


def close(a, b, tol=1e-9):
    return abs(a - b) < tol


def raises(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return True
    return False


def test_keyway_table_and_rules():
    assert standards.keyway_standard(30) == (8, 7, 4.0)
    assert standards.keyway_standard(30.01) == (10, 8, 5.0)
    assert standards.keyway_standard(5) is None
    assert standards.keyway_standard(501) is None
    b, t, L, start, room = standards.resolve_keyway(30, 80)
    assert (b, t) == (8.0, 4.0) and close(L, 37.5) and close(start, (80 - L) / 2) and room == 80
    b, t, L, start, room = standards.resolve_keyway(30, 20)  # short step
    assert close(L, 16.0)
    assert raises(standards.resolve_keyway, 5, 50)
    assert raises(standards.resolve_keyway, 30, 5)


def test_keyway_open_ends():
    # open at the left end: starts exactly at the step start
    b, t, L, start, room = standards.resolve_keyway(45, 140, 10, 0, 100, -1, 1)
    assert (b, t, L, start) == (10, 5.5, 100, 0.0)
    # open at the right end: ends exactly at the step end
    b, t, L, start, room = standards.resolve_keyway(45, 140, 10, 0, 100, -1, 2)
    assert close(start + L, 140)
    # offset 0 still allowed for rounded ends
    b, t, L, start, room = standards.resolve_keyway(45, 140, 10, 0, 100, 0, 0)
    assert start == 0.0


def test_keyway_run_over_equal_diameters():
    d = [50, 50, 60]
    l = [15, 44, 20]
    assert standards.run_length(d, l, 1) == 59
    assert standards.run_length(d, l, 2) == 44
    assert standards.run_length(d, l, 3) == 20
    # a 18 mm keyway on a 15 mm step reaches onto the next equal-diameter step
    b, t, L, start, room = standards.resolve_keyway(50, 15, 8, 2.5, 18, 0, 0, 59)
    assert L == 18 and start == 0 and room == 59
    # too long for the whole run
    assert raises(standards.resolve_keyway, 50, 15, 8, 2.5, 70, 0, 0, 59)
    # without 'run' a key longer than the step is refused
    assert raises(standards.resolve_keyway, 50, 15, 8, 2.5, 18, 0, 0, None)


def test_threads():
    t = standards.resolve_thread("M", 30)
    assert t["label"] == "M30x3.5" and close(t["pitch"], 3.5)
    t = standards.resolve_thread("M", 50, 1.5)
    assert t["label"] == "M50x1.5"
    assert raises(standards.resolve_thread, "M", 35)
    t = standards.resolve_thread("UNF", 38.1)
    assert t["label"] == '1 1/2"-12 UNF-2A', t["label"]
    assert close(t["pitch"], 25.4 / 12)
    t = standards.resolve_thread("UNF", 38.1, cls="none")
    assert t["label"] == '1 1/2"-12 UNF'
    t = standards.resolve_thread("UN", 25.4, 14, internal=True)
    assert t["label"] == '1"-14 UNS-2B', t["label"]
    t = standards.resolve_thread("UN", 25.4, 12)
    assert t["label"] == '1"-12 UN-2A'
    t = standards.resolve_thread("UNC", 25.4)
    assert t["label"] == '1"-8 UNC-2A'
    assert raises(standards.resolve_thread, "UNF", 38.1, 14)   # UNF is fixed
    assert raises(standards.resolve_thread, "UNF", 40)         # not a UNF size
    assert raises(standards.resolve_thread, "UN", 25.4)        # needs TPI
    # minor diameters: internal bigger than external
    ext = standards.resolve_thread("M", 10)
    inn = standards.resolve_thread("M", 10, internal=True)
    assert inn["minor"] > ext["minor"]
    assert close(inn["minor"], 10 - 1.082532 * 1.5)
    # stored-pitch round trip (typed TPI -> pitch mm -> TPI)
    p = standards.input_to_pitch("UN", 12)
    assert standards.pitch_to_input("UN", p) == 12.0
    assert standards.inch_label(28.6) == "1 1/8"
    assert standards.inch_label(25.4) == "1"
    assert standards.inch_label(6.35) == "1/4"


def test_holes():
    d = [45, 50, 50, 60, 50, 47.5, 35, 40]
    l = [140, 15, 44, 136.4, 30, 157.2, 5, 15.4]
    # the 28.6 mm bore, 14.5 deep, from the right end
    standards.check_hole(d, l, 1, 28.6, 14.5, 118)
    standards.check_hole(d, l, 1, 34.5, 10)  # stays inside the 40 mm step: fine
    # deeper: runs into the 35 mm step -> wall 3.2 mm, still fine
    standards.check_hole(d, l, 1, 28.6, 33.5, 118)
    assert raises(standards.check_hole, d, l, 1, 34.5, 20)      # reaches the 35 mm step: wall 0.25
    assert raises(standards.check_hole, d, l, 0, 44.9, 10)      # wall 0.05
    assert raises(standards.check_hole, d, l, 0, 10, 1000)      # longer than shaft
    pts = standards.hole_profile(0, 538, 20, 30, 118)
    assert pts[0] == (-1.0, 0.0) and pts[2] == (30, 10.0)
    assert close(pts[3][0], 30 + 10 / math.tan(math.radians(59)))
    pts = standards.hole_profile(1, 538, 20, 30, 0)
    assert pts[2] == (508, 10.0) and pts[3] == (508, 0.0)


def walk(segments):
    cur = (0.0, 0.0)
    pieces = []
    for s in segments:
        end = s[1] if s[0] == "L" else s[2]
        pieces.append((cur, end, s))
        cur = end
    return pieces, cur


def test_profile_no_fillets():
    segs, notes = build_profile([(30, 50, 0), (40, 80, 0), (35, 60, 0)])
    pieces, last = walk(segs)
    assert last == (0.0, 0.0) and notes == []
    assert all(s[0] == "L" for s in segs)


def test_profile_fillets_are_true_arcs():
    steps = [(30, 50, 0), (40, 80, 2), (35, 60, 1.5)]
    segs, notes = build_profile(steps)
    pieces, last = walk(segs)
    assert last == (0.0, 0.0) and notes == []
    arcs = [p for p in pieces if p[2][0] == "A"]
    assert len(arcs) == 2
    (a0, a1, seg) = arcs[0]
    c = (48.0, 17.0)
    for p in (a0, seg[1], a1):
        assert close(math.hypot(p[0] - c[0], p[1] - c[1]), 2.0)
    (b0, b1, seg) = arcs[1]
    c = (131.5, 19.0)
    for p in (b0, seg[1], b1):
        assert close(math.hypot(p[0] - c[0], p[1] - c[1]), 1.5)


def test_profile_user_shaft():
    # the P-502 sample shaft from the drawing
    d = [45, 50, 50, 60, 50, 47.5, 35, 40]
    l = [140, 15, 44, 136.4, 30, 157.2, 5, 15.4]
    f = [5, 1, 0, 2, 2, 0.5, 0, 0]
    segs, notes = build_profile(list(zip(d, l, f)))
    pieces, last = walk(segs)
    assert last == (0.0, 0.0)
    assert any("Step 1" in n for n in notes)
    assert abs(sum(l) - 543.0) < 1e-9   # drawing says 538: one dimension overlaps


def test_profile_fillet_clamping():
    segs, notes = build_profile([(30, 50, 0), (40, 80, 9)])
    assert len(notes) == 1 and "reduced" in notes[0]
    segs, notes = build_profile([(30, 3, 0), (60, 80, 8)])
    assert len(notes) == 1
    segs, notes = build_profile([(30, 50, 2), (30, 50, 2)])
    assert len(notes) == 2 and all(s[0] == "L" for s in segs)


def test_profile_room_shared_between_two_fillets():
    steps = [(60, 40, 0), (40, 6, 4), (60, 40, 4)]
    segs, notes = build_profile(steps)
    pieces, last = walk(segs)
    assert last == (0.0, 0.0)
    arcs = [p for p in pieces if p[2][0] == "A"]
    assert len(arcs) == 2
    assert close(abs(arcs[1][1][0] - arcs[1][0][0]), 2.0)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
