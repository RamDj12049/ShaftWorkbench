# SPDX-License-Identifier: LGPL-2.1-or-later
"""Plain-text summary of an analysis result (also the basis of the future PDF report)."""


def _status(ok):
    return "OK " if ok else "NOT OK"


def _fmt_rule(v):
    if v["rule"] == ">=":
        return "%.2f  (needs >= %.2f)" % (v["value"], v["limit"])
    if v["rule"] == "<=" and abs(v["limit"]) < 0.01:
        return "%.5f  (needs <= %.5f)" % (v["value"], v["limit"])
    if v["rule"] == "<=":
        return "%.2f  (needs <= %.2f)" % (v["value"], v["limit"])
    return "%.2f  (keep away from 1.0, margin %.2f)" % (v["value"], v["limit"])


def summary_text(out, info=None):
    lines = []
    add = lines.append
    mat = out["material"]
    add("SHAFT STRENGTH CHECK")
    add("Material: %s   Su %g MPa   Sy %g MPa   E %g GPa" % (mat.name, mat.su, mat.sy, mat.e / 1000.0))
    if "shaft_mass_kg" in out:
        add("Mass: shaft %.2f kg   total rotor %.2f kg" % (out["shaft_mass_kg"], out.get("total_mass_kg", out["shaft_mass_kg"])))
    if info:
        add("Power/speed give a rated torque of %.1f N.m; service factor %.2f (%s)"
            " -> design torque %.1f N.m" % (info["t_rated_nm"], info["service_factor"],
                                            info["load_class"], info["t_design_nm"]))
        for c in info["components"]:
            if c["kg"] or c["radial_n"]:
                add("  %s on step %d at x = %.0f mm: weight %g kg, radial load %.0f N %s" % (
                    c["type"], c["step"], c["x"], c["kg"], c["radial_n"],
                    "(%s)" % c["how"] if c["how"] else ""))
    add("")
    add("RESULTS")
    for v in out["verdicts"]:
        add("  [%s] %s: %s" % (_status(v["ok"]), v["name"], _fmt_rule(v)))
    st = out["static"]
    add("")
    add("Highest stress: step %d at x = %.0f mm: bending %.1f MPa, torsion %.1f MPa, "
        "von Mises %.1f MPa (ultimate-strength factor %.2f)" % (
            st["step"], st["x"], st["sigma_b"], st["tau"], st["sigma_vm"], st["n_ultimate"]))
    a = out["asme"]
    add("ASME B106.1M at x = %.0f mm: required diameter %.1f mm for %.1f mm provided "
        "(allowable shear %.1f MPa%s)" % (a["x"], a["d_required"], a["d_actual"], a["tau_allow"],
                                           ", keyway" if a["keyway"] else ""))
    add("")
    add("FATIGUE AT THE CRITICAL LOCATIONS (infinite life)")
    add("  %-44s %6s %6s %6s %6s %8s" % ("location", "Kf", "Goodm.", "Gerber", "ASME", "Soderb."))
    for r in sorted(out["fatigue"], key=lambda q: q["n_asme"]):
        add("  %-44s %6.2f %6.2f %6.2f %6.2f %8.2f" % (r["label"][:44], r["kf"][0], r["n_goodman"],
                                                       r["n_gerber"], r["n_asme"], r["n_soderberg"]))
    g = out["fatigue_governing"]
    if g:
        m = g["marin"]
        add("  Governing: %s; Se = %.0f MPa (ka %.3f, kb %.3f, kd %.3f, ke %.3f)" % (
            g["label"], g["se"], m["ka"], m["kb"], m["kd"], m["ke"]))
    add("")
    add("BEARINGS AND DEFLECTION")
    for s in out["deflection"]["supports"]:
        add("  Bearing at x = %.0f mm: reaction %.0f N, slope %.5f rad" % (s["x"], s["reaction"], s["slope"]))
    add("  Largest deflection %.2f mm at x = %.0f mm" % (out["deflection"]["max"], out["deflection"]["x"]))
    c = out["critical"]
    add("  Critical speeds (rigid bearings): " + ", ".join("%.0f rpm" % r for r in c["rpm"]))
    if c["operating"]:
        add("  Operating speed %.0f rpm = %s of the critical speeds" % (
            c["operating"], ", ".join("%.2f" % r for r in c["ratios"])))
    if out.get("bearing_life"):
        add("")
        add("BEARING LIFE (ISO 281)")
        for b in out["bearing_life"]:
            add("  Bearing %d (%s, C=%g kN): Fr %.0f N, P_eq %.0f N -> L10h = %.0f hours" % (
                b["support"], b["type"], b["c_kn"], b["fr_n"], b["p_eq_n"], b["l10h"]))
    if out.get("interference_fits"):
        add("")
        add("INTERFERENCE FITS (LAME)")
        for f in out["interference_fits"]:
            add("  Step %d (%s, dia %g mm): p = %.1f..%.1f MPa, hub VM %.1f MPa (%s), T_cap %.1f N.m" % (
                f["step"], f["fit"], f["d"], f["p_min_mpa"], f["p_max_mpa"], f["sigma_vm_hub_mpa"],
                "OK" if f["yield_ok"] else "YIELD", f["t_cap_nm"]))
    if out.get("balancing"):
        b = out["balancing"]
        add("")
        add("DYNAMIC BALANCING (ISO 1940-1 %s): e_per = %.2f um, U_per = %.1f g.mm, F_u = %.1f N" % (
            b["grade"], b["e_per_um"], b["u_per_gmm"], b["force_n"]))
    if out.get("load_cases"):
        add("")
        add("ADDITIONAL LOAD CASES")
        for lc in out["load_cases"]:
            add("  %s (%.1fx): VM %.1f MPa, yield SF %.2f, fatigue SF %.2f [%s]" % (
                lc["name"], lc["torque_mult"], lc["sigma_vm"], lc["n_yield"], lc["n_fatigue"],
                "OK" if lc["all_ok"] else "NOT OK"))
    if out["warnings"] or (info and info["warnings"]):
        add("")
        add("WARNINGS")
        for w in list(out["warnings"]) + list(info["warnings"] if info else []):
            add("  - " + w)
    add("")
    add("ASSUMPTIONS")
    for a_ in out["assumptions"]:
        add("  - " + a_)
    return "\n".join(lines)
