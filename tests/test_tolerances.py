# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the ISO 286 shaft limits. Run:  python tests/test_tolerances.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench import tolerances as t

# (diameter, code, (upper, lower)) - well-known values in mm
CASES = [
    (50, "h6", (0, -0.016)), (45, "k6", (0.018, 0.002)), (30, "g6", (-0.007, -0.020)),
    (25, "f7", (-0.020, -0.041)), (60, "m6", (0.030, 0.011)), (80, "n6", (0.039, 0.020)),
    (100, "p6", (0.059, 0.037)), (40, "js7", (0.0125, -0.0125)), (50, "h7", (0, -0.025)),
    (20, "e8", (-0.040, -0.073)), (35, "d9", (-0.080, -0.142)), (10, "k6", (0.010, 0.001)),
    (45, "k8", (0.039, 0)),          # k only has a fundamental deviation for IT5..IT7
    (38.1, "h6", (0, -0.016)),       # 1 1/2 inch shaft falls in the 30..50 range
    (3, "h6", (0, -0.006)), (500, "h6", (0, -0.040)),
]


def test_known_values():
    for d, code, (u, l) in CASES:
        got = t.shaft_limits(d, code)
        assert abs(got[0] - u) < 1e-9 and abs(got[1] - l) < 1e-9, (d, code, got, (u, l))


def test_formatting():
    assert t.format_limits(45, "k6") == "+0.018 / +0.002"
    assert t.format_limits(50, "h6") == "0 / -0.016"
    assert t.format_limits(40, "js7") == "+0.0125 / -0.0125"


def test_bad_input():
    for bad in ("x6", "h", "h4", "h12", "", None, "6h"):
        try:
            t.parse_code(bad)
        except ValueError:
            continue
        raise AssertionError("expected ValueError for %r" % (bad,))
    for d in (0, 501, 1000):
        try:
            t.shaft_limits(d, "h6")
        except ValueError:
            continue
        raise AssertionError("expected ValueError for diameter %r" % d)
    assert t.parse_code(" K6 ".lower()) == ("k", 6)


def test_help_rows():
    rows = t.help_rows(45)
    assert [r[0] for r in rows] == t.COMMON_CODES
    assert all(r[1] >= r[2] for r in rows)         # upper >= lower
    assert all(r[3] for r in rows)                 # every class has a hint


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
