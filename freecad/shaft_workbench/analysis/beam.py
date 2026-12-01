# SPDX-License-Identifier: LGPL-2.1-or-later
"""Finite-element beam model of a stepped shaft (Euler-Bernoulli beam elements).

Bending is solved in two planes (y and z) with the same stiffness matrix. The
shaft axis is x. Supports are points; a support may be 'pin' (no lateral
movement), 'fixed' (no movement, no rotation) or a spring (stiffness in N/mm).

Spec keys used here (all lengths mm, forces N, torque N.mm):
  sections   list of {"x0","x1","d","di"}  outer and inner diameter along the shaft
  supports   list of {"x","kind","stiffness","axial"}
  loads      list of {"x","fy","fz","fx"}
  torques    list of {"x","torque"}   applied torque about the axis (signed)
  masses     list of {"x","m"}        point masses, kg (also loaded by their weight)
  density, e_mod   from the material (kg/m3, MPa)
  orientation  "horizontal" (gravity along -y) or "vertical" (gravity along the shaft)
  gravity      True/False: include the self-weight and the weight of point masses
"""

import math

import numpy as np

G = 9806.65          # mm/s2


class Section:
    """Outer / inner diameter of the shaft at a position."""

    def __init__(self, d, di=0.0):
        self.d = d
        self.di = di

    @property
    def area(self):
        return math.pi / 4.0 * (self.d ** 2 - self.di ** 2)

    @property
    def inertia(self):
        return math.pi / 64.0 * (self.d ** 4 - self.di ** 4)

    @property
    def zmod(self):
        return self.inertia / (self.d / 2.0)

    @property
    def zpol(self):
        return math.pi / 16.0 * (self.d ** 4 - self.di ** 4) / self.d


def section_at(spec, x):
    """Section at position x (the section whose range contains x)."""
    for s in spec["sections"]:
        if s["x0"] - 1e-9 <= x <= s["x1"] + 1e-9:
            return Section(s["d"], s.get("di", 0.0))
    raise ValueError("position %g mm is outside the shaft" % x)


def station_positions(spec, max_len=25.0):
    """All positions that must be nodes: section limits, supports, loads, masses,
    plus extra nodes so that no element is longer than max_len."""
    pts = set()
    for s in spec["sections"]:
        pts.update((s["x0"], s["x1"]))
    for key in ("supports", "loads", "torques", "masses"):
        for item in spec.get(key, []):
            pts.add(item["x"])
    pts = sorted(round(p, 6) for p in pts)
    out = [pts[0]]
    for p in pts[1:]:
        gap = p - out[-1]
        if gap <= 1e-9:
            continue
        n = max(1, int(math.ceil(gap / max_len - 1e-9)))
        for k in range(1, n + 1):
            out.append(out[-1] + gap / n if k < n else p)
    return out


def _elem_stiffness(ei, length):
    L = length
    return ei / L ** 3 * np.array([
        [12, 6 * L, -12, 6 * L],
        [6 * L, 4 * L ** 2, -6 * L, 2 * L ** 2],
        [-12, -6 * L, 12, -6 * L],
        [6 * L, 2 * L ** 2, -6 * L, 4 * L ** 2]])


def _elem_mass(rho_a, length):
    L = length
    return rho_a * L / 420.0 * np.array([
        [156, 22 * L, 54, -13 * L],
        [22 * L, 4 * L ** 2, 13 * L, -3 * L ** 2],
        [54, 13 * L, 156, -22 * L],
        [-13 * L, -3 * L ** 2, -22 * L, 4 * L ** 2]])


class BeamResult:
    """Everything the strength checks need, evaluated at the stations."""

    def __init__(self):
        self.x = None
        self.moment = None        # resultant bending moment, N.mm
        self.shear = None         # resultant shear force, N
        self.torque = None        # transmitted torque, N.mm (signed)
        self.axial = None         # axial force, N (tension positive)
        self.defl = None          # resultant lateral deflection, mm
        self.slope = None         # resultant slope, rad
        self.reactions = []       # per support: dict(x, ry, rz, r)
        self.sections = None      # per station: Section used for the stresses
        self.warnings = []

    def at(self, name, x):
        return float(np.interp(x, self.x, getattr(self, name)))


