# SPDX-License-Identifier: LGPL-2.1-or-later
"""The side panel where the user defines steps, threads, keyways and holes."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from shaftwb import standards, tolerances
from shaftwb.profile import build_profile

RED = QtGui.QColor(255, 170, 170)
BLACK = QtGui.QColor(0, 0, 0)

SERIES = standards.THREAD_SERIES                      # ["M", "UNC", "UNF", "UN"]
SERIES_TEXT = ["Metric", "UNC", "UNF", "UN / UNS"]
KEY_ENDS_TEXT = ["Both rounded", "Open at left", "Open at right"]
HOLE_END_TEXT = ["Left", "Right"]
HOLE_KIND_TEXT = ["Plain", "Threaded"]
BOTTOM_TEXT = ["Flat", "Drill point"]
DRILL_ANGLE = 118.0

# column numbers (Steps table)
S_D, S_D2, S_L, S_F, S_TOL, S_NAME = 0, 1, 2, 3, 4, 5
# column numbers (other tables)
T_STEP, T_SERIES, T_PITCH, T_CLASS, T_DESIG = range(5)
K_STEP, K_W, K_T, K_L, K_ENDS, K_OFF, K_ANG = range(7)
H_END, H_KIND, H_DIA, H_DEPTH, H_BOTTOM, H_SERIES, H_PITCH, H_CLASS, H_TDEPTH = range(9)
G_STEP, G_W, G_D, G_OFF = range(4)
SP_STEP, SP_SPEC, SP_L, SP_OFF = range(4)
XH_STEP, XH_DIA, XH_OFF, XH_ANG, XH_KIND, XH_DEP = range(6)
CROSS_HOLE_KIND = ["Through", "Blind"]


def _pad(values, n, default):
    values = list(values)[:n]
    return values + [default] * (n - len(values))


class ProfileView(QtWidgets.QWidget):
    """A small 2D side view of the shaft, redrawn whenever the tables change."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.steps = []           # list of (diameter, length); 0 means "invalid"
        self.thread_steps = set()
        self.keys = []            # list of (step, offset, length, depth)
        self.holes = []           # list of (end, diameter, depth)
        self.setMinimumHeight(140)

    def set_data(self, steps, thread_steps, keys, holes):
        # steps: list of (d1, d2, length) — d2=0 means same as d1 (cylindrical)
        self.steps = steps
        self.thread_steps = set(thread_steps)
        self.keys = keys
        self.holes = holes
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        w, h = self.width(), self.height()
        painter.fillRect(self.rect(), self.palette().base())
        text_color = self.palette().text().color()

        valid = [(d1, d2 if d2 > 0 else d1, l) for d1, d2, l in self.steps if d1 > 0 and l > 0]
        if not valid:
            painter.setPen(text_color)
            painter.drawText(self.rect(), QtCore.Qt.AlignCenter, "Enter positive numbers")
            painter.end()
            return

        total = sum(l for _, _, l in valid)
        biggest = max(d1 for d1, _, _ in valid)
        margin = 16
        scale = min((w - 2 * margin) / total, (h - 2 * margin) / biggest)
        x_left = (w - total * scale) / 2.0
        x_right = x_left + total * scale
        x = x_left
        cy = h / 2.0

        starts = []
        for index, (d1, d2, l) in enumerate(self.steps):
            if d1 <= 0 or l <= 0:
                starts.append(None)
                continue
            d2v = d2 if d2 > 0 else d1
            # Draw trapezoid (polygon) — works for both cyl (d1==d2) and taper.
            pts = QtGui.QPolygonF([
                QtCore.QPointF(x,               cy - d1 * scale / 2.0),
                QtCore.QPointF(x + l * scale,   cy - d2v * scale / 2.0),
                QtCore.QPointF(x + l * scale,   cy + d2v * scale / 2.0),
                QtCore.QPointF(x,               cy + d1 * scale / 2.0),
            ])
            painter.setPen(QtGui.QPen(text_color, 1))
            painter.setBrush(QtGui.QColor(143, 163, 184))
            painter.drawPolygon(pts)
            if (index + 1) in self.thread_steps:  # hatching = threaded step
                painter.setBrush(QtGui.QBrush(QtGui.QColor(40, 60, 90), QtCore.Qt.BDiagPattern))
                painter.drawPolygon(pts)
            painter.setPen(text_color)
            # centre label at the mid-width, mid-height of the step
            label_rect = QtCore.QRectF(x, cy - d1 * scale / 2.0, l * scale, d1 * scale)
            painter.drawText(label_rect, QtCore.Qt.AlignCenter, str(index + 1))
            starts.append((x, cy - d1 * scale / 2.0))
            x += l * scale

        # holes (drawn as empty boxes, biggest first so stepped holes show)
        painter.setPen(QtGui.QPen(text_color, 1))
        painter.setBrush(self.palette().base())
        for end, dia, depth in sorted(self.holes, key=lambda hole: -hole[1]):
            length = min(depth, total) * scale
            x0 = x_left if end == 0 else x_right - length
            painter.drawRect(QtCore.QRectF(x0, cy - dia * scale / 2.0, length, dia * scale))

        # keyways (dark boxes)
        painter.setPen(QtGui.QPen(text_color, 1))
        painter.setBrush(QtGui.QColor(30, 40, 60))
        for step, offset, length, depth in self.keys:
            if 1 <= step <= len(starts) and starts[step - 1] is not None:
                sx, top = starts[step - 1]
                painter.drawRect(QtCore.QRectF(
                    sx + offset * scale, top, length * scale, max(depth * scale, 3.0)))

        pen = QtGui.QPen(QtGui.QColor(192, 57, 43), 1, QtCore.Qt.DashDotLine)
        painter.setPen(pen)
        painter.drawLine(QtCore.QPointF(4, cy), QtCore.QPointF(w - 4, cy))
        painter.end()


