# SPDX-License-Identifier: LGPL-2.1-or-later
"""Decide what goes on the drawing (pure Python, no FreeCAD needed).

Coordinates
  "local" coordinates are millimetres on the shaft, unscaled, with the origin at
  the middle of the shaft and Y up: u = x - length / 2, v = radial position.
  Dimension positions are in millimetres on the paper, relative to the centre of
  the view (TechDraw's convention).

Dimensioning follows ISO 129-1:
  * step lengths run as a chain above the view; one element of the chain is shown
    in brackets (a reference dimension) so the chain is not over-dimensioned;
  * the overall length is dimensioned below the view;
  * every step diameter is dimensioned on the step, with its fit code (h6, k6 ...)
    or, for a threaded step, with the thread designation.
"""

from shaftwb import tolerances

ISO_SCALES = [50, 20, 10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01]

# distance from the dimension line to the middle of its text (TechDraw: 5 mm)
TEXT_OFFSET = 5.0
ROW_GAP = 14.0          # paper mm between the view and the first dimension row
ROW_STEP = 11.0         # paper mm between stacked dimension rows
CHAR_WIDTH = 3.5        # paper mm per character of dimension text (approximate)
BALLOON_GAP = 16.0      # paper mm between the top dimension row and the balloons
BALLOON_SPACING = 20.0  # paper mm needed between two balloons on the same row


def choose_scale(length, max_diameter, avail_width=700.0, avail_height=250.0):
    """Largest ISO 5455 scale at which the shaft fits the free part of an A0 sheet."""
    for s in ISO_SCALES:
        if length * s <= avail_width and max_diameter * s <= avail_height:
            return s
    return ISO_SCALES[-1]


def scale_text(s):
    return "%g : 1" % s if s >= 1 else "1 : %g" % (1.0 / s)


def _g(value):
    return ("%.4f" % value).rstrip("0").rstrip(".")