def solve(spec, max_len=25.0):
    """Solve the static problem. Returns a BeamResult."""
    xs = station_positions(spec, max_len)
    n = len(xs)
    nd = 2 * n
    rho = spec["density"] * 1e-12          # kg/m3 -> tonne/mm3
    e_mod = spec["e_mod"]
    gravity = spec.get("gravity", True)
    horizontal = spec.get("orientation", "horizontal") == "horizontal"

    K = np.zeros((nd, nd))
    Fy = np.zeros(nd)
    Fz = np.zeros(nd)
    elems = []          # (i, length, K_e, fe_y)
    for i in range(n - 1):
        L = xs[i + 1] - xs[i]
        sec = section_at(spec, 0.5 * (xs[i] + xs[i + 1]))
        ke = _elem_stiffness(e_mod * sec.inertia, L)
        q = rho * sec.area * G if (gravity and horizontal) else 0.0     # N/mm, acts along -y
        fe = np.array([-q * L / 2, -q * L ** 2 / 12, -q * L / 2, q * L ** 2 / 12])
        dofs = slice(2 * i, 2 * i + 4)
        K[dofs, dofs] += ke
        Fy[dofs] += fe
        elems.append((i, L, ke, fe, sec))

    def node(x):
        return int(np.argmin([abs(v - x) for v in xs]))

    for ld in spec.get("loads", []):
        i = node(ld["x"])
        Fy[2 * i] += ld.get("fy", 0.0)
        Fz[2 * i] += ld.get("fz", 0.0)
    if gravity and horizontal:
        for ms in spec.get("masses", []):
            Fy[2 * node(ms["x"])] += -ms["m"] * G * 1e-3          # weight in N (kg -> tonne)

    # supports
    constrained = []
    for sp in spec["supports"]:
        i = node(sp["x"])
        kind = sp.get("kind", "pin")
        stiff = sp.get("stiffness")
        if stiff:
            K[2 * i, 2 * i] += stiff
        else:
            constrained.append(2 * i)
        if kind == "fixed":
            constrained.append(2 * i + 1)
    constrained = sorted(set(constrained))
    free = [d for d in range(nd) if d not in constrained]
    if len(constrained) < 2 and not any(s.get("stiffness") for s in spec["supports"]):
        raise ValueError("The shaft needs at least two bearings (or one fixed support).")

    uy = np.zeros(nd)
    uz = np.zeros(nd)
    Kff = K[np.ix_(free, free)]
    try:
        uy[free] = np.linalg.solve(Kff, Fy[free])
        uz[free] = np.linalg.solve(Kff, Fz[free])
    except np.linalg.LinAlgError:
        raise ValueError("The supports do not hold the shaft: check the bearing positions.")
    if np.linalg.cond(Kff) > 1e16:
        raise ValueError("The supports do not hold the shaft: check the bearing positions.")

    res = BeamResult()
    res.x = np.array(xs)
    mom, shear = np.zeros(n), np.zeros(n)
    secs = [None] * n
    ry = K @ uy - Fy
    rz = K @ uz - Fz
    for sp in spec["supports"]:
        i = node(sp["x"])
        # force that the support exerts on the shaft (K u - F at the supported dof)
        if sp.get("stiffness"):
            fy_r, fz_r = -sp["stiffness"] * uy[2 * i], -sp["stiffness"] * uz[2 * i]
        else:
            fy_r, fz_r = float(ry[2 * i]), float(rz[2 * i])
        res.reactions.append({"x": xs[i], "ry": float(fy_r), "rz": float(fz_r)})
    for r in res.reactions:
        r["r"] = math.hypot(r["ry"], r["rz"])

    # internal forces from the element end forces
    def end_forces(i, u, F):
        dofs = slice(2 * i, 2 * i + 4)
        _, L, ke, fe, sec = elems[i]
        return ke @ u[dofs] - fe

    for i in range(n):
        if i == 0:
            e = 0
            fy_, fz_ = end_forces(0, uy, Fy), end_forces(0, uz, Fz)
            m = math.hypot(fy_[1], fz_[1]); v = math.hypot(fy_[0], fz_[0])
        else:
            e = i - 1
            fy_, fz_ = end_forces(e, uy, Fy), end_forces(e, uz, Fz)
            m = math.hypot(fy_[3], fz_[3]); v = math.hypot(fy_[2], fz_[2])
        mom[i], shear[i] = m, v
    res.moment, res.shear = mom, shear
    res.defl = np.hypot(uy[0::2], uz[0::2])
    res.slope = np.hypot(uy[1::2], uz[1::2])

    # section used for the stresses at each station: the weaker adjacent element
    for i in range(n):
        cands = []
        if i > 0:
            cands.append(elems[i - 1][4])
        if i < n - 1:
            cands.append(elems[i][4])
        secs[i] = min(cands, key=lambda s: s.inertia / s.d)
    res.sections = secs

    # torque: internal torque from the applied torques (left free body)
    tq = spec.get("torques", [])
    total = sum(t["torque"] for t in tq)
    scale = max([abs(t["torque"]) for t in tq] or [1.0])
    if abs(total) > 1e-6 * scale:
        res.warnings.append("The applied torques do not add up to zero (difference %.1f N.m); "
                            "the unbalanced part is ignored." % (total / 1000.0))
    T = np.zeros(n)
    for i, x in enumerate(xs):
        left = -sum(t["torque"] for t in tq if t["x"] < x - 1e-6)
        right = -sum(t["torque"] for t in tq if t["x"] <= x + 1e-6)
        T[i] = left if abs(left) >= abs(right) else right
    res.torque = T

    # axial force
    N = np.zeros(n)
    thrust = next((s for s in spec["supports"] if s.get("axial")), None)
    axial_loads = [(ld["x"], ld.get("fx", 0.0)) for ld in spec.get("loads", []) if ld.get("fx")]
    if gravity and not horizontal:
        # vertical shaft: x points downwards, so weights act in +x (a hanging weight pulls
        # the shaft below the thrust bearing in tension)
        for (i, L, ke, fe, sec) in elems:
            axial_loads.append((0.5 * (xs[i] + xs[i + 1]), rho * sec.area * G * L))
        for ms in spec.get("masses", []):
            axial_loads.append((ms["x"], ms["m"] * G * 1e-3))
    if thrust is not None:
        xt = thrust["x"]
        for i, x in enumerate(xs):
            if x >= xt:
                N[i] = sum(f for (xl, f) in axial_loads if xl > x + 1e-6)
            else:
                N[i] = -sum(f for (xl, f) in axial_loads if xl < x - 1e-6)
    res.axial = N
    return res


