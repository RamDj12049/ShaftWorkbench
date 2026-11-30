# SPDX-License-Identifier: LGPL-2.1-or-later
"""The parametric Shaft object.

The shaft lies along the global X axis, starting at x = 0. It is made by
revolving a stepped outline around the X axis, then cutting the keyways and
the end holes. All lengths are in millimetres and are stored in lists, one
entry per step (or per thread / keyway / hole).

Conventions
  Fillets      radius at the LEFT end of each step (0 = none)
  Thread*      one entry per thread: step number, series (M, UNC, UNF, UN),
               pitch in mm (0 = automatic), tolerance class text.
               Threads are not modelled in 3D (the shaft stays a plain
               cylinder); they are data for the strength checks and drawings.
  Key*         one entry per keyway: step, width, depth, length, offset from
               the left end of the step, angle around the axis and end style.
               0 = automatic (standard value); offset < 0 = centred.
  Hole*        one entry per axial hole: end (0 left, 1 right), diameter
               (nominal diameter for a threaded hole), depth, drill-point
               angle (0 = flat bottom), thread series ('' = plain hole), ...
"""

import FreeCAD as App
import Part

from shaftwb import paths, standards
from shaftwb.profile import build_profile

DEFAULT_STEPS = [(30.0, 50.0), (40.0, 80.0), (35.0, 60.0)]  # (diameter, length) in mm

# (name, type, group, tooltip)
PROPERTIES = [
    ("Diameters", "App::PropertyFloatList", "Shaft", "Start diameter of each step (left end), in mm (step 1 first)"),
    ("EndDiameters", "App::PropertyFloatList", "Shaft", "End diameter of each step (right end), in mm (0 = same as start diameter)"),
    ("Lengths", "App::PropertyFloatList", "Shaft", "Length of each step, in mm (step 1 first)"),
    ("Fillets", "App::PropertyFloatList", "Shaft", "Fillet radius at the left end of each step, in mm (0 = none)"),
    ("DutyJSON", "App::PropertyString", "Analysis", "Loads, supports, duty and criteria of the strength analysis (JSON text)"),
    ("StepNames", "App::PropertyStringList", "Shaft", "Optional name of each step, e.g. Bearing seat (empty = none)"),
    ("Tolerances", "App::PropertyStringList", "Shaft", "Tolerance class of each step diameter, e.g. h6 or k6 (empty = none)"),
    ("ThreadStep", "App::PropertyIntegerList", "Threads", "Step number of each thread"),
    ("ThreadSeries", "App::PropertyStringList", "Threads", "Thread series of each thread: M, UNC, UNF or UN"),
    ("ThreadPitch", "App::PropertyFloatList", "Threads", "Pitch of each thread, in mm (0 = automatic)"),
    ("ThreadClass", "App::PropertyStringList", "Threads", "Tolerance class text of each thread (empty = default)"),
    ("ThreadLabel", "App::PropertyStringList", "Threads", "Designation of each thread (written by the panel)"),
    ("KeyStep", "App::PropertyIntegerList", "Keyways", "Step number of each keyway"),
    ("KeyWidth", "App::PropertyFloatList", "Keyways", "Keyway width b in mm (0 = automatic)"),
    ("KeyDepth", "App::PropertyFloatList", "Keyways", "Keyway depth t in the shaft in mm (0 = automatic)"),
    ("KeyLength", "App::PropertyFloatList", "Keyways", "Keyway length in mm (0 = automatic)"),
    ("KeyOffset", "App::PropertyFloatList", "Keyways", "Distance from the left end of the step in mm (negative = centred)"),
    ("KeyAngle", "App::PropertyFloatList", "Keyways", "Angle around the shaft axis in degrees (0 = top, +Z)"),
    ("KeyEnds", "App::PropertyIntegerList", "Keyways", "0 = both ends rounded, 1 = open at left end of step, 2 = open at right end"),
    ("HoleEnd", "App::PropertyIntegerList", "Holes", "0 = hole in the left end of the shaft, 1 = right end"),
    ("HoleDia", "App::PropertyFloatList", "Holes", "Hole diameter in mm (nominal diameter for threaded holes)"),
    ("HoleDepth", "App::PropertyFloatList", "Holes", "Depth of the full-diameter part of the hole, in mm"),
    ("HoleTip", "App::PropertyFloatList", "Holes", "Drill-point angle in degrees (0 = flat bottom)"),
    ("HoleSeries", "App::PropertyStringList", "Holes", "Thread series of the hole (empty = plain hole)"),
    ("HolePitch", "App::PropertyFloatList", "Holes", "Thread pitch in mm (0 = automatic)"),
    ("HoleClass", "App::PropertyStringList", "Holes", "Thread tolerance class text (empty = default)"),
    ("HoleThreadDepth", "App::PropertyFloatList", "Holes", "Threaded depth in mm (0 = the full hole depth)"),
    ("HoleLabel", "App::PropertyStringList", "Holes", "Thread designation of each hole (written by the panel)"),
    ("GrooveStep", "App::PropertyIntegerList", "Grooves", "Step number of each circlip groove (DIN 471)"),
    ("GrooveWidth", "App::PropertyFloatList", "Grooves", "Circlip groove width in mm (0 = automatic DIN 471)"),
    ("GrooveDepth", "App::PropertyFloatList", "Grooves", "Circlip groove depth in mm (0 = automatic DIN 471)"),
    ("GrooveOffset", "App::PropertyFloatList", "Grooves", "Distance from left end of step in mm (negative = centred)"),
    ("SplineStep", "App::PropertyIntegerList", "Splines", "Step number of each involute spline (DIN 5480)"),
    ("SplineSpec", "App::PropertyStringList", "Splines", "Spline designation (e.g. W30x2x14 or empty for auto)"),
    ("SplineLength", "App::PropertyFloatList", "Splines", "Spline length in mm (0 = automatic)"),
    ("SplineOffset", "App::PropertyFloatList", "Splines", "Distance from left end of step in mm (negative = centred)"),
    ("CrossHoleStep", "App::PropertyIntegerList", "CrossHoles", "Step number of each transverse cross-hole"),
    ("CrossHoleDia", "App::PropertyFloatList", "CrossHoles", "Transverse hole diameter in mm"),
    ("CrossHoleOffset", "App::PropertyFloatList", "CrossHoles", "Distance from left end of step in mm (negative = centred)"),
    ("CrossHoleAngle", "App::PropertyFloatList", "CrossHoles", "Angle around shaft axis in degrees (0 = +Z)"),
    ("CrossHoleThrough", "App::PropertyIntegerList", "CrossHoles", "1 = through-hole, 0 = blind hole"),
    ("CrossHoleDepth", "App::PropertyFloatList", "CrossHoles", "Blind hole depth from surface in mm (if not through)"),
]


