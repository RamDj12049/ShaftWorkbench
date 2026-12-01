# SPDX-License-Identifier: LGPL-2.1-or-later
"""Tests for the PDF report, plots, and CalculiX 3D FEM verification.

Run with standard Python:
    python tests/test_report_and_fem.py
Or with FreeCAD's Python (also runs live Gmsh + CalculiX 3D FEM + Qt PDF):
    "C:/Users/e12049/AppData/Local/Programs/FreeCAD 1.1/bin/python.exe" tests/test_report_and_fem.py
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from freecad.shaft_workbench.analysis import calculix_fem, checks, duty, pdf_report, report_plots
from freecad.shaft_workbench.analysis.materials import MATERIALS


def _sample_case():
    data = {
        "diameters": [40.0, 55.0, 45.0],
        "lengths": [120.0, 180.0, 100.0],
        "fillets": [0.0, 2.5, 2.0],
        "tolerances": ["h6", "k6", "h6"],
        "names": ["Drive", "Body", "Impeller"],
        "threads": {},
        "keyways": [{"step": 1, "width": 12.0, "depth": 5.0, "length": 80.0, "start": 20.0, "ends": 0, "angle": 0.0}],
        "holes": [],
    }
    d = {
        "power_kw": 7.5,
        "speed_rpm": 150.0,
        "application": "Agitator / mixer (liquids)",
        "hours": "continuous",
        "orientation": "horizontal",
        "supports": [
            {"step": 1, "offset": 90.0, "kind": "pin", "axial": True},
            {"step": 3, "offset": 20.0, "kind": "pin", "axial": False},
        ],
        "components": [
            {"type": "V pulley", "role": "drive", "step": 1, "offset": 40.0, "weight_kg": 18.0, "diameter": 250.0},
            {"type": "Impeller", "role": "driven", "step": 3, "offset": 80.0, "weight_kg": 22.0, "diameter": 500.0},
        ],
    }
    mat = MATERIALS["SS316"]
    inputs, info = duty.build_engine_inputs(data, d, mat)
    out = checks.analyze(data, inputs, mat)
    return data, inputs, mat, info, out


def test_plots_and_html():
    data, inputs, mat, info, out = _sample_case()
    s_uri = report_plots.render_shaft_schematic(data, inputs, info)
    d_uri = report_plots.render_engineering_diagrams(out)
    assert s_uri.startswith("data:image/")
    assert d_uri.startswith("data:image/")

    html_doc = pdf_report.build_report_html(data, out, info=info, ccx_res=None, title="Test Shaft Report")
    for required in (
        "Executive Summary",
        "Shaft Drawing",
        "Design Considerations",
        "1D Finite-Element Beam Analysis",
        "Strength, Fatigue",
        "ASME B106.1M",
        "Shigley",
        "CalculiX",
    ):
        assert required in html_doc, "Missing section/reference: " + required


def test_pdf_export_and_optional_calculix():
    data, inputs, mat, info, out = _sample_case()
    gmsh, ccx = calculix_fem.find_executables()

    ccx_res = None
    has_freecad = False
    try:
        import FreeCAD  # noqa: F401
        has_freecad = True
    except ImportError:
        pass

    if gmsh and ccx and has_freecad:
        ccx_res = calculix_fem.run_calculix(data, inputs, mat, mesh_size=12.0, timeout=90)
        assert ccx_res["node_count"] > 50
        assert ccx_res["element_count"] > 20
        assert ccx_res["max_vm_mpa"] > 0.0
        assert ccx_res["max_disp_mm"] >= 0.0
        assert len(ccx_res["profile_x"]) > 5
        print("  CalculiX 3D FEM ok:", ccx_res["node_count"], "nodes,",
              "peak VM =", round(ccx_res["max_vm_mpa"], 2), "MPa,",
              "max disp =", round(ccx_res["max_disp_mm"], 4), "mm")

    with tempfile.TemporaryDirectory() as tmp:
        pdf_path = os.path.join(tmp, "test_report.pdf")
        pdf_report.write_pdf_report(pdf_path, data, out, info=info, ccx_res=ccx_res)
        assert os.path.isfile(pdf_path)
        size = os.path.getsize(pdf_path)
        assert size > 1000, "PDF too small: %d" % size
        with open(pdf_path, "rb") as f:
            assert f.read(4) == b"%PDF"
        print("  PDF generated ok:", size, "bytes")


if __name__ == "__main__":
    test_plots_and_html()
    print("ok test_plots_and_html")
    test_pdf_export_and_optional_calculix()
    print("ok test_pdf_export_and_optional_calculix")
    print("ALL PASSED")
