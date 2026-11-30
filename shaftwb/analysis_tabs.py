# SPDX-License-Identifier: LGPL-2.1-or-later
"""The Supports, Components, Duty and Results tabs of the shaft panel."""

import dataclasses
import json

from PySide import QtCore, QtGui, QtWidgets

from shaftwb.analysis import checks, duty as dutymod
from shaftwb.analysis.materials import MATERIALS
from shaftwb.analysis.summary import summary_text

GREEN = QtGui.QColor(190, 235, 190)
RED = QtGui.QColor(255, 170, 170)
BLACK = QtGui.QColor(0, 0, 0)

COMPONENT_TYPES = ["V pulley", "Impeller", "Gear", "Coupling", "Other mass"]
ROLES = ["Drive", "Driven", "None"]
ROLE_KEYS = ["drive", "driven", ""]
SUPPORT_TYPES = ["Bearing (pin)", "Fixed"]
SURFACES = ["machined", "ground", "cold drawn", "hot rolled", "as forged"]
RELIABILITY = [0.5, 0.9, 0.95, 0.99, 0.999, 0.9999]
RELIABILITY_TEXT = ["50 %", "90 %", "95 %", "99 %", "99.9 %", "99.99 %"]

S_STEP, S_POS, S_TYPE, S_THRUST, S_CKN, S_BTYPE = range(6)
C_TYPE, C_STEP, C_POS, C_KG, C_DIA, C_ROLE, C_SHARE, C_RADIAL = range(8)
BALANCE_GRADES = ["None", "G1.0", "G2.5", "G6.3", "G16"]
BEARING_TYPES = ["ball", "roller"]


def material_from_duty(d):
    """Library material with the values the user has edited."""
    base = MATERIALS.get(d.get("material"), MATERIALS["SS316"])
    changes = {}
    for key, attr in (("su", "su"), ("sy", "sy"), ("e", "e"), ("density", "density")):
        if d.get(key):
            changes[attr] = float(d[key])
    return dataclasses.replace(base, **changes) if changes else base


