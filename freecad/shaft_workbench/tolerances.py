# SPDX-License-Identifier: LGPL-2.1-or-later
"""ISO 286-1 limits for shaft tolerance classes (pure Python).

A code such as "h6" or "k6" gives the upper and lower deviation of a shaft
diameter. Indian Standard IS 919 is based on ISO 286; these tables still have
to be checked against the IS document. Values are in micrometres (um) in the
tables and in millimetres in the results.

Supported: letters c d e f g h js k m n p r s, IT grades 5 to 11, diameters up to
500 mm.
"""

import re

# nominal size ranges: over a, up to and including b (mm)
RANGES = [(0, 3), (3, 6), (6, 10), (10, 18), (18, 30), (30, 50), (50, 80),
          (80, 120), (120, 180), (180, 250), (250, 315), (315, 400), (400, 500)]

# standard tolerance grades IT5 .. IT11 (um), one value per range
IT = {
    5: [4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27],
    6: [6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40],
    7: [10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63],
    8: [14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97],
    9: [25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155],
    10: [40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250],
    11: [60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400],
}

# fundamental deviations (um): ("es", upper deviation) or ("ei", lower deviation)
FUNDAMENTAL = {
    "c": ("es", [-60, -70, -80, -95, -110, -120, -140, -170, -200, -230, -300, -360, -440]),
    "d": ("es", [-20, -30, -40, -50, -65, -80, -100, -120, -145, -170, -190, -210, -230]),
    "e": ("es", [-14, -20, -25, -32, -40, -50, -60, -72, -85, -100, -110, -125, -135]),
    "f": ("es", [-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68]),
    "g": ("es", [-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20]),
    "h": ("es", [0] * 13),
    "k": ("ei", [0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5]),   # only for IT5 .. IT7
    "m": ("ei", [2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23]),
    "n": ("ei", [4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40]),
    "p": ("ei", [6, 12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68]),
    "r": ("ei", [10, 15, 19, 23, 28, 34, 41, 51, 63, 77, 94, 108, 126]),
    "s": ("ei", [14, 19, 23, 28, 35, 43, 53, 71, 92, 122, 158, 190, 232]),
}

# typical use, as a hint only (check with the bearing / component maker)
USE = {
    "c11": "loose running fit (wide commercial tolerances)",
    "d9": "free running fit (multiple bearings, loose pulleys)",
    "e8": "easy running fit (lubricated bearings)",
    "f7": "close running fit (plain bearing journals, sleeves)",
    "g6": "precision sliding fit (push-on gears, clutches)",
    "h6": "location clearance / precision location; light-duty bearing seats",
    "h7": "general location and sliding fits",
    "js6": "location fit, light transition (gears, couplings)",
    "k6": "transition fit; bearing inner rings, normal loads",
    "m6": "tight transition; heavier bearing loads, hubs",
    "n6": "location transition / light press fit",
    "p6": "locational interference / press fit",
    "r6": "heavy interference / medium drive fit",
    "s6": "medium drive / shrink fit on steel parts",
}
COMMON_CODES = ["d9", "e8", "f7", "g6", "h6", "h7", "js6", "k6", "m6", "n6", "p6"]