def _ensure_properties(obj):
    for name, ptype, group, tip in PROPERTIES:
        if name not in obj.PropertiesList:
            obj.addProperty(ptype, name, group, tip)


def _padded(values, n, default=0.0):
    values = list(values)[:n]
    return values + [default] * (n - len(values))


def _profile_wire(steps):
    segments, notes = build_profile(steps)
    edges = []
    cur = App.Vector(0, 0, 0)
    for seg in segments:
        if seg[0] == "L":
            end = App.Vector(seg[1][0], seg[1][1], 0)
            edges.append(Part.LineSegment(cur, end).toShape())
        else:
            mid = App.Vector(seg[1][0], seg[1][1], 0)
            end = App.Vector(seg[2][0], seg[2][1], 0)
            edges.append(Part.Arc(cur, mid, end).toShape())
        cur = end
    return Part.Wire(edges), notes


def _keyway_solid(x0, length, b, t, r, angle, ends, x_lo, x_hi):
    """The material to remove for one keyway.

    ends = 0: slot with both ends rounded, from x0 to x0 + length.
    ends = 1: square (open) at the left end of the step, round at the right.
    ends = 2: round at the left, square (open) at the right end.
    For open ends the slot is trimmed to the step's range x_lo..x_hi so it
    does not cut into a neighbouring step.
    """
    z0 = r - t
    height = t + b  # reaches well beyond the shaft surface
    rad = b / 2.0
    down = App.Vector(0, 0, 1)

    def cyl(xc):
        return Part.makeCylinder(rad, height, App.Vector(xc, 0, z0), down)

    def box(xa, xb):
        return Part.makeBox(xb - xa, b, height, App.Vector(xa, -rad, z0))

    if ends == 1:
        xb = x0 + length - rad
        parts = [box(x_lo - b, xb), cyl(xb)]
    elif ends == 2:
        xa = x0 + rad
        parts = [box(xa, x_hi + b), cyl(xa)]
    else:
        xa = x0 + rad
        xb = x0 + length - rad
        if xb - xa > 1e-9:
            parts = [box(xa, xb), cyl(xa), cyl(xb)]
        else:
            parts = [cyl(xa)]

    slot = parts[0]
    for part in parts[1:]:
        slot = slot.fuse(part)
    if abs(angle) > 1e-9:
        slot.rotate(App.Vector(0, 0, 0), App.Vector(1, 0, 0), angle)
    if ends in (1, 2):
        big = 4.0 * (r + b)
        clip = Part.makeBox(x_hi - x_lo, 2 * big, 2 * big, App.Vector(x_lo, -big, -big))
        slot = slot.common(clip)
    return slot


