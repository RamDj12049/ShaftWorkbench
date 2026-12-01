# SPDX-License-Identifier: LGPL-2.1-or-later
"""Standard tables and simple rules (pure Python, no FreeCAD needed).

IMPORTANT - to be verified:
  * The keyway table below holds the values of ISO 773 / DIN 6885-1
    (parallel keys). Indian Standard IS 2048 is believed to follow the same
    sizes, but this has NOT yet been checked against the IS document.
  * Metric threads use ISO 261 coarse pitches (the basis of IS 4218).
  * UNC / UNF pitches follow ASME B1.1 for the common fractional sizes.
"""

import math

# ISO metric coarse pitch: nominal diameter (mm) -> pitch (mm)
ISO_COARSE_PITCH = {
    3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2.0,
    16: 2.0, 18: 2.5, 20: 2.5, 22: 2.5, 24: 3.0, 27: 3.0, 30: 3.5, 33: 3.5,
    36: 4.0, 39: 4.0, 42: 4.5, 45: 4.5, 48: 5.0, 52: 5.0, 56: 5.5, 60: 5.5,
    64: 6.0, 68: 6.0,
}

# Unified threads: (nominal diameter in inches, threads per inch)
UNC_TABLE = [
    (0.25, 20), (0.3125, 18), (0.375, 16), (0.4375, 14), (0.5, 13),
    (0.5625, 12), (0.625, 11), (0.75, 10), (0.875, 9), (1.0, 8),
    (1.125, 7), (1.25, 7), (1.375, 6), (1.5, 6), (1.75, 5), (2.0, 4.5),
    (2.25, 4.5), (2.5, 4), (2.75, 4), (3.0, 4), (3.25, 4), (3.5, 4),
    (3.75, 4), (4.0, 4),
]
UNF_TABLE = [
    (0.25, 28), (0.3125, 24), (0.375, 24), (0.4375, 20), (0.5, 20),
    (0.5625, 18), (0.625, 18), (0.75, 16), (0.875, 14), (1.0, 12),
    (1.125, 12), (1.25, 12), (1.375, 12), (1.5, 12),
]
UN_CONSTANT_TPI = (4, 6, 8, 12, 16, 20, 28, 32)  # other pitches are called UNS

THREAD_SERIES = ["M", "UNC", "UNF", "UN"]

# Parallel keys: (shaft diameter over, up to and including, width b,
#                 height h, depth in the shaft t1)   all in mm
KEYWAY_TABLE = [
    (6, 8, 2, 2, 1.2),
    (8, 10, 3, 3, 1.8),
    (10, 12, 4, 4, 2.5),
    (12, 17, 5, 5, 3.0),
    (17, 22, 6, 6, 3.5),
    (22, 30, 8, 7, 4.0),
    (30, 38, 10, 8, 5.0),
    (38, 44, 12, 8, 5.0),
    (44, 50, 14, 9, 5.5),
    (50, 58, 16, 10, 6.0),
    (58, 65, 18, 11, 7.0),
    (65, 75, 20, 12, 7.5),
    (75, 85, 22, 14, 9.0),
    (85, 95, 25, 14, 9.0),
    (95, 110, 28, 16, 10.0),
    (110, 130, 32, 18, 11.0),
    (130, 150, 36, 20, 12.0),
    (150, 170, 40, 22, 13.0),
    (170, 200, 45, 25, 15.0),
    (200, 230, 50, 28, 17.0),
    (230, 260, 56, 32, 20.0),
    (260, 290, 63, 32, 20.0),
    (290, 330, 70, 36, 22.0),
    (330, 380, 80, 40, 25.0),
    (380, 440, 90, 45, 28.0),
    (440, 500, 100, 50, 31.0),
]


# ---------------------------------------------------------------- threads
def coarse_pitch(diameter):
    """Coarse pitch for a standard metric size, or None if not a standard size."""
    nominal = round(diameter)
    if abs(diameter - nominal) > 1e-6:
        return None
    return ISO_COARSE_PITCH.get(int(nominal))


