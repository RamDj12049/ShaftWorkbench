# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for all newly added engineering & UI-backing features (pure Python)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from freecad.shaft_workbench import drawing_plan, standards, tolerances
from freecad.shaft_workbench.analysis import checks, duty, fatigue, materials, pdf_report, summary


def test_tolerance_guide_is2709_and_bearings():
    guide = tolerances.fit_guide_rows(50.0)
    names = {r["fit_name"]: r for r in guide}
    assert names["Sliding fit"]["iso_fit"] == "H7/g6"
    assert names["Sliding fit"]["shaft_code"] == "g6"
    assert names["Sliding fit"]["min_clear"] > 0  # clearance fit
    assert names["Medium drive fit"]["iso_fit"] == "H7/s6"
    assert names["Medium drive fit"]["min_clear"] < 0  # interference fit

    brg = tolerances.bearing_fit_rows(50.0)
    assert any(r["shaft_code"] == "k6" for r in brg)
    assert tolerances.shaft_limits(50.0, "s6")[1] > 0  # ei > 0
    assert tolerances.shaft_limits(250.0, "r6")[1] > 0


def test_materials_csv_loaded():
    mats = materials.load_materials()
    assert "SS316" in mats
    assert "C45 (SAE 1045) normalised" in mats
    assert "4140 (42CrMo4) QT" in mats


def test_gear_forces_and_bearing_life_and_balance_and_mass_and_fit():
    # Step 1: d=40, L=60 (bearing k6); Step 2: d=50, L=100 (gear s6); Step 3: d=40, L=60 (bearing k6)
    data = {
        "diameters": [40.0, 50.0, 40.0],
        "end_diameters": [40.0, 50.0, 40.0],
        "lengths": [60.0, 100.0, 60.0],
        "fillets": [0.0, 2.0, 2.0],
        "tolerances": ["k6", "s6", "k6"],
        "names": ["Brg 1", "Gear", "Brg 2"],
        "threads": {},
        "keyways": [],
        "holes": [],
        "grooves": [{"step": 1, "width": 1.85, "depth": 1.1, "offset": 10.0}],
        "splines": [{"step": 2, "spec": "DIN 5480 W50x2.5x18", "module": 2.5,
                     "teeth": 18, "d_tip": 50.0, "d_root": 47.0, "length": 60.0, "offset": 20.0}],
    }
    d_cfg = duty.merged_duty({
        "power_kw": 15.0,
        "speed_rpm": 1450.0,
        "gear_pressure_angle": 20.0,
        "gear_helix_angle": 15.0,
        "balance_grade": "G6.3",
        "supports": [
            {"step": 1, "offset": 30.0, "kind": "pin", "axial": True, "c_kn": 32.0, "bearing_type": "ball"},
            {"step": 3, "offset": 30.0, "kind": "pin", "axial": False, "c_kn": 32.0, "bearing_type": "ball"},
        ],
        "components": [
            {"type": "Gear", "step": 2, "offset": 50.0, "weight_kg": 12.0, "diameter": 180.0, "role": "drive"},
            {"type": "Coupling", "step": 3, "offset": 45.0, "weight_kg": 5.0, "diameter": 120.0, "role": "driven"},
        ],
        "load_cases": [
            {"name": "Starting / Peak", "torque_mult": 2.0, "load_mult": 2.0},
        ],
    })
    mat = materials.get("4140 (42CrMo4) QT")
    inputs, info = duty.build_engine_inputs(data, d_cfg, mat)
    assert any("gear:" in c["how"] for c in info["components"])

    out = checks.analyze(data, inputs, mat)
    # Mass
    assert out["shaft_mass_kg"] > 2.0
    assert out["total_mass_kg"] > out["shaft_mass_kg"] + 16.9
    # Bearing life
    assert len(out["bearing_life"]) == 2
    assert all(b["l10h"] > 0 for b in out["bearing_life"])
    # Interference fit (step 2 has s6)
    assert len(out["interference_fits"]) >= 1
    s2_fit = [f for f in out["interference_fits"] if f["step"] == 2][0]
    assert s2_fit["p_max_mpa"] > 0 and s2_fit["t_cap_nm"] > 0
    # Balancing
    assert out["balancing"]["grade"] == "G6.3"
    assert out["balancing"]["e_per_um"] > 0
    # Load cases
    assert len(out["load_cases"]) == 1
    assert out["load_cases"][0]["sigma_vm"] > out["static"]["sigma_vm"]
    # Grooves & Splines in fatigue
    kinds = {r["kind"] for r in out["fatigue"]}
    assert "groove" in kinds and "spline" in kinds

    # Summary & PDF HTML include new sections
    txt = summary.summary_text(out, info)
    assert "BEARING LIFE (ISO 281)" in txt
    assert "INTERFERENCE FITS (LAME)" in txt
    assert "DYNAMIC BALANCING" in txt
    assert "ADDITIONAL LOAD CASES" in txt
    html = pdf_report.build_report_html(data, out, info=info)
    assert "Bearing Rating Life" in html
    assert "Interference Fit Stress" in html
    assert "Dynamic Balancing Check" in html

    # Drawing plan includes BOM & groove/spline notes
    plan = drawing_plan.plan_drawing(data, 1.0)
    joined = "\n".join(plan["notes"])
    assert "FEATURE SCHEDULE / BOM:" in joined
    assert "CIRCLIP GROOVE" in joined
    assert "INVOLUTE SPLINE" in joined


def test_standards_grooves_and_splines():
    w, t, off = standards.resolve_circlip_groove(40.0, 50.0)
    assert w > 0 and t > 0 and off > 0
    sp = standards.resolve_din5480_spline(45.0, 80.0, "auto")
    assert "DIN 5480" in sp["spec"] and sp["d_root"] < 45.0
    sp2 = standards.resolve_din5480_spline(30.0, 60.0, "W30x2x14")
    assert sp2["teeth"] == 14 and abs(sp2["module"] - 2.0) < 1e-9

    xh = standards.resolve_cross_hole(40.0, 60.0, 8.0, offset=-1.0, angle=90.0, through=True)
    assert xh["offset"] == 30.0 and xh["depth"] == 40.0


def test_applications_and_icons_and_cross_holes():
    apps = [a["application"] for a in duty.load_applications()]
    assert "Axial flow circulation pump" in apps
    from freecad.shaft_workbench import paths
    for p in (paths.ICON_NEW, paths.ICON_EDIT, paths.ICON_DRAWING):
        assert os.path.isfile(p), "missing icon: %s" % p

    data = {
        "diameters": [40.0, 50.0],
        "end_diameters": [40.0, 50.0],
        "lengths": [80.0, 100.0],
        "fillets": [0.0, 2.0],
        "tolerances": ["", ""],
        "names": ["", ""],
        "threads": {}, "keyways": [], "holes": [], "grooves": [], "splines": [],
        "cross_holes": [{"step": 1, "dia": 8.0, "offset": 40.0, "angle": 0.0, "through": True, "depth": 40.0}],
    }
    plan = drawing_plan.plan_drawing(data, 1.0)
    assert any(l["name"].startswith("Cross hole 1") for l in plan["lines"])
    assert any("CROSS HOLE 1" in n for n in plan["notes"])
    # Diameter dimensions should sit below the shaft (y < 0), never inside the shaft
    dias = [d for d in plan["dims"] if d["name"].startswith("Diameter")]
    assert all(d["y"] < 0 for d in dias)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL PASSED")
