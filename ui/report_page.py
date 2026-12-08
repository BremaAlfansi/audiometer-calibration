from PyQt6.QtCore import QDate, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QDateEdit,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QFileDialog,
    QMessageBox,
    QHeaderView,
    QAbstractItemView
)

from core.calibration_engine import CalibrationEngine
from PyQt6.QtCore import Qt
from reports.report_data import collect_report_data, report_warnings, report_file_name
from reports.pdf_report import PDFReport
from reports.csv_report import export_csv, export_xlsx
from ui.i18n import tr
from ui.style import (
    banner, status_item, style_status_label, setup_table, info_icon, section_title, fit_table_height
)
from ui.result_dialog import ResultDetailDialog


class ReportPage(QWidget):
    retake_requested = pyqtSignal(int, float)
    data_cleared = pyqtSignal()

    def __init__(self, engine: CalibrationEngine):
        super().__init__()

        self.engine = engine

        self.setup_ui()
        self.refresh()

    def setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        title = QLabel(tr("Report"))
        title.setObjectName("pageTitle")
        root.addWidget(title)

        self.device_label = QLabel()
        self.device_label.setObjectName("caption")
        self.device_label.setWordWrap(True)
        root.addWidget(self.device_label)

        # Summary chips
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chips = {key: QLabel() for key in ["measured", "passed", "failed", "missing", "overall"]}
        for label in self.chips.values():
            chips.addWidget(label)
        chips.addStretch(1)
        root.addLayout(chips)

        self.warning_banner = QLabel()
        self.warning_banner.setVisible(False)
        root.addWidget(self.warning_banner)

        grid_header = QHBoxLayout()
        grid_header.addWidget(section_title(tr("Data completeness")))
        grid_header.addWidget(info_icon(tr(
            "Each cell is one planned test point.\n"
            "— = not measured yet. Double-click a cell to see details, retake or delete it."
        )))
        grid_header.addStretch(1)
        root.addLayout(grid_header)

        # One row per test: output level at every frequency, linearity at 1 kHz per dial setting.
        self.point_tables = {}
        for test, title in [("output", tr("Output level (70 dB HL or maximum output)")),
                            ("linearity", tr("Hearing level control linearity at 1 kHz")),
                            ("max_output", tr("Maximum hearing level per frequency")),
                            ("thd", tr("THD at the IEC 60645-1 Table 3 level per frequency"))]:
            label = QLabel(title)
            label.setObjectName("caption")
            root.addWidget(label)
            table = QTableWidget(1, 0)
            table.verticalHeader().setVisible(False)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            table.cellDoubleClicked.connect(lambda _, col, t=test: self.open_point(*self.points[t][col]))
            setup_table(table)
            root.addWidget(table)
            self.point_tables[test] = table
        self.points = {"output": [], "linearity": [], "max_output": [], "thd": []}
        root.addStretch(1)

        buttons = QHBoxLayout()
        pdf_button = QPushButton(tr("Export PDF"))
        pdf_button.setObjectName("primary")
        pdf_button.clicked.connect(self.export_pdf)
        csv_button = QPushButton(tr("Export CSV"))
        csv_button.setObjectName("primary")
        csv_button.clicked.connect(self.export_csv)
        xlsx_button = QPushButton(tr("Export Excel"))
        xlsx_button.clicked.connect(self.export_xlsx)
        clear = QPushButton(tr("New Calibration"))
        clear.setObjectName("danger")
        clear.setToolTip(tr("Delete the calibration and all measurement results"))
        clear.clicked.connect(self.clear_all)

        self.report_date = QDateEdit()
        self.report_date.setCalendarPopup(True)
        self.report_date.setDisplayFormat("yyyy-MM-dd")
        self.report_date.setToolTip(tr("Date printed at the signature and used in the file name"))
        self.report_date.dateChanged.connect(self.on_report_date_changed)

        buttons.addWidget(QLabel(tr("Report date")))
        buttons.addWidget(self.report_date)
        buttons.addSpacing(12)
        buttons.addWidget(pdf_button)
        buttons.addWidget(csv_button)
        buttons.addWidget(xlsx_button)
        buttons.addStretch(1)
        buttons.addWidget(clear)
        root.addLayout(buttons)

    def on_report_date_changed(self, value):
        self.engine.database.save_device_info({"report_date": value.toString("yyyy-MM-dd")})

    def refresh(self):
        data = collect_report_data(self.engine)
        info = data["device_info"]

        self.report_date.blockSignals(True)
        self.report_date.setDate(QDate.fromString(data["report_date"], "yyyy-MM-dd"))
        self.report_date.blockSignals(False)

        device = " ".join(v for v in [info["brand"], info["model"]] if v) or "—"
        self.device_label.setText(
            f"{device}   ·   S/N {info['serial_number'] or '—'}   ·   "
            f"{tr('Earphone')}: {tr(info['earphone_side']) if info['earphone_side'] else '—'}   ·   "
            f"{info['technician'] or '—'}   ·   {info['calibration_date'] or '—'}"
        )

        s = data["summary"]
        style_status_label(self.chips["measured"], None, f"{tr('Measured')} {s['measured']}/{s['planned']}")
        style_status_label(self.chips["passed"], "PASS", f"PASS {s['passed']}")
        style_status_label(self.chips["failed"], "FAIL" if s["failed"] else None, f"FAIL {s['failed']}")
        style_status_label(self.chips["missing"], "FAIL" if s["missing"] else None,
                           f"{tr('Missing')} {s['missing']}")
        verdict = data["conformity"]
        style_status_label(self.chips["overall"], "PASS" if verdict == "PASS" else "FAIL",
                           "IEC 60645-1: " + {"INCOMPLETE": tr("INCOMPLETE"),
                                              "NOT DEMONSTRATED": tr("NOT DEMONSTRATED")}.get(verdict, verdict))

        warnings = report_warnings(data, tr)
        if warnings:
            banner(self.warning_banner, "warn", "⚠ " + "<br>⚠ ".join(warnings))
        else:
            banner(self.warning_banner, "ok", tr("Data complete. Ready to export."))

        coverage = data["coverage"]
        self.points = {"output": data["output_points"], "linearity": data["linearity_points"],
                       "max_output": data["max_points"], "thd": data["thd_points"]}
        for test, points in self.points.items():
            table = self.point_tables[test]
            table.setColumnCount(len(points))
            # Output: one column per frequency. Linearity: one column per dial setting at 1 kHz.
            table.setHorizontalHeaderLabels([
                f"{level:.0f}" if test == "linearity" else f"{f} Hz" for f, level in points
            ])
            for col, (f, level) in enumerate(points):
                result = coverage[(f, level)]
                if result is None:
                    item = status_item(None, "—")
                    item.setToolTip(f"{f} Hz · {level:.0f} dB HL")
                else:
                    status = result["overall_status"]
                    # Linearity has many narrow columns: a mark instead of the word.
                    item = status_item(status, None if test != "linearity" else ("✓" if status == "PASS" else "✗"))
                    tip = (f"{f} Hz · {level:.0f} dB HL → {result['calibrated_db']:.1f} dB SPL "
                           f"({result['level_deviation_db']:+.1f} dB)")
                    if test == "thd":
                        tip += f" · THD {result['thd']:.2f} %"
                    item.setToolTip(tip)
                table.setItem(0, col, item)
            fit_table_height(table)

    def showEvent(self, event):
        super().showEvent(event)
        for table in self.point_tables.values():
            fit_table_height(table)

    def open_point(self, frequency, level_db):
        result = self.engine.coverage().get((frequency, level_db))

        if result is None:
            answer = QMessageBox.question(
                self, tr("Not measured"),
                tr("{freq} Hz / {level:.0f} dB has no result yet. Measure it now?").format(
                    freq=frequency, level=level_db)
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.retake_requested.emit(frequency, level_db)
            return

        action = ResultDetailDialog(result, self).exec()
        if action == ResultDetailDialog.RETAKE:
            self.retake_requested.emit(frequency, level_db)
        elif action == ResultDetailDialog.DELETE:
            answer = QMessageBox.question(
                self, tr("Delete results"),
                tr("Delete {n} result(s)?").format(n=1) + f"\n{frequency} Hz/{level_db:.0f} dB"
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.engine.delete_result(frequency, level_db)
                self.refresh()
                self.data_cleared.emit()

    # Export

    def confirm_export(self, data):
        warnings = report_warnings(data, tr)
        if not warnings:
            return True

        answer = QMessageBox.question(
            self, tr("Report is incomplete"),
            "• " + "\n• ".join(warnings) + "\n\n" + tr("Export anyway? The issues will be listed in the report.")
        )
        return answer == QMessageBox.StandardButton.Yes

    def export_file(self, default_name, file_filter, writer):
        data = collect_report_data(self.engine)
        if not data["results"] and data["reference_point"] is None:
            QMessageBox.warning(self, tr("Nothing to export"), tr("There is no calibration or measurement data yet."))
            return

        if not self.confirm_export(data):
            return

        path, _ = QFileDialog.getSaveFileName(self, tr("Save report"), default_name, file_filter)
        if not path:
            return

        try:
            writer(path, data)
        except Exception as e:
            QMessageBox.warning(self, tr("Export failed"), tr("Could not write the file:") + f"\n{e}")
            return

        QMessageBox.information(self, tr("Exported"), tr("Saved to:") + f"\n{path}")

    def default_name(self, ext):
        return report_file_name(self.engine, ext)

    def export_pdf(self):
        self.export_file(self.default_name(".pdf"), "PDF (*.pdf)", PDFReport.export_calibration_report)

    def export_csv(self):
        self.export_file(self.default_name(".csv"), "CSV (*.csv)", export_csv)

    def export_xlsx(self):
        self.export_file(self.default_name(".xlsx"), "Excel (*.xlsx)", export_xlsx)

    def clear_all(self):
        answer = QMessageBox.warning(
            self, tr("New Calibration"),
            tr("This deletes the calibration and ALL measurement results.\n"
               "Device information and microphone response corrections are kept.\n"
               "Export the report or save the session first if you need it.\n\nContinue?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.engine.clear_all()
        self.refresh()
        self.data_cleared.emit()
