# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for tapered-step support (pure Python, no FreeCAD needed)."""

import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freecad.shaft_workbench.profile import build_profile


def _pts(segments):
    """Collect all coordinate pairs visited by the segment list."""
    pts = [(0.0, 0.0)]
    for seg in segments:
        if seg[0] == "L":
            pts.append(seg[1])
        else:
            pts.append(seg[1])  # midpoint
            pts.append(seg[2])  # endpoint
    return pts


def _xs_ys(segments):
    pts = _pts(segments)
    return [p[0] for p in pts], [p[1] for p in pts]


def test_cylindrical_unchanged():
    """3-tuple (old API) still works; profile closes on axis."""
    segs, notes = build_profile([(40.0, 100.0, 0.0), (30.0, 80.0, 2.0)])
    assert not any(s for s in notes if "error" in s.lower()), "unexpected error note"
    xs, ys = _xs_ys(segs)
    # Must start at origin and end at origin
    assert abs(xs[0]) < 1e-9 and abs(ys[0]) < 1e-9, "profile should start at (0,0)"
    assert abs(xs[-1]) < 1e-9 and abs(ys[-1]) < 1e-9, "profile should end at (0,0)"
    # Total length = 100 + 80 = 180
    assert max(xs) == pytest_approx(180.0, rel=1e-6)
    # Max radius = 20 (d=40)
    assert max(ys) == pytest_approx(20.0, rel=1e-6)
    print("  test_cylindrical_unchanged: OK")


def test_taper_single_step():
    """Single tapered step: d1=40 → d2=20, length=100, fillet=0."""
    segs, notes = build_profile([(40.0, 20.0, 100.0, 0.0)])
    xs, ys = _xs_ys(segs)
    assert abs(xs[0]) < 1e-9 and abs(ys[0]) < 1e-9, "should start at origin"
    assert abs(xs[-1]) < 1e-9 and abs(ys[-1]) < 1e-9, "should end at origin"
    # The profile must reach r=20 at x=0 and r=10 at x=100
    # First line: (0,0) → (0,20)
    assert any(abs(p[0]) < 1e-9 and abs(p[1] - 20.0) < 1e-9 for p in _pts(segs)), \
        "should touch (0, 20)"
    # At end of step: (100, 10)
    assert any(abs(p[0] - 100.0) < 1e-9 and abs(p[1] - 10.0) < 1e-9 for p in _pts(segs)), \
        "should touch (100, 10)"
    print("  test_taper_single_step: OK")


def test_taper_mixed():
    """Cylindrical + tapered + cylindrical — total length and axis-close."""
    # Step 1: cyl d=30, L=50
    # Step 2: taper d=30→50, L=80
    # Step 3: cyl d=50, L=60
    segs, notes = build_profile([
        (30.0, 50.0, 0.0),
        (30.0, 50.0, 80.0, 0.0),
        (50.0, 60.0, 0.0),
    ])
    xs, ys = _xs_ys(segs)
    assert abs(xs[-1]) < 1e-9 and abs(ys[-1]) < 1e-9, "should end at origin"
    total = 50.0 + 80.0 + 60.0
    assert max(xs) == pytest_approx(total, rel=1e-6)
    # Max radius = 25 (d=50)
    assert max(ys) == pytest_approx(25.0, rel=1e-6)
    print("  test_taper_mixed: OK")


def test_taper_equal_diameters_is_cylindrical():
    """4-tuple with d1==d2 behaves identically to 3-tuple (cylindrical)."""
    segs3, _ = build_profile([(40.0, 100.0, 0.0)])
    segs4, _ = build_profile([(40.0, 40.0, 100.0, 0.0)])
    # Same set of visited coordinates
    pts3 = set((round(p[0], 6), round(p[1], 6)) for p in _pts(segs3))
    pts4 = set((round(p[0], 6), round(p[1], 6)) for p in _pts(segs4))
    assert pts3 == pts4, "cyl 3-tuple and cyl 4-tuple should produce same profile"
    print("  test_taper_equal_diameters_is_cylindrical: OK")


def test_taper_d2_zero_means_cylindrical():
    """4-tuple with d2=0 is treated as cylindrical."""
    segs_cyl, _ = build_profile([(40.0, 100.0, 0.0)])
    segs_tap, _ = build_profile([(40.0, 0.0, 100.0, 0.0)])
    pts_cyl = set((round(p[0], 6), round(p[1], 6)) for p in _pts(segs_cyl))
    pts_tap = set((round(p[0], 6), round(p[1], 6)) for p in _pts(segs_tap))
    assert pts_cyl == pts_tap, "d2=0 should be treated as cylindrical"
    print("  test_taper_d2_zero_means_cylindrical: OK")


def test_checks_average_diameter():
    """checks.build_sections uses local average d for tapered steps."""
    # Minimal stub of data dict as build_sections expects.
    data = {
        "diameters": [40.0, 60.0],
        "lengths": [100.0, 80.0],
        "end_diameters": [30.0, 60.0],  # step1 tapers 40→30, step2 cyl 60
        "holes": [],
    }
    # We import without FreeCAD — checks.py only uses math + beam.
    from freecad.shaft_workbench.analysis.checks import build_sections
    sections, xs = build_sections(data)
    # Step 1 midpoint at x=50, frac=0.5, d_local = 40 + 0.5*(30-40) = 35
    s1 = next(s for s in sections if s["step"] == 1)
    mid1 = 0.5 * (s1["x0"] + s1["x1"])
    frac1 = mid1 / 100.0
    expected_d1 = 40.0 + frac1 * (30.0 - 40.0)
    assert abs(s1["d"] - expected_d1) < 1e-6, \
        "Step 1 diameter should be local average %.4f, got %.4f" % (expected_d1, s1["d"])
    # Step 2 is cylindrical: d=60 everywhere
    s2 = next(s for s in sections if s["step"] == 2)
    assert abs(s2["d"] - 60.0) < 1e-6, "Step 2 should be d=60"
    print("  test_checks_average_diameter: OK")


# Simple approximate equality helper (avoids pytest dependency)
class _Approx:
    def __init__(self, val, rel=1e-6):
        self.val = val
        self.rel = rel

    def __eq__(self, other):
        return abs(other - self.val) <= self.rel * abs(self.val)

    def __repr__(self):
        return "approx(%g)" % self.val


def pytest_approx(val, rel=1e-6):
    return _Approx(val, rel)


if __name__ == "__main__":
    tests = [
        test_cylindrical_unchanged,
        test_taper_single_step,
        test_taper_mixed,
        test_taper_equal_diameters_is_cylindrical,
        test_taper_d2_zero_means_cylindrical,
        test_checks_average_diameter,
    ]
    passed = failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            print("  FAIL %s: %s" % (t.__name__, e))
            import traceback; traceback.print_exc()
            failed += 1
    print("\n%d passed, %d failed" % (passed, failed))
    if failed:
        sys.exit(1)
    print("ALL PASSED")