def _hole_solid(end, total, dia, depth, tip):
    """The material to remove for one axial hole (a revolved outline)."""
    pts = standards.hole_profile(end, total, dia, depth, tip)
    vecs = [App.Vector(x, y, 0) for x, y in pts]
    vecs.append(vecs[0])
    face = Part.Face(Part.makePolygon(vecs))
    return face.revolve(App.Vector(0, 0, 0), App.Vector(1, 0, 0), 360)


class Shaft:
    """Behaviour of the Shaft object (this is the 'Proxy')."""

    def __init__(self, obj):
        obj.Proxy = self
        _ensure_properties(obj)

    def onDocumentRestored(self, obj):
        # Files made by older versions lack the newer properties.
        _ensure_properties(obj)

    def execute(self, obj):
        """Rebuild the 3D solid. Called by FreeCAD on every recompute."""
        diameters = list(obj.Diameters)
        lengths = list(obj.Lengths)
        n = min(len(diameters), len(lengths))
        if n == 0:
            raise ValueError("Shaft needs at least one step")
        diameters, lengths = diameters[:n], lengths[:n]
        end_dias = _padded(obj.EndDiameters, n, 0.0) if "EndDiameters" in obj.PropertiesList else [0.0] * n
        fillets = _padded(obj.Fillets, n)

        steps = []
        for i in range(n):
            d2 = end_dias[i] if end_dias[i] > 0 else diameters[i]
            if diameters[i] <= 0 or d2 <= 0 or lengths[i] <= 0:
                raise ValueError("Step %d needs positive diameters and length" % (i + 1))
            steps.append((diameters[i], d2, lengths[i], fillets[i]))
        total = sum(lengths)

        wire, notes = _profile_wire(steps)
        for note in notes:
            App.Console.PrintWarning("Shaft: " + note + "\n")
        face = Part.Face(wire)
        solid = face.revolve(App.Vector(0, 0, 0), App.Vector(1, 0, 0), 360)

        starts = []
        x = 0.0
        for length in lengths:
            starts.append(x)
            x += length

        # keyways
        ends_list = _padded(obj.KeyEnds, len(obj.KeyStep), 0)
        keys = zip(obj.KeyStep, obj.KeyWidth, obj.KeyDepth, obj.KeyLength,
                   obj.KeyOffset, obj.KeyAngle, ends_list)
        for number, (s, w, t, kl, off, ang, en) in enumerate(keys, start=1):
            if s < 1 or s > n:
                App.Console.PrintWarning(
                    "Shaft: keyway %d refers to missing step %d - skipped\n" % (number, s))
                continue
            d, step_length = diameters[s - 1], lengths[s - 1]
            run = standards.run_length(diameters, lengths, s)
            try:
                b, depth, length, offset, room = standards.resolve_keyway(
                    d, step_length, w, t, kl, off, int(en), run)
            except ValueError as err:
                raise ValueError("Keyway %d (step %d): %s" % (number, s, err))
            x_lo = starts[s - 1]
            slot = _keyway_solid(x_lo + offset, length, b, depth, d / 2.0, ang,
                                 int(en), x_lo, x_lo + room)
            solid = solid.cut(slot)

        # axial holes
        holes = zip(obj.HoleEnd, obj.HoleDia, obj.HoleDepth, obj.HoleTip,
                    obj.HoleSeries, obj.HolePitch, obj.HoleClass)
        for number, (en, dia, depth, tip, series, pitch, cls) in enumerate(holes, start=1):
            try:
                bore = dia
                if series:
                    info = standards.resolve_thread(
                        series, dia, standards.pitch_to_input(series, pitch),
                        cls, internal=True)
                    bore = info["minor"]
                standards.check_hole(diameters, lengths, int(en), bore, depth, tip)
            except ValueError as err:
                raise ValueError("Hole %d: %s" % (number, err))
            solid = solid.cut(_hole_solid(int(en), total, bore, depth, tip))

        # circlip grooves (DIN 471)
        g_steps = list(obj.GrooveStep) if "GrooveStep" in obj.PropertiesList else []
        if g_steps:
            k_g = len(g_steps)
            for number, (s, gw, gd, goff) in enumerate(zip(
                    g_steps,
                    _padded(obj.GrooveWidth, k_g, 0.0),
                    _padded(obj.GrooveDepth, k_g, 0.0),
                    _padded(obj.GrooveOffset, k_g, -1.0)), start=1):
                if s < 1 or s > n:
                    App.Console.PrintWarning(
                        "Shaft: groove %d refers to missing step %d - skipped\n" % (number, s))
                    continue
                d, step_length = diameters[s - 1], lengths[s - 1]
                try:
                    w_g, t_g, off_g = standards.resolve_circlip_groove(d, step_length, gw, gd, goff)
                except ValueError as err:
                    raise ValueError("Groove %d (step %d): %s" % (number, s, err))
                x_g = starts[s - 1] + off_g
                r_out = d / 2.0 + 1.0
                r_in = d / 2.0 - t_g
                outer_c = Part.makeCylinder(r_out, w_g, App.Vector(x_g, 0, 0), App.Vector(1, 0, 0))
                inner_c = Part.makeCylinder(r_in, w_g, App.Vector(x_g, 0, 0), App.Vector(1, 0, 0))
                solid = solid.cut(outer_c.cut(inner_c))

        # transverse cross-holes (perpendicular to shaft X axis)
        xh_steps = list(obj.CrossHoleStep) if "CrossHoleStep" in obj.PropertiesList else []
        if xh_steps:
            import math as _math
            k_xh = len(xh_steps)
            for number, (s, xdia, xoff, xang, xthru, xdep) in enumerate(zip(
                    xh_steps,
                    _padded(obj.CrossHoleDia, k_xh, 6.0),
                    _padded(obj.CrossHoleOffset, k_xh, -1.0),
                    _padded(obj.CrossHoleAngle, k_xh, 0.0),
                    _padded(obj.CrossHoleThrough, k_xh, 1),
                    _padded(obj.CrossHoleDepth, k_xh, 0.0)), start=1):
                if s < 1 or s > n:
                    App.Console.PrintWarning(
                        "Shaft: cross-hole %d refers to missing step %d - skipped\n" % (number, s))
                    continue
                d_s = diameters[s - 1]
                d2_s = end_dias[s - 1] if end_dias[s - 1] > 0 else d_s
                d_min = min(d_s, d2_s)
                try:
                    info_xh = standards.resolve_cross_hole(
                        d_min, lengths[s - 1], xdia, xoff, xang, bool(xthru), xdep)
                except ValueError as err:
                    raise ValueError("Cross-hole %d (step %d): %s" % (number, s, err))
                xc = starts[s - 1] + info_xh["offset"]
                rad_x = info_xh["dia"] / 2.0
                ang_r = _math.radians(info_xh["angle"])
                ny, nz = _math.sin(ang_r), _math.cos(ang_r)
                r_local = 0.5 * (d_s + (d2_s - d_s) * (info_xh["offset"] / max(lengths[s - 1], 1e-9)))
                if info_xh["through"]:
                    p0 = App.Vector(xc, -(r_local + 2.0) * ny, -(r_local + 2.0) * nz)
                    dir_v = App.Vector(0, ny, nz)
                    cyl_xh = Part.makeCylinder(rad_x, 2.0 * (r_local + 2.0), p0, dir_v)
                else:
                    p0 = App.Vector(xc, (r_local + 2.0) * ny, (r_local + 2.0) * nz)
                    dir_v = App.Vector(0, -ny, -nz)
                    cyl_xh = Part.makeCylinder(rad_x, info_xh["depth"] + 2.0, p0, dir_v)
                solid = solid.cut(cyl_xh)

        placement = obj.Placement
        obj.Shape = solid
        obj.Placement = placement

    # Needed so the object can be saved and reopened.
    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderShaft:
    """How the Shaft looks and behaves in the 3D view and tree."""

    def __init__(self, vobj):
        vobj.Proxy = self

    def getIcon(self):
        return paths.ICON

    def doubleClicked(self, vobj):
        import FreeCADGui as Gui
        from shaftwb.task_panel import ShaftTaskPanel

        Gui.Control.showDialog(ShaftTaskPanel(vobj.Object))
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make_shaft(doc, steps=None, name="Shaft"):
    """Create a Shaft object in the document and return it."""
    steps = steps or DEFAULT_STEPS
    obj = doc.addObject("Part::FeaturePython", name)
    Shaft(obj)
    if App.GuiUp:
        ViewProviderShaft(obj.ViewObject)
    obj.Diameters = [float(d) for d, _ in steps]
    obj.EndDiameters = [0.0] * len(steps)
    obj.Lengths = [float(l) for _, l in steps]
    obj.Fillets = [0.0] * len(steps)
    obj.Tolerances = [""] * len(steps)
    obj.StepNames = [""] * len(steps)
    doc.recompute()
    return obj


def is_shaft(obj):
    return isinstance(getattr(obj, "Proxy", None), Shaft)