def critical_speeds(spec, count=3, max_len=25.0):
    """First lateral critical speeds in rpm (no gyroscopic effect, rigid supports)."""
    xs = station_positions(spec, max_len)
    n = len(xs)
    nd = 2 * n
    rho = spec["density"] * 1e-12
    e_mod = spec["e_mod"]
    K = np.zeros((nd, nd))
    M = np.zeros((nd, nd))
    for i in range(n - 1):
        L = xs[i + 1] - xs[i]
        sec = section_at(spec, 0.5 * (xs[i] + xs[i + 1]))
        dofs = slice(2 * i, 2 * i + 4)
        K[dofs, dofs] += _elem_stiffness(e_mod * sec.inertia, L)
        M[dofs, dofs] += _elem_mass(rho * sec.area, L)
    for ms in spec.get("masses", []):
        i = int(np.argmin([abs(v - ms["x"]) for v in xs]))
        M[2 * i, 2 * i] += ms["m"] * 1e-3          # kg -> tonne
    constrained = []
    for sp in spec["supports"]:
        i = int(np.argmin([abs(v - sp["x"]) for v in xs]))
        if sp.get("stiffness"):
            K[2 * i, 2 * i] += sp["stiffness"]
        else:
            constrained.append(2 * i)
        if sp.get("kind") == "fixed":
            constrained.append(2 * i + 1)
    free = [d for d in range(nd) if d not in set(constrained)]
    Kff, Mff = K[np.ix_(free, free)], M[np.ix_(free, free)]
    try:
        from scipy.linalg import eigh
        w2 = eigh(Kff, Mff, eigvals_only=True)
    except ImportError:          # numpy only (less accurate for very light shafts)
        L_ = np.linalg.cholesky(Mff)
        Li = np.linalg.inv(L_)
        w2 = np.linalg.eigvalsh(Li @ Kff @ Li.T)
    w2 = np.sort(w2[w2 > 1e-6])[:count]
    return [math.sqrt(v) * 60.0 / (2.0 * math.pi) for v in w2]