class ShaftTaskPanel:
    """Panel shown in the Tasks tab. FreeCAD needs the attribute `form`."""

    def __init__(self, obj):
        self.obj = obj
        self._loading = True
        self._dirty = False       # the tables differ from the 3D model
        self._tx_open = False     # one undo step covers the whole editing session
        self._closed = False
        self._build_error = ""

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Shaft design")
        layout = QtWidgets.QVBoxLayout(self.form)
        layout.addWidget(QtWidgets.QLabel(
            "Steps are numbered from the left end. Values in millimetres."))

        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs)

        self.steps_table = self._make_table(
            ["Diameter\n(mm)", "End Diam\n(0=cyl)", "Length\n(mm)", "Fillet R at\nleft end (mm)",
             "Tolerance\n(e.g. h6, k6)", "Name\n(optional)"])
        self.thread_table = self._make_table(
            ["Step", "Series", "Pitch (mm)\nor TPI", "Class", "Designation"],
            fixed={T_STEP: 130, T_SERIES: 95})
        self.key_table = self._make_table(
            ["Step", "Width b\n(mm)", "Depth t\n(mm)", "Length\n(mm)", "Ends",
             "Offset\n(mm)", "Angle\n(deg)"],
            fixed={K_STEP: 130, K_ENDS: 115})
        self.hole_table = self._make_table(
            ["End", "Type", "Diameter\n(mm)", "Depth\n(mm)", "Bottom", "Series",
             "Pitch (mm)\nor TPI", "Class", "Thread\ndepth (mm)"],
            fixed={H_END: 70, H_KIND: 90, H_BOTTOM: 105, H_SERIES: 95})
        self.groove_table = self._make_table(
            ["Step", "Width\n(mm, auto)", "Depth\n(mm, auto)", "Offset\n(mm, auto)"],
            fixed={G_STEP: 130})
        self.spline_table = self._make_table(
            ["Step", "DIN 5480 Spec\n(e.g. W30x2x14)", "Length\n(mm, auto)", "Offset\n(mm, auto)"],
            fixed={SP_STEP: 130})
        self.cross_hole_table = self._make_table(
            ["Step", "Diameter\n(mm)", "Offset\n(mm, auto)", "Angle\n(deg)", "Type", "Depth\n(if blind)"],
            fixed={XH_STEP: 130, XH_KIND: 85})

        self._add_tab(
            "Steps", self.steps_table, "Add step", self._on_add_step,
            "Remove selected step", self._on_remove_step,
            "Fillet = rounding of the inside corner at the shoulder where the "
            "step starts (0 = none). Needs a different diameter from the step before. "
            "Tolerance = shaft fit class such as h6 or k6 (IS 919 / ISO 286); leave "
            "empty for none. 'Fit table...' shows the limits for the selected step. "
            "Name = what the step is for (e.g. Bearing seat, Impeller seat); the name "
            "is shown in the lists of this panel and in the drawing notes.",
            extra=[("Insert step before", self._on_insert_step),
                   ("Fit table...", self._on_fit_table)])
        self._add_tab(
            "Threads", self.thread_table, "Add thread",
            lambda: self._on_add_row(self._add_thread_row),
            "Remove selected thread",
            lambda: self._on_remove_row(self.thread_table),
            "Pick the step that carries a thread (the step diameter is the thread "
            "diameter). Pitch: 'auto' = standard coarse (Metric) or standard UNC/UNF "
            "pitch. For UN / UNS enter the threads per inch (TPI). Class 'auto' = "
            "2A for UN threads, none for metric; type 'none' to leave it out. "
            "The 3D model stays a plain cylinder; hatching in the preview marks "
            "threaded steps.")
        self._add_tab(
            "Keyways", self.key_table, "Add keyway",
            lambda: self._on_add_row(self._add_key_row),
            "Remove selected keyway",
            lambda: self._on_remove_row(self.key_table),
            "'auto' = standard size for the diameter. 'Both rounded' keyways "
            "are centred unless you give an offset from the left end of the step. "
            "'Open at left/right' keyways start at that end of the step with a "
            "square end (for a keyway that runs out at the shaft end); the offset "
            "is not used. Angle (deg): 0 = top (+Z), 90 = front (+Y), 180 = bottom (-Z) "
            "- set different angles to orient keyways at relative positions rather than "
            "collinear. A keyway longer than its step may continue onto the following "
            "steps of the same diameter.")
        self._add_tab(
            "Holes", self.hole_table, "Add hole",
            lambda: self._on_add_row(self._add_hole_row),
            "Remove selected hole",
            lambda: self._on_remove_row(self.hole_table),
            "Axial holes in the end of the shaft. Depth = length of the "
            "full-diameter part; 'Drill point' adds a 118 degree cone. For a "
            "stepped hole add several rows on the same end. A threaded hole: "
            "Diameter = nominal thread diameter (the model is drilled at the "
            "thread's minor diameter); Pitch / Class as for threads; Thread "
            "depth 'auto' = full depth.")
        self._add_tab(
            "Grooves", self.groove_table, "Add groove",
            lambda: self._on_add_row(self._add_groove_row),
            "Remove selected groove",
            lambda: self._on_remove_row(self.groove_table),
            "DIN 471 circlip / snap-ring grooves. 'auto' = standard width and depth "
            "for the step diameter; offset 'auto' = centred on the step.")
        self._add_tab(
            "Splines", self.spline_table, "Add spline",
            lambda: self._on_add_row(self._add_spline_row),
            "Remove selected spline",
            lambda: self._on_remove_row(self.spline_table),
            "DIN 5480 involute splines (e.g. W30x2x14 or 'auto'). Higher torque capacity "
            "and lower stress concentration than a parallel keyway.")
        self._add_tab(
            "Cross holes", self.cross_hole_table, "Add cross hole",
            lambda: self._on_add_row(self._add_cross_hole_row),
            "Remove selected cross hole",
            lambda: self._on_remove_row(self.cross_hole_table),
            "Holes perpendicular to the shaft axis (e.g. locking pin / bolt holes for "
            "screw conveyors). Offset 'auto' = middle of the step. Angle: 0 = top (+Z), "
            "90 = front (+Y).")

        from shaftwb.analysis_tabs import AnalysisTabs
        self.analysis = AnalysisTabs(self)

        self.preview = ProfileView()
        layout.addWidget(self.preview)

        self.status = QtWidgets.QLabel("")
        layout.addWidget(self.status)

        self.warning = QtWidgets.QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color: #c0392b; font-weight: bold;")
        self.warning.hide()
        layout.addWidget(self.warning)

        bottom = QtWidgets.QHBoxLayout()
        self.auto_check = QtWidgets.QCheckBox("Update 3D model automatically")
        self.auto_check.setChecked(True)
        self.update_button = QtWidgets.QPushButton("Update 3D model")
        bottom.addWidget(self.auto_check)
        bottom.addWidget(self.update_button)
        layout.addLayout(bottom)

        self._timer = QtCore.QTimer(self.form)
        self._timer.setSingleShot(True)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._auto_apply)

        self._load_from_object()
        for table in self._tables().values():
            table.itemChanged.connect(self._on_changed)
        self.steps_table.itemChanged.connect(self._on_step_name_changed)
        self.update_button.clicked.connect(self._on_update_clicked)
        self.auto_check.stateChanged.connect(self._on_auto_toggled)

        self._loading = False
        self._update_display()

    # ---- building the widgets -------------------------------------------
    def _tables(self):
        return {
            "steps": self.steps_table, "threads": self.thread_table,
            "keys": self.key_table, "holes": self.hole_table,
            "grooves": self.groove_table, "splines": self.spline_table,
            "cross_holes": self.cross_hole_table,
        }

    def _make_table(self, headers, fixed=None):
        table = QtWidgets.QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        header = table.horizontalHeader()
        header.setDefaultAlignment(QtCore.Qt.AlignCenter)
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)
        for col, width in (fixed or {}).items():
            header.setSectionResizeMode(col, QtWidgets.QHeaderView.Fixed)
            table.setColumnWidth(col, width)
        table.setWordWrap(True)
        table.setTextElideMode(QtCore.Qt.ElideNone)
        table.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        table.setMinimumHeight(130)
        return table

    def _add_tab(self, title, table, add_text, add_cb, remove_text, remove_cb, hint,
                 extra=()):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.addWidget(table)
        buttons = QtWidgets.QHBoxLayout()
        add_button = QtWidgets.QPushButton(add_text)
        remove_button = QtWidgets.QPushButton(remove_text)
        add_button.clicked.connect(add_cb)
        remove_button.clicked.connect(remove_cb)
        buttons.addWidget(add_button)
        buttons.addWidget(remove_button)
        for text, callback in extra:
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        lay.addLayout(buttons)
        label = QtWidgets.QLabel(hint)
        label.setWordWrap(True)
        lay.addWidget(label)
        self.tabs.addTab(page, title)

    def _item(self, text, editable=True):
        item = QtWidgets.QTableWidgetItem(text)
        if not editable:
            item.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
        return item

    def _make_choice(self, items, current):
        combo = QtWidgets.QComboBox()
        combo.addItems(items)
        combo.setCurrentIndex(min(max(int(current), 0), len(items) - 1))
        combo.currentIndexChanged.connect(self._on_changed)
        return combo

    def _step_labels(self):
        """'1', '2 - Bearing seat', ... for the step dropdowns."""
        n = max(self.steps_table.rowCount(), 1)
        labels = []
        for i in range(n):
            name = self._text(self.steps_table, i, S_NAME) if i < self.steps_table.rowCount() else ""
            labels.append("%d - %s" % (i + 1, name) if name else "%d" % (i + 1))
        return labels

    def _make_step_combo(self, current):
        labels = self._step_labels()
        combo = self._make_choice(labels, int(current) - 1)
        combo.setToolTip("Step number and name")
        return combo

    def _on_step_name_changed(self, item):
        if item.column() == S_NAME and not self._loading:
            self._sync_step_combos()

    def _step_combo_tables(self):
        """(table, column) pairs that hold a step dropdown."""
        pairs = [(self.thread_table, 0), (self.key_table, 0),
                 (self.groove_table, 0), (self.spline_table, 0),
                 (self.cross_hole_table, 0)]
        if getattr(self, "analysis", None) is not None:
            pairs += self.analysis.step_tables()
        return pairs

    def _sync_step_combos(self):
        for table, col in self._step_combo_tables():
            for row in range(table.rowCount()):
                old = table.cellWidget(row, col)
                current = old.currentIndex() + 1 if old is not None else 1
                table.setCellWidget(row, col, self._make_step_combo(current))

    def _add_step_row(self, d, l, f, tol="", name="", d2=0.0, row_at=None):
        row = self.steps_table.rowCount() if row_at is None else row_at
        self.steps_table.insertRow(row)
        for col, value in enumerate((d, d2, l, f)):
            self.steps_table.setItem(row, col, self._item("%g" % value))
        self.steps_table.setItem(row, S_TOL, self._item(tol))
        self.steps_table.setItem(row, S_NAME, self._item(name))

    def _add_thread_row(self, step=1, series="M", pitch_mm=0.0, cls=""):
        table = self.thread_table
        row = table.rowCount()
        table.insertRow(row)
        series_index = SERIES.index(series) if series in SERIES else 0
        shown = standards.pitch_to_input(SERIES[series_index], pitch_mm)
        table.setCellWidget(row, T_STEP, self._make_step_combo(step))
        table.setCellWidget(row, T_SERIES, self._make_choice(SERIES_TEXT, series_index))
        table.setItem(row, T_PITCH, self._item("auto" if shown <= 0 else "%g" % shown))
        table.setItem(row, T_CLASS, self._item(cls or "auto"))
        table.setItem(row, T_DESIG, self._item("", editable=False))

    def _add_key_row(self, step=1, w=0.0, t=0.0, length=0.0, offset=-1.0,
                     angle=0.0, ends=0):
        table = self.key_table
        row = table.rowCount()
        table.insertRow(row)
        table.setCellWidget(row, K_STEP, self._make_step_combo(step))
        table.setItem(row, K_W, self._item("auto" if w <= 0 else "%g" % w))
        table.setItem(row, K_T, self._item("auto" if t <= 0 else "%g" % t))
        table.setItem(row, K_L, self._item("auto" if length <= 0 else "%g" % length))
        table.setCellWidget(row, K_ENDS, self._make_choice(KEY_ENDS_TEXT, ends))
        table.setItem(row, K_OFF, self._item("auto" if offset < 0 else "%g" % offset))
        table.setItem(row, K_ANG, self._item("%g" % angle))

    def _add_hole_row(self, end=0, dia=10.0, depth=20.0, tip=0.0, series="",
                      pitch_mm=0.0, cls="", tdepth=0.0):
        table = self.hole_table
        row = table.rowCount()
        table.insertRow(row)
        series_index = SERIES.index(series) if series in SERIES else 0
        shown = standards.pitch_to_input(SERIES[series_index], pitch_mm)
        table.setCellWidget(row, H_END, self._make_choice(HOLE_END_TEXT, end))
        table.setCellWidget(row, H_KIND, self._make_choice(HOLE_KIND_TEXT, 1 if series else 0))
        table.setItem(row, H_DIA, self._item("%g" % dia))
        table.setItem(row, H_DEPTH, self._item("%g" % depth))
        table.setCellWidget(row, H_BOTTOM, self._make_choice(BOTTOM_TEXT, 1 if tip > 0 else 0))
        table.setCellWidget(row, H_SERIES, self._make_choice(SERIES_TEXT, series_index))
        table.setItem(row, H_PITCH, self._item("auto" if shown <= 0 else "%g" % shown))
        table.setItem(row, H_CLASS, self._item(cls or "auto"))
        table.setItem(row, H_TDEPTH, self._item("auto" if tdepth <= 0 else "%g" % tdepth))

    def _add_groove_row(self, step=1, width=0.0, depth=0.0, offset=-1.0):
        table = self.groove_table
        row = table.rowCount()
        table.insertRow(row)
        table.setCellWidget(row, G_STEP, self._make_step_combo(step))
        table.setItem(row, G_W, self._item("auto" if width <= 0 else "%g" % width))
        table.setItem(row, G_D, self._item("auto" if depth <= 0 else "%g" % depth))
        table.setItem(row, G_OFF, self._item("auto" if offset < 0 else "%g" % offset))

    def _add_spline_row(self, step=1, spec="", length=0.0, offset=-1.0):
        table = self.spline_table
        row = table.rowCount()
        table.insertRow(row)
        table.setCellWidget(row, SP_STEP, self._make_step_combo(step))
        table.setItem(row, SP_SPEC, self._item(spec or "auto"))
        table.setItem(row, SP_L, self._item("auto" if length <= 0 else "%g" % length))
        table.setItem(row, SP_OFF, self._item("auto" if offset < 0 else "%g" % offset))

    def _add_cross_hole_row(self, step=1, dia=8.0, offset=-1.0, angle=0.0, through=1, depth=0.0):
        table = self.cross_hole_table
        row = table.rowCount()
        table.insertRow(row)
        table.setCellWidget(row, XH_STEP, self._make_step_combo(step))
        table.setItem(row, XH_DIA, self._item("%g" % dia))
        table.setItem(row, XH_OFF, self._item("auto" if offset < 0 else "%g" % offset))
        table.setItem(row, XH_ANG, self._item("%g" % angle))
        table.setCellWidget(row, XH_KIND, self._make_choice(CROSS_HOLE_KIND, 0 if through else 1))
        table.setItem(row, XH_DEP, self._item("auto" if depth <= 0 else "%g" % depth))

    def _load_from_object(self):
        o = self.obj
        props = o.PropertiesList
        fillets = list(o.Fillets) if "Fillets" in props else []
        tols = list(o.Tolerances) if "Tolerances" in props else []
        names = list(o.StepNames) if "StepNames" in props else []
        end_dias = list(o.EndDiameters) if "EndDiameters" in props else []
        for i, (d, l) in enumerate(zip(o.Diameters, o.Lengths)):
            d2 = end_dias[i] if i < len(end_dias) else 0.0
            # Treat "same as start" (0 or equal) as 0 so the column stays blank/0.
            if abs(d2 - d) < 1e-9:
                d2 = 0.0
            self._add_step_row(d, l, fillets[i] if i < len(fillets) else 0.0,
                               tols[i] if i < len(tols) else "",
                               names[i] if i < len(names) else "",
                               d2=d2)

        if "ThreadStep" in props:
            n = len(o.ThreadStep)
            series = _pad(o.ThreadSeries, n, "M") if "ThreadSeries" in props else ["M"] * n
            classes = _pad(o.ThreadClass, n, "") if "ThreadClass" in props else [""] * n
            for s, p, se, c in zip(o.ThreadStep, _pad(o.ThreadPitch, n, 0.0), series, classes):
                self._add_thread_row(s, se, p, c)

        if "KeyStep" in props:
            n = len(o.KeyStep)
            ends = _pad(o.KeyEnds, n, 0) if "KeyEnds" in props else [0] * n
            for s, w, t, kl, off, ang, en in zip(
                    o.KeyStep, _pad(o.KeyWidth, n, 0.0), _pad(o.KeyDepth, n, 0.0),
                    _pad(o.KeyLength, n, 0.0), _pad(o.KeyOffset, n, -1.0),
                    _pad(o.KeyAngle, n, 0.0), ends):
                self._add_key_row(s, w, t, kl, off, ang, en)

        if getattr(self, "analysis", None) is not None:
            self.analysis.load(o.DutyJSON if "DutyJSON" in props else "")

        if "HoleEnd" in props:
            n = len(o.HoleEnd)
            for en, dia, depth, tip, se, p, c, td in zip(
                    o.HoleEnd, _pad(o.HoleDia, n, 10.0), _pad(o.HoleDepth, n, 20.0),
                    _pad(o.HoleTip, n, 0.0), _pad(o.HoleSeries, n, ""),
                    _pad(o.HolePitch, n, 0.0), _pad(o.HoleClass, n, ""),
                    _pad(o.HoleThreadDepth, n, 0.0)):
                self._add_hole_row(en, dia, depth, tip, se, p, c, td)

        if "GrooveStep" in props:
            n = len(o.GrooveStep)
            for s, gw, gd, goff in zip(
                    o.GrooveStep, _pad(o.GrooveWidth, n, 0.0),
                    _pad(o.GrooveDepth, n, 0.0), _pad(o.GrooveOffset, n, -1.0)):
                self._add_groove_row(s, gw, gd, goff)

        if "SplineStep" in props:
            n = len(o.SplineStep)
            for s, spec, slen, soff in zip(
                    o.SplineStep, _pad(o.SplineSpec, n, ""),
                    _pad(o.SplineLength, n, 0.0), _pad(o.SplineOffset, n, -1.0)):
                self._add_spline_row(s, spec, slen, soff)

        if "CrossHoleStep" in props:
            n = len(o.CrossHoleStep)
            for s, xdia, xoff, xang, xthru, xdep in zip(
                    o.CrossHoleStep, _pad(o.CrossHoleDia, n, 8.0),
                    _pad(o.CrossHoleOffset, n, -1.0), _pad(o.CrossHoleAngle, n, 0.0),
                    _pad(o.CrossHoleThrough, n, 1), _pad(o.CrossHoleDepth, n, 0.0)):
                self._add_cross_hole_row(s, xdia, xoff, xang, xthru, xdep)

    # ---- buttons -----------------------------------------------------------
    def _on_add_step(self):
        d, l, f, d2 = 30.0, 50.0, 0.0, 0.0
        if self.steps_table.rowCount():
            last = self.steps_table.rowCount() - 1
            d = self._num(self.steps_table, last, S_D) or d
            d2_last = self._num(self.steps_table, last, S_D2, allow_zero=True) or 0.0
            # New step starts at the right-end diameter of the previous step.
            d = d2_last if d2_last > 0 else d
            l = self._num(self.steps_table, last, S_L) or l
        self._add_step_row(d, l, f, d2=d2)
        self._sync_step_combos()
        self._on_changed()

    def _on_insert_step(self):
        table = self.steps_table
        row = table.currentRow()
        if row < 0:
            row = 0
        d = self._num(table, row, S_D) if row < table.rowCount() else 30.0
        d = d or 30.0
        l = 30.0
        # Shift downstream step references by +1 so existing features keep pointing to their step
        saved_idx = []
        for tbl, col in self._step_combo_tables():
            for r in range(tbl.rowCount()):
                w = tbl.cellWidget(r, col)
                if w is not None:
                    cur = w.currentIndex()
                    saved_idx.append((tbl, r, col, cur + 1 if cur >= row else cur))
        self._add_step_row(d, l, 0.0, row_at=row)
        self._sync_step_combos()
        for tbl, r, col, new_idx in saved_idx:
            w = tbl.cellWidget(r, col)
            if w is not None:
                w.blockSignals(True)
                w.setCurrentIndex(min(new_idx, w.count() - 1))
                w.blockSignals(False)
        table.setCurrentCell(row, S_D)
        self._on_changed()

    def _on_remove_step(self):
        table = self.steps_table
        row = table.currentRow()
        if row < 0:
            row = table.rowCount() - 1
        if table.rowCount() <= 1 or row < 0:
            return
        moved = any(
            tbl.cellWidget(r, col) is not None and tbl.cellWidget(r, col).currentIndex() >= row
            for tbl, col in self._step_combo_tables()
            for r in range(tbl.rowCount())
        )
        table.removeRow(row)
        self._sync_step_combos()
        if moved:
            QtWidgets.QMessageBox.information(
                self.form, "Shaft",
                "Threads, keyways, bearings or components on the removed step (or later "
                "steps) were moved to the nearest remaining step. Please check them.")
        self._on_changed()

    def _on_add_row(self, add_row):
        add_row()
        self._on_changed()

    def _on_remove_row(self, table):
        row = table.currentRow()
        if row < 0:
            row = table.rowCount() - 1
        if row >= 0:
            table.removeRow(row)
            self._on_changed()

    def _on_fit_table(self):
        row = self.steps_table.currentRow()
        if row < 0:
            row = 0
        d = self._num(self.steps_table, row, S_D) or 0.0
        if d <= 0:
            QtWidgets.QMessageBox.information(
                self.form, "Shaft", "Select a step with a valid diameter first.")
            return
        try:
            rows = tolerances.help_rows(d)
            guide_rows = tolerances.fit_guide_rows(d)
            brg_rows = tolerances.bearing_fit_rows(d)
        except ValueError as err:
            QtWidgets.QMessageBox.information(self.form, "Shaft", str(err))
            return
        dialog = QtWidgets.QDialog(self.form)
        dialog.setWindowTitle("Shaft fits & Tolerance Guide for step %d: diameter %g mm" % (row + 1, d))
        lay = QtWidgets.QVBoxLayout(dialog)
        lay.addWidget(QtWidgets.QLabel(
            "Limits in mm (IS 2709 / ISO 286 / NSK Table 6.9). Double-click any row to apply "
            "its shaft tolerance class to step %d." % (row + 1)))

        tabs = QtWidgets.QTabWidget()

        def make_ro_table(headers, n_rows):
            tbl = QtWidgets.QTableWidget(n_rows, len(headers))
            tbl.setHorizontalHeaderLabels(headers)
            tbl.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            tbl.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
            return tbl

        def apply_code(code):
            self.steps_table.item(row, S_TOL).setText(code)
            dialog.accept()

        # Tab 1: Preferred Fits Guide (IS 2709 / Table 19.1)
        g_tbl = make_ro_table(
            ["Fit Class", "Type of Fit", "Preferred ISO Fit", "Shaft Code",
             "Shaft Limits (mm)", "Clearance / Interf. (mm)", "Typical Applications"],
            len(guide_rows))
        for r, g in enumerate(guide_rows):
            s_lim = "%s / %s" % (tolerances.format_deviation(g["shaft_upper"]),
                                 tolerances.format_deviation(g["shaft_lower"]))
            c_lim = "%s .. %s" % (tolerances.format_deviation(g["min_clear"]),
                                  tolerances.format_deviation(g["max_clear"]))
            vals = (g["fit_class"], g["fit_name"], g["iso_fit"], g["shaft_code"],
                    s_lim, c_lim, g["applications"])
            for c, text in enumerate(vals):
                g_tbl.setItem(r, c, QtWidgets.QTableWidgetItem(text))
        g_tbl.resizeColumnsToContents()
        g_tbl.horizontalHeader().setStretchLastSection(True)
        g_tbl.cellDoubleClicked.connect(lambda r, _c: apply_code(g_tbl.item(r, 3).text()))
        tabs.addTab(g_tbl, "Preferred Fits Guide (IS 2709)")

        # Tab 2: Bearing Shaft Fits (Table 6.9)
        b_tbl = make_ro_table(
            ["Load Condition", "Shaft Code", "Shaft Limits (mm)", "Examples", "Remarks"],
            len(brg_rows))
        for r, b in enumerate(brg_rows):
            s_lim = "%s / %s" % (tolerances.format_deviation(b["shaft_upper"]),
                                 tolerances.format_deviation(b["shaft_lower"]))
            for c, text in enumerate((b["condition"], b["shaft_code"], s_lim,
                                      b["examples"], b["remarks"])):
                b_tbl.setItem(r, c, QtWidgets.QTableWidgetItem(text))
        b_tbl.resizeColumnsToContents()
        b_tbl.horizontalHeader().setStretchLastSection(True)
        b_tbl.cellDoubleClicked.connect(lambda r, _c: apply_code(b_tbl.item(r, 1).text()))
        tabs.addTab(b_tbl, "Bearing Shaft Fits")

        # Tab 3: All Common Shaft Classes
        table = make_ro_table(["Class", "Upper", "Lower", "Typical use"], len(rows))
        for r, (code, upper, lower, use) in enumerate(rows):
            for c, text in enumerate((code, tolerances.format_deviation(upper),
                                      tolerances.format_deviation(lower), use)):
                table.setItem(r, c, QtWidgets.QTableWidgetItem(text))
        table.resizeColumnsToContents()
        table.horizontalHeader().setStretchLastSection(True)
        table.cellDoubleClicked.connect(lambda r, _c: apply_code(table.item(r, 0).text()))
        tabs.addTab(table, "All Shaft Classes")

        lay.addWidget(tabs)
        lay.addWidget(QtWidgets.QLabel(
            "Typical uses are hints only. Confirm with bearing/component makers' "
            "recommendations and IS 2709 / IS 919."))

        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(dialog.reject)
        lay.addWidget(close)
        dialog.resize(860, 440)
        dialog.exec()

    # ---- reading the tables ------------------------------------------------
    def _num(self, table, row, col, allow_zero=False, allow_auto=False):
        """A positive number, or 'auto', or None if the cell is invalid."""
        item = table.item(row, col)
        text = item.text().strip().replace(",", ".") if item is not None else ""
        if allow_auto and text.lower() in ("", "auto"):
            return "auto"
        if text == "":
            return 0.0 if allow_zero else None
        try:
            value = float(text)
        except ValueError:
            return None
        if value < 0 or (value == 0 and not allow_zero):
            return None
        return value

    def _angle(self, table, row, col):
        item = table.item(row, col)
        text = item.text().strip().replace(",", ".") if item is not None else ""
        if text == "":
            return 0.0
        try:
            return float(text)
        except ValueError:
            return None

    def _text(self, table, row, col):
        item = table.item(row, col)
        return item.text().strip() if item is not None else ""

    def _choice(self, table, row, col):
        widget = table.cellWidget(row, col)
        return widget.currentIndex() if widget is not None else 0

    def _collect(self):
        errors = set()      # (table name, row, column) of invalid cells
        problems = []       # messages that block the 3D update

        # ---- steps
        steps = []
        tols = []
        names = []
        for r in range(self.steps_table.rowCount()):
            d = self._num(self.steps_table, r, S_D)
            d2 = self._num(self.steps_table, r, S_D2, allow_zero=True) or 0.0
            l = self._num(self.steps_table, r, S_L)
            f = self._num(self.steps_table, r, S_F, allow_zero=True)
            for col, v in ((S_D, d), (S_L, l), (S_F, f)):
                if v is None:
                    errors.add(("steps", r, col))
            steps.append((d or 0.0, d2, l or 0.0, f or 0.0))
            code = self._text(self.steps_table, r, S_TOL)
            tols.append(code)
            names.append(self._text(self.steps_table, r, S_NAME)[:40])
            if code and (d or 0.0) > 0:
                try:
                    tolerances.shaft_limits(d, code)
                except ValueError as err:
                    errors.add(("steps", r, S_TOL))
                    problems.append("Step %d: %s." % (r + 1, err))
        bad_steps = sorted({r + 1 for (name, r, c) in errors
                            if name == "steps" and c in (S_D, S_L, S_F)})
        if bad_steps:
            problems.append("Check step(s) %s: enter a number greater than 0 "
                            "(fillet may be 0)." % ", ".join(str(b) for b in bad_steps))
        steps_ok = bool(steps) and all(d > 0 and l > 0 for d, _d2, l, _ in steps)
        dlist = [d for d, _d2, _l, _f in steps]
        llist = [l for _d, _d2, l, _f in steps]

        # ---- threads on steps
        threads, designations, seen = [], [], set()
        t = self.thread_table
        for r in range(t.rowCount()):
            step = self._choice(t, r, T_STEP) + 1
            series = SERIES[self._choice(t, r, T_SERIES)]
            pitch = self._num(t, r, T_PITCH, allow_auto=True)
            cls = self._text(t, r, T_CLASS)
            cls = "" if cls.lower() == "auto" else cls
            d = dlist[step - 1] if step - 1 < len(dlist) else 0.0
            label, pin = "", 0.0
            if pitch is None:
                errors.add(("threads", r, T_PITCH))
                problems.append("Thread %d: pitch must be a number greater than 0 or 'auto'." % (r + 1))
            else:
                pin = 0.0 if pitch == "auto" else pitch
                if d > 0:
                    try:
                        label = standards.resolve_thread(series, d, pin, cls, False)["label"]
                    except ValueError as err:
                        errors.add(("threads", r, T_PITCH))
                        label = "-"
                        problems.append("Thread %d (step %d): %s." % (r + 1, step, err))
            if step in seen:
                errors.add(("threads", r, T_PITCH))
                problems.append("Step %d has more than one thread." % step)
            seen.add(step)
            designations.append(label)
            threads.append((step, series, standards.input_to_pitch(series, pin), cls, label))

        # ---- keyways
        keys, spans = [], []
        k = self.key_table
        for r in range(k.rowCount()):
            step = self._choice(k, r, K_STEP) + 1
            w = self._num(k, r, K_W, allow_auto=True)
            tt = self._num(k, r, K_T, allow_auto=True)
            kl = self._num(k, r, K_L, allow_auto=True)
            ends = self._choice(k, r, K_ENDS)
            off = self._num(k, r, K_OFF, allow_zero=True, allow_auto=True)
            ang = self._angle(k, r, K_ANG)
            checks = [(K_W, w), (K_T, tt), (K_L, kl), (K_ANG, ang)]
            if ends == 0:
                checks.append((K_OFF, off))
            bad = False
            for col, v in checks:
                if v is None:
                    errors.add(("keys", r, col))
                    bad = True
            if bad:
                problems.append("Keyway %d: check the highlighted values." % (r + 1))
                continue
            wv = 0.0 if w == "auto" else w
            tv = 0.0 if tt == "auto" else tt
            lv = 0.0 if kl == "auto" else kl
            ov = -1.0 if (ends != 0 or off in (None, "auto")) else off
            if steps_ok and step - 1 < len(steps):
                try:
                    b, depth, length, offset, room = standards.resolve_keyway(
                        dlist[step - 1], llist[step - 1], wv, tv, lv, ov, ends,
                        standards.run_length(dlist, llist, step))
                except ValueError as err:
                    for col in (K_W, K_T, K_L, K_OFF):
                        errors.add(("keys", r, col))
                    problems.append("Keyway %d (step %d): %s." % (r + 1, step, err))
                    continue
                spans.append((step, offset, length, depth))
            keys.append((step, wv, tv, lv, ov, ang, ends))

        # ---- holes
        holes, hole_view = [], []
        h = self.hole_table
        for r in range(h.rowCount()):
            end = self._choice(h, r, H_END)
            kind = self._choice(h, r, H_KIND)
            dia = self._num(h, r, H_DIA)
            depth = self._num(h, r, H_DEPTH)
            tip = DRILL_ANGLE if self._choice(h, r, H_BOTTOM) == 1 else 0.0
            series = SERIES[self._choice(h, r, H_SERIES)]
            pitch = self._num(h, r, H_PITCH, allow_auto=True)
            cls = self._text(h, r, H_CLASS)
            cls = "" if cls.lower() == "auto" else cls
            tdepth = self._num(h, r, H_TDEPTH, allow_auto=True)
            checks = [(H_DIA, dia), (H_DEPTH, depth)]
            if kind == 1:
                checks += [(H_PITCH, pitch), (H_TDEPTH, tdepth)]
            bad = False
            for col, v in checks:
                if v is None:
                    errors.add(("holes", r, col))
                    bad = True
            if bad:
                problems.append("Hole %d: check the highlighted values." % (r + 1))
                continue
            bore, label, pitch_mm, td = dia, "", 0.0, 0.0
            if kind == 1:
                pin = 0.0 if pitch == "auto" else pitch
                td = 0.0 if tdepth == "auto" else tdepth
                try:
                    info = standards.resolve_thread(series, dia, pin, cls, True)
                except ValueError as err:
                    errors.add(("holes", r, H_PITCH))
                    problems.append("Hole %d: %s." % (r + 1, err))
                    continue
                if td > depth:
                    errors.add(("holes", r, H_TDEPTH))
                    problems.append("Hole %d: thread depth is more than the hole depth." % (r + 1))
                    continue
                bore, label = info["minor"], info["label"]
                pitch_mm = standards.input_to_pitch(series, pin)
            if steps_ok:
                try:
                    standards.check_hole(dlist, llist, end, bore, depth, tip)
                except ValueError as err:
                    errors.add(("holes", r, H_DIA))
                    errors.add(("holes", r, H_DEPTH))
                    problems.append("Hole %d: %s." % (r + 1, err))
                    continue
            holes.append((end, dia, depth, tip, series if kind == 1 else "",
                          pitch_mm, cls if kind == 1 else "", td, label))
            hole_view.append((end, dia, depth))

        # ---- circlip grooves (DIN 471)
        grooves = []
        g_tbl = self.groove_table
        for r in range(g_tbl.rowCount()):
            step = self._choice(g_tbl, r, G_STEP) + 1
            gw = self._num(g_tbl, r, G_W, allow_auto=True)
            gd = self._num(g_tbl, r, G_D, allow_auto=True)
            goff = self._num(g_tbl, r, G_OFF, allow_zero=True, allow_auto=True)
            bad = False
            for col, v in ((G_W, gw), (G_D, gd), (G_OFF, goff)):
                if v is None:
                    errors.add(("grooves", r, col))
                    bad = True
            if bad:
                problems.append("Groove %d: check the highlighted values." % (r + 1))
                continue
            gwv = 0.0 if gw == "auto" else gw
            gdv = 0.0 if gd == "auto" else gd
            gov = -1.0 if goff in (None, "auto") else goff
            if steps_ok and step - 1 < len(steps):
                try:
                    standards.resolve_circlip_groove(dlist[step - 1], llist[step - 1], gwv, gdv, gov)
                except ValueError as err:
                    for col in (G_W, G_D, G_OFF):
                        errors.add(("grooves", r, col))
                    problems.append("Groove %d (step %d): %s." % (r + 1, step, err))
                    continue
            grooves.append((step, gwv, gdv, gov))

        # ---- involute splines (DIN 5480)
        splines = []
        sp_tbl = self.spline_table
        for r in range(sp_tbl.rowCount()):
            step = self._choice(sp_tbl, r, SP_STEP) + 1
            spec = self._text(sp_tbl, r, SP_SPEC)
            spec = "" if spec.lower() in ("", "auto") else spec
            slen = self._num(sp_tbl, r, SP_L, allow_auto=True)
            soff = self._num(sp_tbl, r, SP_OFF, allow_zero=True, allow_auto=True)
            bad = False
            for col, v in ((SP_L, slen), (SP_OFF, soff)):
                if v is None:
                    errors.add(("splines", r, col))
                    bad = True
            if bad:
                problems.append("Spline %d: check the highlighted values." % (r + 1))
                continue
            slv = 0.0 if slen == "auto" else slen
            sov = -1.0 if soff in (None, "auto") else soff
            if steps_ok and step - 1 < len(steps):
                try:
                    standards.resolve_din5480_spline(dlist[step - 1], llist[step - 1], spec, slv, sov)
                except ValueError as err:
                    errors.add(("splines", r, SP_SPEC))
                    problems.append("Spline %d (step %d): %s." % (r + 1, step, err))
                    continue
            splines.append((step, spec, slv, sov))

        # ---- transverse cross-holes
        cross_holes = []
        xh_tbl = self.cross_hole_table
        for r in range(xh_tbl.rowCount()):
            step = self._choice(xh_tbl, r, XH_STEP) + 1
            xdia = self._num(xh_tbl, r, XH_DIA)
            xoff = self._num(xh_tbl, r, XH_OFF, allow_zero=True, allow_auto=True)
            xang = self._angle(xh_tbl, r, XH_ANG)
            thru = 1 if self._choice(xh_tbl, r, XH_KIND) == 0 else 0
            xdep = self._num(xh_tbl, r, XH_DEP, allow_auto=True)
            checks = [(XH_DIA, xdia), (XH_OFF, xoff), (XH_ANG, xang)]
            if not thru:
                checks.append((XH_DEP, xdep))
            bad = False
            for col, v in checks:
                if v is None:
                    errors.add(("cross_holes", r, col))
                    bad = True
            if bad:
                problems.append("Cross hole %d: check the highlighted values." % (r + 1))
                continue
            xov = -1.0 if xoff in (None, "auto") else xoff
            xdv = 0.0 if (thru or xdep in (None, "auto")) else xdep
            if steps_ok and step - 1 < len(steps):
                try:
                    standards.resolve_cross_hole(
                        min(dlist[step - 1], steps[step - 1][1] or dlist[step - 1]),
                        llist[step - 1], xdia, xov, xang, bool(thru), xdv)
                except ValueError as err:
                    for col in (XH_DIA, XH_OFF):
                        errors.add(("cross_holes", r, col))
                    problems.append("Cross hole %d (step %d): %s." % (r + 1, step, err))
                    continue
            cross_holes.append((step, xdia, xov, xang, thru, xdv))

        return {
            "steps": steps, "tols": tols, "names": names, "steps_ok": steps_ok,
            "threads": threads,
            "designations": designations, "keys": keys, "spans": spans,
            "holes": holes, "hole_view": hole_view,
            "grooves": grooves, "splines": splines, "cross_holes": cross_holes,
            "errors": errors, "problems": problems,
        }

    # ---- refreshing the display -------------------------------------------
    def _update_display(self):
        data = self._collect()
        errors = data["errors"]

        for name, table in self._tables().items():
            table.blockSignals(True)
            for r in range(table.rowCount()):
                for c in range(table.columnCount()):
                    item = table.item(r, c)
                    if item is None:
                        continue
                    if (name, r, c) in errors:
                        item.setBackground(QtGui.QBrush(RED))
                        item.setForeground(QtGui.QBrush(BLACK))
                    else:
                        item.setData(QtCore.Qt.BackgroundRole, None)
                        item.setData(QtCore.Qt.ForegroundRole, None)
            if name == "threads":
                for r, text in enumerate(data["designations"]):
                    item = table.item(r, T_DESIG)
                    if item is not None:
                        item.setText(text)
            table.resizeRowsToContents()
            table.blockSignals(False)

        steps = data["steps"]
        self.preview.set_data(
            [(d, d2, l) for d, d2, l, _ in steps],
            [s[0] for s in data["threads"]],
            data["spans"],
            data["hole_view"],
        )

        total = sum(l for d, _d2, l, _ in steps if d > 0 and l > 0)
        self.status.setText(
            "%d steps, total length %g mm; %d thread(s); %d keyway(s); %d hole(s)" % (
                len(steps), total, len(data["threads"]), len(data["keys"]),
                len(data["holes"])))

        lines = list(data["problems"])
        if self._build_error:
            lines.append("3D model could not be built: " + self._build_error)
        if data["steps_ok"]:
            lines += build_profile([(d, d2, l, f) for d, d2, l, f in steps])[1]
        if lines:
            self.warning.setText("\n".join(lines))
            self.warning.show()
        else:
            self.warning.hide()

    def _on_changed(self, *args):
        if self._loading or self._closed:
            return
        self._dirty = True
        self._update_display()
        if self.auto_check.isChecked():
            self._timer.start()   # restarts the 0.5 s countdown

    def _on_auto_toggled(self, *args):
        if self.auto_check.isChecked() and self._dirty:
            self._timer.start()
        else:
            self._timer.stop()

    def _on_update_clicked(self):
        self._timer.stop()
        self._apply(quiet=False)

    def _auto_apply(self):
        if not self._closed:
            self._apply(quiet=True)

    # ---- writing to the shaft object --------------------------------------
    def _write(self, o, data):
        steps = data["steps"]
        o.Diameters = [d1 for d1, _d2, _l, _f in steps]
        o.EndDiameters = [d2 if d2 > 0 else d1 for d1, d2, _l, _f in steps]
        o.Lengths = [l for _d1, _d2, l, _f in steps]
        o.Fillets = [f for _d1, _d2, _l, f in steps]
        o.Tolerances = list(data["tols"])
        o.StepNames = list(data["names"])

        th = data["threads"]
        o.ThreadStep = [int(x[0]) for x in th]
        o.ThreadSeries = [x[1] for x in th]
        o.ThreadPitch = [float(x[2]) for x in th]
        o.ThreadClass = [x[3] for x in th]
        o.ThreadLabel = [x[4] for x in th]

        ks = data["keys"]
        o.KeyStep = [int(x[0]) for x in ks]
        o.KeyWidth = [float(x[1]) for x in ks]
        o.KeyDepth = [float(x[2]) for x in ks]
        o.KeyLength = [float(x[3]) for x in ks]
        o.KeyOffset = [float(x[4]) for x in ks]
        o.KeyAngle = [float(x[5]) for x in ks]
        o.KeyEnds = [int(x[6]) for x in ks]

        hs = data["holes"]
        o.HoleEnd = [int(x[0]) for x in hs]
        o.HoleDia = [float(x[1]) for x in hs]
        o.HoleDepth = [float(x[2]) for x in hs]
        o.HoleTip = [float(x[3]) for x in hs]
        o.HoleSeries = [x[4] for x in hs]
        o.HolePitch = [float(x[5]) for x in hs]
        o.HoleClass = [x[6] for x in hs]
        o.HoleThreadDepth = [float(x[7]) for x in hs]
        o.HoleLabel = [x[8] for x in hs]

        if "GrooveStep" in o.PropertiesList:
            grs = data["grooves"]
            o.GrooveStep = [int(x[0]) for x in grs]
            o.GrooveWidth = [float(x[1]) for x in grs]
            o.GrooveDepth = [float(x[2]) for x in grs]
            o.GrooveOffset = [float(x[3]) for x in grs]

        if "SplineStep" in o.PropertiesList:
            sps = data["splines"]
            o.SplineStep = [int(x[0]) for x in sps]
            o.SplineSpec = [str(x[1]) for x in sps]
            o.SplineLength = [float(x[2]) for x in sps]
            o.SplineOffset = [float(x[3]) for x in sps]

        if "CrossHoleStep" in o.PropertiesList:
            xhs = data["cross_holes"]
            o.CrossHoleStep = [int(x[0]) for x in xhs]
            o.CrossHoleDia = [float(x[1]) for x in xhs]
            o.CrossHoleOffset = [float(x[2]) for x in xhs]
            o.CrossHoleAngle = [float(x[3]) for x in xhs]
            o.CrossHoleThrough = [int(x[4]) for x in xhs]
            o.CrossHoleDepth = [float(x[5]) for x in xhs]

    def _apply(self, quiet=False):
        data = self._collect()
        if data["problems"] or data["errors"]:
            if not quiet:
                QtWidgets.QMessageBox.warning(
                    self.form, "Shaft",
                    "Please fix the highlighted values first:\n\n"
                    + "\n".join(data["problems"]))
            return False
        o = self.obj
        doc = o.Document
        try:
            if not self._tx_open:
                doc.openTransaction("Edit shaft")   # one undo step for the session
                self._tx_open = True
            self._write(o, data)
            doc.recompute()
            failed = "Invalid" in o.State
            message = o.getStatusString() if failed else ""
        except Exception as err:  # keep the panel alive whatever happens
            failed, message = True, str(err)
        self._build_error = message if failed else ""
        if not failed:
            self._dirty = False
        self._update_display()
        if failed and not quiet:
            QtWidgets.QMessageBox.warning(
                self.form, "Shaft",
                "The 3D shape could not be rebuilt:\n\n" + message)
        return not failed

    # ---- FreeCAD task dialog interface ------------------------------------
    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def _save_duty(self):
        """Store the analysis inputs with the shaft (never blocks closing the panel)."""
        try:
            if "DutyJSON" in self.obj.PropertiesList:
                self.obj.DutyJSON = self.analysis.to_json()
        except Exception as err:
            App.Console.PrintWarning("Shaft: could not save the analysis inputs: %s\n" % err)

    def accept(self):
        self._timer.stop()
        self._save_duty()
        if self._dirty and not self._apply(quiet=False):
            return          # keep the panel open so the problem can be fixed
        if self._tx_open:
            self.obj.Document.commitTransaction()
            self._tx_open = False
        self._closed = True
        Gui.Control.closeDialog()

    def reject(self):
        self._timer.stop()
        self._closed = True
        if self._tx_open:   # undo everything done in this session
            doc = self.obj.Document
            doc.abortTransaction()
            self._tx_open = False
            doc.recompute()
        Gui.Control.closeDialog()