# Preferred hole-basis fits (IS 2709 / ISO 286-2 / BS 4500A)
# (fit_class, fit_name, hole_code, shaft_code, assembly_note, typical_applications)
PREFERRED_FITS = [
    ("Clearance", "Loose running fit", "H11", "c11",
     "Noticeable clearance; wide commercial tolerances",
     "Exhaust valves in guides, agricultural/construction linkages"),
    ("Clearance", "Free running fit", "H9", "d9",
     "Noticeable clearance; good for thermal expansion & high speeds",
     "Multiple bearing shafts, hydraulic pistons, removable levers, loose pulleys"),
    ("Clearance", "Easy running fit", "H8", "e8",
     "Appreciable clearance for lubricated journal bearings",
     "Electric motor & turbogenerator plain bearings"),
    ("Clearance", "Close running fit", "H8", "f7",
     "Small clearance; accurate location at moderate speeds",
     "Machine tool main bearings, crankshaft/conrod bearings, shaft/clutch sleeves"),
    ("Clearance", "Sliding fit", "H7", "g6",
     "Push fit without noticeable clearance; turns & slides accurately",
     "Push-on gearwheels, clutches, conrod bearings, indicator pistons"),
    ("Clearance", "Location clearance fit", "H7", "h6",
     "Snug fit for stationary parts; freely assembled with lubrication",
     "Gears, tailstock sleeves, adjusting rings, loose bushes"),
    ("Transition", "Transition fit (light keying)", "H7", "k6",
     "Compromise between clearance & interference; tapped with hammer",
     "Pulleys, clutches, gears, flywheels, bearing inner rings (normal load)"),
    ("Transition", "Location transition fit", "H7", "n6",
     "More accurate location; needs press/pressure",
     "Motor shaft armatures, toothed collars on wheels, heavy-duty hubs"),
    ("Interference", "Locational interference fit", "H7", "p6",
     "Rigidity and alignment with accuracy of location; needs press",
     "Split journal bearings, heavy-load bearing seats, pressed bushes"),
    ("Interference", "Medium drive fit", "H7", "s6",
     "Permanent/semi-permanent on steel; press or shrink fit",
     "Clutch hubs, bearing bushes in blocks, bronze collars on cast iron hubs"),
]

# Radial rolling-element bearing shaft fits (solid steel shaft, NSK / ISO Table 6.9)
# (load_condition, d_min, d_max, shaft_code, examples, remarks)
BEARING_FITS = [
    ("Rotating outer ring (easy axial disp.)", 0, 500, "g6",
     "Wheels on stationary axles", "Use g5/h5 where high accuracy is needed"),
    ("Rotating outer ring (axial disp. not needed)", 0, 500, "h6",
     "Tension pulleys, rope sheaves", "General stationary inner-ring seat"),
    ("Rotating inner ring, light load (<0.06C)", 0, 18, "js5",
     "Electrical appliances, small pumps, blowers", "Light or variable loads"),
    ("Rotating inner ring, light load (<0.06C)", 18, 100, "js6",
     "Pumps, blowers, transport vehicles", "Ball & roller bearings"),
    ("Rotating inner ring, light load (<0.06C)", 100, 200, "k6",
     "Precision machinery, machine tools", "Ball & roller bearings"),
    ("Rotating inner ring, normal load (0.06-0.13C)", 0, 18, "js6",
     "Small motors, general bearing applications", "Ball bearings"),
    ("Rotating inner ring, normal load (0.06-0.13C)", 18, 100, "k6",
     "General motors, pumps, gears, turbines", "k5/k6 for ball; up to 40 mm roller"),
    ("Rotating inner ring, normal load (0.06-0.13C)", 100, 140, "m6",
     "Medium/large motors, gears, turbines", "m5/m6 for ball; 40-100 mm roller"),
    ("Rotating inner ring, normal load (0.06-0.13C)", 140, 200, "m6",
     "Large motors, woodworking machines", "n6 for roller bearings 100-140 mm"),
    ("Rotating inner ring, normal load (0.06-0.13C)", 200, 280, "n6",
     "Heavy industrial drives", "p6 for roller bearings 140-280 mm"),
    ("Rotating inner ring, heavy/shock (>0.13C)", 50, 140, "n6",
     "Railway axleboxes, traction motors, crushers", "More than CN internal clearance needed"),
    ("Rotating inner ring, heavy/shock (>0.13C)", 140, 200, "p6",
     "Construction equipment, crushers", "More than CN internal clearance needed"),
    ("Rotating inner ring, heavy/shock (>0.13C)", 200, 500, "r6",
     "Heavy crushers, rolling mills", "More than CN internal clearance needed"),
    ("Axial loads only", 0, 500, "js6",
     "Thrust bearing seats", "Pure axial load"),
]

_CODE = re.compile(r"^(js|[cdefghkmnprs])(\d{1,2})$")
_HOLE_CODE = re.compile(r"^H(\d{1,2})$")


def _range_index(d):
    for i, (over, upto) in enumerate(RANGES):
        if over < d <= upto:
            return i
    raise ValueError("diameter %g mm is outside the 0 - 500 mm range of the tolerance tables" % d)


