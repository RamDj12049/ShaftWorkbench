# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the strength checks. Run:  python tests/test_checks.py"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench.analysis import checks, fatigue
from freecad.shaft_workbench.analysis.materials import MATERIALS

EN24 = MATERIALS["EN24 (817M40), cond. T"]


def near(a, b, rel=1e-6):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-12)


def simple_shaft(d=50.0, length=1000.0, load=8000.0, torque=1.2e6, **extra):
    data = {"diameters": [d], "lengths": [length], "fillets": [0.0], "names": [""],
            "threads": {}, "keyways": [], "holes": []}
    inputs = {"speed_rpm": 300.0, "gravity": False,
              "supports": [{"x": 0, "kind": "pin"}, {"x": length, "kind": "pin"}],
              "loads": [{"x": length / 2, "fy": -load}],
              "torques": [{"x": 0, "torque": torque}, {"x": length, "torque": -torque}]}
    inputs.update(extra)
    return data, inputs


def test_plain_shaft_matches_hand_calculation():
    data, inputs = simple_shaft()
    r = checks.analyze(data, inputs, EN24)
    d, M, T = 50.0, 8000.0 * 1000 / 4, 1.2e6
    sb = 32 * M / (math.pi * d ** 3)
    tau = 16 * T / (math.pi * d ** 3)
    st = r["static"]
    assert near(st["sigma_b"], sb, 1e-6) and near(st["tau"], tau, 1e-6)
    assert near(st["sigma_vm"], math.sqrt(sb ** 2 + 3 * tau ** 2), 1e-6)
    assert near(st["n_yield_de"], EN24.sy / st["sigma_vm"])
    # fatigue at the plain section, by hand
    se = (4.51 * EN24.su ** -0.265) * (1.24 * d ** -0.107) * fatigue.marin_ke(0.99) * \
        fatigue.marin_kd(20.0) * EN24.se_prime()
    row = [x for x in r["fatigue"] if x["kind"] == "plain"][0]
    assert near(row["se"], se, 1e-9)
    sm = math.sqrt(3) * tau
    assert near(row["n_goodman"], 1.0 / (sb / se + sm / EN24.su), 1e-6)
    assert near(row["n_asme"], 1.0 / math.sqrt((sb / se) ** 2 + (sm / EN24.sy) ** 2), 1e-6)
    assert row["n_soderberg"] <= row["n_asme"] <= row["n_goodman"] * 1.5
    assert row["n_gerber"] >= row["n_goodman"]


def test_asme_code_formula():
    data, inputs = simple_shaft()
    r = checks.analyze(data, inputs, EN24)
    a = r["asme"]
    M, T = 2.0e6, 1.2e6
    tau_all = min(0.3 * EN24.sy, 0.18 * EN24.su)
    d_req = (16 / (math.pi * tau_all) * math.sqrt((1.5 * M) ** 2 + T ** 2)) ** (1 / 3)
    assert near(a["d_required"], d_req, 1e-9) and near(a["tau_allow"], tau_all)
    # keyway reduces the allowable shear by 25 %
    assert near(fatigue.asme_allowable_shear(EN24, True), 0.75 * tau_all)


def test_shoulder_keyway_thread_rows_reduce_the_factor():
    data = {"diameters": [40.0, 50.0, 40.0], "lengths": [300.0, 400.0, 300.0], "fillets": [0.0, 2.0, 2.0],
            "names": ["DE", "Seat", "NDE"],
            "threads": {3: {"label": "M40x1.5", "minor": 38.1}},
            "keyways": [{"step": 1, "width": 12, "depth": 5, "length": 100, "start": 100, "ends": 0, "angle": 0}],
            "holes": []}
    inputs = {"speed_rpm": 300.0, "gravity": False,
              "supports": [{"x": 50, "kind": "pin"}, {"x": 950, "kind": "pin"}],
              "loads": [{"x": 500, "fy": -6000.0}],
              "torques": [{"x": 0, "torque": 6e5}, {"x": 1000, "torque": -6e5}]}
    r = checks.analyze(data, inputs, EN24)
    kinds = [x["kind"] for x in r["fatigue"]]
    assert kinds.count("plain") == 3 and kinds.count("shoulder") == 2
    assert kinds.count("keyway") == 1 and kinds.count("thread") == 1
    plain1 = [x for x in r["fatigue"] if x["kind"] == "plain" and "step 1" in x["label"]][0]
    key = [x for x in r["fatigue"] if x["kind"] == "keyway"][0]
    assert key["kf"][0] > 1.5 and key["n_asme"] < plain1["n_asme"] + 1e-9
    thread = [x for x in r["fatigue"] if x["kind"] == "thread"][0]
    assert thread["d"] == 38.1 and thread["kf"][0] > 2.0
    # a shoulder with no fillet is flagged and gets the sharp-corner factor
    data["fillets"][1] = 0.0
    r2 = checks.analyze(data, inputs, EN24)
    assert any("no fillet" in w for w in r2["warnings"])
    assert r2["fatigue_governing"]["n_asme"] <= r["fatigue_governing"]["n_asme"]


