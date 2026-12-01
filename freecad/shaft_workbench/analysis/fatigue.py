# SPDX-License-Identifier: LGPL-2.1-or-later
"""Strength criteria for shafts under combined bending, torsion and axial load.

Static: distortion energy (von Mises) and maximum shear stress against yield.
Fatigue: Shigley / Budynas "Mechanical Engineering Design" shaft method with the
Marin factors, Neuber notch sensitivity and the DE-Goodman, DE-Gerber, DE-ASME
elliptic and DE-Soderberg criteria (rotating shaft: alternating bending, steady
torque). ASME B106.1M transmission shaft formula for the required diameter.

Stress concentration factors are the first-iteration values of Shigley
(Table 7-1); they are conservative guides and should be refined (for example
with FEM) for critical shafts.
"""

import math
from statistics import NormalDist

KPSI = 6.894757          # MPa per kpsi

# ------------------------------------------------------------ Marin factors
SURFACE = {   # a (MPa), b: ka = a * Sut^b
    "ground": (1.58, -0.085),
    "machined": (4.51, -0.265),
    "cold drawn": (4.51, -0.265),
    "hot rolled": (57.7, -0.718),
    "as forged": (272.0, -0.995),
}


def marin_ka(su, surface="machined"):
    a, b = SURFACE[surface]
    return a * su ** b


def marin_kb(d):
    """Size factor for rotating bending / torsion (d in mm)."""
    if d <= 2.79:
        return 1.0
    if d <= 51.0:
        return 1.24 * d ** -0.107
    if d <= 254.0:
        return 1.51 * d ** -0.157
    return 0.6                      # very large shafts: Shigley suggests 0.6 to 0.75


def marin_kd(temp_c):
    """Temperature factor (Shigley Eq. 6-27, polynomial in degrees F)."""
    t = temp_c * 9.0 / 5.0 + 32.0
    return 0.975 + 0.432e-3 * t - 0.115e-5 * t ** 2 + 0.104e-8 * t ** 3 - 0.595e-12 * t ** 4


def marin_ke(reliability):
    """Reliability factor ke = 1 - 0.08 z (reliability as a fraction, e.g. 0.99)."""
    z = NormalDist().inv_cdf(reliability)
    return 1.0 - 0.08 * z


def endurance_limit(material, d, surface="machined", reliability=0.99, temp_c=20.0, other=1.0):
    """Endurance limit Se (MPa) of the shaft at diameter d, and the factors used."""
    ka = marin_ka(material.su, surface)
    kb = marin_kb(d)
    kc = 1.0                      # combined loading: handled with the von Mises equivalent
    kd = marin_kd(temp_c)
    ke = marin_ke(reliability)
    se = ka * kb * kc * kd * ke * other * material.se_prime()
    return se, {"ka": ka, "kb": kb, "kc": kc, "kd": kd, "ke": ke, "kf": other,
                "se_prime": material.se_prime()}


# ------------------------------------------------- stress concentration
def neuber_q(r, su, torsion=False):
    """Notch sensitivity from Neuber's constant (Shigley Eq. 6-35): r in mm, Su in MPa."""
    s = su / KPSI
    if torsion:
        sqrt_a = 0.190 - 2.51e-3 * s + 1.35e-5 * s ** 2 - 2.67e-8 * s ** 3
    else:
        sqrt_a = 0.246 - 3.08e-3 * s + 1.51e-5 * s ** 2 - 2.67e-8 * s ** 3
    sqrt_a = max(sqrt_a, 0.0)                          # sqrt(inch)
    r_in = max(r, 1e-6) / 25.4
    return 1.0 / (1.0 + sqrt_a / math.sqrt(r_in))


def kt_shoulder(r, d_small):
    """First-iteration Kt for a shoulder fillet: (bending, torsion, axial).
    Sharp (r/d = 0.02) -> 2.7, 2.2, 3.0; well rounded (r/d = 0.1) -> 1.7, 1.5, 1.9
    (interpolated in log(r/d); values beyond the range are held)."""
    sharp = (2.7, 2.2, 3.0)
    round_ = (1.7, 1.5, 1.9)
    ratio = max(r, 0.0) / d_small
    if ratio <= 0.02:
        return sharp
    if ratio >= 0.1:
        return round_
    t = (math.log(ratio) - math.log(0.02)) / (math.log(0.1) - math.log(0.02))
    return tuple(a + t * (b - a) for a, b in zip(sharp, round_))