class AnalysisTabs:
    def __init__(self, panel):
        self.panel = panel
        self.last_output = None
        self._building = True
        self._errors = False
        self._build_supports()
        self._build_components()
        self._build_duty()
        self._build_results()
        self._building = False
        self.refresh_info()

    # ------------------------------------------------------------------ helpers
    def step_tables(self):
        """(table, column) pairs that hold a step dropdown."""
        return [(self.support_table, S_STEP), (self.comp_table, C_STEP)]

    def _changed(self, *args):
        if self._building or self.panel._loading:
            return
        self.refresh_info()

    def _spin(self, low, high, decimals, suffix="", value=0.0, step=None):
        w = QtWidgets.QDoubleSpinBox()
        w.setRange(low, high)
        w.setDecimals(decimals)
        if suffix:
            w.setSuffix(suffix)
        if step:
            w.setSingleStep(step)
        w.setValue(value)
        w.valueChanged.connect(self._changed)
        return w

    def _combo(self, items, index=0):
        w = QtWidgets.QComboBox()
        w.addItems(items)
        w.setCurrentIndex(index)
        w.currentIndexChanged.connect(self._changed)
        return w

    def _table_page(self, title, table, add_cb, remove_cb, hint, add_text, remove_text):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.addWidget(table)
        row = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton(add_text)
        remove = QtWidgets.QPushButton(remove_text)
        add.clicked.connect(add_cb)
        remove.clicked.connect(remove_cb)
        row.addWidget(add)
        row.addWidget(remove)
        lay.addLayout(row)
        label = QtWidgets.QLabel(hint)
        label.setWordWrap(True)
        lay.addWidget(label)
        self.panel.tabs.addTab(page, title)

    def _remove_row(self, table):
        row = table.currentRow()
        if row < 0:
            row = table.rowCount() - 1
        if row >= 0:
            table.removeRow(row)
            self._changed()

    # ------------------------------------------------------------------ supports
    def _build_supports(self):
        p = self.panel
        self.support_table = p._make_table(
            ["Step", "Position\n(mm from step start)", "Type", "Thrust\nbearing",
             "Dynamic C\n(kN, 0=skip)", "Bearing\nType"],
            fixed={S_STEP: 130, S_TYPE: 110, S_THRUST: 70, S_BTYPE: 75})
        self._table_page(
            "Supports", self.support_table, lambda: (self.add_support(), self._changed()),
            lambda: self._remove_row(self.support_table),
            "Bearings that hold the shaft. Position 'auto' = middle of the step. Two bearings "
            "are needed (or one 'Fixed' support). 'Thrust bearing' = the bearing that takes "
            "the axial load; mark one. Enter Dynamic C (kN) to compute ISO 281 L10h bearing life.",
            "Add bearing", "Remove selected bearing")

    def add_support(self, step=1, offset=None, kind="pin", axial=False, c_kn=0.0, bearing_type="ball"):
        t = self.support_table
        r = t.rowCount()
        t.insertRow(r)
        t.setCellWidget(r, S_STEP, self.panel._make_step_combo(step))
        t.setItem(r, S_POS, self.panel._item("auto" if offset is None or offset < 0 else "%g" % offset))
        t.setCellWidget(r, S_TYPE, self._combo(SUPPORT_TYPES, 1 if kind == "fixed" else 0))
        t.setCellWidget(r, S_THRUST, self._combo(["No", "Yes"], 1 if axial else 0))
        t.setItem(r, S_CKN, self.panel._item("%g" % c_kn if c_kn else "0"))
        b_idx = BEARING_TYPES.index(bearing_type) if bearing_type in BEARING_TYPES else 0
        t.setCellWidget(r, S_BTYPE, self._combo(["Ball", "Roller"], b_idx))

    # ---------------------------------------------------------------- components
    def _build_components(self):
        p = self.panel
        self.comp_table = p._make_table(
            ["Type", "Step", "Position\\n(mm)", "Weight\\n(kg)", "Diameter\\n(mm)", "Role",
             "Share\\n(%)", "Radial load\\n(kN)"],
            fixed={C_TYPE: 105, C_STEP: 130, C_ROLE: 90})
        self._table_page(
            "Components", self.comp_table, lambda: (self.add_component(), self._changed()),
            lambda: self._remove_row(self.comp_table),
            "Things mounted on the shaft, with their weight (kg) and the step they sit on. "
            "Position 'auto' = middle of the step (for an impeller at the end of the shaft "
            "enter the step length). Role 'Drive' receives the power (V pulley, coupling, "
            "gear); 'Driven' absorbs it (impeller). Diameter: pitch diameter of a V pulley, "
            "or impeller diameter. Share (%): split of the torque if there are several "
            "(auto = equal). Radial load: 'auto' = belt pull (pulley) or vendor method "
            "(impeller); enter kN to override.", "Add component", "Remove selected component")

    def add_component(self, ctype="V pulley", step=1, offset=None, kg=0.0, dia=0.0, role="drive",
                      share=0.0, radial=None):
        t = self.comp_table
        r = t.rowCount()
        t.insertRow(r)
        pnl = self.panel
        t.setCellWidget(r, C_TYPE, self._combo(COMPONENT_TYPES, COMPONENT_TYPES.index(ctype)
                                               if ctype in COMPONENT_TYPES else 4))
        t.setCellWidget(r, C_STEP, pnl._make_step_combo(step))
        t.setItem(r, C_POS, pnl._item("auto" if offset is None or offset < 0 else "%g" % offset))
        t.setItem(r, C_KG, pnl._item("%g" % kg))
        t.setItem(r, C_DIA, pnl._item("%g" % dia))
        t.setCellWidget(r, C_ROLE, self._combo(ROLES, ROLE_KEYS.index(role) if role in ROLE_KEYS else 2))
        t.setItem(r, C_SHARE, pnl._item("auto" if not share else "%g" % share))
        t.setItem(r, C_RADIAL, pnl._item("auto" if radial in (None, "", "auto") else "%g" % radial))

    # --------------------------------------------------------------------- duty
    def _build_duty(self):
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        page = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(page)
        scroll.setWidget(page)

        def heading(text):
            label = QtWidgets.QLabel("<b>%s</b>" % text)
            form.addRow(label)

        apps = [a["application"] for a in dutymod.load_applications()]
        heading("Drive and application")
        self.power = self._spin(0, 100000, 3, " kW", 0.0, 1.0)
        self.speed = self._spin(0, 100000, 2, " rpm", 0.0, 10.0)
        self.app = self._combo(apps, 0)
        self.hours = self._combo([t for _, t in dutymod.HOURS], 2)
        self.sf_override = self._spin(0, 10, 2, "", 0.0, 0.05)
        self.sf_label = QtWidgets.QLabel("")
        self.torque_label = QtWidgets.QLabel("")
        self.rec_label = QtWidgets.QLabel("")
        self.rec_label.setWordWrap(True)
        form.addRow("Power (kW) at the drive", self.power)
        form.addRow("Shaft speed (rpm)", self.speed)
        form.addRow("Application", self.app)
        form.addRow("Operating hours", self.hours)
        form.addRow("Service factor (0 = recommended)", self.sf_override)
        form.addRow("Service factor used", self.sf_label)
        form.addRow("Rated / design torque", self.torque_label)
        form.addRow("Recommended for this class", self.rec_label)

        heading("Loads")
        self.orient = self._combo(["Horizontal", "Vertical (hanging down)"], 0)
        self.gravity = QtWidgets.QCheckBox("Include the shaft weight and the component weights")
        self.gravity.setChecked(True)
        self.gravity.stateChanged.connect(self._changed)
        self.blade = self._spin(0, 90, 1, " deg", 45.0, 1.0)
        self.belt_factor = self._spin(0.5, 5, 2, "", 1.5, 0.1)
        self.belt_dir = self._spin(0, 360, 0, " deg", 0.0, 15.0)
        self.gear_alpha = self._spin(10, 35, 1, " deg", 20.0, 0.5)
        self.gear_beta = self._spin(0, 45, 1, " deg", 0.0, 1.0)
        self.balance_grade = self._combo(BALANCE_GRADES, 0)
        self.peak_mult = self._spin(0, 10, 2, " x", 0.0, 0.5)
        self.peak_mult.setSpecialValueText("none")
        form.addRow("Shaft position", self.orient)
        form.addRow("", self.gravity)
        form.addRow("Impeller blade angle", self.blade)
        form.addRow("Belt pull factor (x 2T/D)", self.belt_factor)
        form.addRow("Belt pull direction (0 = down)", self.belt_dir)
        form.addRow("Gear pressure angle", self.gear_alpha)
        form.addRow("Gear helix angle (0 = spur)", self.gear_beta)
        form.addRow("Dynamic balance grade (ISO 1940)", self.balance_grade)
        form.addRow("Starting / peak torque case", self.peak_mult)

        heading("Material")
        names = list(MATERIALS)
        self.material = self._combo(
            [n + (" (typical - confirm)" if MATERIALS[n].confirm else "") for n in names], names.index("SS316"))
        self._material_names = names
        self.su = self._spin(0, 3000, 0, " MPa", 0.0, 10.0)
        self.sy = self._spin(0, 3000, 0, " MPa", 0.0, 10.0)
        self.e_mod = self._spin(0, 400, 0, " GPa", 0.0, 5.0)
        self.density = self._spin(0, 20000, 0, " kg/m3", 0.0, 50.0)
        self.mat_note = QtWidgets.QLabel("")
        self.mat_note.setWordWrap(True)
        self.material.currentIndexChanged.connect(self._material_changed)
        mat_row = QtWidgets.QHBoxLayout()
        mat_row.addWidget(self.material, 1)
        save_mat_btn = QtWidgets.QPushButton("Save custom...")
        save_mat_btn.clicked.connect(self._save_custom_material)
        mat_row.addWidget(save_mat_btn)
        form.addRow("Material", mat_row)
        form.addRow("Ultimate strength Su", self.su)
        form.addRow("Yield strength Sy", self.sy)
        form.addRow("Young's modulus E", self.e_mod)
        form.addRow("Density", self.density)
        form.addRow("", self.mat_note)

        heading("Fatigue factors")
        self.surface = self._combo(SURFACES, 0)
        self.reliab = self._combo(RELIABILITY_TEXT, 3)
        self.temp = self._spin(-200, 800, 0, " C", 20.0, 10.0)
        self.other = self._spin(0.1, 1.0, 2, "", 1.0, 0.05)
        self.torque_alt = self._spin(0, 100, 0, " %", 0.0, 5.0)
        form.addRow("Surface finish", self.surface)
        form.addRow("Reliability", self.reliab)
        form.addRow("Temperature", self.temp)
        form.addRow("Corrosion / other factor (1 = none)", self.other)
        form.addRow("Torque fluctuation (+/- % of torque)", self.torque_alt)

        heading("Criteria (0 = recommended)")
        self.km = self._spin(0, 5, 2, "", 0.0, 0.25)
        self.kt = self._spin(0, 5, 2, "", 0.0, 0.25)
        self.n_yield = self._spin(0, 10, 2, "", 0.0, 0.1)
        self.n_fatigue = self._spin(0, 10, 2, "", 0.0, 0.1)
        self.slope = self._spin(0, 1, 5, " rad", 0.001, 0.0005)
        self.margin = self._spin(0.1, 1.0, 2, "", 0.7, 0.05)
        form.addRow("ASME shock factor Km", self.km)
        form.addRow("ASME shock factor Kt", self.kt)
        form.addRow("Minimum safety factor, yield", self.n_yield)
        form.addRow("Minimum safety factor, fatigue", self.n_fatigue)
        form.addRow("Largest slope at a bearing", self.slope)
        form.addRow("Operating / critical speed, at most", self.margin)
        reset = QtWidgets.QPushButton("Use recommended values")
        reset.clicked.connect(self._reset_recommended)
        form.addRow("", reset)

        self.panel.tabs.addTab(scroll, "Duty")
        self._material_changed()

    def _material_changed(self, *args):
        name = self._material_names[self.material.currentIndex()]
        m = MATERIALS[name]
        self._building_backup = self._building
        self._building = True
        self.su.setValue(m.su)
        self.sy.setValue(m.sy)
        self.e_mod.setValue(m.e / 1000.0)
        self.density.setValue(m.density)
        self._building = self._building_backup
        self.mat_note.setText(m.note + (" Values are typical: confirm with your certificate." if m.confirm else ""))
        self._changed()

    def _save_custom_material(self):
        from shaftwb.analysis.materials import Material, save_custom_material
        name, ok = QtWidgets.QInputDialog.getText(
            self.panel.form, "Save custom material", "Material name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        mat = Material(
            name=name,
            su=self.su.value(),
            sy=self.sy.value(),
            e=self.e_mod.value() * 1000.0,
            density=self.density.value(),
            confirm=True,
            note="Custom user material saved via panel.",
        )
        save_custom_material(mat)
        self._building = True
        if name not in self._material_names:
            self._material_names.append(name)
            self.material.addItem(name + " (typical - confirm)")
        self.material.setCurrentIndex(self._material_names.index(name))
        self._building = False
        self._material_changed()

    def _reset_recommended(self):
        for w in (self.km, self.kt, self.n_yield, self.n_fatigue, self.sf_override):
            w.setValue(0.0)

    def refresh_info(self):
        d = self.read(light=True)
        app = d["application"]
        rec = dutymod.recommended(app)
        sf = d["service_factor"] or dutymod.service_factor(app, d["hours"])
        t = dutymod.torque_nm(d["power_kw"], d["speed_rpm"])
        self.sf_label.setText("%.2f%s" % (sf, "  (your value)" if d["service_factor"] else "  (recommended)"))
        self.torque_label.setText("%.1f N.m  /  %.1f N.m" % (t, t * sf))
        self.rec_label.setText(
            "%s: ASME Km %.2f, Kt %.2f; safety factors: yield %.1f, fatigue %.1f. Typical industry "
            "practice: confirm with your plant standard." % (
                rec["label"], rec["asme_km"], rec["asme_kt"], rec["n_yield"], rec["n_fatigue"]))
        self.km.setSpecialValueText("recommended (%.2f)" % rec["asme_km"])
        self.kt.setSpecialValueText("recommended (%.2f)" % rec["asme_kt"])
        self.n_yield.setSpecialValueText("recommended (%.1f)" % rec["n_yield"])
        self.n_fatigue.setSpecialValueText("recommended (%.1f)" % rec["n_fatigue"])
        self.sf_override.setSpecialValueText("recommended")

    # ------------------------------------------------------------------ results
    def _build_results(self):
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        top = QtWidgets.QHBoxLayout()
        self.run_button = QtWidgets.QPushButton("Analyse the shaft")
        self.run_button.clicked.connect(self.run)
        self.pdf_button = QtWidgets.QPushButton("Export PDF report...")
        self.pdf_button.clicked.connect(self.export_pdf)
        self.sheet_button = QtWidgets.QPushButton("Export Spreadsheet")
        self.sheet_button.clicked.connect(self.export_spreadsheet)
        self.copy_button = QtWidgets.QPushButton("Copy report text")
        self.copy_button.clicked.connect(self._copy)
        top.addWidget(self.run_button)
        top.addWidget(self.pdf_button)
        top.addWidget(self.sheet_button)
        top.addWidget(self.copy_button)
        lay.addLayout(top)
        self.ccx_check = QtWidgets.QCheckBox("Include 3D CalculiX (ccx) FEM verification (slower)")
        lay.addWidget(self.ccx_check)
        self.result_status = QtWidgets.QLabel("Add the supports and components, enter the duty, then analyse.")
        self.result_status.setWordWrap(True)
        lay.addWidget(self.result_status)
        self.verdict_table = self.panel._make_table(["Check", "Value", "Limit", "Result"])
        self.verdict_table.setMinimumHeight(170)
        lay.addWidget(self.verdict_table)
        self.report = QtWidgets.QPlainTextEdit()
        self.report.setReadOnly(True)
        try:
            self.report.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        except Exception:
            pass
        self.report.setMinimumHeight(240)
        lay.addWidget(self.report)
        self.panel.tabs.addTab(page, "Results")

    def _copy(self):
        QtGui.QGuiApplication.clipboard().setText(self.report.toPlainText())

    # ---------------------------------------------------------------- read/write
    def _parse(self, table, row, col, allow_auto=True):
        """Number from a cell; None if 'auto' / empty; raises ValueError if invalid."""
        item = table.item(row, col)
        text = item.text().strip().replace(",", ".") if item is not None else ""
        if text == "" or (allow_auto and text.lower() == "auto"):
            return None
        value = float(text)
        if value < 0:
            raise ValueError(text)
        return value

    def _mark(self, table, row, col, bad):
        item = table.item(row, col)
        if item is None:
            return
        if bad:
            item.setBackground(QtGui.QBrush(RED))
            item.setForeground(QtGui.QBrush(BLACK))
        else:
            item.setData(QtCore.Qt.BackgroundRole, None)
            item.setData(QtCore.Qt.ForegroundRole, None)

    def read(self, light=False):
        """The duty as a dictionary (the form stored with the shaft)."""
        names = self._material_names
        d = {
            "version": 1,
            "power_kw": self.power.value(), "speed_rpm": self.speed.value(),
            "application": self.app.currentText(),
            "hours": dutymod.HOURS[self.hours.currentIndex()][0],
            "service_factor": self.sf_override.value(),
            "orientation": "vertical" if self.orient.currentIndex() == 1 else "horizontal",
            "gravity": self.gravity.isChecked(),
            "material": names[self.material.currentIndex()],
            "su": self.su.value(), "sy": self.sy.value(), "e": self.e_mod.value() * 1000.0,
            "density": self.density.value(),
            "surface": SURFACES[self.surface.currentIndex()],
            "reliability": RELIABILITY[self.reliab.currentIndex()],
            "temperature_c": self.temp.value(), "other_factor": self.other.value(),
            "torque_alt_pct": self.torque_alt.value(),
            "asme_km": self.km.value(), "asme_kt": self.kt.value(),
            "n_yield": self.n_yield.value(), "n_fatigue": self.n_fatigue.value(),
            "slope_limit": self.slope.value(), "speed_margin": self.margin.value(),
            "blade_angle": self.blade.value(), "belt_factor": self.belt_factor.value(),
            "belt_direction": self.belt_dir.value(),
            "gear_pressure_angle": self.gear_alpha.value(), "gear_helix_angle": self.gear_beta.value(),
            "balance_grade": "" if self.balance_grade.currentIndex() == 0 else self.balance_grade.currentText(),
            "load_cases": ([{"name": "Starting / Peak", "torque_mult": self.peak_mult.value(),
                             "load_mult": self.peak_mult.value()}] if self.peak_mult.value() > 0 else []),
            "supports": [], "components": [],
        }
        if light:
            return d
        errors = False
        pnl = self.panel
        for r in range(self.support_table.rowCount()):
            try:
                off = self._parse(self.support_table, r, S_POS)
                self._mark(self.support_table, r, S_POS, False)
            except ValueError:
                off, errors = None, True
                self._mark(self.support_table, r, S_POS, True)
            try:
                c_kn = self._parse(self.support_table, r, S_CKN) or 0.0
                self._mark(self.support_table, r, S_CKN, False)
            except ValueError:
                c_kn, errors = 0.0, True
                self._mark(self.support_table, r, S_CKN, True)
            d["supports"].append({
                "step": pnl._choice(self.support_table, r, S_STEP) + 1, "offset": off,
                "kind": "fixed" if pnl._choice(self.support_table, r, S_TYPE) == 1 else "pin",
                "axial": pnl._choice(self.support_table, r, S_THRUST) == 1,
                "c_kn": c_kn,
                "bearing_type": BEARING_TYPES[pnl._choice(self.support_table, r, S_BTYPE)]})
        for r in range(self.comp_table.rowCount()):
            vals = {}
            for key, col in (("offset", C_POS), ("weight_kg", C_KG), ("diameter", C_DIA),
                             ("share", C_SHARE), ("radial_kn", C_RADIAL)):
                try:
                    vals[key] = self._parse(self.comp_table, r, col)
                    self._mark(self.comp_table, r, col, False)
                except ValueError:
                    vals[key], errors = None, True
                    self._mark(self.comp_table, r, col, True)
            d["components"].append({
                "type": COMPONENT_TYPES[pnl._choice(self.comp_table, r, C_TYPE)],
                "step": pnl._choice(self.comp_table, r, C_STEP) + 1,
                "role": ROLE_KEYS[pnl._choice(self.comp_table, r, C_ROLE)],
                "offset": vals["offset"], "weight_kg": vals["weight_kg"] or 0.0,
                "diameter": vals["diameter"] or 0.0, "share": vals["share"] or 0.0,
                "radial_kn": vals["radial_kn"]})
        self._errors = errors
        return d

    def to_json(self):
        return json.dumps(self.read())

    def load(self, text):
        """Fill the tabs from the stored JSON text (empty = defaults)."""
        self._building = True
        try:
            d = dutymod.merged_duty(json.loads(text) if text else {})
        except ValueError:
            d = dutymod.merged_duty({})
        names = self._material_names
        self.power.setValue(d["power_kw"])
        self.speed.setValue(d["speed_rpm"])
        apps = [self.app.itemText(i) for i in range(self.app.count())]
        self.app.setCurrentIndex(apps.index(d["application"]) if d["application"] in apps else 0)
        keys = [k for k, _ in dutymod.HOURS]
        self.hours.setCurrentIndex(keys.index(d["hours"]) if d["hours"] in keys else 2)
        self.sf_override.setValue(d["service_factor"])
        self.orient.setCurrentIndex(1 if d["orientation"] == "vertical" else 0)
        self.gravity.setChecked(bool(d["gravity"]))
        if d["material"] in names:
            self.material.setCurrentIndex(names.index(d["material"]))
        self._material_changed()
        for spin, key in ((self.su, "su"), (self.sy, "sy"), (self.density, "density")):
            if d[key]:
                spin.setValue(d[key])
        if d["e"]:
            self.e_mod.setValue(d["e"] / 1000.0)
        if d["surface"] in SURFACES:
            self.surface.setCurrentIndex(SURFACES.index(d["surface"]))
        rel = min(range(len(RELIABILITY)), key=lambda i: abs(RELIABILITY[i] - d["reliability"]))
        self.reliab.setCurrentIndex(rel)
        self.temp.setValue(d["temperature_c"])
        self.other.setValue(d["other_factor"])
        self.torque_alt.setValue(d["torque_alt_pct"])
        for spin, key in ((self.km, "asme_km"), (self.kt, "asme_kt"), (self.n_yield, "n_yield"),
                          (self.n_fatigue, "n_fatigue"), (self.slope, "slope_limit"),
                          (self.margin, "speed_margin"), (self.blade, "blade_angle"),
                          (self.belt_factor, "belt_factor"), (self.belt_dir, "belt_direction"),
                          (self.gear_alpha, "gear_pressure_angle"), (self.gear_beta, "gear_helix_angle")):
            spin.setValue(d[key])
        bg = d.get("balance_grade", "")
        self.balance_grade.setCurrentIndex(BALANCE_GRADES.index(bg) if bg in BALANCE_GRADES else 0)
        lcs = d.get("load_cases") or []
        self.peak_mult.setValue(float(lcs[0]["torque_mult"]) if lcs else 0.0)
        for s in d["supports"]:
            self.add_support(s["step"], s.get("offset"), s.get("kind", "pin"), s.get("axial", False),
                             s.get("c_kn", 0.0), s.get("bearing_type", "ball"))
        for c in d["components"]:
            self.add_component(c.get("type", "Other mass"), c.get("step", 1), c.get("offset"),
                               c.get("weight_kg", 0.0), c.get("diameter", 0.0), c.get("role", ""),
                               c.get("share", 0.0), c.get("radial_kn"))
        self._building = False
        self.refresh_info()

    # ---------------------------------------------------------------------- run
    def run(self):
        pnl = self.panel
        Box = QtWidgets.QMessageBox
        if pnl._dirty and not pnl._apply(quiet=False):
            return
        d = self.read()
        if self._errors:
            Box.warning(pnl.form, "Shaft", "Please correct the highlighted numbers on the "
                                           "Supports / Components tabs first.")
            return
        try:
            from shaftwb.drawing import collect_shaft_data
            data = collect_shaft_data(pnl.obj)
            material = material_from_duty(d)
            inputs, info = dutymod.build_engine_inputs(data, d, material)
            out = checks.analyze(data, inputs, material)
        except ValueError as err:
            self.result_status.setText("The analysis could not run: %s" % err)
            Box.warning(pnl.form, "Shaft", "The analysis could not run:\n\n%s" % err)
            return
        except Exception as err:       # never take FreeCAD down because of a calculation problem
            self.result_status.setText("The analysis failed: %s" % err)
            Box.warning(pnl.form, "Shaft", "The analysis failed:\n\n%s" % err)
            return
        ccx_res = None
        if self.ccx_check.isChecked():
            try:
                QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
                from shaftwb.analysis import calculix_fem
                ccx_res = calculix_fem.run_calculix(data, inputs, material, shaft_obj=pnl.obj)
            except Exception as err:
                Box.warning(pnl.form, "Shaft - 3D CalculiX FEM",
                            "3D CalculiX FEM could not run (1D results are still shown):\n\n%s" % err)
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
        self.last_output = (data, out, info, ccx_res)
        pnl._save_duty()
        self._show(out, info, ccx_res)

    def export_pdf(self):
        pnl = self.panel
        Box = QtWidgets.QMessageBox
        if self.last_output is None or pnl._dirty:
            self.run()
        if self.last_output is None:
            return
        data, out, info, ccx_res = self.last_output
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            pnl.form, "Save Shaft Engineering Report", "shaft_report.pdf", "PDF Files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            from shaftwb.analysis import pdf_report
            title = "%s - Engineering & FEM Report" % (getattr(pnl.obj, "Label", None) or "Shaft")
            pdf_report.write_pdf_report(path, data, out, info=info, ccx_res=ccx_res, title=title)
        except Exception as err:
            Box.warning(pnl.form, "Shaft - PDF Report", "Could not write PDF report:\n\n%s" % err)
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        Box.information(pnl.form, "Shaft - PDF Report", "PDF report saved to:\n%s" % path)

    def export_spreadsheet(self):
        pnl = self.panel
        Box = QtWidgets.QMessageBox
        if self.last_output is None or pnl._dirty:
            self.run()
        if self.last_output is None:
            return
        data, out, info, ccx_res = self.last_output
        try:
            from shaftwb.analysis.spreadsheet_export import export_to_spreadsheet
            sheet = export_to_spreadsheet(pnl.obj.Document, data, out, info=info, ccx_res=ccx_res)
        except Exception as err:
            Box.warning(pnl.form, "Shaft - Spreadsheet", "Could not export spreadsheet:\n\n%s" % err)
            return
        Box.information(pnl.form, "Shaft - Spreadsheet",
                        "Analysis results exported to '%s' in the active document." % sheet.Label)

    def _show(self, out, info, ccx_res=None):
        t = self.verdict_table
        t.setRowCount(0)
        all_ok = True
        for v in out["verdicts"]:
            r = t.rowCount()
            t.insertRow(r)
            value = "%.5f" % v["value"] if abs(v["limit"]) < 0.01 else "%.2f" % v["value"]
            limit = ("%s %.5f" % (v["rule"], v["limit"])) if abs(v["limit"]) < 0.01 else \
                    ("%s %.2f" % (v["rule"] if v["rule"] != "band" else "<=", v["limit"]))
            for c, text in enumerate((v["name"], value, limit, "OK" if v["ok"] else "NOT OK")):
                item = QtWidgets.QTableWidgetItem(text)
                item.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                if c == 3:
                    item.setBackground(QtGui.QBrush(GREEN if v["ok"] else RED))
                    item.setForeground(QtGui.QBrush(BLACK))
                t.setItem(r, c, item)
            all_ok = all_ok and v["ok"]
        t.resizeRowsToContents()
        n_bad = sum(1 for v in out["verdicts"] if not v["ok"])
        self.result_status.setText("All checks passed." if all_ok else
                                   "%d of %d checks NOT OK. See the details below." % (n_bad, len(out["verdicts"])))
        text = summary_text(out, info)
        if ccx_res:
            text += (
                "\n\n3D CALCULIX FEM VERIFICATION\n"
                "  Mesh: %d nodes, %d %s elements (%.1f mm), solved in %.1f s\n"
                "  Peak 3D von Mises stress: %.1f MPa   Max deflection: %.3f mm" % (
                    ccx_res["node_count"], ccx_res["element_count"], ccx_res["element_type"],
                    ccx_res["mesh_size_mm"], ccx_res["elapsed_s"],
                    ccx_res["max_vm_mpa"], ccx_res["max_disp_mm"]
                )
            )
        self.report.setPlainText(text)
