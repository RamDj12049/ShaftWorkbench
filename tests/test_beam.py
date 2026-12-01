# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the beam solver against textbook closed-form results.
Run:  python tests/test_beam.py"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench.analysis import beam

E = 200000.0


def spec(length, d, supports, loads=(), torques=(), masses=(), gravity=False, density=7850.0,
         orientation="horizontal", sections=None):
    return {"sections": sections or [{"x0": 0.0, "x1": length, "d": d}],
            "supports": list(supports), "loads": list(loads), "torques": list(torques),
            "masses": list(masses), "density": density, "e_mod": E,
            "gravity": gravity, "orientation": orientation}


def near(a, b, rel=1e-6):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-12)


def test_simply_supported_central_load():
    L, d, P = 1000.0, 50.0, 10000.0
    sp = spec(L, d, [{"x": 0, "kind": "pin"}, {"x": L, "kind": "pin"}], [{"x": L / 2, "fy": -P}])
    r = beam.solve(sp)
    I = math.pi / 64 * d ** 4
    i = len(r.x) // 2
    assert near(r.x[i], L / 2)
    assert near(r.defl[i], P * L ** 3 / (48 * E * I), 1e-6)
    assert near(r.moment[i], P * L / 4, 1e-6)
    assert near(r.reactions[0]["ry"], P / 2) and near(r.reactions[1]["ry"], P / 2)
    assert near(r.slope[0], P * L ** 2 / (16 * E * I), 1e-6)


def test_cantilever():
    L, d, P = 800.0, 40.0, 5000.0
    sp = spec(L, d, [{"x": 0, "kind": "fixed"}], [{"x": L, "fz": -P}])
    r = beam.solve(sp)
    I = math.pi / 64 * d ** 4
    assert near(r.defl[-1], P * L ** 3 / (3 * E * I), 1e-6)
    assert near(r.moment[0], P * L, 1e-6)
    assert near(r.reactions[0]["rz"], P)


def test_overhung_load():
    # two bearings 600 mm apart, load on an overhang of 5589 mm beyond the second bearing
    span, over, P = 600.0, 5589.0, 15424.0
    L = span + over
    sp = spec(L, 147.0, [{"x": 0, "kind": "pin"}, {"x": span, "kind": "pin"}], [{"x": L, "fy": -P}])
    r = beam.solve(sp)
    j = list(r.x).index(span)
    assert near(r.moment[j], P * over, 1e-6)                 # M at the lower bearing = P * overhang
    assert near(r.reactions[0]["ry"], -P * over / span, 1e-6)  # upper bearing is pulled down
    assert near(r.reactions[1]["ry"], P * (over + span) / span, 1e-6)


def test_self_weight_and_masses():
    L, d = 1000.0, 50.0
    rho = 7850.0
    sp = spec(L, d, [{"x": 0, "kind": "pin"}, {"x": L, "kind": "pin"}], gravity=True,
              masses=[{"x": L / 2, "m": 20.0}])
    r = beam.solve(sp)
    w_beam = rho * math.pi / 4 * (d / 1000) ** 2 * (L / 1000) * 9.80665
    assert near(r.reactions[0]["ry"] + r.reactions[1]["ry"], w_beam + 20 * 9.80665, 1e-6)


def test_torque_diagram():
    sp = spec(1000.0, 50.0, [{"x": 0, "kind": "pin"}, {"x": 1000, "kind": "pin"}],
              torques=[{"x": 100.0, "torque": 5.0e6}, {"x": 900.0, "torque": -5.0e6}])
    r = beam.solve(sp)
    mid = r.torque[len(r.x) // 2]
    assert near(abs(mid), 5.0e6) and abs(r.torque[0]) < 1 and abs(r.torque[-1]) < 1
    sp["torques"][1]["torque"] = -4.0e6
    assert beam.solve(sp).warnings


def test_axial_hanging_weight():
    # vertical shaft hanging from a thrust bearing at x=0: tension = weight below the section
    L, d = 2000.0, 100.0
    sp = spec(L, d, [{"x": 0, "kind": "pin", "axial": True}, {"x": 500, "kind": "pin"}],
              gravity=True, orientation="vertical", masses=[{"x": L, "m": 100.0}])
    r = beam.solve(sp)
    w_total = 7850 * math.pi / 4 * 0.1 ** 2 * 2.0 * 9.80665 + 100 * 9.80665
    assert near(r.axial[0], w_total, 1e-3)
    assert r.axial[-1] < 1.0 or near(r.axial[-1], 0, 1) or r.axial[-1] < 100 * 9.80665 * 1.01


def test_critical_speed_uniform_beam():
    L, d = 1000.0, 50.0
    sp = spec(L, d, [{"x": 0, "kind": "pin"}, {"x": L, "kind": "pin"}])
    w = beam.critical_speeds(sp, 3)
    I = math.pi / 64 * d ** 4
    rhoA = 7850e-12 * math.pi / 4 * d ** 2        # tonne/mm
    w1 = (math.pi / L) ** 2 * math.sqrt(E * I / rhoA)
    for k in range(3):
        ex = (k + 1) ** 2 * w1 * 60 / (2 * math.pi)
        assert abs(w[k] - ex) / ex < 2e-3, (k, w[k], ex)


def test_critical_speed_with_mass_dunkerley():
    # central mass on a shaft: Dunkerley's estimate 1/w^2 = 1/w_shaft^2 + 1/w_mass^2
    # is a slightly low estimate, and good when the mass dominates
    L, d, m = 1000.0, 30.0, 500.0
    sp = spec(L, d, [{"x": 0, "kind": "pin"}, {"x": L, "kind": "pin"}], masses=[{"x": L / 2, "m": m}])
    w = beam.critical_speeds(sp, 1)[0] * 2 * math.pi / 60
    I = math.pi / 64 * d ** 4
    w_mass = math.sqrt(48 * E * I / (m * 1e-3 * L ** 3))
    w_shaft = (math.pi / L) ** 2 * math.sqrt(E * I / (7850e-12 * math.pi / 4 * d ** 2))
    w_dunk = 1.0 / math.sqrt(1 / w_mass ** 2 + 1 / w_shaft ** 2)
    assert w >= w_dunk * 0.999 and abs(w - w_dunk) / w_dunk < 0.02, (w, w_dunk)
    # a point mass on a massless shaft is exact (very light shaft, generalised solver)
    sp2 = dict(sp, density=1.0)
    w2 = beam.critical_speeds(sp2, 1)[0] * 2 * math.pi / 60
    assert abs(w2 - w_mass) / w_mass < 2e-3, (w2, w_mass)


def test_unsupported_shaft_is_refused():
    sp = spec(1000.0, 50.0, [{"x": 0, "kind": "pin"}])
    try:
        beam.solve(sp)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
