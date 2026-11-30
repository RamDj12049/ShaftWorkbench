# SPDX-License-Identifier: LGPL-2.1-or-later
"""Create a TechDraw page (A0 landscape) for a Shaft object.

TechDraw works out the projected view in the background while FreeCAD's window
is open, and the dimensions can only be attached once that is finished. The
DrawingBuilder therefore works in stages and, with the GUI open, waits between
stages with a timer (it never blocks the window). Without the GUI (scripts)
every stage runs at once.

  stage 1  create template, page and view
  stage 2  add anchor points and thin lines (centre line, thread lines)
  stage 3  add the dimensions and the notes
"""

import FreeCAD as App

from shaftwb import paths, standards
from shaftwb.drawing_plan import choose_scale, notes_text_size, plan_drawing, wrap_notes

VIEW_X, VIEW_Y = 594.5, 400.0       # centre of the view on the A0 sheet (mm)
NOTES_X, NOTES_Y = 45.0, 806.0      # top-left corner of the notes block (mm)


def _prop(obj, name, default=()):
    return list(getattr(obj, name)) if name in obj.PropertiesList else list(default)


def _padded(obj, name, default, n):
    return (_prop(obj, name) + [default] * n)[:n]


def collect_shaft_data(shaft):
    """Read everything the drawing needs from a Shaft object."""
    d = _prop(shaft, "Diameters")
    l = _prop(shaft, "Lengths")
    n = min(len(d), len(l))
    d, l = d[:n], l[:n]
    end_dias_raw = _padded(shaft, "EndDiameters", 0.0, n)
    end_dias = [end_dias_raw[i] if end_dias_raw[i] > 0 else d[i] for i in range(n)]
    data = {
        "diameters": d, "lengths": l,
        "end_diameters": end_dias,
        "fillets": _padded(shaft, "Fillets", 0.0, n),
        "tolerances": _padded(shaft, "Tolerances", "", n),
        "names": _padded(shaft, "StepNames", "", n),
        "threads": {}, "keyways": [], "holes": [], "grooves": [], "splines": [], "cross_holes": [],
    }

    steps = _prop(shaft, "ThreadStep")
    k = len(steps)
    for s, series, pitch, cls in zip(
            steps, _padded(shaft, "ThreadSeries", "M", k), _padded(shaft, "ThreadPitch", 0.0, k),
            _padded(shaft, "ThreadClass", "", k)):
        if 1 <= s <= n:
            try:
                info = standards.resolve_thread(
                    series, d[s - 1], standards.pitch_to_input(series, pitch), cls, False)
            except ValueError:
                continue
            data["threads"][s] = {"label": info["label"], "minor": info["minor"]}

    steps = _prop(shaft, "KeyStep")
    k = len(steps)
    for s, w, t, kl, off, ang, en in zip(
            steps, _padded(shaft, "KeyWidth", 0.0, k), _padded(shaft, "KeyDepth", 0.0, k),
            _padded(shaft, "KeyLength", 0.0, k), _padded(shaft, "KeyOffset", -1.0, k),
            _padded(shaft, "KeyAngle", 0.0, k), _padded(shaft, "KeyEnds", 0, k)):
        if not 1 <= s <= n:
            continue
        try:
            b, depth, length, start, room = standards.resolve_keyway(
                d[s - 1], l[s - 1], w, t, kl, off, int(en), standards.run_length(d, l, s))
        except ValueError:
            continue
        data["keyways"].append({"step": s, "width": b, "depth": depth, "length": length,
                                "start": start, "ends": int(en), "angle": ang})

    ends = _prop(shaft, "HoleEnd")
    k = len(ends)
    for en, dia, depth, tip, series, pitch, cls, td in zip(
            ends, _padded(shaft, "HoleDia", 10.0, k), _padded(shaft, "HoleDepth", 20.0, k),
            _padded(shaft, "HoleTip", 0.0, k), _padded(shaft, "HoleSeries", "", k),
            _padded(shaft, "HolePitch", 0.0, k), _padded(shaft, "HoleClass", "", k),
            _padded(shaft, "HoleThreadDepth", 0.0, k)):
        label, drill = "", dia
        if series:
            try:
                info = standards.resolve_thread(
                    series, dia, standards.pitch_to_input(series, pitch), cls, True)
            except ValueError:
                continue
            label, drill = info["label"], info["minor"]
        data["holes"].append({"end": int(en), "diameter": dia, "depth": depth, "tip": tip,
                              "label": label, "thread_depth": td, "drill": drill})

    g_steps = _prop(shaft, "GrooveStep")
    k_g = len(g_steps)
    for s, gw, gd, goff in zip(
            g_steps, _padded(shaft, "GrooveWidth", 0.0, k_g),
            _padded(shaft, "GrooveDepth", 0.0, k_g), _padded(shaft, "GrooveOffset", -1.0, k_g)):
        if not 1 <= s <= n:
            continue
        try:
            w_g, t_g, off_g = standards.resolve_circlip_groove(d[s - 1], l[s - 1], gw, gd, goff)
        except ValueError:
            continue
        data["grooves"].append({"step": s, "width": w_g, "depth": t_g, "offset": off_g})

    sp_steps = _prop(shaft, "SplineStep")
    k_sp = len(sp_steps)
    for s, spec, slen, soff in zip(
            sp_steps, _padded(shaft, "SplineSpec", "", k_sp),
            _padded(shaft, "SplineLength", 0.0, k_sp), _padded(shaft, "SplineOffset", -1.0, k_sp)):
        if not 1 <= s <= n:
            continue
        try:
            sp_info = standards.resolve_din5480_spline(d[s - 1], l[s - 1], spec, slen, soff)
        except ValueError:
            continue
        sp_info["step"] = s
        data["splines"].append(sp_info)

    xh_steps = _prop(shaft, "CrossHoleStep")
    k_xh = len(xh_steps)
    for s, xdia, xoff, xang, xthru, xdep in zip(
            xh_steps, _padded(shaft, "CrossHoleDia", 6.0, k_xh),
            _padded(shaft, "CrossHoleOffset", -1.0, k_xh),
            _padded(shaft, "CrossHoleAngle", 0.0, k_xh),
            _padded(shaft, "CrossHoleThrough", 1, k_xh),
            _padded(shaft, "CrossHoleDepth", 0.0, k_xh)):
        if not 1 <= s <= n:
            continue
        try:
            xh_info = standards.resolve_cross_hole(
                min(d[s - 1], end_dias[s - 1]), l[s - 1], xdia, xoff, xang, bool(xthru), xdep)
        except ValueError:
            continue
        xh_info["step"] = s
        data["cross_holes"].append(xh_info)
    return data


