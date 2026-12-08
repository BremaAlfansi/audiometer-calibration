from PyQt6.QtCore import QDate, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QDateEdit,
    QPlainTextEdit,
    QPushButton,
    QGroupBox
)

from core.standards import AUDIOMETER_TYPES, EARPHONE_SIDES
from reports.report_data import missing_device_fields
from ui.i18n import TYPE_HELP, tr
from ui.style import banner, info_icon, s


class DeviceInfoPage(QWidget):
    info_saved = pyqtSignal()
    type_changed = pyqtSignal()  # the test plan follows the audiometer type

    def __init__(self, engine):
        super().__init__()

        self.engine = engine
        self.db = engine.database

        self.setup_ui()
        self.load()

    def setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        title = QLabel(tr("Device Information"))
        title.setObjectName("pageTitle")
        root.addWidget(title)

        group = QGroupBox(tr("Audiometer under test"))
        group.setMaximumWidth(s(820))
        form = QFormLayout(group)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)

        self.brand_input = QLineEdit()
        self.brand_input.setPlaceholderText("Interacoustics")
        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("AD629")
        self.serial_input = QLineEdit()

        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.date_input.setDate(QDate.currentDate())

        self.technician_input = QLineEdit()

        # The type sets the test frequencies and the maximum hearing level to check (IEC 60645-1).
        self.type_combo = QComboBox()
        self.type_combo.addItems(AUDIOMETER_TYPES)
        self.type_combo.activated.connect(self.on_type_chosen)
        type_row = QHBoxLayout()
        type_row.addWidget(self.type_combo, 1)
        type_row.addWidget(info_icon(tr(TYPE_HELP)))

        # IEC 60645-1:2017 13.7.1: each earphone is measured on its own; one report per earphone.
        self.side_combo = QComboBox()
        self.side_combo.addItem("—", "")
        for side in EARPHONE_SIDES:
            self.side_combo.addItem(tr(side), side)
        side_row = QHBoxLayout()
        side_row.addWidget(self.side_combo, 1)
        side_row.addWidget(info_icon(tr(
            "IEC 60645-1:2017 13.7.1: the output is checked on each earphone separately.\n"
            "Measure the right earphone, export the report and save the session; then start a new\n"
            "calibration for the left earphone. The side is printed in the report and its file name."
        )))
        self.earphone_serial_input = QLineEdit()
        self.headband_input = QLineEdit()
        self.headband_input.setPlaceholderText(tr("e.g. 4.5 (measured with a force gauge)"))

        self.notes_input = QPlainTextEdit()
        self.notes_input.setPlaceholderText(tr("Calibrator & microphone used, room temperature / humidity, remarks"))
        self.notes_input.setFixedHeight(100)

        form.addRow(tr("Brand") + " *", self.brand_input)
        form.addRow(tr("Model / Type") + " *", self.model_input)
        form.addRow(tr("Serial number") + " *", self.serial_input)
        form.addRow(tr("Audiometer type (IEC 60645-1)"), type_row)
        form.addRow(tr("Earphone measured") + " *", side_row)
        form.addRow(tr("Earphone serial number"), self.earphone_serial_input)
        form.addRow(tr("Headband static force (N)"), self.headband_input)
        form.addRow(tr("Calibration date"), self.date_input)
        form.addRow(tr("Technician") + " *", self.technician_input)
        form.addRow(tr("Notes"), self.notes_input)

        root.addWidget(group)

        required = QLabel("* " + tr("required for the report"))
        required.setObjectName("caption")
        root.addWidget(required)

        self.status_banner = QLabel()
        self.status_banner.setVisible(False)
        self.status_banner.setMaximumWidth(s(820))
        root.addWidget(self.status_banner)

        button_row = QHBoxLayout()
        self.save_button = QPushButton(tr("Save"))
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self.save)
        button_row.addWidget(self.save_button)
        button_row.addStretch(1)
        root.addLayout(button_row)

        root.addStretch(1)

    def values(self):
        return {
            "brand": self.brand_input.text().strip(),
            "model": self.model_input.text().strip(),
            "serial_number": self.serial_input.text().strip(),
            "calibration_date": self.date_input.date().toString("yyyy-MM-dd"),
            "technician": self.technician_input.text().strip(),
            "earphone_side": self.side_combo.currentData() or "",
            "earphone_serial": self.earphone_serial_input.text().strip(),
            "headband_force_n": self.headband_input.text().strip().replace(",", "."),
            "notes": self.notes_input.toPlainText().strip()
        }

    def load(self):
        info = self.db.get_device_info()

        self.brand_input.setText(info["brand"])
        self.model_input.setText(info["model"])
        self.serial_input.setText(info["serial_number"])
        self.technician_input.setText(info["technician"])
        self.notes_input.setPlainText(info["notes"])
        self.side_combo.setCurrentIndex(max(self.side_combo.findData(info["earphone_side"]), 0))
        self.earphone_serial_input.setText(info["earphone_serial"])
        self.headband_input.setText(info["headband_force_n"])
        self.type_combo.setCurrentText(self.engine.get_audiometer_type())

        if info["calibration_date"]:
            self.date_input.setDate(QDate.fromString(info["calibration_date"], "yyyy-MM-dd"))

    def on_type_chosen(self, index):
        self.engine.apply_audiometer_type(self.type_combo.itemText(index))
        self.type_changed.emit()

    def save(self):
        info = self.values()
        self.db.save_device_info(info)

        missing = missing_device_fields(info)
        if missing:
            banner(self.status_banner, "warn",
                   tr("Saved, but still missing: {fields}").format(fields=", ".join(tr(m) for m in missing)))
        else:
            banner(self.status_banner, "ok", tr("Device information saved."))

        self.info_saved.emit()
