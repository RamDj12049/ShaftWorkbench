# SPDX-License-Identifier: LGPL-2.1-or-later
"""Duty, loads and criteria: turn the user's simple inputs into engine inputs.

The application and load-class tables are plain CSV files in Resources/data. Edit
them (any text editor or spreadsheet) to match your own plant standard. The values
shipped with the workbench are typical industrial V-belt / drive practice (service
factors) and ASME B106.1M shock factors. The suggested safety factors are common
practice, NOT taken from a standard: confirm them before use.
"""

import csv
import math
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Resources", "data")

HOURS = [
    ("intermittent", "Intermittent (3 - 5 hours/day)"),
    ("normal", "Normal (8 - 10 hours/day)"),
    ("continuous", "Continuous (16 - 24 hours/day)"),
]

_FALLBACK_CLASSES = {
    "light": dict(label="Light duty (uniform load)", sf_intermittent=1.0, sf_normal=1.1,
                  sf_continuous=1.2, asme_km=1.5, asme_kt=1.0, n_yield=1.5, n_fatigue=2.0),
    "medium": dict(label="Medium duty (moderate shock)", sf_intermittent=1.1, sf_normal=1.2,
                   sf_continuous=1.3, asme_km=1.75, asme_kt=1.25, n_yield=1.5, n_fatigue=2.0),
}
_FALLBACK_APPS = [{"application": "Other (enter the service factor yourself)", "class": "medium", "note": ""}]