def parse_code(code):
    """'k6' -> ('k', 6). Raises ValueError for unsupported codes."""
    m = _CODE.match((code or "").strip().replace(" ", ""))
    if not m:
        raise ValueError("'%s' is not a supported shaft tolerance (use c, d, e, f, g, h, js, k, m, n, p, r or s "
                         "with a grade 5 to 11, e.g. h6 or k6)" % code)
    letter, grade = m.group(1), int(m.group(2))
    if grade not in IT:
        raise ValueError("grade IT%d is not supported (use 5 to 11)" % grade)
    return letter, grade


def shaft_limits(d, code):
    """(upper, lower) deviation in mm of tolerance class `code` at diameter d (mm)."""
    letter, grade = parse_code(code)
    i = _range_index(d)
    it = IT[grade][i]
    if letter == "js":
        upper, lower = it / 2.0, -it / 2.0
    else:
        kind, values = FUNDAMENTAL[letter]
        dev = values[i]
        if letter == "k" and grade > 7:
            dev = 0
        if kind == "es":
            upper, lower = dev, dev - it
        else:
            lower, upper = dev, dev + it
    return upper / 1000.0, lower / 1000.0


def format_deviation(value):
    """0.018 -> '+0.018', 0 -> '0', -0.016 -> '-0.016'."""
    if abs(value) < 1e-9:
        return "0"
    return "%+.3f" % value if abs(value * 1000 - round(value * 1000)) < 1e-6 else "%+.4f" % value


def format_limits(d, code):
    upper, lower = shaft_limits(d, code)
    return "%s / %s" % (format_deviation(upper), format_deviation(lower))


def help_rows(d):
    """Rows (code, upper, lower, typical use) for the common classes at diameter d."""
    rows = []
    for code in COMMON_CODES:
        upper, lower = shaft_limits(d, code)
        rows.append((code, upper, lower, USE.get(code, "")))
    return rows


def hole_limits(d, hole_code="H7"):
    """(upper, lower) deviation in mm for basic hole class H5..H11 at diameter d."""
    m = _HOLE_CODE.match((hole_code or "").strip().replace(" ", ""))
    if not m:
        raise ValueError("Unsupported hole code '%s' (use H5..H11)" % hole_code)
    grade = int(m.group(1))
    if grade not in IT:
        raise ValueError("grade IT%d is not supported (use 5 to 11)" % grade)
    i = _range_index(d)
    return IT[grade][i] / 1000.0, 0.0


def fit_clearance(d, hole_code, shaft_code):
    """(min_clearance_mm, max_clearance_mm) for hole_code/shaft_code at diameter d.
    Negative values indicate interference."""
    hu, hl = hole_limits(d, hole_code)
    su, sl = shaft_limits(d, shaft_code)
    return hl - su, hu - sl


def fit_guide_rows(d):
    """Preferred ISO 286 / IS 2709 fit guide rows for diameter d.

    Returns list of dicts with keys:
      fit_class, fit_name, iso_fit, shaft_code, hole_code,
      shaft_upper, shaft_lower, min_clear, max_clear, assembly, applications
    """
    rows = []
    for fcls, fname, hcode, scode, note, apps in PREFERRED_FITS:
        su, sl = shaft_limits(d, scode)
        cmin, cmax = fit_clearance(d, hcode, scode)
        rows.append({
            "fit_class": fcls,
            "fit_name": fname,
            "iso_fit": "%s/%s" % (hcode, scode),
            "hole_code": hcode,
            "shaft_code": scode,
            "shaft_upper": su,
            "shaft_lower": sl,
            "min_clear": cmin,
            "max_clear": cmax,
            "assembly": note,
            "applications": apps,
        })
    return rows


def bearing_fit_rows(d):
    """Recommended rolling-element bearing shaft fits (Table 6.9) matching diameter d."""
    rows = []
    for cond, dmin, dmax, scode, ex, rem in BEARING_FITS:
        if dmin < d <= dmax or (d <= 3 and dmin == 0):
            su, sl = shaft_limits(d, scode)
            rows.append({
                "condition": cond,
                "shaft_code": scode,
                "shaft_upper": su,
                "shaft_lower": sl,
                "examples": ex,
                "remarks": rem,
            })
    return rows
