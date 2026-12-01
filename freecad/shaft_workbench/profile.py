# SPDX-License-Identifier: LGPL-2.1-or-later
"""Outline of the shaft (pure Python, no FreeCAD needed).

The outline is the upper half of the shaft side view, closed along the axis.
It is returned as a list of segments starting at (0, 0):
    ("L", (x, y))              straight line to (x, y)
    ("A", (xm, ym), (x, y))    circular arc through (xm, ym) ending at (x, y)
"""

import math

_S = math.sqrt(0.5)
_EPS = 1e-9


def build_profile(steps):
    """steps: list of (diameter, length, fillet) or (d_start, d_end, length, fillet).

    Returns (segments, notes). 'notes' lists fillets that were reduced/ignored.
    """
    segments = []
    notes = []
    cur = [0.0, 0.0]

    def line(p):
        if math.hypot(p[0] - cur[0], p[1] - cur[1]) > _EPS:
            segments.append(("L", (p[0], p[1])))
            cur[0], cur[1] = p

    def arc(mid, end):
        segments.append(("A", (mid[0], mid[1]), (end[0], end[1])))
        cur[0], cur[1] = end

    norm = []
    for st in steps:
        if len(st) == 3:
            d1, length, f = st
            d2 = d1
        else:
            d1, d2, length, f = st
        norm.append((d1, d2 if d2 and d2 > 0 else d1, length, f))

    r_prev = norm[0][0] / 2.0
    prev_len = norm[0][2]
    line((0.0, r_prev))
    x = 0.0
    used_left = 0.0  # room on the previous step's top taken by its own fillet

    for i, (d1, d2, length, f) in enumerate(norm):
        r1 = d1 / 2.0
        r2 = d2 / 2.0
        if i == 0:
            if f > 0:
                notes.append("Step 1: fillet ignored (no shoulder at the shaft end).")
        else:
            f_eff = 0.0
            if f > 0 and abs(r1 - r_prev) <= _EPS:
                notes.append(
                    "Step %d: fillet ignored (same diameter as step %d)." % (i + 1, i)
                )
            elif f > 0:
                height = abs(r1 - r_prev)
                room = (prev_len - used_left) if r1 > r_prev else length
                f_eff = max(0.0, min(f, height, room))
                if f_eff < f - _EPS:
                    notes.append(
                        "Step %d: fillet reduced from %g to %g mm (not enough room)."
                        % (i + 1, f, f_eff)
                    )

            if r1 > r_prev + _EPS:  # step up: inside corner on the smaller step
                if f_eff > 0:
                    line((x - f_eff, r_prev))
                    arc((x - f_eff + f_eff * _S, r_prev + f_eff - f_eff * _S),
                        (x, r_prev + f_eff))
                else:
                    line((x, r_prev))
                line((x, r1))
                used_left = 0.0
            elif r1 < r_prev - _EPS:  # step down: inside corner on this step
                line((x, r_prev))
                if f_eff > 0:
                    line((x, r1 + f_eff))
                    arc((x + f_eff - f_eff * _S, r1 + f_eff - f_eff * _S),
                        (x + f_eff, r1))
                else:
                    line((x, r1))
                used_left = f_eff
            else:
                used_left = 0.0

        x += length
        line((x, r2))
        r_prev = r2
        prev_len = length

    line((x, 0.0))
    line((0.0, 0.0))
    return segments, notes
