from PyQt6.QtCore import Qt, QDate, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QDateEdit,
    QPushButton,
    QGroupBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QMessageBox
)

from core.constants import IEC_FREQUENCIES
from core.standards import (
    STANDARDS, CONFORMITY_RULE, TRANSDUCERS, DEFAULT_TRANSDUCER, AUDIOMETER_TYPES,
    CALIBRATOR_CLASSES, CRITERIA, EQUIPMENT_FIELDS, CONDITION_FIELDS, standard_problems
)
from ui.i18n import tr
from ui import style
from ui.style import (
    banner, setup_table, fit_table_height, two_line_header, info_icon, db_validator, INPUT_BORDER
)

CRITERION_COLUMNS = {1: "limit", 2: "u", 3: "umax"}
NO_DATE = QDate(2000, 1, 1)


def editable_item(text):
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    item.setForeground(QColor(INPUT_BORDER))
    item.setToolTip(tr("Double-click to edit"))
    return item


def fixed_item(text):
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class StandardPage(QWidget):
    settings_changed = pyqtSignal()

    def __init__(self, engine):
        super().__init__()

        self.engine = engine
        self.db = engine.database
        self.filling = False

        self.setup_ui()
        self.load()

    def setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel(tr("Standard & Equipment"))
        title.setObjectName("pageTitle")
        header.addWidget(title)
        header.addWidget(info_icon(CONFORMITY_RULE))
        header.addStretch(1)
        root.addLayout(header)

        self.status_banner = QLabel()
        self.status_banner.setVisible(False)
        root.addWidget(self.status_banner)

        # Side by side on wide screens, stacked on narrow ones (14" laptops at 125-150 %).
        columns = QVBoxLayout() if style.COMPACT else QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        right = QVBoxLayout()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        root.addLayout(columns)

        # Applied standards (read-only)
        standards_group = QGroupBox(tr("Applied standards"))
        standards_layout = QVBoxLayout(standards_group)
        for designation, title_text, use in STANDARDS:
            label = QLabel(f"<b>{designation}</b> — {use}")
            label.setToolTip(title_text)
            label.setWordWrap(True)
            standards_layout.addWidget(label)
        left.addWidget(standards_group)

        # Audiometer type, transducer and RETSPL
        transducer_group = QGroupBox(tr("Audiometer & earphone").replace("&", "&&"))
        transducer_layout = QVBoxLayout(transducer_group)
        form = QFormLayout()
        self.type_combo = QComboBox()
        self.type_combo.addItems(AUDIOMETER_TYPES)
        self.type_combo.currentTextChanged.connect(lambda v: self.save_field("audiometer_type", v))
        self.transducer_combo = QComboBox()
        self.transducer_combo.addItems(list(TRANSDUCERS))
        self.transducer_combo.activated.connect(self.on_transducer_chosen)
        self.coupler_input = QLineEdit()
        self.coupler_input.editingFinished.connect(
            lambda: self.save_field("coupler", self.coupler_input.text().strip()))
        form.addRow(tr("Audiometer type (IEC 60645-1)"), self.type_combo)
        form.addRow(tr("Earphone / RETSPL preset"), self.transducer_combo)
        form.addRow(tr("Coupler / ear simulator"), self.coupler_input)
        transducer_layout.addLayout(form)

        retspl_header = QHBoxLayout()
        retspl_header.addWidget(QLabel(tr("Per frequency (Hz)")))
        retspl_header.addWidget(info_icon(tr(
            "RETSPL: reference equivalent threshold sound pressure level (dB re 20 µPa) from "
            "ISO 389-1:2017 for the earphone and coupler used.\n"
            "Expected level in the coupler = dial setting (dB HL) + RETSPL.\n"
            "Max output: highest dial setting of the audiometer (dB HL), from its manual; "
            "it caps the test levels.\n"
            "Check every value against ISO 389-1:2017 and the manual; double-click to edit."
        )))
        retspl_header.addStretch(1)
        transducer_layout.addLayout(retspl_header)

        self.retspl_table = QTableWidget(2, len(IEC_FREQUENCIES))
        self.retspl_table.setHorizontalHeaderLabels([f"{f}" for f in IEC_FREQUENCIES])
        self.retspl_table.setVerticalHeaderLabels([tr("RETSPL (dB)"), tr("Max output (dB HL)")])
        self.retspl_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.retspl_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.retspl_table.itemChanged.connect(self.on_retspl_edited)
        setup_table(self.retspl_table)
        transducer_layout.addWidget(self.retspl_table)
        left.addWidget(transducer_group)
        left.addStretch(1)

        # Reference equipment (traceability)
        equipment_group = QGroupBox(tr("Reference equipment (traceability)"))
        equipment_form = QFormLayout(equipment_group)
        self.text_inputs = {}
        for key, label, placeholder in EQUIPMENT_FIELDS:
            field = QLineEdit()
            field.setPlaceholderText(tr(placeholder) if placeholder else "")
            field.editingFinished.connect(lambda k=key, w=field: self.save_field(k, w.text().strip()))
            self.text_inputs[key] = field
            if key == "calibrator_serial":
                self.class_combo = QComboBox()
                self.class_combo.addItems(CALIBRATOR_CLASSES)
                self.class_combo.currentTextChanged.connect(lambda v: self.save_field("calibrator_class", v))
                equipment_form.addRow(tr("Calibrator class (IEC 60942)"), self.class_combo)
            equipment_form.addRow(tr(label), field)
            if key == "calibrator_certificate":
                # Blank until entered: the minimum date stands for "not set".
                self.valid_until = QDateEdit()
                self.valid_until.setCalendarPopup(True)
                self.valid_until.setDisplayFormat("yyyy-MM-dd")
                self.valid_until.setMinimumDate(NO_DATE)
                self.valid_until.setSpecialValueText(" ")
                self.valid_until.dateChanged.connect(
                    lambda d: self.save_field("calibrator_valid_until",
                                              "" if d == NO_DATE else d.toString("yyyy-MM-dd")))
                equipment_form.addRow(tr("Certificate valid until"), self.valid_until)
        right.addWidget(equipment_group)

        # Environmental conditions at the time of calibration
        conditions_group = QGroupBox(tr("Environmental conditions"))
        conditions_layout = QGridLayout(conditions_group)
        self.condition_inputs = {}
        for col, (key, label) in enumerate(CONDITION_FIELDS):
            field = QLineEdit()
            field.setValidator(db_validator())
            field.editingFinished.connect(lambda k=key, w=field: self.save_field(k, w.text().strip()))
            self.condition_inputs[key] = field
            conditions_layout.addWidget(QLabel(tr(label)), 0, col)
            conditions_layout.addWidget(field, 1, col)
        self.location_input = QLineEdit()
        self.location_input.setPlaceholderText(tr("Room / laboratory"))
        self.location_input.editingFinished.connect(
            lambda: self.save_field("location", self.location_input.text().strip()))
        conditions_layout.addWidget(QLabel(tr("Location")), 2, 0)
        conditions_layout.addWidget(self.location_input, 3, 0, 1, 3)
        right.addWidget(conditions_group)

        # Acceptance limits and uncertainty
        criteria_group = QGroupBox(tr("Acceptance limits & uncertainty (k = 2)").replace("&", "&&"))
        criteria_layout = QVBoxLayout(criteria_group)
        criteria_hint = QHBoxLayout()
        hint = QLabel(tr("Enter U from your uncertainty budget and Umax from IEC 60645-1:2017 Table 7."))
        hint.setObjectName("caption")
        hint.setWordWrap(True)
        criteria_hint.addWidget(hint, 1)
        criteria_hint.addWidget(info_icon(CONFORMITY_RULE))
        criteria_layout.addLayout(criteria_hint)

        headers = [tr("Quantity"), tr("Acceptance limit (±)"), tr("Lab uncertainty U"), tr("Umax (Table 7)")]
        self.criteria_table = QTableWidget(len(CRITERIA), len(headers))
        self.criteria_table.setHorizontalHeaderLabels([two_line_header(h) for h in headers])
        self.criteria_table.verticalHeader().setVisible(False)
        self.criteria_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.criteria_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.criteria_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.criteria_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.criteria_table.itemChanged.connect(self.on_criterion_edited)
        setup_table(self.criteria_table)
        criteria_layout.addWidget(self.criteria_table)
        right.addWidget(criteria_group)
        right.addStretch(1)

        reset_row = QHBoxLayout()
        reset_button = QPushButton(tr("Reset RETSPL and max output to preset"))
        reset_button.clicked.connect(lambda: self.on_transducer_chosen(self.transducer_combo.currentIndex()))
        reset_row.addWidget(reset_button)
        reset_row.addStretch(1)
        root.addLayout(reset_row)
        root.addStretch(1)

    def showEvent(self, event):
        super().showEvent(event)
        fit_table_height(self.retspl_table)
        fit_table_height(self.criteria_table)

    # Load / save

    def load(self):
        info = self.db.get_device_info()

        # What the combos show must be what the report prints: store the defaults.
        defaults = {
            "audiometer_type": AUDIOMETER_TYPES[0],
            "calibrator_class": CALIBRATOR_CLASSES[1],
            "transducer": DEFAULT_TRANSDUCER,
            "coupler": TRANSDUCERS[info["transducer"] or DEFAULT_TRANSDUCER]["coupler"],
        }
        unset = {key: value for key, value in defaults.items() if not info[key]}
        if unset:
            self.db.save_device_info(unset)
            info.update(unset)

        self.filling = True
        for combo, key in [
            (self.type_combo, "audiometer_type"),
            (self.class_combo, "calibrator_class"),
            (self.transducer_combo, "transducer"),
        ]:
            combo.blockSignals(True)
            combo.setCurrentText(info[key])
            combo.blockSignals(False)

        self.coupler_input.setText(info["coupler"])
        for key, field in self.text_inputs.items():
            field.setText(info[key])
        for key, field in self.condition_inputs.items():
            field.setText(info[key])
        self.location_input.setText(info["location"])

        self.valid_until.blockSignals(True)
        self.valid_until.setDate(QDate.fromString(info["calibrator_valid_until"], "yyyy-MM-dd")
                                 if info["calibrator_valid_until"] else NO_DATE)
        self.valid_until.blockSignals(False)

        self.fill_retspl()
        self.fill_criteria()
        self.filling = False
        self.update_status()

    def save_field(self, key, value):
        if self.filling:
            return
        self.db.save_device_info({key: value})
        self.update_status()
        self.settings_changed.emit()

    def on_transducer_chosen(self, index):
        name = self.transducer_combo.itemText(index)
        self.engine.apply_transducer_preset(name)
        self.coupler_input.setText(TRANSDUCERS[name]["coupler"])
        self.filling = True
        self.fill_retspl()
        self.filling = False
        self.update_status()
        self.settings_changed.emit()

    @staticmethod
    def parse(text):
        try:
            return float(text.strip().replace(",", "."))
        except ValueError:
            return None

    def fill_retspl(self):
        retspl = self.engine.get_retspl()
        max_output = self.engine.get_max_output()
        for col, f in enumerate(IEC_FREQUENCIES):
            self.retspl_table.setItem(0, col, editable_item(f"{retspl[f]:.1f}"))
            self.retspl_table.setItem(1, col, editable_item(f"{max_output[f]:.0f}"))
        fit_table_height(self.retspl_table)

    def on_retspl_edited(self, item):
        if self.filling:
            return
        frequency = IEC_FREQUENCIES[item.column()]
        value = self.parse(item.text())
        if item.row() == 0:
            if value is None or not -20 <= value <= 80:
                QMessageBox.warning(self, tr("Invalid value"), tr("Enter a RETSPL in dB between −20 and 80."))
            else:
                retspl = self.engine.get_retspl()
                retspl[frequency] = value
                self.engine.set_retspl(retspl)
                self.settings_changed.emit()
        else:
            if value is None or not 20 <= value <= 130:
                QMessageBox.warning(self, tr("Invalid value"),
                                    tr("Enter the maximum dial setting in dB HL between 20 and 130."))
            else:
                self.engine.set_max_output(frequency, value)
                self.settings_changed.emit()
        self.filling = True
        self.fill_retspl()
        self.filling = False

    def fill_criteria(self):
        criteria = self.engine.get_criteria()
        for row, (key, label, unit, _) in enumerate(CRITERIA):
            self.criteria_table.setItem(row, 0, fixed_item(f"{tr(label)} ({unit})"))
            for col, field in CRITERION_COLUMNS.items():
                value = criteria[key][field]
                self.criteria_table.setItem(row, col, editable_item("" if value is None else f"{value:g}"))
        fit_table_height(self.criteria_table)

    def on_criterion_edited(self, item):
        if self.filling or item.column() not in CRITERION_COLUMNS:
            return
        key = CRITERIA[item.row()][0]
        field = CRITERION_COLUMNS[item.column()]
        text = item.text().strip()
        value = None if text == "" else self.parse(text)

        if (text and value is None) or (value is not None and value < 0) or (field == "limit" and value is None):
            QMessageBox.warning(self, tr("Invalid value"), tr("Enter a positive number."))
        else:
            self.engine.set_criterion(key, field, value)
            self.settings_changed.emit()

        self.filling = True
        self.fill_criteria()
        self.filling = False
        self.update_status()

    def update_status(self):
        problems = standard_problems(self.db.get_device_info(), self.engine.get_criteria(), tr)
        if problems:
            banner(self.status_banner, "warn", "⚠ " + "<br>⚠ ".join(problems))
        else:
            banner(self.status_banner, "ok", tr("Standard settings complete."))
