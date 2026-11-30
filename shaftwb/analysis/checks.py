# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run all strength checks for one shaft and collect the results.

`data` describes the shaft (the same dictionary the drawing code uses):
  diameters, lengths, fillets, names (lists, one per step)
  threads  {step: {"label", "minor"}}
  keyways  [{"step","width","depth","length","start","ends","angle"}]
  holes    [{"end","diameter","depth","drill"}]
`inputs` describes the duty (see DEFAULT_INPUTS).
"""

import copy
import math

from shaftwb.analysis import beam, fatigue
from shaftwb.analysis.beam import Section

DEFAULT_CRITERIA = {
    "n_yield": 1.5,        # minimum static safety factor against yielding
    "n_fatigue": 2.0,      # minimum fatigue safety factor
    "slope_limit": 0.001,  # rad, at bearings (deep-groove ball bearings; check your bearing)
    "speed_margin": 0.7,   # operating speed must stay below this fraction of a critical speed
}

DEFAULT_INPUTS = {
    "speed_rpm": 0.0,
    "orientation": "horizontal",
    "gravity": True,
    "torque_factor": 1.0,       # design torque = factor x applied torque
    "torque_alt": 0.0,          # torque fluctuation amplitude, fraction of the design torque
    "surface": "machined",
    "reliability": 0.99,
    "temperature_c": 20.0,
    "other_factor": 1.0,        # corrosion / environment (1 = none)
    "asme_km": 1.5,
    "asme_kt": 1.0,
    "criteria": DEFAULT_CRITERIA,
}


def build_sections(data):
    """Shaft sections (outer and inner diameter) along x, with holes cut in."""
    d, l = data["diameters"], data["lengths"]
    total = sum(l)
    xs = [0.0]
    for step_length in l:
        xs.append(xs[-1] + step_length)
    holes = []
    for h in data.get("holes") or []:
        bore = h.get("drill", h["diameter"])
        a, b = (0.0, h["depth"]) if h["end"] == 0 else (total - h["depth"], total)
        holes.append((a, b, bore))
    cuts = set(xs)
    for a, b, _ in holes:
        cuts.update((a, b))
    cuts = sorted(cuts)
    sections = []
    end_dias = data.get("end_diameters") or d
    for x0, x1 in zip(cuts, cuts[1:]):
        mid = 0.5 * (x0 + x1)
        i = next(k for k in range(len(d)) if xs[k] - 1e-9 <= mid <= xs[k + 1] + 1e-9)
        # For tapered steps use the local average diameter at the section midpoint.
        d2 = end_dias[i] if i < len(end_dias) else d[i]
        frac = (mid - xs[i]) / (xs[i + 1] - xs[i]) if xs[i + 1] > xs[i] else 0.0
        d_local = d[i] + frac * (d2 - d[i])
        di = max([bore for a, b, bore in holes if a - 1e-9 <= mid <= b + 1e-9] or [0.0])
        sections.append({"x0": x0, "x1": x1, "d": d_local, "di": di, "step": i + 1})
    return sections, xs


def make_spec(data, inputs, material):
    sections, xs = build_sections(data)
    return {
        "sections": sections, "supports": copy.deepcopy(inputs["supports"]),
        "loads": copy.deepcopy(inputs.get("loads", [])),
        "torques": [dict(t, torque=t["torque"] * inputs["torque_factor"])
                    for t in inputs.get("torques", [])],
        "masses": copy.deepcopy(inputs.get("masses", [])),
        "density": material.density, "e_mod": material.e,
        "gravity": inputs["gravity"], "orientation": inputs["orientation"],
    }, xs


def _merged(inputs):
    out = copy.deepcopy(DEFAULT_INPUTS)
    out.update({k: v for k, v in inputs.items() if k != "criteria"})
    out["criteria"] = dict(DEFAULT_CRITERIA, **inputs.get("criteria", {}))
    return out


def _location_section(res, spec, x, d_override=None):
    sec = beam.section_at(spec, x)
    return Section(d_override or sec.d, sec.di)


def analyze(data, inputs, material, max_len=25.0):
    inputs = _merged(inputs)
    spec, xs = make_spec(data, inputs, material)
    res = beam.solve(spec, max_len)
    out = {"inputs": inputs, "material": material, "warnings": list(res.warnings),
           "assumptions": [], "res": res, "spec": spec}
    d, l = data["diameters"], data["lengths"]
    n_steps = len(d)
    names = (list(data.get("names") or []) + [""] * n_steps)[:n_steps]
    out["step_names"] = names
    ta_frac = inputs["torque_alt"]

    # ---- static check at every station
    best = None
    stations = []
    for i, x in enumerate(res.x):
        sec = res.sections[i]
        sb, tau, sa = fatigue.nominal_stresses(sec, res.moment[i], res.torque[i], res.axial[i])
        st = fatigue.static_factors(material, sb, tau, sa)
        st.update({"x": float(x), "sigma_b": sb, "tau": tau, "sigma_axial": sa,
                   "moment": float(res.moment[i]), "torque": float(res.torque[i]),
                   "step": next(k for k in range(n_steps) if xs[k] - 1e-9 <= x <= xs[k + 1] + 1e-9) + 1})
        stations.append(st)
        if best is None or st["sigma_vm"] > best["sigma_vm"]:
            best = st
    out["stations"] = stations
    out["static"] = best

    # ---- fatigue at the critical locations
    out["fatigue"] = _fatigue_locations(data, inputs, material, res, spec, xs, ta_frac, out)
    out["fatigue_governing"] = min(out["fatigue"], key=lambda r: r["n_asme"]) if out["fatigue"] else None

    # ---- ASME code (B106.1M) check at the most loaded section
    worst = None
    for i, x in enumerate(res.x):
        sec = res.sections[i]
        keyway = any(_in_keyway(data, xs, kw, x) for kw in data.get("keyways") or [])
        ratio_k = sec.di / sec.d if sec.d else 0.0
        d_req = fatigue.asme_required_diameter(
            material, res.moment[i], res.torque[i], inputs["asme_km"], inputs["asme_kt"],
            keyway, ratio_k)
        util = d_req / sec.d
        if worst is None or util > worst["utilisation"]:
            worst = {"x": float(x), "d_required": d_req, "d_actual": sec.d, "utilisation": util,
                     "tau_allow": fatigue.asme_allowable_shear(material, keyway), "keyway": keyway,
                     "moment": float(res.moment[i]), "torque": float(res.torque[i])}
    worst["margin"] = 1.0 / worst["utilisation"] ** 3 if worst["utilisation"] > 0 else float("inf")
    out["asme"] = worst

    # ---- deflection and slope
    sup = []
    for r in res.reactions:
        k = int(min(range(len(res.x)), key=lambda j: abs(res.x[j] - r["x"])))
        sup.append({"x": r["x"], "slope": float(res.slope[k]), "reaction": r["r"]})
    j = int(max(range(len(res.x)), key=lambda q: res.defl[q]))
    out["deflection"] = {"max": float(res.defl[j]), "x": float(res.x[j]), "supports": sup,
                         "max_slope": max(s["slope"] for s in sup) if sup else 0.0}

    # ---- critical speeds
    crit = beam.critical_speeds(spec, 3, max_len)
    n_op = inputs["speed_rpm"]
    out["critical"] = {"rpm": crit,
                       "ratios": [n_op / c if c else 0.0 for c in crit],
                       "operating": n_op}

    # ---- shaft mass, bearing life, balancing, interference fits
    shaft_kg = compute_shaft_mass(data, material.density)
    comp_kg = sum(float(m.get("m", 0.0)) for m in inputs.get("masses", []))
    out["shaft_mass_kg"] = shaft_kg
    out["total_mass_kg"] = shaft_kg + comp_kg
    out["bearing_life"] = compute_bearing_life(res, inputs, out)
    out["balancing"] = compute_balancing(out["total_mass_kg"], n_op, inputs.get("balance_grade", ""))
    out["interference_fits"] = compute_interference_fits(data, material, xs, res, out)

    # ---- multiple load cases (if defined)
    out["load_cases"] = _evaluate_load_cases(data, inputs, material, max_len, out)

    out["verdicts"] = _verdicts(out)
    out["assumptions"] += _assumptions(data, inputs, material, out)
    return out


def _in_keyway(data, xs, kw, x):
    i = kw["step"] - 1
    x0 = xs[i] + kw["start"]
    return x0 - 1e-9 <= x <= x0 + kw["length"] + 1e-9


def _fatigue_row(label, kind, x, sec, res, material, inputs, kf, ta_frac, extra=None):
    m = res.at("moment", x)
    t = res.at("torque", x)
    n = res.at("axial", x)
    sb, tau, sa = fatigue.nominal_stresses(sec, m, t, n)
    kfb, kft, kfa = kf
    se, marin = fatigue.endurance_limit(material, sec.d, inputs["surface"], inputs["reliability"],
                                        inputs["temperature_c"], inputs["other_factor"])
    f = fatigue.fatigue_factors(
        material, se, kfb * abs(sb), kft * tau, kfa * sa, tau_alt=kft * tau * ta_frac)
    row = {"label": label, "kind": kind, "x": float(x), "d": sec.d, "moment": m, "torque": t, "axial": n,
           "kf": kf, "se": se, "marin": marin, "sigma_b": sb, "tau": tau}
    row.update(f)
    if extra:
        row.update(extra)
    return row


def _max_moment_in(res, x0, x1):
    idx = [i for i, x in enumerate(res.x) if x0 - 1e-9 <= x <= x1 + 1e-9]
    if not idx:
        return 0.5 * (x0 + x1)
    k = max(idx, key=lambda i: res.moment[i])
    return float(res.x[k])


def _fatigue_locations(data, inputs, material, res, spec, xs, ta_frac, out):
    d, l = data["diameters"], data["lengths"]
    n = len(d)
    names = out["step_names"]
    fillets = (list(data.get("fillets") or []) + [0.0] * n)[:n]
    rows = []

    def tag(i):
        return "step %d%s" % (i + 1, " (%s)" % names[i] if names[i] else "")

    # plain sections: highest bending moment in each step
    for i in range(n):
        x = _max_moment_in(res, xs[i], xs[i + 1])
        rows.append(_fatigue_row("%s, plain section" % tag(i), "plain", x,
                                 _location_section(res, spec, x), res, material, inputs,
                                 fatigue.KT_NONE, ta_frac))

    # shoulders
    for i in range(1, n):
        if abs(d[i] - d[i - 1]) < 1e-9:
            continue
        small = min(d[i], d[i - 1])
        r = fillets[i]
        note = ""
        if r <= 0:
            r = 0.02 * small
            note = "no fillet given: sharp corner assumed (r/d = 0.02)"
            out["warnings"].append("Shoulder at %s has no fillet radius: a sharp corner (r/d = 0.02) "
                                   "was assumed. Add a fillet radius for a better result." % tag(i))
        kt = fatigue.kt_shoulder(r, small)
        kf = fatigue.fatigue_concentration(kt, r, material.su)
        x = xs[i]
        sec = _location_section(res, spec, x, small)
        label = ("shoulder %d/%d (no fillet: r/d = 0.02 assumed)" % (i, i + 1) if note
                 else "shoulder %d/%d (r = %g mm)" % (i, i + 1, r))
        rows.append(_fatigue_row(label, "shoulder", x, sec, res, material, inputs, kf, ta_frac,
                                 {"kt": kt, "note": note}))

    # keyways
    for number, kw in enumerate(data.get("keyways") or [], start=1):
        i = kw["step"] - 1
        x0 = xs[i] + kw["start"]
        x = _max_moment_in(res, x0, x0 + kw["length"])
        kt = fatigue.KT_KEYWAY["end mill"]
        r = 0.02 * d[i]
        kf = fatigue.fatigue_concentration(kt, r, material.su)
        rows.append(_fatigue_row("keyway %d on %s" % (number, tag(i)), "keyway", x,
                                 _location_section(res, spec, x), res, material, inputs, kf, ta_frac,
                                 {"kt": kt}))

    # threads
    for step, info in sorted((data.get("threads") or {}).items()):
        i = step - 1
        if not 0 <= i < n:
            continue
        x = _max_moment_in(res, xs[i], xs[i + 1])
        sec = Section(info.get("minor", d[i]), beam.section_at(spec, x).di)
        kt = fatigue.KT_THREAD
        kf = fatigue.fatigue_concentration(kt, 0.2 * 1.0, material.su)
        rows.append(_fatigue_row("thread %s on %s (minor dia %.1f)" % (info["label"], tag(i),
                                                                    sec.d), "thread", x, sec, res,
                                 material, inputs, kf, ta_frac, {"kt": kt}))

    # circlip grooves (DIN 471)
    for number, gr in enumerate(data.get("grooves") or [], start=1):
        i = gr["step"] - 1
        if not 0 <= i < n:
            continue
        x = xs[i] + gr["offset"] + 0.5 * gr["width"]
        d_root = max(d[i] - 2.0 * gr["depth"], 1.0)
        sec = Section(d_root, beam.section_at(spec, x).di)
        kt = fatigue.KT_GROOVE
        r_gr = max(0.2, 0.1 * gr["width"])
        kf = fatigue.fatigue_concentration(kt, r_gr, material.su)
        rows.append(_fatigue_row(
            "circlip groove %d on %s (root dia %.1f)" % (number, tag(i), d_root),
            "groove", x, sec, res, material, inputs, kf, ta_frac, {"kt": kt}))

    # involute splines (DIN 5480)
    for number, sp in enumerate(data.get("splines") or [], start=1):
        i = sp["step"] - 1
        if not 0 <= i < n:
            continue
        x0 = xs[i] + sp["offset"]
        x = _max_moment_in(res, x0, x0 + sp["length"])
        d_root = sp.get("d_root", d[i])
        sec = Section(d_root, beam.section_at(spec, x).di)
        kt = fatigue.KT_SPLINE
        r_sp = max(0.3, 0.15 * sp.get("module", 2.0))
        kf = fatigue.fatigue_concentration(kt, r_sp, material.su)
        rows.append(_fatigue_row(
            "spline %d (%s) on %s" % (number, sp.get("spec", "DIN 5480"), tag(i)),
            "spline", x, sec, res, material, inputs, kf, ta_frac, {"kt": kt}))

    # transverse cross-holes
    for number, xh in enumerate(data.get("cross_holes") or [], start=1):
        i = xh["step"] - 1
        if not 0 <= i < n:
            continue
        x = xs[i] + xh["offset"]
        sec = _location_section(res, spec, x)
        kt = fatigue.KT_CROSS_HOLE
        r_xh = max(0.3, 0.5 * xh["dia"])
        kf = fatigue.fatigue_concentration(kt, r_xh, material.su)
        rows.append(_fatigue_row(
            "cross-hole %d on %s (dia %g)" % (number, tag(i), xh["dia"]),
            "cross_hole", x, sec, res, material, inputs, kf, ta_frac, {"kt": kt}))
    return rows


def _verdicts(out):
    inp = out["inputs"]
    c = inp["criteria"]
    v = []
    st = out["static"]
    v.append(("Static yield safety factor (distortion energy)", st["n_yield_de"], c["n_yield"], ">="))
    g = out["fatigue_governing"]
    if g:
        v.append(("Fatigue safety factor (DE-ASME elliptic) at " + g["label"], g["n_asme"],
                  c["n_fatigue"], ">="))
        v.append(("Fatigue safety factor (DE-Goodman) at " + g["label"], g["n_goodman"],
                  c["n_fatigue"], ">="))
    a = out["asme"]
    v.append(("ASME B106.1M code: required / actual diameter", a["utilisation"], 1.0, "<="))
    v.append(("Largest slope at a bearing, rad", out["deflection"]["max_slope"], c["slope_limit"], "<="))
    if inp["speed_rpm"] > 0 and out["critical"]["rpm"]:
        worst = max(out["critical"]["ratios"][:3])
        ok_band = [not (c["speed_margin"] < r < 2.0 - c["speed_margin"]) for r in out["critical"]["ratios"]]
        v.append(("Operating speed / critical speed (largest of first 3 modes)", worst,
                  c["speed_margin"], "band" if not all(ok_band) else "<="))
    return [{"name": n, "value": val, "limit": lim, "rule": rule,
             "ok": (val >= lim if rule == ">=" else val <= lim if rule == "<=" else False)}
            for n, val, lim, rule in v]


def _assumptions(data, inputs, material, out):
    a = [
        "Material %s: Su = %g MPa, Sy = %g MPa (typical minimum values%s)." % (
            material.name, material.su, material.sy,
            " - PLEASE CONFIRM with the certificate" if material.confirm else ""),
        "Endurance limit of the specimen taken as %.0f %% of Su (%g MPa); Marin factors: "
        "%s surface, %.1f %% reliability, %g C." % (material.fatigue_ratio * 100, material.se_prime(),
                                                      inputs["surface"], inputs["reliability"] * 100,
                                                      inputs["temperature_c"]),
        "Rotating shaft with a load of fixed direction: bending is fully reversed, torque is steady"
        + (" with a superimposed fluctuation of +/- %.0f %%." % (inputs["torque_alt"] * 100)
           if inputs["torque_alt"] else "."),
        ("Torques are used as given (service factor already included)."
         if inputs["torque_factor"] == 1 else
         "Design torque = %g x the applied torque." % inputs["torque_factor"]),
        "Stress concentration factors are first-iteration values (Shigley Table 7-1) with Neuber "
        "notch sensitivity; threads use Kt = 2.8.",
        "Critical speeds: lateral, rigid bearings, no gyroscopic effect: real bearings and "
        "foundations are softer, so the true critical speeds are lower.",
        "Infinite life (at least 10^6 cycles) is assumed in the fatigue check.",
    ]
    return a


def compute_shaft_mass(data, density):
    """Exact shaft mass in kg (frustum steps minus axial bores and keyways)."""
    d = data["diameters"]
    l = data["lengths"]
    end_d = data.get("end_diameters") or d
    vol_mm3 = 0.0
    for i in range(len(d)):
        d1 = d[i]
        d2 = end_d[i] if i < len(end_d) else d1
        vol_mm3 += math.pi * l[i] / 12.0 * (d1 * d1 + d1 * d2 + d2 * d2)
    for h in data.get("holes") or []:
        bore = h.get("drill", h["diameter"])
        vol_mm3 -= math.pi / 4.0 * bore * bore * h["depth"]
    for kw in data.get("keyways") or []:
        vol_mm3 -= kw["width"] * kw["depth"] * kw["length"]
    for gr in data.get("grooves") or []:
        i = gr["step"] - 1
        if 0 <= i < len(d):
            d_o = d[i]
            d_i = max(d_o - 2.0 * gr["depth"], 0.0)
            vol_mm3 -= math.pi / 4.0 * (d_o * d_o - d_i * d_i) * gr["width"]
    for xh in data.get("cross_holes") or []:
        vol_mm3 -= math.pi / 4.0 * (xh["dia"] ** 2) * xh["depth"]
    return max(vol_mm3, 0.0) * density * 1e-9


def compute_bearing_life(res, inputs, out=None):
    """ISO 281 L10 (million revs) & L10h (hours) for supports with dynamic rating c_kn > 0."""
    n_op = inputs.get("speed_rpm", 0.0)
    axial_total = sum(abs(ld.get("fx", 0.0)) for ld in inputs.get("loads", []))
    rows = []
    for idx, sp in enumerate(inputs.get("supports", []), start=1):
        c_kn = float(sp.get("c_kn") or 0.0)
        if c_kn <= 0:
            continue
        rxn = next((r for r in res.reactions if abs(r["x"] - sp["x"]) < 1e-6), None)
        fr = rxn["r"] if rxn else 0.0
        fa = axial_total if sp.get("axial") else 0.0
        btype = sp.get("bearing_type", "ball")
        p_exp = 3.0 if btype == "ball" else 10.0 / 3.0
        # Simplified equivalent load P = Fr + 0.5*Fa when Fa > 0 (conservative ISO 281 approximation)
        p_eq = max(fr + (0.5 * fa if fa > 0 else 0.0), 1e-3)
        c_n = c_kn * 1000.0
        l10_mrev = (c_n / p_eq) ** p_exp
        l10h = (1e6 / (60.0 * n_op)) * l10_mrev if n_op > 0 else float("inf")
        rows.append({
            "support": idx, "x": sp["x"], "type": btype, "c_kn": c_kn,
            "fr_n": fr, "fa_n": fa, "p_eq_n": p_eq, "l10_mrev": l10_mrev, "l10h": l10h,
        })
        if out is not None and l10h < 10000.0:
            out["warnings"].append(
                "Bearing %d at x = %.0f mm has L10h = %.0f hours (< 10,000 hrs)." % (idx, sp["x"], l10h))
    return rows


def compute_balancing(total_mass_kg, speed_rpm, balance_grade):
    """ISO 1940-1 permissible residual unbalance for the given balance grade (e.g. 'G6.3')."""
    g_str = (balance_grade or "").strip().upper()
    if not g_str or speed_rpm <= 0 or total_mass_kg <= 0:
        return None
    try:
        g_val = float(g_str.lstrip("G"))
    except ValueError:
        return None
    omega = 2.0 * math.pi * speed_rpm / 60.0
    e_per_mm = g_val / omega                 # mm
    e_per_um = e_per_mm * 1000.0             # um
    u_per_gmm = total_mass_kg * 1000.0 * e_per_mm
    f_unbal_n = total_mass_kg * (e_per_mm / 1000.0) * (omega ** 2)
    return {
        "grade": "G%g" % g_val, "g_mm_s": g_val, "mass_kg": total_mass_kg,
        "speed_rpm": speed_rpm, "e_per_um": e_per_um, "u_per_gmm": u_per_gmm,
        "force_n": f_unbal_n,
    }


def compute_interference_fits(data, material, xs, res, out=None, hub_ratio=2.0, mu=0.12):
    """Lamé interference fit check against H7 hub for steps with interference/transition fits."""
    from shaftwb import tolerances
    tols = list(data.get("tolerances") or [])
    d_list, l_list = data["diameters"], data["lengths"]
    rows = []
    for i, code in enumerate(tols[:len(d_list)]):
        code = (code or "").strip()
        if not code:
            continue
        d = d_list[i]
        try:
            c_min, c_max = tolerances.fit_clearance(d, "H7", code)
        except ValueError:
            continue
        if c_min >= 0:
            continue  # clearance fit only
        delta_max = -c_min
        delta_min = max(0.0, -c_max)
        d_hub = hub_ratio * d
        # Solid shaft (or hollow di at midpoint)
        mid = 0.5 * (xs[i] + xs[i + 1])
        di = 0.0
        for h in data.get("holes") or []:
            total = sum(l_list)
            a, b = (0.0, h["depth"]) if h["end"] == 0 else (total - h["depth"], total)
            if a - 1e-9 <= mid <= b + 1e-9:
                di = max(di, h.get("drill", h["diameter"]))
        e_mod = material.e
        nu = material.nu
        k_shaft = ((d * d + di * di) / max(d * d - di * di, 1e-6)) - nu
        k_hub = ((d_hub * d_hub + d * d) / (d_hub * d_hub - d * d)) + nu
        denom = d * (k_shaft + k_hub) / e_mod
        p_max = delta_max / denom
        p_min = delta_min / denom
        sigma_theta_hub = p_max * (d_hub * d_hub + d * d) / (d_hub * d_hub - d * d)
        sigma_vm_hub = math.sqrt(sigma_theta_hub ** 2 + p_max ** 2 + sigma_theta_hub * p_max)
        # Friction torque capacity using step length (or min(L, d))
        l_fit = min(l_list[i], d)
        t_cap_nm = (mu * math.pi * d * l_fit * p_min * (d / 2.0)) / 1000.0
        t_applied_nm = abs(res.at("torque", mid)) / 1000.0
        yield_ok = sigma_vm_hub <= material.sy
        rows.append({
            "step": i + 1, "d": d, "fit": "H7/%s" % code,
            "delta_min_um": delta_min * 1000.0, "delta_max_um": delta_max * 1000.0,
            "p_min_mpa": p_min, "p_max_mpa": p_max,
            "sigma_vm_hub_mpa": sigma_vm_hub, "yield_ok": yield_ok,
            "t_cap_nm": t_cap_nm, "t_applied_nm": t_applied_nm,
        })
        if out is not None and not yield_ok:
            out["warnings"].append(
                "Interference fit H7/%s on step %d (Ø%g mm): hub max von Mises %.0f MPa exceeds Sy (%g MPa)."
                % (code, i + 1, d, sigma_vm_hub, material.sy))
    return rows


def _evaluate_load_cases(data, inputs, material, max_len, base_out):
    """Evaluate any extra load cases (e.g. Starting, Peak) defined in inputs['load_cases']."""
    cases = inputs.get("load_cases") or []
    if not cases:
        return []
    results = []
    for lc in cases:
        name = lc.get("name", "Case")
        t_mult = float(lc.get("torque_mult", 1.0))
        l_mult = float(lc.get("load_mult", t_mult))
        rpm = float(lc.get("speed_rpm", inputs["speed_rpm"]))
        lc_inp = copy.deepcopy(inputs)
        lc_inp["load_cases"] = []
        lc_inp["speed_rpm"] = rpm
        for tq in lc_inp.get("torques", []):
            tq["torque"] *= t_mult
        for ld in lc_inp.get("loads", []):
            for k in ("fx", "fy", "fz"):
                if k in ld:
                    ld[k] *= l_mult
        lc_out = analyze(data, lc_inp, material, max_len=max_len)
        st = lc_out["static"]
        fg = lc_out["fatigue_governing"]
        results.append({
            "name": name, "torque_mult": t_mult, "load_mult": l_mult, "speed_rpm": rpm,
            "sigma_vm": st["sigma_vm"], "n_yield": st["n_yield_de"],
            "n_fatigue": fg["n_asme"] if fg else 0.0,
            "max_defl": lc_out["deflection"]["max"],
            "all_ok": all(v["ok"] for v in lc_out["verdicts"]),
        })
    return results