class DrawingBuilder:
    POLL_MS = 250
    MAX_POLLS = 80          # about 20 seconds

    def __init__(self, shaft, scale=None, first_angle=True, reference_step=None, report=None):
        self.shaft = shaft
        self.doc = shaft.Document
        self.first_angle = first_angle
        self.report = report or (lambda message: App.Console.PrintMessage(message + "\n"))
        self.data = collect_shaft_data(shaft)
        total = sum(self.data["lengths"])
        self.scale = scale or choose_scale(total, max(self.data["diameters"]))
        self.plan = plan_drawing(self.data, self.scale, reference_step)
        self.page = None
        self.view = None
        self.n_real = 0
        self.done = False
        self.error = ""
        self._polls = 0

    # ---- public ------------------------------------------------------------
    def start(self):
        self._run(self._stage_create)

    # ---- helpers -----------------------------------------------------------
    def _fail(self, err):
        self.error = str(err)
        self.report("Shaft drawing failed: %s" % self.error)

    def _run(self, fn, *args):
        try:
            fn(*args)
        except Exception as err:
            self._fail(err)

    def _vertex_count(self):
        return len(self.view.getVisibleVertexes())

    def _wait(self, expected, nxt):
        """Call nxt(count) once the view has at least `expected` vertices."""
        if not App.GuiUp:
            count = self._vertex_count()
            if count < expected:
                raise RuntimeError("TechDraw produced no geometry for the view")
            nxt(count)
            return
        self._polls = 0
        self._poll(expected, nxt)

    def _poll(self, expected, nxt):
        count = 0
        try:
            count = self._vertex_count()
        except Exception:
            count = 0                      # not ready yet
        if count >= expected:
            self._run(nxt, count)
            return
        self._polls += 1
        if self._polls >= self.MAX_POLLS:
            self._fail("TechDraw did not finish calculating the view. Close the page, "
                       "recompute the document and try again.")
            return
        from PySide import QtCore
        QtCore.QTimer.singleShot(self.POLL_MS, lambda: self._poll(expected, nxt))

    # ---- stage 1 -----------------------------------------------------------
    def _stage_create(self):
        import TechDraw  # noqa: F401  (loads the module)
        if App.GuiUp:
            import TechDrawGui  # noqa: F401
        doc = self.doc
        template = doc.addObject("TechDraw::DrawSVGTemplate", "ShaftTemplate")
        template.Template = (paths.TEMPLATE_FIRST_ANGLE if self.first_angle
                             else paths.TEMPLATE_THIRD_ANGLE)
        page = doc.addObject("TechDraw::DrawPage", "ShaftDrawing")
        page.Template = template
        wanted = "irst" if self.first_angle else "hird"
        for option in page.getEnumerationsOfProperty("ProjectionType"):
            if wanted in option:
                page.ProjectionType = option
                break
        page.Scale = self.scale
        try:
            texts = dict(template.EditableTexts)
            texts["title"] = self.shaft.Label
            template.EditableTexts = texts
        except Exception:
            pass

        view = doc.addObject("TechDraw::DrawViewPart", "ShaftView")
        page.addView(view)
        view.Source = [self.shaft]
        view.Direction = App.Vector(0, -1, 0)      # looking at the shaft from the front
        view.XDirection = App.Vector(1, 0, 0)
        try:
            view.ScaleType = "Custom"
        except Exception:
            pass
        view.Scale = self.scale
        view.X, view.Y = VIEW_X, VIEW_Y
        view.HardHidden = False
        self.page, self.view = page, view
        doc.recompute()
        self._show_page()
        self._wait(1, self._stage_anchors)

    def _show_page(self):
        if not App.GuiUp:
            return
        try:
            import FreeCADGui as Gui
            Gui.getDocument(self.doc.Name).getObject(self.page.Name).doubleClicked()
        except Exception:
            pass

    # ---- stage 2 -----------------------------------------------------------
    def _stage_anchors(self, count):
        self.n_real = count
        view = self.view
        for uu, vv in self.plan["anchors"]:
            view.makeCosmeticVertex(App.Vector(uu, vv, 0))
        for line in self.plan["lines"]:
            tag = view.makeCosmeticLine(App.Vector(line["p1"][0], line["p1"][1], 0),
                                        App.Vector(line["p2"][0], line["p2"][1], 0))
            try:
                edge = view.getCosmeticEdge(tag)
                edge.Format = {"style": line["style"], "weight": line["weight"],
                               "color": (0.0, 0.0, 0.0, 1.0), "visible": True}
            except Exception:
                pass
        self.doc.recompute()
        self._wait(self.n_real + len(self.plan["anchors"]), self._stage_dimensions)

    def _add_balloons(self):
        """Numbered bubbles that tie each step to the notes. Positions are in paper
        millimetres relative to the centre of the view."""
        param = App.ParamGet("User parameter:BaseApp/Preferences/Mod/ShaftWorkbench")
        if not param.GetBool("StepBalloons", True):
            return
        try:
            shapes = self.page.Document.addObject("TechDraw::DrawViewBalloon", "ShaftBalloon")
            enum_shape = shapes.getEnumerationsOfProperty("BubbleShape")
            enum_end = shapes.getEnumerationsOfProperty("EndType")
            self.doc.removeObject(shapes.Name)
        except Exception:
            return
        shape = next((e for e in enum_shape if "ircul" in e), None)
        end = next((e for e in enum_end if e == "Dot"), None)
        for spec in self.plan["balloons"]:
            try:
                balloon = self.doc.addObject("TechDraw::DrawViewBalloon", "ShaftBalloon")
                self.page.addView(balloon)
                balloon.SourceView = self.view
                balloon.Text = spec["text"]
                if shape:
                    balloon.BubbleShape = shape
                if end:
                    balloon.EndType = end
                balloon.OriginX, balloon.OriginY = spec["ox"], spec["oy"]
                balloon.X, balloon.Y = spec["bx"], spec["by"]
                balloon.Label = "Step %d" % spec["step"]
            except Exception as err:
                self.report("Step balloons skipped: %s" % err)
                return

    # ---- stage 3 -----------------------------------------------------------
    def _stage_dimensions(self, count):
        doc, view, page = self.doc, self.view, self.page
        for spec in self.plan["dims"]:
            dim = doc.addObject("TechDraw::DrawViewDimension", "ShaftDim")
            page.addView(dim)
            dim.Type = "DistanceX" if spec["kind"] == "h" else "DistanceY"
            dim.MeasureType = "Projected"
            dim.References2D = [(view, "Vertex%d" % (self.n_real + spec["a"])),
                                (view, "Vertex%d" % (self.n_real + spec["b"]))]
            dim.FormatSpec = spec["format"]
            dim.Arbitrary = bool(spec["arbitrary"])
            dim.X = spec["x"]
            dim.Y = spec["y"]
            dim.Label = spec["name"]

        notes = doc.addObject("TechDraw::DrawViewAnnotation", "ShaftNotes")
        page.addView(notes)
        self._add_balloons()
        lines = wrap_notes(self.plan["notes"])
        notes.Text = lines
        notes.TextSize = notes_text_size(len(lines))
        notes.X, notes.Y = NOTES_X, NOTES_Y
        doc.recompute()
        self.done = True
        self.report("Shaft drawing created: page '%s', scale %s, %d dimensions."
                    % (page.Label, "%g:1" % self.scale if self.scale >= 1 else "1:%g" % (1 / self.scale),
                       len(self.plan["dims"])))
