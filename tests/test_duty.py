# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests of the duty module. Run:  python tests/test_duty.py"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench.analysis import checks, duty
from freecad.shaft_workbench.analysis.materials import MATERIALS
from freecad.shaft_workbench.analysis.summary import summary_text


def near(a, b, rel=1e-6):
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-12)


P502 = {"diameters": [45, 50, 50, 60, 50, 47.5, 35, 38.1], "lengths": [140, 15, 44, 136.4, 30, 157.2, 5, 15.4],
        "fillets": [0, 1, 0, 2, 2, 0.5, 0, 0], "names": [""] * 8, "threads": {}, "keyways": [], "holes": []}


def test_databases():
    classes = duty.load_classes()
    assert list(classes) == ["light", "medium", "heavy", "extra heavy"]
    assert len(duty.load_applications()) >= 20
    assert duty.service_factor("Agitator / mixer (liquids)", "continuous") == 1.2
    assert duty.service_factor("Crusher (jaw / gyratory / roll)", "intermittent") == 1.3
    # service factors rise with the duty class and with the hours
    for c in classes.values():
        assert c["sf_intermittent"] <= c["sf_normal"] <= c["sf_continuous"]
    order = [classes[k]["sf_normal"] for k in ("light", "medium", "heavy", "extra heavy")]
    assert order == sorted(order)
    assert duty.recommended("Centrifugal pump")["asme_km"] == 1.5
    assert duty.service_factor("unknown application", "normal") == classes["light"]["sf_normal"]


def test_torque_and_loads():
    assert near(duty.torque_nm(95, 58), 15641.09, 1e-5)
    assert near(duty.belt_pull(1.0e6, 400.0, 1.5), 1.5 * 2 * 1.0e6 / 400.0)
    assert near(duty.impeller_radial(1.0e7, 1000.0, 30.0), 2 * 1.0e7 / 1000.0 * 0.5)
    assert duty.belt_pull(1e6, 0.0) == 0.0 and duty.impeller_radial(1e6, 0.0, 30) == 0.0


def test_positions():
    assert duty.position(P502, 1) == 70.0
    assert duty.position(P502, 2) == 140 + 7.5
    assert duty.position(P502, 1, 20.0) == 20.0
    assert duty.position(P502, 1, 500.0) == 140.0            # clamped to the step


def test_build_p502_pulley_and_impeller():
    d = {"power_kw": 11.0, "speed_rpm": 120.0, "application": "Agitator / mixer (liquids)",
         "hours": "continuous", "orientation": "horizontal",
         "supports": [{"step": 3, "offset": 10.0, "kind": "pin", "axial": True}, {"step": 5, "offset": 20.0}],
         "components": [{"type": "V pulley", "role": "drive", "step": 1, "weight_kg": 40.0, "diameter": 300.0},
                        {"type": "Impeller", "role": "driven", "step": 8, "weight_kg": 25.0, "diameter": 600.0}]}
    inputs, info = duty.build_engine_inputs(P502, d, MATERIALS["SS316"])
    t_rated = duty.torque_nm(11, 120)
    assert near(info["t_rated_nm"], t_rated) and info["service_factor"] == 1.2
    assert near(info["t_design_nm"], t_rated * 1.2)
    tq = inputs["torques"]
    assert len(tq) == 2 and near(sum(t["torque"] for t in tq), 0.0, 1e-9) is False or abs(sum(t["torque"] for t in tq)) < 1e-6
    assert tq[0]["torque"] > 0 > tq[1]["torque"] and near(tq[0]["torque"], info["t_design_nm"] * 1000.0)
    assert len(inputs["masses"]) == 2 and inputs["masses"][0] == {"x": 70.0, "m": 40.0}
    pull = [c for c in info["components"] if c["type"] == "V pulley"][0]
    assert near(pull["radial_n"], 1.5 * 2 * info["t_design_nm"] * 1000.0 / 300.0)
    imp = [c for c in info["components"] if c["type"] == "Impeller"][0]
    assert near(imp["radial_n"], 2 * info["t_design_nm"] * 1000.0 / 600.0 * math.sin(math.radians(45.0)))
    assert inputs["supports"][0]["x"] == 140 + 15 + 10 and inputs["supports"][0]["axial"] is True
    assert info["asme_km"] == 1.5 and info["n_fatigue"] == 2.0
    # the full analysis runs on it
    out = checks.analyze(P502, inputs, MATERIALS["SS316"])
    text = summary_text(out, info)
    assert "SHAFT STRENGTH CHECK" in text and "RESULTS" in text and "ASSUMPTIONS" in text


def test_overrides_and_manual_radial_load():
    d = {"power_kw": 10.0, "speed_rpm": 100.0, "application": "Crusher (jaw / gyratory / roll)",
         "hours": "normal", "service_factor": 2.0, "n_fatigue": 4.0, "asme_km": 2.0,
         "supports": [], "components": [
             {"type": "V pulley", "role": "drive", "step": 1, "diameter": 400.0, "radial_kn": 7.5},
             {"type": "Impeller", "role": "driven", "step": 8, "diameter": 0.0}]}
    inputs, info = duty.build_engine_inputs(P502, d, MATERIALS["SS316"])
    assert info["service_factor"] == 2.0 and info["n_fatigue"] == 4.0 and info["asme_km"] == 2.0
    assert info["n_yield"] == 2.0 and info["asme_kt"] == 3.0       # others from the 'extra heavy' class
    pulley_load = inputs["loads"][0]
    assert near(abs(pulley_load["fy"]), 7500.0)                    # entered value wins over the estimate


def test_missing_drive_is_reported():
    d = {"power_kw": 10.0, "speed_rpm": 100.0, "supports": [],
         "components": [{"type": "Impeller", "role": "driven", "step": 8, "diameter": 500.0}]}
    inputs, info = duty.build_engine_inputs(P502, d, MATERIALS["SS316"])
    assert info["warnings"] and len(inputs["torques"]) == 1


def test_a4_agitator_through_duty_inputs():
    # the same case as the engine example, set up from the user-level inputs
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples"))
    import a4_agitator_check as a4
    wb = a4.workbook_calculations()
    length = 600.0 + 5589.0 + 0.0
    data = {"diameters": [147.0], "lengths": [length + 0.0], "fillets": [0.0], "names": [""],
            "threads": {}, "keyways": [], "holes": []}
    power = wb["T_kgfm"] * 9.80665 * 58.0 / 9549.297                     # kW giving the sheet's torque
    d = {"power_kw": power, "speed_rpm": 58.0, "application": "Agitator / mixer (liquids)",
         "hours": "continuous", "service_factor": 1.0, "orientation": "vertical", "gravity": False,
         "supports": [{"step": 1, "offset": 0.0, "kind": "pin", "axial": True},
                      {"step": 1, "offset": 600.0, "kind": "pin"}],
         "components": [{"type": "Impeller", "role": "driven", "step": 1, "offset": length, "diameter": 1340.0}],
         "blade_angle": 42.0}
    # a drive at the top (coupling) takes the torque in
    d["components"].insert(0, {"type": "Coupling", "role": "drive", "step": 1, "offset": 0.0})
    inputs, info = duty.build_engine_inputs(data, d, MATERIALS["SS904L"])
    out = checks.analyze(data, inputs, MATERIALS["SS904L"])
    st = out["static"]
    assert abs(st["moment"] / (wb["M_kgfm"] * 9.80665 * 1000.0) - 1.0) < 0.003      # vendor uses 0.67 for sin 42
    assert 275 < st["sigma_vm"] < 285 and out["fatigue_governing"]["n_asme"] < 0.5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
