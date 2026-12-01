# SPDX-License-Identifier: LGPL-2.1-or-later
"""A4 agitator shaft (SS904L) - reproduces the two workbooks of the design department and
runs the same loads through the strength engine.

Run:  python examples/a4_agitator_check.py
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from freecad.shaft_workbench.analysis import checks
from freecad.shaft_workbench.analysis.materials import MATERIALS

KGF = 9.80665


def workbook_calculations():
    """The formulas of 'A4 Agitator Bending Analysis.xlsx' and 'Shaft Design Calculations.xlsx'."""
    out = {}
    # --- bending analysis workbook (units: kgf, m, cm)
    da, ng, hp, l, ft = 1340.0, 58.0, 127.4, 5589.0, 4996.7
    t = hp * 716 / ng                                  # kgf.m
    f = t * 1000 * 2 / da                              # kgf
    fr = f * 0.67
    m = fr * l * 0.001                                 # kgf.m
    bme = math.sqrt(m ** 2 + 0.75 * t ** 2)
    z = bme * 100 / ft                                 # cm3
    d_req = (32 * z / math.pi) ** (1 / 3) * 10         # mm
    out.update(T_kgfm=t, F_kgf=f, Fr_kgf=fr, M_kgfm=m, BMe_kgfm=bme, Z_cm3=z, d_req=d_req,
               SF_sheet=147.0 / d_req)
    # --- pure torsion workbook (SI)
    p_kw, n = 95.0, 58.0
    w = 2 * math.pi * n / 60
    tq = p_kw * 1000 / w * 1000                        # N.mm
    for d in (150.0, 147.0):
        out["tau_%g" % d] = 16 * tq / (math.pi * d ** 3)
        out["S_%g" % d] = (490.0 / 2) / out["tau_%g" % d]
    out["T_Nmm_torsion_sheet"] = tq
    return out


def engine_case(d_shaft, span=600.0, torque_factor=1.0):
    wb = workbook_calculations()
    overhang = 5589.0
    fr_n = wb["Fr_kgf"] * KGF
    t_nmm = wb["T_kgfm"] * KGF * 1000.0
    length = span + overhang
    data = {"diameters": [d_shaft], "lengths": [length], "fillets": [0.0], "names": [""],
            "threads": {}, "keyways": [], "holes": []}
    inputs = {
        "speed_rpm": 58.0, "orientation": "vertical", "gravity": False,
        "torque_factor": torque_factor,
        "supports": [{"x": 0.0, "kind": "pin", "axial": True}, {"x": span, "kind": "pin"}],
        "loads": [{"x": length, "fy": -fr_n}],
        "torques": [{"x": 0.0, "torque": t_nmm}, {"x": length, "torque": -t_nmm}],
    }
    return checks.analyze(data, inputs, MATERIALS["SS904L"])


def allowable_side_load(d_shaft, n_yield=1.5, n_fatigue=2.0):
    """Largest lateral load at the impeller (kN) that meets the two safety factors,
    with the torque unchanged. Stresses are linear in the load, so a bisection is exact."""
    wb = workbook_calculations()
    base = wb["Fr_kgf"] * KGF
    out = {}
    for name, key, target in (("static yield", "n_yield_de", n_yield), ("fatigue (ASME elliptic)", "n_asme", n_fatigue)):
        lo, hi = 0.0, 4.0
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            r = engine_case_scaled(d_shaft, base * mid)
            val = r["static"]["n_yield_de"] if key == "n_yield_de" else r["fatigue_governing"]["n_asme"]
            lo, hi = (mid, hi) if val >= target else (lo, mid)
        out[name] = lo * base / 1000.0
    return out


def engine_case_scaled(d_shaft, fr_n, span=600.0):
    wb = workbook_calculations()
    overhang = 5589.0
    t_nmm = wb["T_kgfm"] * KGF * 1000.0
    length = span + overhang
    data = {"diameters": [d_shaft], "lengths": [length], "fillets": [0.0], "names": [""],
            "threads": {}, "keyways": [], "holes": []}
    inputs = {"speed_rpm": 58.0, "orientation": "vertical", "gravity": False,
              "supports": [{"x": 0.0, "kind": "pin", "axial": True}, {"x": span, "kind": "pin"}],
              "loads": [{"x": length, "fy": -fr_n}],
              "torques": [{"x": 0.0, "torque": t_nmm}, {"x": length, "torque": -t_nmm}]}
    return checks.analyze(data, inputs, MATERIALS["SS904L"])


if __name__ == "__main__":
    wb = workbook_calculations()
    print("Design department workbooks, recalculated:")
    for k, v in wb.items():
        print("  %-22s %.4f" % (k, v))
    for d in (147.0, 150.0):
        r = engine_case(d)
        st, g, a = r["static"], r["fatigue_governing"], r["asme"]
        print("\nEngine, d = %g mm, same loads" % d)
        print("  max bending moment  %.1f kN.m   torque %.1f kN.m" % (st["moment"] / 1e6, abs(st["torque"]) / 1e6))
        print("  bending stress %.1f MPa  shear %.1f MPa  von Mises %.1f MPa" % (st["sigma_b"], st["tau"], st["sigma_vm"]))
        print("  vs ultimate (Su 490): %.2f   vs yield (Sy 220): %.2f" % (st["n_ultimate"], st["n_yield_de"]))
        print("  fatigue (%s): Goodman %.2f  ASME-elliptic %.2f  Soderberg %.2f  (Se = %.0f MPa)" % (
            g["label"], g["n_goodman"], g["n_asme"], g["n_soderberg"], g["se"]))
        print("  ASME code: required d = %.1f mm (allowable shear %.1f MPa)" % (a["d_required"], a["tau_allow"]))

    print("\nLateral load at the impeller that would meet n(yield) >= 1.5 and n(fatigue) >= 2.0:")
    for d in (147.0, 150.0):
        lim = allowable_side_load(d)
        print("  d = %g mm: %s   (the sheets assume %.1f kN)" % (
            d, ", ".join("%s %.1f kN" % kv for kv in lim.items()), wb["Fr_kgf"] * KGF / 1000.0))