def _read_csv(name):
    path = os.path.join(DATA_DIR, name)
    with open(path, newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def load_classes():
    try:
        rows = _read_csv("load_classes.csv")
        out = {}
        for r in rows:
            out[r["class"].strip()] = {
                "label": r["label"].strip(),
                **{k: float(r[k]) for k in ("sf_intermittent", "sf_normal", "sf_continuous",
                                            "asme_km", "asme_kt", "n_yield", "n_fatigue")}}
        return out or dict(_FALLBACK_CLASSES)
    except (OSError, KeyError, ValueError):
        return dict(_FALLBACK_CLASSES)


def load_applications():
    try:
        rows = [{"application": r["application"].strip(), "class": r["class"].strip(),
                 "note": (r.get("note") or "").strip()} for r in _read_csv("applications.csv")]
        return rows or list(_FALLBACK_APPS)
    except (OSError, KeyError):
        return list(_FALLBACK_APPS)


def application_class(application, classes=None, apps=None):
    classes = classes or load_classes()
    apps = apps or load_applications()
    for a in apps:
        if a["application"] == application and a["class"] in classes:
            return a["class"], classes[a["class"]]
    first = next(iter(classes))
    return first, classes[first]


def service_factor(application, hours="normal"):
    """Recommended service factor for the application and duty hours."""
    _, cls = application_class(application)
    return cls["sf_" + hours]


def recommended(application):
    """ASME shock factors and suggested safety factors for the application's load class."""
    name, cls = application_class(application)
    return {"class": name, "label": cls["label"], "asme_km": cls["asme_km"],
            "asme_kt": cls["asme_kt"], "n_yield": cls["n_yield"], "n_fatigue": cls["n_fatigue"]}


# ------------------------------------------------------------------ loads
def torque_nm(power_kw, speed_rpm):
    """Torque in N.m from power (kW) and speed (rpm)."""
    if speed_rpm <= 0:
        return 0.0
    return 9549.297 * power_kw / speed_rpm


def belt_pull(torque_nmm_value, pitch_dia_mm, factor=1.5):
    """Shaft load (N) of a belt drive: factor x the effective pull 2T/D."""
    if pitch_dia_mm <= 0:
        return 0.0
    return factor * 2.0 * torque_nmm_value / pitch_dia_mm


def impeller_radial(torque_nmm_value, dia_mm, angle_deg):
    """Radial load (N) of an impeller, vendor method: F = 2T/D, Fr = F sin(theta)."""
    if dia_mm <= 0:
        return 0.0
    return 2.0 * torque_nmm_value / dia_mm * math.sin(math.radians(angle_deg))


def gear_forces(torque_nmm_value, pitch_dia_mm, pressure_deg=20.0, helix_deg=0.0):
    """Tangential, radial, axial and resultant radial force (N) for a spur/helical gear."""
    if pitch_dia_mm <= 0:
        return 0.0, 0.0, 0.0, 0.0
    ft = 2.0 * abs(torque_nmm_value) / pitch_dia_mm
    alpha = math.radians(pressure_deg)
    beta = math.radians(helix_deg)
    cos_b = max(math.cos(beta), 1e-6)
    fr = ft * math.tan(alpha) / cos_b
    fa = ft * math.tan(beta)
    f_rad = math.hypot(ft, fr)
    return ft, fr, fa, f_rad


def position(data, step, offset=None):
    """Axial position (mm from the left end) of a point on a step; the middle of the
    step when no offset is given."""
    d, l = data["diameters"], data["lengths"]
    i = min(max(int(step), 1), len(d)) - 1
    start = sum(l[:i])
    if offset is None or offset < 0:
        return start + l[i] / 2.0
    return start + min(offset, l[i])


DEFAULT_DUTY = {
    "version": 1,
    "power_kw": 0.0, "speed_rpm": 0.0,
    "application": "Agitator / mixer (liquids)", "hours": "continuous",
    "service_factor": 0.0,              # 0 = use the recommended value
    "orientation": "horizontal", "gravity": True,
    "material": "SS316", "su": 0.0, "sy": 0.0, "e": 0.0, "density": 0.0,   # 0 = from the library
    "surface": "machined", "reliability": 0.99, "temperature_c": 20.0, "other_factor": 1.0,
    "torque_alt_pct": 0.0,
    "asme_km": 0.0, "asme_kt": 0.0,     # 0 = recommended for the application
    "n_yield": 0.0, "n_fatigue": 0.0,   # 0 = recommended for the application
    "slope_limit": 0.001, "speed_margin": 0.7,
    "blade_angle": 45.0, "belt_factor": 1.5, "belt_direction": 0.0,
    "gear_pressure_angle": 20.0, "gear_helix_angle": 0.0,
    "balance_grade": "",
    "supports": [], "components": [],
    "load_cases": [],
}


def merged_duty(duty):
    out = dict(DEFAULT_DUTY)
    out.update(duty or {})
    return out


def build_engine_inputs(data, duty, material):
    """Return (inputs, info). `info` holds the computed torque, service factor and loads
    for display; `info['warnings']` lists problems found while setting the model up."""
    duty = merged_duty(duty)
    rec = recommended(duty["application"])
    sf = duty["service_factor"] or service_factor(duty["application"], duty["hours"])
    t_rated = torque_nm(duty["power_kw"], duty["speed_rpm"]) * 1000.0        # N.mm
    t_design = t_rated * sf
    info = {"t_rated_nm": t_rated / 1000.0, "t_design_nm": t_design / 1000.0, "service_factor": sf,
            "load_class": rec["label"], "components": [], "warnings": []}

    supports = []
    for s in duty["supports"]:
        supports.append({"x": position(data, s["step"], s.get("offset")),
                         "kind": "fixed" if s.get("kind") == "fixed" else "pin",
                         "axial": bool(s.get("axial")),
                         "c_kn": float(s.get("c_kn") or 0.0),
                         "bearing_type": s.get("bearing_type", "ball")})

    loads, masses, torques = [], [], []
    drives = [c for c in duty["components"] if c.get("role") == "drive"]
    driven = [c for c in duty["components"] if c.get("role") == "driven"]

    def shares(items):
        total = sum(c.get("share", 0.0) or 0.0 for c in items)
        if total <= 0:
            return [1.0 / len(items)] * len(items) if items else []
        return [(c.get("share", 0.0) or 0.0) / total for c in items]

    for group, sign in ((drives, +1.0), (driven, -1.0)):
        for c, frac in zip(group, shares(group)):
            if t_design > 0:
                torques.append({"x": position(data, c["step"], c.get("offset")),
                                "torque": sign * t_design * frac})
    if t_design > 0 and (not drives or not driven):
        info["warnings"].append("Torque is not transmitted: mark one component as 'Drive' "
                                "and at least one as 'Driven'.")

    for c in duty["components"]:
        x = position(data, c["step"], c.get("offset"))
        kg = float(c.get("weight_kg") or 0.0)
        if kg > 0:
            masses.append({"x": x, "m": kg})
        radial_kn = c.get("radial_kn")
        entered = radial_kn not in (None, "", "auto") and float(radial_kn) > 0
        if entered:
            force = float(radial_kn) * 1000.0
            how = "entered"
        elif c.get("type") == "V pulley" and c.get("role") == "drive":
            force = belt_pull(t_design, float(c.get("diameter") or 0.0), duty["belt_factor"])
            how = "belt pull, %.2g x 2T/D" % duty["belt_factor"]
        elif c.get("type") == "Impeller" and c.get("role") == "driven":
            share = shares(driven)[driven.index(c)] if c in driven else 1.0
            force = impeller_radial(t_design * share, float(c.get("diameter") or 0.0),
                                    duty["blade_angle"])
            how = "vendor method, 2T/D x sin(%g deg)" % duty["blade_angle"]
        elif c.get("type") == "Gear" and c.get("role") in ("drive", "driven"):
            group = drives if c.get("role") == "drive" else driven
            share = shares(group)[group.index(c)] if c in group else 1.0
            ft, fr, fa, force = gear_forces(
                t_design * share, float(c.get("diameter") or 0.0),
                duty["gear_pressure_angle"], duty["gear_helix_angle"])
            how = "gear: Ft=%.0f N, Fr=%.0f N%s" % (
                ft, fr, ", Fa=%.0f N" % fa if fa > 0.5 else "")
            if force > 0:
                loads.append({"x": x, "fx": fa, "fy": -fr, "fz": ft})
                info["components"].append({"type": c.get("type"), "step": c["step"], "x": x, "kg": kg,
                                           "radial_n": force, "how": how})
                continue
        else:
            force, how = 0.0, ""
        if force > 0:
            phi = math.radians(duty["belt_direction"] if c.get("type") == "V pulley" else 0.0)
            loads.append({"x": x, "fy": -force * math.cos(phi), "fz": force * math.sin(phi)})
        info["components"].append({"type": c.get("type"), "step": c["step"], "x": x, "kg": kg,
                                   "radial_n": force, "how": how})

    km = duty["asme_km"] or rec["asme_km"]
    kt = duty["asme_kt"] or rec["asme_kt"]
    info.update({"asme_km": km, "asme_kt": kt,
                 "n_yield": duty["n_yield"] or rec["n_yield"],
                 "n_fatigue": duty["n_fatigue"] or rec["n_fatigue"]})
    inputs = {
        "speed_rpm": duty["speed_rpm"], "orientation": duty["orientation"], "gravity": duty["gravity"],
        "torque_factor": 1.0, "torque_alt": duty["torque_alt_pct"] / 100.0,
        "surface": duty["surface"], "reliability": duty["reliability"],
        "temperature_c": duty["temperature_c"], "other_factor": duty["other_factor"],
        "asme_km": km, "asme_kt": kt,
        "balance_grade": duty.get("balance_grade", ""),
        "load_cases": list(duty.get("load_cases") or []),
        "criteria": {"n_yield": info["n_yield"], "n_fatigue": info["n_fatigue"],
                     "slope_limit": duty["slope_limit"], "speed_margin": duty["speed_margin"]},
        "supports": supports, "loads": loads, "torques": torques, "masses": masses,
    }
    return inputs, info
