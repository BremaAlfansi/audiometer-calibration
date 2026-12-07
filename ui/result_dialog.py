from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView
)
from PyQt6.QtCore import Qt

from ui.i18n import tr
from ui.style import status_item, style_status_label, setup_table, s


def parameter_names():
    return [tr("Frequency"), tr("Level"), "THD"]


def parameter_rows(result):
    """Per-parameter breakdown: Frequency, Level, THD (same order everywhere)."""
    names = parameter_names()
    return [
        (
            names[0],
            f"{result['frequency']} Hz",
            f"{result['measured_frequency']:.1f} Hz",
            f"± {result['frequency_limit_pct']:g} %",
            result["frequency_status"]
        ),
        (
            # Dial setting in dB HL; the coupler should read HL + RETSPL in dB SPL.
            names[1],
            f"{result['level_db']:.0f} dB HL = {result['expected_spl_db']:.1f} dB SPL",
            f"{result['calibrated_db']:.1f} dB SPL ({result['level_deviation_db']:+.1f})",
            f"± {result['level_limit_db']:g} dB",
            result["level_status"]
        ),
        (
            names[2],
            "—",
            f"{result['thd']:.2f} %",
            f"≤ {result['thd_limit_pct']:g} %",
            result["thd_status"]
        )
    ] + ([(
        # Linearity points: change from the 5 dB lower setting vs. the 5 dB dial change.
        tr("Level step"),
        "5.0 dB",
        f"{5 + result['step_error_db']:.1f} dB ({result['step_error_db']:+.1f})",
        f"± {result['step_limit_db']:g} dB",
        result["step_status"]
    )] if "step_status" in result else [])


def make_parameter_table(rows=3):
    columns = [tr("Parameter"), tr("Target"), tr("Result"), tr("Criterion"), tr("Status")]
    table = QTableWidget(rows, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    row_height = s(36)
    table.horizontalHeader().setFixedHeight(row_height)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    setup_table(table)
    for r in range(rows):
        table.setRowHeight(r, row_height)
    table.setFixedHeight(row_height * (rows + 1) + 4)
    return table


def fill_parameter_table(table, result):
    if result is None:
        for r, name in enumerate(parameter_names()):
            table.setItem(r, 0, QTableWidgetItem(name))
            for c in range(1, 5):
                table.setItem(r, c, status_item(None, "—"))
        return

    for r, (name, target, value, criterion, status) in enumerate(parameter_rows(result)):
        table.setItem(r, 0, QTableWidgetItem(name))
        for c, text in enumerate([target, value, criterion], start=1):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(r, c, item)
        table.setItem(r, 4, status_item(status))


class ResultDetailDialog(QDialog):
    """Small pop-up with the full breakdown of one saved test point."""

    RETAKE = 2
    DELETE = 3

    def __init__(self, result, parent=None):
        super().__init__(parent)

        self.setWindowTitle(f"{result['frequency']} Hz · {result['level_db']:.0f} dB HL")
        self.setMinimumWidth(s(640))

        root = QVBoxLayout(self)
        root.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel(f"{result['frequency']} Hz · {result['level_db']:.0f} dB HL")
        title.setObjectName("pageTitle")
        overall = QLabel()
        style_status_label(overall, result["overall_status"])
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(overall)
        root.addLayout(header)

        table = make_parameter_table(4 if "step_status" in result else 3)
        fill_parameter_table(table, result)
        root.addWidget(table)

        info = QLabel(tr("{raw:.2f} dB (raw) {corr:+.2f} dB (total correction) = {cal:.2f} dB  ·  saved {time}").format(
            raw=result["measured_db"],
            corr=result["gain_correction_db"],
            cal=result["calibrated_db"],
            time=result["timestamp"]
        ))
        info.setObjectName("caption")
        root.addWidget(info)

        buttons = QHBoxLayout()
        retake = QPushButton(tr("Retake"))
        retake.setObjectName("primary")
        retake.clicked.connect(lambda: self.done(self.RETAKE))
        delete = QPushButton(tr("Delete"))
        delete.setObjectName("danger")
        delete.clicked.connect(lambda: self.done(self.DELETE))
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        buttons.addWidget(retake)
        buttons.addWidget(delete)
        buttons.addStretch(1)
        buttons.addWidget(close)
        root.addLayout(buttons)
