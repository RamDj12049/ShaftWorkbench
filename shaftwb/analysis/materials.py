# SPDX-License-Identifier: LGPL-2.1-or-later
"""Material library.

The strength values are TYPICAL MINIMUMS for common product forms (mostly ASTM
A240 / BS 970 style values). Real values depend on the product form, heat
treatment and section size: always confirm with the mill certificate or the
purchase specification. Entries marked confirm=True are less certain and must be
checked before use. Users can edit the values or enter their own material.
"""

import csv
import os
from dataclasses import dataclass

_CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Resources", "data", "materials.csv")


@dataclass
class Material:
    name: str
    su: float            # ultimate tensile strength, MPa
    sy: float            # 0.2 % yield strength, MPa
    e: float             # Young's modulus, MPa
    density: float       # kg/m3
    nu: float = 0.3      # Poisson's ratio
    fatigue_ratio: float = 0.5   # endurance limit of a polished specimen / Su
    family: str = "carbon"
    confirm: bool = False
    note: str = ""

    def se_prime(self):
        """Endurance limit of the rotating-beam specimen, MPa (capped at 700 MPa)."""
        return min(self.fatigue_ratio * self.su, 700.0)


_BUILTIN = [
    Material("EN8 (080M40), cond. T", 700, 465, 205000, 7850, 0.29, 0.5, "carbon", True,
             "Condition T, ruling section up to about 63 mm. Normalised bar is lower."),
    Material("EN24 (817M40), cond. T", 850, 635, 205000, 7850, 0.29, 0.5, "alloy", True,
             "Condition T. Check the condition and section size."),
    Material("EN36 (655M13), core", 880, 630, 205000, 7850, 0.29, 0.5, "alloy", True,
             "Case-hardening steel; core strength depends on the heat treatment. "
             "Values are approximate: enter your own."),
    Material("SS304", 515, 205, 193000, 8000, 0.29, 0.4, "austenitic", False,
             "ASTM A240 minimums."),
    Material("SS316", 515, 205, 193000, 8000, 0.29, 0.4, "austenitic", False,
             "ASTM A240 minimums."),
    Material("SS316L", 485, 170, 193000, 8000, 0.29, 0.4, "austenitic", False,
             "ASTM A240 minimums."),
    Material("SS904L", 490, 220, 190000, 7950, 0.30, 0.4, "austenitic", False,
             "ASTM A240 / B625 minimums (UNS N08904)."),
    Material("Duplex 2205", 655, 450, 200000, 7800, 0.30, 0.45, "duplex", False,
             "ASTM A240 minimums (UNS S32205)."),
]


def load_materials():
    """Load materials from Resources/data/materials.csv, keeping built-in defaults."""
    mats = {m.name: m for m in _BUILTIN}
    if os.path.isfile(_CSV_PATH):
        try:
            with open(_CSV_PATH, newline="", encoding="utf8") as f:
                for r in csv.DictReader(f):
                    name = (r.get("name") or "").strip()
                    if not name:
                        continue
                    m = Material(
                        name=name,
                        su=float(r["su"]),
                        sy=float(r["sy"]),
                        e=float(r["e"]),
                        density=float(r["density"]),
                        nu=float(r.get("nu") or 0.3),
                        fatigue_ratio=float(r.get("fatigue_ratio") or 0.5),
                        family=(r.get("family") or "carbon").strip(),
                        confirm=(r.get("confirm", "true").strip().lower() in ("true", "1", "yes")),
                        note=(r.get("note") or "").strip(),
                    )
                    mats[name] = m
        except Exception:
            pass
    return mats


def save_custom_material(mat):
    """Append or update a material in Resources/data/materials.csv and MATERIALS."""
    MATERIALS[mat.name] = mat
    rows = []
    if os.path.isfile(_CSV_PATH):
        try:
            with open(_CSV_PATH, newline="", encoding="utf8") as f:
                rows = [r for r in csv.DictReader(f) if (r.get("name") or "").strip() != mat.name]
        except Exception:
            rows = []
    rows.append({
        "name": mat.name, "su": "%g" % mat.su, "sy": "%g" % mat.sy,
        "e": "%g" % mat.e, "density": "%g" % mat.density,
        "nu": "%g" % mat.nu, "fatigue_ratio": "%g" % mat.fatigue_ratio,
        "family": mat.family, "confirm": "true" if mat.confirm else "false",
        "note": mat.note,
    })
    os.makedirs(os.path.dirname(_CSV_PATH), exist_ok=True)
    fields = ["name", "su", "sy", "e", "density", "nu", "fatigue_ratio", "family", "confirm", "note"]
    with open(_CSV_PATH, "w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


MATERIALS = load_materials()


def get(name):
    return MATERIALS[name]