def plan_drawing(data, scale, reference_step=None):
    """Return the plan for one drawing.

    data: dict with
      diameters, lengths, fillets, tolerances (lists, one per step)
      threads   {step: {"label": str, "minor": float}}
      keyways   [{"step", "width", "depth", "length", "start", "ends", "angle"}]
      holes     [{"end", "diameter", "depth", "tip", "label", "thread_depth"}]
    """
    d = list(data["diameters"])
    l = list(data["lengths"])
    n = len(d)
    length = sum(l)
    s = float(scale)
    rmax = max(d) / 2.0
    xs = [0.0]
    for step_length in l:
        xs.append(xs[-1] + step_length)

    def u(x):
        return x - length / 2.0

    tols = list(data.get("tolerances") or []) + [""] * n
    tols = [t.strip() for t in tols[:n]]
    threads = data.get("threads") or {}
    names = [(x or "").strip().upper() for x in (list(data.get("names") or []) + [""] * n)[:n]]
    end_dias = list(data.get("end_diameters") or d) + d
    end_dias = end_dias[:n]

    def sref(i):
        """'STEP 3' or 'STEP 3 (BEARING SEAT)'."""
        return "STEP %d" % (i + 1) + (" (%s)" % names[i] if names[i] else "")

    def sdesc(i):
        """'STEP 3 (\u00d850)' or tapered 'STEP 3 (BEARING SEAT, \u00d850\u2192\u00d840)'."""
        d2 = end_dias[i]
        if abs(d2 - d[i]) > 0.1:
            diam_str = "\u00d8%s\u2192\u00d8%s" % (_g(d[i]), _g(d2))
        else:
            diam_str = "\u00d8%s" % _g(d[i])
        return "STEP %d (%s%s)" % (i + 1, names[i] + ", " if names[i] else "", diam_str)

    anchors = []   # (u, v) in local coordinates

    def anchor(uu, vv):
        anchors.append((uu, vv))
        return len(anchors) - 1

    dims, lines = [], []
    notes = []

    # ---- chain of step lengths (above the view)
    if n > 1:
        ref = reference_step if reference_step else n
        top = []
        for k in range(n + 1):
            radii = []
            if k > 0:
                radii.append(d[k - 1] / 2.0)
            if k < n:
                radii.append(d[k] / 2.0)
            top.append(anchor(u(xs[k]), max(radii)))
        # Wide dimensions claim the first row; a dimension whose text would run into
        # another one on the same row is moved up to the next row (stacked dimensions).
        order = sorted(range(n), key=lambda i: -l[i])
        rows = []          # per row: list of (x_from, x_to) paper spans of the texts
        row_of = {}
        for i in order:
            text = ("(%s)" if (i + 1) == ref else "%s") % _g(l[i])
            mid = (u(xs[i]) + u(xs[i + 1])) / 2.0 * s
            half = CHAR_WIDTH * len(text) / 2.0 + 1.5
            span = (mid - half, mid + half)
            for r, spans in enumerate(rows):
                if all(span[1] < a or span[0] > b for a, b in spans):
                    spans.append(span)
                    row_of[i] = r
                    break
            else:
                rows.append([span])
                row_of[i] = len(rows) - 1
        for i in range(n):
            row_y = rmax * s + ROW_GAP + row_of[i] * ROW_STEP
            dims.append({
                "name": "Length step %d" % (i + 1) + (" (%s)" % names[i] if names[i] else ""), "kind": "h", "a": top[i], "b": top[i + 1],
                "x": (u(xs[i]) + u(xs[i + 1])) / 2.0 * s, "y": row_y + TEXT_OFFSET,
                "format": "(%.2w)" if (i + 1) == ref else "%.2w", "arbitrary": False,
            })

    # ---- diameters (staggered cleanly below the shaft so text never overlaps shaft geometry)
    dia_items = []
    for i in range(n):
        has_thread = (i + 1) in threads
        d2 = end_dias[i]
        tapered = abs(d2 - d[i]) > 0.1
        prev_same = (i > 0 and not tapered and abs(d[i] - d[i - 1]) < 1e-9
                     and abs(end_dias[i - 1] - d[i - 1]) <= 0.1
                     and tols[i] == tols[i - 1]
                     and not has_thread and (i) not in threads)
        if prev_same:
            continue
        r = d[i] / 2.0
        uu = (u(xs[i]) + u(xs[i + 1])) / 2.0
        top_a = anchor(uu, r)
        bot_a = anchor(uu, -r)
        if has_thread:
            fmt, arbitrary = threads[i + 1]["label"], True
            disp_len = len(fmt)
        elif tapered:
            fmt, arbitrary = "\u00d8%s\u2192\u00d8%s" % (_g(d[i]), _g(d2)), True
            disp_len = len(fmt)
        else:
            fmt, arbitrary = "\u00d8%.2w" + (" " + tols[i] if tols[i] else ""), False
            disp_len = len("\u00d8" + _g(d[i]) + (" " + tols[i] if tols[i] else ""))
        dia_items.append((i, uu, top_a, bot_a, fmt, arbitrary, disp_len))

    dia_rows = []
    dia_row_of = {}
    for i, uu, _ta, _ba, _fmt, _arb, disp_len in dia_items:
        mid = uu * s
        half = CHAR_WIDTH * disp_len / 2.0 + 2.0
        span = (mid - half, mid + half)
        for row_idx, spans in enumerate(dia_rows):
            if all(span[1] < a or span[0] > b for a, b in spans):
                spans.append(span)
                dia_row_of[i] = row_idx
                break
        else:
            dia_rows.append([span])
            dia_row_of[i] = len(dia_rows) - 1

    # ---- overall length (below all diameter rows)
    a0 = anchor(u(0.0), -d[0] / 2.0)
    a1 = anchor(u(length), -d[-1] / 2.0)
    overall_y = -(rmax * s + ROW_GAP + max(len(dia_rows), 1) * ROW_STEP + 3.0)
    dims.append({
        "name": "Overall length", "kind": "h", "a": a0, "b": a1, "x": 0.0,
        "y": overall_y + TEXT_OFFSET, "format": "%.2w", "arbitrary": False,
    })

    for i, uu, top_a, bot_a, fmt, arbitrary, _disp_len in dia_items:
        row_y = -(rmax * s + ROW_GAP + dia_row_of[i] * ROW_STEP)
        dims.append({
            "name": "Diameter step %d" % (i + 1) + (" (%s)" % names[i] if names[i] else ""),
            "kind": "v", "a": top_a, "b": bot_a,
            "x": uu * s, "y": row_y + TEXT_OFFSET, "format": fmt, "arbitrary": arbitrary,
        })

    # ---- lines
    ext = 8.0 / s
    lines.append({"name": "Centre line", "p1": (-length / 2.0 - ext, 0.0),
                  "p2": (length / 2.0 + ext, 0.0), "style": 4, "weight": 0.25})
    limit_done = set()
    for step, info in sorted(threads.items()):
        i = step - 1
        if not (0 <= i < n):
            continue
        rm = info.get("minor", 0.0) / 2.0
        if 0 < rm < d[i] / 2.0 - 0.05:
            for sign in (1, -1):
                lines.append({"name": "Thread %d minor" % step,
                              "p1": (u(xs[i]), sign * rm), "p2": (u(xs[i + 1]), sign * rm),
                              "style": 1, "weight": 0.25})
        # thread end line where the thread runs into a step of the same diameter
        for k in (i, i + 1):
            if 0 < k < n and abs(d[k] - d[k - 1]) < 1e-9 and k not in limit_done:
                limit_done.add(k)
                lines.append({"name": "Thread %d limit" % step,
                              "p1": (u(xs[k]), -d[k] / 2.0), "p2": (u(xs[k]), d[k] / 2.0),
                              "style": 1, "weight": 0.5})

    # ---- hidden features drawn as dashed lines (ISO line type 02)
    def dashed(name, p1, p2, weight=0.25):
        lines.append({"name": name, "p1": p1, "p2": p2, "style": 2, "weight": weight})

    for number, kw in enumerate(data.get("keyways") or [], start=1):
        if abs(kw["angle"]) > 1e-9:
            continue        # only a keyway on the top side shows up in this view
        i = kw["step"] - 1
        r = d[i] / 2.0
        x0 = u(xs[i] + kw["start"])
        x1 = x0 + kw["length"]
        v = r - kw["depth"]
        dashed("Keyway %d bottom" % number, (x0, v), (x1, v))
        if kw["ends"] in (0, 2):
            dashed("Keyway %d end" % number, (x0, v), (x0, r))
        if kw["ends"] in (0, 1):
            dashed("Keyway %d end" % number, (x1, v), (x1, r))

    for number, h in enumerate(data.get("holes") or [], start=1):
        sign = 1.0 if h["end"] == 0 else -1.0
        face = u(0.0) if h["end"] == 0 else u(length)
        bottom = face + sign * h["depth"]
        rb = h["drill"] / 2.0
        for side in (1, -1):
            dashed("Hole %d wall" % number, (face, side * rb), (bottom, side * rb))
        tip = h.get("tip") or 0.0
        if tip > 0:
            from shaftwb import standards
            cone = standards.hole_cone_length(h["drill"], tip)
            for side in (1, -1):
                dashed("Hole %d point" % number, (bottom, side * rb), (bottom + sign * cone, 0.0))
        else:
            dashed("Hole %d bottom" % number, (bottom, rb), (bottom, -rb))
        if h.get("label"):
            td = h.get("thread_depth") or h["depth"]
            major = face + sign * min(td, h["depth"])
            for side in (1, -1):
                dashed("Hole %d thread" % number, (face, side * h["diameter"] / 2.0),
                       (major, side * h["diameter"] / 2.0), 0.18)

    for number, xh in enumerate(data.get("cross_holes") or [], start=1):
        i = xh["step"] - 1
        if 0 <= i < n:
            xc = u(xs[i] + xh["offset"])
            rh = xh["dia"] / 2.0
            rs = d[i] / 2.0
            dashed("Cross hole %d left" % number, (xc - rh, rs), (xc - rh, -rs))
            dashed("Cross hole %d right" % number, (xc + rh, rs), (xc + rh, -rs))

    # ---- notes
    notes.append("NOTES:")
    notes.append("1. ALL DIMENSIONS IN mm.")
    count = 2
    fillet_groups = {}
    for i, f in enumerate((list(data.get("fillets") or []) + [0.0] * n)[:n]):
        if f and i > 0 and abs(d[i] - d[i - 1]) > 1e-9:
            fillet_groups.setdefault(f, []).append(i + 1)
    if fillet_groups:
        parts = ["R%s AT STEP %s" % (_g(f), ", ".join(str(x) for x in st))
                 for f, st in sorted(fillet_groups.items())]
        notes.append("%d. FILLET RADII: %s." % (count, "; ".join(parts)))
        count += 1
    for number, kw in enumerate(data.get("keyways") or [], start=1):
        ends = {0: "ROUNDED BOTH ENDS", 1: "OPEN AT LEFT END OF STEP",
                2: "OPEN AT RIGHT END OF STEP"}[kw["ends"]]
        pos = "" if kw["ends"] else ", %s FROM LEFT END OF STEP" % _g(kw["start"])
        notes.append("%d. KEYWAY %d ON %s: %s W x %s D x %s L, %s%s%s." % (
            count, number, sdesc(kw["step"] - 1), _g(kw["width"]), _g(kw["depth"]),
            _g(kw["length"]), ends, pos,
            ", AT %s DEG" % _g(kw["angle"]) if abs(kw["angle"]) > 1e-9 else ""))
        count += 1
    for number, h in enumerate(data.get("holes") or [], start=1):
        text = "%d. HOLE %d IN %s END: \u00d8%s x %s DEEP" % (
            count, number, "LEFT" if h["end"] == 0 else "RIGHT", _g(h["diameter"]), _g(h["depth"]))
        if h.get("label"):
            td = h.get("thread_depth") or h["depth"]
            text = "%d. HOLE %d IN %s END: %s, THREAD %s DEEP, DRILL \u00d8%s x %s DEEP" % (
                count, number, "LEFT" if h["end"] == 0 else "RIGHT", h["label"], _g(td),
                _g(h["drill"]), _g(h["depth"]))
        if h.get("tip"):
            text += ", %s DEG DRILL POINT" % _g(h["tip"])
        notes.append(text + ".")
        count += 1
    if threads:
        notes.append("%d. THREADS: %s." % (count, "; ".join(
            "%s: %s" % (sref(st - 1), info["label"]) for st, info in sorted(threads.items())
            if 1 <= st <= n)))
        count += 1

    if any(names):
        notes.append("")
        notes.append("STEPS (FROM LEFT END):")
        for i in range(n):
            notes.append("%d  %s  \u00d8%s x %s LONG" % (
                i + 1, names[i] or "-", _g(d[i]), _g(l[i])))

    limits = []
    for i in range(n):
        if tols[i] and (i + 1) not in threads:
            limits.append("%s  \u00d8%s %s : %s" % (
                sref(i), _g(d[i]), tols[i], tolerances.format_limits(d[i], tols[i])))
    if limits:
        notes.append("")
        notes.append("TOLERANCE LIMITS (mm):")
        notes.extend(limits)

    grooves = data.get("grooves") or []
    for gr in grooves:
        i = gr["step"] - 1
        if 0 <= i < n:
            notes.append("%d. CIRCLIP GROOVE (DIN 471) ON %s: %s W x %s DEEP, %s FROM LEFT END." % (
                count, sdesc(i), _g(gr["width"]), _g(gr["depth"]), _g(gr["offset"])))
            count += 1

    splines = data.get("splines") or []
    for sp in splines:
        i = sp["step"] - 1
        if 0 <= i < n:
            notes.append("%d. INVOLUTE SPLINE ON %s: %s, LENGTH %s, %s FROM LEFT END." % (
                count, sdesc(i), sp["spec"], _g(sp["length"]), _g(sp["offset"])))
            count += 1

    for number, xh in enumerate(data.get("cross_holes") or [], start=1):
        i = xh["step"] - 1
        if 0 <= i < n:
            kind_txt = "THRU" if xh.get("through", True) else "%s DEEP" % _g(xh["depth"])
            notes.append("%d. CROSS HOLE %d ON %s: \u00d8%s %s, %s FROM LEFT END, AT %s DEG." % (
                count, number, sdesc(i), _g(xh["dia"]), kind_txt, _g(xh["offset"]), _g(xh["angle"])))
            count += 1

    # ---- Feature Schedule / BOM block
    notes.append("")
    notes.append("FEATURE SCHEDULE / BOM:")
    for i in range(n):
        tol_txt = (" " + tols[i]) if tols[i] else ""
        th_txt = (" | " + threads[i + 1]["label"]) if (i + 1) in threads else ""
        notes.append("  ITEM %d: %s, L = %s MM%s%s" % (i + 1, sdesc(i), _g(l[i]), tol_txt, th_txt))

    # ---- balloons: one numbered bubble per step, above the dimension rows
    balloons = []
    chain_rows = 1 + max([(x["y"] - TEXT_OFFSET - rmax * s - ROW_GAP) / ROW_STEP
                          for x in dims if x["name"].startswith("Length step")] or [0])
    base_y = rmax * s + ROW_GAP + round(chain_rows) * ROW_STEP + BALLOON_GAP
    last_in_row = []     # per bubble row: x of the last bubble
    for i in range(n):
        mid = (u(xs[i]) + u(xs[i + 1])) / 2.0 * s
        for r, last in enumerate(last_in_row):
            if mid - last >= BALLOON_SPACING:
                last_in_row[r] = mid
                row = r
                break
        else:
            last_in_row.append(mid)
            row = len(last_in_row) - 1
        balloons.append({"step": i + 1, "text": str(i + 1), "ox": mid, "oy": d[i] / 2.0 * s,
                         "bx": mid, "by": base_y + row * BALLOON_SPACING})

    return {
        "scale": s, "length": length, "anchors": anchors, "dims": dims,
        "lines": lines, "notes": notes, "balloons": balloons,
    }


NOTES_MAX_SIZE = 10.0     # mm, preferred text size of the notes
NOTES_LINE_PITCH = 2.3    # line pitch of TechDraw annotations, in text sizes
NOTES_MAX_HEIGHT = 320.0  # mm, height available for the notes block


def wrap_notes(notes, width=80):
    """Break long note lines at spaces so the block stays narrow; wrapped lines
    are indented by three spaces."""
    out = []
    for line in notes:
        if len(line) <= width:
            out.append(line)
            continue
        words, current = line.split(" "), ""
        first = True
        for word in words:
            candidate = (current + " " + word) if current else word
            if len(candidate) > width and current:
                out.append(current)
                current = "   " + word
            else:
                current = candidate
        out.append(current)
    return out


def notes_text_size(line_count):
    """Text size (mm) for a block of `line_count` lines: 10 mm when it fits,
    smaller for long notes (never below 4 mm)."""
    if line_count <= 0:
        return NOTES_MAX_SIZE
    return max(4.0, min(NOTES_MAX_SIZE, NOTES_MAX_HEIGHT / (line_count * NOTES_LINE_PITCH)))