def test_hollow_shaft_stress():
    data, inputs = simple_shaft(d=100.0, load=20000.0, torque=0.0)
    data["holes"] = [{"end": 0, "diameter": 60.0, "depth": 1000.0, "drill": 60.0}]
    inputs["torques"] = []
    r = checks.analyze(data, inputs, EN24)
    I = math.pi / 64 * (100 ** 4 - 60 ** 4)
    sb = 20000.0 * 1000 / 4 / (I / 50.0)
    assert near(r["static"]["sigma_b"], sb, 1e-6)


def test_torque_factor_and_alternating_torque():
    data, inputs = simple_shaft()
    a = checks.analyze(data, inputs, EN24)
    b = checks.analyze(data, dict(inputs, torque_factor=2.0), EN24)
    assert near(b["static"]["tau"], 2 * a["static"]["tau"], 1e-6)
    c = checks.analyze(data, dict(inputs, torque_alt=0.5), EN24)
    ra = [x for x in a["fatigue"] if x["kind"] == "plain"][0]
    rc = [x for x in c["fatigue"] if x["kind"] == "plain"][0]
    assert rc["n_goodman"] < ra["n_goodman"]


def test_verdicts_and_critical_speed():
    data, inputs = simple_shaft(load=2000.0, torque=2e5)
    r = checks.analyze(data, inputs, EN24)
    names = [v["name"] for v in r["verdicts"]]
    assert any("Static yield" in n for n in names) and any("ASME" in n for n in names)
    assert all(isinstance(v["ok"], bool) for v in r["verdicts"])
    assert len(r["critical"]["rpm"]) == 3 and r["critical"]["rpm"][0] < r["critical"]["rpm"][1]
    assert r["critical"]["ratios"][0] == 300.0 / r["critical"]["rpm"][0]


def test_kt_and_neuber():
    assert fatigue.kt_shoulder(0.5, 50) == (2.7, 2.2, 3.0)         # r/d below 0.02: sharp
    assert fatigue.kt_shoulder(10, 50) == (1.7, 1.5, 1.9)          # r/d above 0.1: well rounded
    q = fatigue.neuber_q(1.0, 490.0)
    assert 0.5 < q < 0.9 and fatigue.neuber_q(5.0, 490.0) > q
    assert fatigue.neuber_q(1.0, 490.0, torsion=True) > q
    kf = fatigue.fatigue_concentration((2.0, 1.8, 2.0), 1.0, 490.0)
    assert 1.0 < kf[0] < 2.0


def test_a4_agitator_matches_the_department_workbooks():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples"))
    import a4_agitator_check as a4
    wb = a4.workbook_calculations()
    # values read from the two .xlsx files
    assert near(wb["T_kgfm"], 1572.7310344827588, 1e-9)
    assert near(wb["M_kgfm"], 8789.99375172414, 1e-9)
    assert near(wb["BMe_kgfm"], 8894.891923765477, 1e-9)
    assert near(wb["Z_cm3"], 178.0153285921804, 1e-9)
    assert near(wb["d_req"], 121.94177207601837, 1e-9)
    assert near(wb["SF_sheet"], 1.2054933883391523, 1e-9)
    r = a4.engine_case(147.0)
    st = r["static"]
    assert near(st["moment"], 8789.99375172414 * 9.80665 * 1000, 1e-6)    # M at the lower bearing
    assert near(st["sigma_b"], 32 * st["moment"] / (math.pi * 147 ** 3), 1e-6)
    assert 275 < st["sigma_vm"] < 285 and 1.7 < st["n_ultimate"] < 1.8
    assert r["fatigue_governing"]["n_asme"] < 0.5          # far below any accepted fatigue factor


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
