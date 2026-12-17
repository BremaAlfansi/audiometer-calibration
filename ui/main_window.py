from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QMainWindow,
    QScrollArea,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QTabWidget,
    QFrame,
    QComboBox,
    QPushButton,
    QFileDialog,
    QMessageBox
)

from core.calibration_engine import CalibrationEngine
from core.constants import APP_NAME, ORG_NAME, REFERENCE_FREQUENCY
from core.session import SESSION_EXTENSION, SessionError, save_session, load_session
from reports.report_data import missing_device_fields, report_file_name
from ui.i18n import tr, LANGUAGES, get_language, set_language
from ui.style import app_stylesheet
from ui.widgets.live_panel import LivePanel
from ui.device_info_page import DeviceInfoPage
from ui.calibration_page import CalibrationPage
from ui.measurement_page import MeasurementPage
from ui.report_page import ReportPage


def scrollable(page):
    """Wrap a tab page so short screens scroll it instead of clipping the window."""
    area = QScrollArea()
    area.setWidget(page)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(f"{APP_NAME} - {ORG_NAME}")
        self.resize(1400, 880)
        self.setStyleSheet(app_stylesheet())

        self.engine = CalibrationEngine()
        self.live_panel = None

        self.build()
        # After the window is up: list what migrating older data changed (shown once).
        QTimer.singleShot(0, self.show_migration_notice)

    def show_migration_notice(self):
        changes = self.engine.pop_migration_notice()
        if not changes:
            return

        def value(item, number):
            if number is None:
                return tr("blank (not required)")
            return f"{number:.1f} dB" if item == "retspl" else f"{number:.0f} dB HL"

        lines = []
        for change in changes:
            name = "RETSPL" if change["item"] == "retspl" else tr("Max output")
            if change.get("kept"):
                lines.append(tr("{name} {freq} Hz: {old} kept (marked as manual entry)").format(
                    name=name, freq=change["frequency"], old=value(change["item"], change["old"])))
            else:
                lines.append(f"{name} {change['frequency']} Hz: {value(change['item'], change['old'])} → "
                             f"{value(change['item'], change['new'])}")
        QMessageBox.information(
            self, tr("Settings updated"),
            tr("Values stored by an earlier version were updated to the corrected presets:") + "\n\n• "
            + "\n• ".join(lines)
        )

    def build(self, tab_index=0):
        """(Re)create every widget, e.g. after the language changes."""
        if self.live_panel is not None:
            self.live_panel.timer.stop()

        self.setup_ui()
        self.connect_signals()
        self.tabs.setCurrentIndex(tab_index)
        self.update_progress()
        self.update_band_target()

    def setup_ui(self):
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left: live readings, visible from every step.
        self.live_panel = LivePanel(self.engine)
        root.addWidget(self.live_panel)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setStyleSheet("color: rgba(255,255,255,0.12);")
        root.addWidget(divider)

        # Right: workflow progress + language + one tab per step.
        right = QVBoxLayout()
        right.setContentsMargins(10, 10, 10, 10)
        right.setSpacing(8)

        top_row = QHBoxLayout()
        self.progress_label = QLabel()
        self.progress_label.setObjectName("caption")
        self.language_combo = QComboBox()
        for code, name in LANGUAGES.items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(list(LANGUAGES).index(get_language()))
        self.language_combo.currentIndexChanged.connect(self.on_language_changed)
        new_button = QPushButton(tr("New Session"))
        new_button.setToolTip(tr("Start on another audiometer: clears the device information, "
                                 "calibration and results"))
        new_button.clicked.connect(self.new_session)
        load_button = QPushButton(tr("Load Session"))
        load_button.setToolTip(tr("Continue a session saved earlier (*{ext})").format(ext=SESSION_EXTENSION))
        load_button.clicked.connect(self.load_session_file)
        save_button = QPushButton(tr("Save Session"))
        save_button.setToolTip(tr("Save all current work to a file to continue later (*{ext})").format(
            ext=SESSION_EXTENSION))
        save_button.clicked.connect(self.save_session)

        top_row.addWidget(self.progress_label)
        top_row.addStretch(1)
        top_row.addWidget(new_button)
        top_row.addWidget(load_button)
        top_row.addWidget(save_button)
        top_row.addSpacing(12)
        top_row.addWidget(QLabel("🌐"))
        top_row.addWidget(self.language_combo)
        right.addLayout(top_row)

        self.tabs = QTabWidget()
        self.device_page = DeviceInfoPage(self.engine)
        self.calibration_page = CalibrationPage(self.engine, self.live_panel)
        self.measurement_page = MeasurementPage(self.engine, self.live_panel)
        self.report_page = ReportPage(self.engine)

        self.pages = [self.device_page, self.calibration_page, self.measurement_page, self.report_page]
        titles = [tr("Device Info"), tr("Calibration"), tr("Measurement"), tr("Report")]
        for number, (page, title) in enumerate(zip(self.pages, titles), start=1):
            self.tabs.addTab(scrollable(page), f"{number}  {title}")
        right.addWidget(self.tabs, 1)

        root.addLayout(right, 1)
        self.setCentralWidget(central)  # deletes the previous central widget, if any

    def connect_signals(self):
        self.device_page.info_saved.connect(self.on_data_changed)

        # The audiometer type sets the test plan (frequencies, maximum hearing level).
        self.device_page.type_changed.connect(self.measurement_page.refresh_table)
        self.device_page.type_changed.connect(self.measurement_page.fill_levels)
        self.device_page.type_changed.connect(self.measurement_page.update_preview)
        self.device_page.type_changed.connect(self.on_data_changed)

        self.calibration_page.calibration_changed.connect(self.measurement_page.update_correction_info)
        self.calibration_page.calibration_changed.connect(self.live_panel.refresh_corrections)
        self.calibration_page.calibration_changed.connect(self.on_data_changed)

        self.measurement_page.frequency_combo.currentIndexChanged.connect(self.update_band_target)

        self.measurement_page.results_changed.connect(self.on_data_changed)
        self.measurement_page.go_to_calibration.connect(self.show_calibration)

        self.report_page.retake_requested.connect(self.show_measurement)
        self.report_page.data_cleared.connect(self.on_report_cleared)

        self.tabs.currentChanged.connect(self.on_tab_changed)

    def on_language_changed(self):
        set_language(self.language_combo.currentData())
        # Defer: the combo emitting this signal is destroyed by the rebuild.
        tab_index = self.tabs.currentIndex()
        QTimer.singleShot(0, lambda: self.build(tab_index))

    def on_data_changed(self):
        self.report_page.refresh()
        self.update_progress()

    def on_report_cleared(self):
        self.calibration_page.refresh()
        self.live_panel.refresh_corrections()
        self.measurement_page.refresh_table()
        self.measurement_page.update_correction_info()
        self.update_progress()

    # Session files

    def session_filter(self):
        return f"{tr('AudiCalPro session')} (*{SESSION_EXTENSION})"

    def has_work(self):
        info = self.engine.database.get_device_info()
        return bool(self.engine.get_results() or self.engine.is_calibrated()
                    or info["brand"] or info["model"] or info["serial_number"])

    def new_session(self):
        if self.has_work():
            box = QMessageBox(QMessageBox.Icon.Question, tr("New Session"), tr(
                "Start a new session for another audiometer?\n\n"
                "Cleared: device information, audiometer type, the 1 kHz calibration and all results.\n"
                "Kept: technician, microphone response corrections.\n\n"
                "Save the current session first?"), parent=self)
            save = box.addButton(tr("Save first"), QMessageBox.ButtonRole.AcceptRole)
            discard = box.addButton(tr("Don't save"), QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(save)
            box.exec()
            if box.clickedButton() is save:
                if not self.save_session():
                    return  # save cancelled or failed: keep the current work
            elif box.clickedButton() is not discard:
                return

        self.engine.new_session()
        self.build(0)
        QMessageBox.information(self, tr("New Session"),
                                tr("New session started. Fill in the device information, then calibrate."))

    def save_session(self):
        """Save to a file the user picks; True when saved."""
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save Session"),
            report_file_name(self.engine, SESSION_EXTENSION, kind="Session"),
            self.session_filter()
        )
        if not path:
            return False

        try:
            save_session(path, self.engine)
        except OSError as e:
            QMessageBox.warning(self, tr("Save failed"), tr("Could not write the file:") + f"\n{e}")
            return False

        QMessageBox.information(self, tr("Session saved"), tr("Saved to:") + f"\n{path}")
        return True

    def load_session_file(self):
        answer = QMessageBox.question(
            self, tr("Load Session"),
            tr("Loading a session replaces the current device info, calibration and results.\n"
               "Save the current session first if you still need it.\n\nContinue?")
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        path, _ = QFileDialog.getOpenFileName(self, tr("Load Session"), "", self.session_filter())
        if not path:
            return

        try:
            saved_at = load_session(path, self.engine)
        except SessionError as e:
            QMessageBox.warning(self, tr("Cannot load session"), str(e))
            return

        self.build(self.tabs.currentIndex())
        QMessageBox.information(self, tr("Session loaded"),
                                tr("Session saved at {time} is loaded.").format(time=saved_at or "—"))
        self.show_migration_notice()  # an older session file may have been migrated

    def show_page(self, page):
        self.tabs.setCurrentIndex(self.pages.index(page))

    def on_tab_changed(self, index):
        if self.pages[index] is self.report_page:
            self.report_page.refresh()
        self.update_band_target()

    def update_band_target(self):
        """Frame the octave band the user is testing: 1 kHz while calibrating,
        the selected frequency while measuring, nothing on the other tabs."""
        page = self.pages[self.tabs.currentIndex()]
        if page is self.calibration_page:
            target = REFERENCE_FREQUENCY
        elif page is self.measurement_page:
            target = self.measurement_page.selected_point()[0]
        else:
            target = None
        self.live_panel.set_target_frequency(target)

    def show_calibration(self):
        self.show_page(self.calibration_page)

    def show_measurement(self, frequency, level_db):
        self.show_page(self.measurement_page)
        self.measurement_page.set_point(frequency, level_db)

    def update_progress(self):
        info = self.engine.database.get_device_info()
        info_missing = missing_device_fields(info)
        summary = self.engine.summary()

        def mark(done):
            return "✔" if done else "○"

        self.progress_label.setText(
            f"{mark(not info_missing)} {tr('Device Info')}   ›   "
            f"{mark(self.engine.is_calibrated())} {tr('Calibration')}   ›   "
            f"{mark(summary['missing'] == 0)} {tr('Measurement')} {summary['measured']}/{summary['planned']}"
        )

    def closeEvent(self, event):
        self.live_panel.timer.stop()
        super().closeEvent(event)