def un_tpi(series, diameter_mm):
    """Standard threads per inch for UNC / UNF at this diameter, or None."""
    table = UNC_TABLE if series == "UNC" else UNF_TABLE
    for inches, tpi in table:
        if abs(inches * 25.4 - diameter_mm) <= 0.06:
            return tpi
    return None


def inch_label(diameter_mm):
    """Diameter in inches as a fraction when possible: 38.1 -> '1 1/2'."""
    inches = diameter_mm / 25.4
    n64 = int(round(inches * 64))
    if abs(inches - n64 / 64.0) > 0.0015:
        return "%.3f" % inches
    whole, rem = divmod(n64, 64)
    if rem == 0:
        return "%d" % whole
    g = math.gcd(rem, 64)
    frac = "%d/%d" % (rem // g, 64 // g)
    return frac if whole == 0 else "%d %s" % (whole, frac)


def pitch_to_input(series, pitch_mm):
    """Stored pitch (mm) -> number typed by the user (mm for M, TPI for UN*)."""
    if pitch_mm <= 0:
        return 0.0
    return pitch_mm if series == "M" else round(25.4 / pitch_mm, 4)


def input_to_pitch(series, value):
    """Number typed by the user (mm for M, TPI for UN*) -> pitch in mm."""
    if value <= 0:
        return 0.0
    return value if series == "M" else 25.4 / value


def resolve_thread(series, d, pitch_input=0.0, cls="", internal=False):
    """Describe a thread on a diameter d (mm, the nominal/major diameter).

    series       'M', 'UNC', 'UNF' or 'UN'
    pitch_input  pitch in mm for 'M', threads per inch for 'UN'; 0 = automatic
    cls          tolerance class text; '' = default, 'none' = leave out
    Returns a dict: label, pitch (mm), major, minor, stress (all mm).
    Raises ValueError when the thread cannot be defined.
    """
    if d <= 0:
        raise ValueError("diameter must be positive")
    if series == "M":
        pitch = pitch_input if pitch_input > 0 else coarse_pitch(d)
        if pitch is None:
            raise ValueError("%g mm is not a standard metric size - enter the pitch" % d)
        label = "M%gx%g" % (d, pitch)
        default_class = ""
        stress_k = 0.9382
    elif series in ("UNC", "UNF"):
        if pitch_input > 0:
            raise ValueError(
                "%s uses the standard pitch - leave it 'auto' or choose UN" % series)
        tpi = un_tpi(series, d)
        if tpi is None:
            raise ValueError(
                "%g mm (%s in) is not a standard %s size - choose UN and enter the "
                "threads per inch" % (d, inch_label(d), series))
        pitch = 25.4 / tpi
        label = '%s"-%g %s' % (inch_label(d), tpi, series)
        default_class = "2B" if internal else "2A"
        stress_k = 0.9743
    elif series == "UN":
        if pitch_input <= 0:
            raise ValueError("enter the threads per inch (TPI)")
        tpi = pitch_input
        pitch = 25.4 / tpi
        name = "UN" if tpi in UN_CONSTANT_TPI else "UNS"
        label = '%s"-%g %s' % (inch_label(d), tpi, name)
        default_class = "2B" if internal else "2A"
        stress_k = 0.9743
    else:
        raise ValueError("unknown thread series %r" % (series,))

    if pitch >= d / 2.0:
        raise ValueError("pitch is too large for a %g mm diameter" % d)
    cls = (cls or "").strip()
    if cls == "" or cls.lower() == "auto":
        cls = default_class
    if cls and cls.lower() != "none":
        label += "-" + cls
    minor_k = 1.082532 if internal else 1.22687
    return {
        "label": label,
        "pitch": pitch,
        "major": d,
        "minor": d - minor_k * pitch,
        "stress": d - stress_k * pitch,
    }


# ----------------------------------------------------------------- keyways
def keyway_standard(diameter):
    """(b, h, t1) for a shaft diameter, or None if outside the table."""
    for over, upto, b, h, t1 in KEYWAY_TABLE:
        if over < diameter <= upto:
            return (b, h, t1)
    return None


def run_length(diameters, lengths, step):
    """Length from the left end of `step` (1-based) to the end of the run of
    consecutive steps that have the same diameter."""
    i = step - 1
    total = lengths[i]
    j = i + 1
    while j < len(diameters) and abs(diameters[j] - diameters[i]) < 1e-9:
        total += lengths[j]
        j += 1
    return total


def resolve_keyway(d, step_length, width=0.0, depth=0.0, length=0.0,
                   offset=-1.0, ends=0, run=None):
    """Turn a keyway request into real numbers.

    width, depth, length: 0 means "automatic".
    offset: distance from the left end of the step; negative means "centred".
    ends: 0 = both ends rounded, 1 = open at the left end of the step,
          2 = open at the right end.
    run:  length available if the keyway is longer than the step and the
          following steps have the same diameter.
    Returns (b, t, key_length, start, room). Raises ValueError when impossible.
    """
    std = keyway_standard(d)
    b = width if width > 0 else None
    t = depth if depth > 0 else None
    if b is None or t is None:
        if std is None:
            raise ValueError(
                "no standard keyway for a %g mm diameter - enter width and depth" % d
            )
        if b is None:
            b = float(std[0])
        if t is None:
            t = float(std[2])
    if b >= d or t >= d / 2.0:
        raise ValueError("keyway is too large for the shaft diameter")

    room = run if (run is not None and length > step_length) else step_length
    if room < b:
        raise ValueError("the step is shorter than the keyway width")
    if length > room + 1e-9:
        raise ValueError(
            "keyway length %g is more than the %g mm available on this step"
            % (length, room))
    key_length = length if length > 0 else min(1.25 * d, 0.8 * room)
    key_length = min(max(key_length, b), room)

    if ends == 1:
        start = 0.0
    elif ends == 2:
        start = room - key_length
    elif offset < 0:
        start = (room - key_length) / 2.0
    else:
        start = min(offset, room - key_length)
    return b, t, key_length, start, room


# ------------------------------------------------------------------- holes
def hole_cone_length(dia, tip_angle):
    """Length of the conical drill point (0 for a flat bottom)."""
    if tip_angle <= 0:
        return 0.0
    return (dia / 2.0) / math.tan(math.radians(tip_angle / 2.0))


def check_hole(diameters, lengths, end, dia, depth, tip_angle=0.0, min_wall=0.5):
    """Check an axial hole. end: 0 = left end, 1 = right end.
    Raises ValueError if it does not fit in the shaft."""
    if dia <= 0 or depth <= 0:
        raise ValueError("diameter and depth must be positive")
    total = sum(lengths)
    if depth + hole_cone_length(dia, tip_angle) > total + 1e-9:
        raise ValueError("the hole is longer than the shaft")
    n = len(diameters)
    order = range(n) if end == 0 else range(n - 1, -1, -1)
    pos = 0.0
    for i in order:
        if pos >= depth - 1e-9:
            break
        wall = (diameters[i] - dia) / 2.0
        if wall < min_wall:
            raise ValueError(
                "hole is too big for step %d (wall would be %.2f mm, minimum %g mm)"
                % (i + 1, wall, min_wall))
        pos += lengths[i]


def hole_profile(end, total, dia, depth, tip_angle=0.0, overshoot=1.0):
    """Closed half-outline (x, y) to revolve around the X axis to make the
    material to remove for one axial hole."""
    r = dia / 2.0
    cone = hole_cone_length(dia, tip_angle)
    if end == 0:
        pts = [(-overshoot, 0.0), (-overshoot, r), (depth, r), (depth + cone, 0.0)]
    else:
        pts = [(total + overshoot, 0.0), (total + overshoot, r),
               (total - depth, r), (total - depth - cone, 0.0)]
    return pts


# ------------------------------------------------------------------ grooves (DIN 471)
# (d_min, d_max, width_m, depth_t) in mm
DIN471_TABLE = [
    (3, 12, 1.1, 0.25),
    (12, 20, 1.1, 0.5),
    (20, 30, 1.3, 0.7),
    (30, 42, 1.6, 0.9),
    (42, 55, 1.85, 1.1),
    (55, 75, 2.15, 1.3),
    (75, 100, 2.65, 1.5),
    (100, 140, 3.15, 1.75),
    (140, 200, 4.15, 2.0),
    (200, 500, 5.15, 2.5),
]


def resolve_circlip_groove(d, step_len, width=0.0, depth=0.0, offset=-1.0):
    """Resolve DIN 471 circlip groove (width, depth, offset_from_left) in mm."""
    if d <= 0 or step_len <= 0:
        raise ValueError("step diameter and length must be positive")
    w_std, t_std = 2.15, 1.3
    for d0, d1, wm, tm in DIN471_TABLE:
        if d0 <= d < d1:
            w_std, t_std = wm, tm
            break
    w = width if width > 0 else w_std
    t = depth if depth > 0 else t_std
    if t >= d / 2.0 - 0.5:
        raise ValueError("groove depth (%g mm) is too large for shaft diameter %g mm" % (t, d))
    off = (step_len - w) / 2.0 if offset < 0 else offset
    if off < 0 or off + w > step_len + 1e-9:
        raise ValueError("groove (%.1f..%.1f mm) does not fit in step length %g mm" % (off, off + w, step_len))
    return w, t, off


# ------------------------------------------------------------------ splines (DIN 5480)
def resolve_din5480_spline(d, step_len, spec="", length=0.0, offset=-1.0):
    """Resolve DIN 5480 involute spline (W d x m x z).

    If spec is empty/'auto', selects standard module m for shaft diameter d and computes
    tooth count z = round(d / m) - 2.
    """
    if d < 6 or step_len <= 0:
        raise ValueError("spline requires diameter >= 6 mm and positive step length")
    spec = (spec or "").strip()
    if spec and spec.lower() != "auto":
        # Parse e.g. "W30x2x14" or "30x2x14"
        import re as _re
        m_re = _re.match(r"^[WN]?(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)x(\d+)$", spec.replace(" ", ""), _re.I)
        if not m_re:
            raise ValueError("spline spec '%s' must look like W30x2x14 (or 'auto')" % spec)
        d_nom = float(m_re.group(1))
        mod = float(m_re.group(2))
        teeth = int(m_re.group(3))
        label = "DIN 5480 W%gx%gx%d" % (d_nom, mod, teeth)
    else:
        for d_lim, mod in ((16, 0.8), (28, 1.25), (45, 2.0), (75, 2.5), (120, 3.0), (200, 4.0), (500, 5.0)):
            if d <= d_lim:
                break
        teeth = max(6, int(round(d / mod)) - 2)
        d_nom = d
        label = "DIN 5480 W%gx%gx%d" % (d_nom, mod, teeth)
    d_root = max(d_nom - 1.2 * mod, 1.0)
    spl_len = length if length > 0 else min(step_len, max(1.2 * d, 10.0))
    if spl_len > step_len + 1e-9:
        raise ValueError("spline length (%g mm) exceeds step length (%g mm)" % (spl_len, step_len))
    off = (step_len - spl_len) / 2.0 if offset < 0 else offset
    if off < 0 or off + spl_len > step_len + 1e-9:
        raise ValueError("spline (%.1f..%.1f mm) does not fit in step length %g mm" % (off, off + spl_len, step_len))
    return {
        "spec": label, "module": mod, "teeth": teeth,
        "d_tip": d_nom, "d_root": d_root,
        "length": spl_len, "offset": off,
    }


# ------------------------------------------------------------------ cross-holes (transverse)
def resolve_cross_hole(d, step_len, dia, offset=-1.0, angle=0.0, through=True, depth=0.0):
    """Resolve a transverse (perpendicular to shaft axis) hole for locking pins/bolts."""
    if d <= 0 or step_len <= 0:
        raise ValueError("step diameter and length must be positive")
    if dia <= 0:
        raise ValueError("cross-hole diameter must be positive")
    if dia >= 0.7 * d:
        raise ValueError("cross-hole diameter (%g mm) is too large for shaft diameter %g mm" % (dia, d))
    off = step_len / 2.0 if offset < 0 else offset
    if off - dia / 2.0 < -1e-9 or off + dia / 2.0 > step_len + 1e-9:
        raise ValueError("cross-hole (centre %g, dia %g mm) does not fit in step length %g mm" % (off, dia, step_len))
    dep = d if through or depth <= 0 else min(depth, d)
    return {"dia": dia, "offset": off, "angle": angle, "through": bool(through), "depth": dep}