KT_KEYWAY = {"end mill": (2.14, 3.0, 2.14), "sled runner": (1.7, 3.0, 1.7)}   # bending, torsion, axial
KT_THREAD = (2.8, 2.8, 2.8)         # cut thread, conservative first-iteration value
KT_GROOVE = (2.5, 1.9, 2.5)         # DIN 471 circlip / snap-ring groove
KT_SPLINE = (1.8, 2.2, 1.8)         # DIN 5480 involute spline (much milder than keyway)
KT_CROSS_HOLE = (2.4, 2.0, 2.4)     # transverse pin / bolt hole perpendicular to axis
KT_NONE = (1.0, 1.0, 1.0)


def fatigue_concentration(kt, r, su):
    """Kf = 1 + q (Kt - 1) for bending, torsion and axial given the notch radius r (mm)."""
    kb_, kt_, ka_ = kt
    qb = neuber_q(r, su)
    qt = neuber_q(r, su, torsion=True)
    return (1 + qb * (kb_ - 1), 1 + qt * (kt_ - 1), 1 + qb * (ka_ - 1))


# ------------------------------------------------------------ stresses
def nominal_stresses(section, moment, torque, axial):
    """Nominal bending, shear and axial stress (MPa) of a hollow or solid round section."""
    sig_b = moment / section.zmod
    tau = abs(torque) / section.zpol
    sig_a = axial / section.area
    return sig_b, tau, sig_a


def von_mises(sig, tau):
    return math.sqrt(sig ** 2 + 3.0 * tau ** 2)


def static_factors(material, sig_b, tau, sig_a):
    """Safety factors against yielding (distortion energy and maximum shear)."""
    sig_max = abs(sig_b) + abs(sig_a)       # worst fibre: bending plus axial stress
    vm = von_mises(sig_max, tau)
    tau_max = math.sqrt((sig_max / 2.0) ** 2 + tau ** 2)
    return {
        "sigma_vm": vm, "tau_max": tau_max,
        "n_yield_de": material.sy / vm if vm > 0 else float("inf"),
        "n_yield_mss": 0.5 * material.sy / tau_max if tau_max > 0 else float("inf"),
        "n_ultimate": material.su / vm if vm > 0 else float("inf"),
    }


def fatigue_factors(material, se, sig_a_alt, tau_m, sig_m_axial, tau_alt=0.0):
    """Safety factors for fully reversed bending (alternating) with steady torsion
    and axial stress. All stresses include the fatigue concentration factors.

    Returns the von Mises alternating and mean stresses and the safety factors from
    the DE-Goodman, DE-Gerber, DE-ASME elliptic and DE-Soderberg criteria."""
    sa = math.sqrt(sig_a_alt ** 2 + 3.0 * tau_alt ** 2)
    sm = math.sqrt(sig_m_axial ** 2 + 3.0 * tau_m ** 2)
    su, sy = material.su, material.sy
    inf = float("inf")

    def inv(x):
        return 1.0 / x if x > 0 else inf

    n_goodman = inv(sa / se + sm / su)
    n_soderberg = inv(sa / se + sm / sy)
    n_asme = inv(math.sqrt((sa / se) ** 2 + (sm / sy) ** 2))
    if sa <= 0:
        n_gerber = inf
    elif sm <= 0:
        n_gerber = se / sa
    else:
        n_gerber = 0.5 * (su / sm) ** 2 * (sa / se) * (
            -1.0 + math.sqrt(1.0 + (2.0 * sm * se / (su * sa)) ** 2))
    n_langer = inv((sa + sm) / sy)           # first-cycle yielding check
    return {"sigma_a": sa, "sigma_m": sm, "n_goodman": n_goodman, "n_gerber": n_gerber,
            "n_asme": n_asme, "n_soderberg": n_soderberg, "n_langer": n_langer}


# ------------------------------------------------------ ASME code sizing
def asme_allowable_shear(material, keyway=False):
    """ASME B106.1M allowable shear stress: smaller of 0.30 Sy and 0.18 Su (MPa);
    reduced by 25 % when the shaft has a keyway."""
    tau = min(0.30 * material.sy, 0.18 * material.su)
    return tau * (0.75 if keyway else 1.0)


def asme_required_diameter(material, moment, torque, km=1.5, kt=1.0, keyway=False, di_ratio=0.0):
    """Solid or hollow shaft diameter needed by the ASME code formula
        d^3 (1 - k^4) = 16 / (pi tau_allow) * sqrt((Km M)^2 + (Kt T)^2)
    (M, T in N.mm; k = inner/outer diameter ratio). Returns mm."""
    tau = asme_allowable_shear(material, keyway)
    rhs = 16.0 / (math.pi * tau) * math.sqrt((km * moment) ** 2 + (kt * abs(torque)) ** 2)
    return (rhs / (1.0 - di_ratio ** 4)) ** (1.0 / 3.0)
