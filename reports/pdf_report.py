import os
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    KeepTogether
)

from core.constants import (
    APP_NAME,
    REFERENCE_FREQUENCY,
    ORG_NAME,
    IEC_FREQUENCIES,
    LEVEL_RESOLUTION_DB,
    PASS,
    FAIL
)
from core.standards import (
    CRITERIA, CONFORMITY_RULE, SIMPLE_DECISION_RULE, VERIFICATION_STATUSES, STEP_LEVEL_RULE_NOTE,
    ACCUMULATED_LIMIT_DB,
    criterion_for_level
)

# How the step limit was applied, printed with the acceptance limits.
STEP_RULE_REPORT = {
    "fixed": "IEC 60645-1:2017 8.4.3, limit = min(0.3 × step, {cap:g} dB) (5 dB step: ±{cap:g} dB at most). "
             "Accumulated deviation from the setting used for calibration: ±{acc:g} dB.",
    "level": "ČMI OOP-C064 / OIML R 104 rule (not part of IEC 60645-1:2017), limit = min(0.3 × step, cap); "
             "cap 1.5 dB below 0 dB HL, 1.4 dB from 0 to below 45 dB HL, 1.2 dB from 45 dB HL. "
             "Accumulated deviation (IEC 60645-1:2017 8.4.3): ±{acc:g} dB.",
}
from reports.report_data import report_warnings

PASS_BG = colors.HexColor("#d4f4dd")
PASS_FG = colors.HexColor("#1b5e20")
FAIL_BG = colors.HexColor("#fbd5d5")
FAIL_FG = colors.HexColor("#8b1a1a")
MISSING_BG = colors.HexColor("#eeeeee")
MISSING_FG = colors.HexColor("#777777")
HEADER_BG = colors.HexColor("#1f3a5f")

DISCLAIMER = (
    "This report states results against IEC 60645-1:2017 using the RETSPL, acceptance limits and "
    "uncertainties listed above. It is an accredited calibration certificate only when issued by a "
    "laboratory accredited to ISO/IEC 17025 for this scope, with a traceable sound calibrator and "
    "measuring chain."
)


# Embedded TrueType font (DejaVu Sans, assets/fonts, license in LICENSE_DEJAVU). Unlike the
# built-in Helvetica it has glyphs for e.g. Č, ≤ and −, so source names print as written.
FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts")
FONT = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"


def register_fonts():
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    for name, filename in [(FONT, "DejaVuSans.ttf"), (FONT_BOLD, "DejaVuSans-Bold.ttf"),
                           ("DejaVuSans-Oblique", "DejaVuSans-Oblique.ttf"),
                           ("DejaVuSans-BoldOblique", "DejaVuSans-BoldOblique.ttf")]:
        pdfmetrics.registerFont(TTFont(name, os.path.join(FONT_DIR, filename)))
    # <b> and <i> in Paragraph markup pick the matching face.
    registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic="DejaVuSans-Oblique",
                       boldItalic="DejaVuSans-BoldOblique")


def pdf_text(text):
    """Escape for Paragraph markup."""
    return escape(text)


def status_style(col, row, status):
    if status == PASS:
        bg, fg = PASS_BG, PASS_FG
    elif status == FAIL:
        bg, fg = FAIL_BG, FAIL_FG
    else:
        bg, fg = MISSING_BG, MISSING_FG
    return [
        ("BACKGROUND", (col, row), (col, row), bg),
        ("TEXTCOLOR", (col, row), (col, row), fg),
        ("FONTNAME", (col, row), (col, row), FONT_BOLD),
    ]


def base_table_style():
    return [
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]


def label_table(rows, widths):
    """Two label/value pairs per row, labels in bold grey."""
    table = Table(rows, colWidths=widths)
    table.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTNAME", (0, 0), (0, -1), FONT_BOLD),
        ("FONTNAME", (2, 0), (2, -1), FONT_BOLD),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#444444")),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor("#444444")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def number(value, fmt="{:g}"):
    return "—" if value is None else fmt.format(value)


def results_table(data, points, with_step, lookup=None, not_required=""):
    """One row per (frequency, dial setting); planned points without a result read MISSING.
    A point with level None is a frequency the type does not require: one row with `not_required`."""
    lookup = lookup or data["coverage"]
    header = ["Freq\n(Hz)", "Dial\n(dB HL)", "Expected\n(dB SPL)", "Measured\n(dB SPL)", "Dev.\n(dB)", "Level"]
    if with_step:
        header += ["Step\nerror (dB)", "Step\nlimit (±dB)", "Step"]
    header += ["Measured\nfreq (Hz)", "Freq", "THD\n(%)", "THD", "Overall"]
    status_cols = {"level_status": 5}
    offset = 3 if with_step else 0
    if with_step:
        status_cols["step_status"] = 8
    status_cols.update({"frequency_status": 7 + offset, "thd_status": 9 + offset, "overall_status": 10 + offset})

    rows, style = [header], base_table_style()
    for i, (frequency, level) in enumerate(points, start=1):
        if level is None:
            rows.append([frequency, not_required] + [""] * (len(header) - 2))
            style += [("SPAN", (1, i), (-1, i)), ("TEXTCOLOR", (1, i), (-1, i), MISSING_FG),
                      ("BACKGROUND", (0, i), (-1, i), MISSING_BG)]
            continue
        r = lookup.get((frequency, level))
        if r is None:
            rows.append([frequency, f"{level:.0f}"] + ["—"] * (len(header) - 3) + ["MISSING"])
            style += status_style(len(header) - 1, i, None)
            continue
        row = [frequency, f"{level:.0f}", f"{r['expected_spl_db']:.1f}", f"{r['calibrated_db']:.1f}",
               f"{r['level_deviation_db']:+.1f}", r["level_status"]]
        if with_step:
            row += [number(r.get("step_error_db"), "{:+.1f}"), number(r.get("step_limit_db"), "{:.1f}"),
                    r.get("step_status", "—")]
        row += [f"{r['measured_frequency']:.1f}", r["frequency_status"], f"{r['thd']:.2f}",
                r["thd_status"], r["overall_status"]]
        rows.append(row)
        for key, col in status_cols.items():
            style += status_style(col, i, r.get(key))
    if with_step:
        # 14 columns: fixed widths and a smaller font keep the table inside the 180 mm text width.
        widths = [11, 12, 15, 15, 11, 13, 13, 14, 12, 16, 12, 10, 12, 14]
        table = Table(rows, colWidths=[w * mm for w in widths], repeatRows=1)
        style += [("FONTSIZE", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                  ("RIGHTPADDING", (0, 0), (-1, -1), 2)]
    else:
        table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


def accumulated_table(data):
    """IEC 60645-1:2017 8.4.3: accumulated deviation from attenuator linearity at every
    1 kHz setting, measured from the setting used for calibration; limit 1.5 dB."""
    reference = data["linearity_reference_db"]
    header = ["Dial\n(dB HL)", "Dial change\n(dB)", "Measured\nchange (dB)", "Accumulated\ndev. (dB)",
              "Limit\n(±dB)", "Status"]
    rows, style = [header], base_table_style()
    for i, (frequency, level) in enumerate(data["linearity_points"], start=1):
        r = data["coverage"].get((frequency, level))
        if r is None or r.get("accumulated_status") is None:
            rows.append([f"{level:.0f}", f"{level - reference:+.0f}", "—", "—", "1.5",
                         "MISSING" if r is None else "NO REF."])
            style += status_style(5, i, None)
            continue
        deviation = r["accumulated_deviation_db"]
        rows.append([f"{level:.0f}", f"{level - reference:+.0f}", f"{level - reference + deviation:+.1f}",
                     f"{deviation:+.1f}", f"{r['accumulated_limit_db']:.1f}", r["accumulated_status"]])
        style += status_style(5, i, r["accumulated_status"])
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


def max_level_table(data):
    """Maximum hearing level test: one row per frequency. PASS when the measured SPL reaches
    RETSPL + MaxHL - level tolerance. Frequencies without a requirement say so."""
    header = ["Freq\n(Hz)", "MaxHL\n(dB HL)", "Required\n>= (dB SPL)", "Measured\n(dB SPL)", "Margin\n(dB)",
              "Max", "Measured\nfreq (Hz)", "Freq", "THD\n(%)", "THD", "Overall"]
    status_cols = {"max_status": 5, "frequency_status": 7, "thd_status": 9, "overall_status": 10}
    planned = dict(data["max_points"])
    rows, style = [header], base_table_style()
    for i, f in enumerate(IEC_FREQUENCIES, start=1):
        if f not in planned:
            rows.append([f, f"Not required for {data['audiometer_type']}"] + [""] * (len(header) - 2))
            style += [("SPAN", (1, i), (-1, i)), ("TEXTCOLOR", (1, i), (-1, i), MISSING_FG),
                      ("BACKGROUND", (0, i), (-1, i), MISSING_BG)]
            continue
        level = planned[f]
        limit = data["criteria"][criterion_for_level(f)]["limit"]
        required = data["retspl"][f] + level - limit
        r = data["coverage"].get((f, level))
        max_text = f"{level:.0f}" + ("*" if f in data["manual"]["max_output"] else "")
        if r is None:
            rows.append([f, max_text, f"{required:.1f}"] + ["—"] * (len(header) - 4) + ["MISSING"])
            style += status_style(len(header) - 1, i, None)
            continue
        rows.append([f, max_text, f"{required:.1f}", f"{r['calibrated_db']:.1f}", f"{r['max_margin_db']:+.1f}",
                     r["max_status"], f"{r['measured_frequency']:.1f}", r["frequency_status"],
                     f"{r['thd']:.2f}", r["thd_status"], r["overall_status"]])
        for key, col in status_cols.items():
            style += status_style(col, i, r.get(key))
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


class PDFReport:
    @staticmethod
    def export_calibration_report(file_path, data):
        doc = SimpleDocTemplate(
            file_path,
            pagesize=A4,
            leftMargin=15 * mm,
            rightMargin=15 * mm,
            topMargin=15 * mm,
            bottomMargin=15 * mm,
            title="Audiometer Calibration Report"
        )
        register_fonts()
        styles = getSampleStyleSheet()
        for style in styles.byName.values():
            if hasattr(style, "fontName"):  # list styles have none
                style.fontName = FONT_BOLD if "Bold" in style.fontName else FONT
        small = ParagraphStyle("small", parent=styles["Normal"], fontSize=8, leading=10)
        cell = ParagraphStyle("cell", parent=small, fontSize=7.5, leading=9)
        h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, spaceBefore=8, spaceAfter=4)

        info = data["device_info"]
        summary = data["summary"]
        verdict = data["conformity"]
        elements = []

        def v(key):
            # Plain text for table cells; wrap in escape() inside Paragraph markup.
            return info.get(key) or "—"

        elements.append(Paragraph("Audiometer Calibration Report", styles["Title"]))
        elements.append(Paragraph(
            f"According to IEC 60645-1:2017 and ISO 389-1:2017 · {escape(APP_NAME)} · {escape(ORG_NAME)} · "
            f"Generated {data['generated']}", small
        ))
        elements.append(Spacer(1, 6))

        # 1. Item calibrated
        elements.append(Paragraph("1. Audiometer under Test", h2))
        elements.append(label_table([
            ["Brand", v("brand"), "Calibration date", v("calibration_date")],
            ["Model / Type", v("model"), "Audiometer type", v("audiometer_type")],
            ["Serial number", v("serial_number"), "Earphone", v("transducer")],
            ["Technician", v("technician"), "Report date", data["report_date"]],
            ["Earphone side", v("earphone_side"), "Earphone S/N", v("earphone_serial")],
            ["Headband force", (v("headband_force_n") + " N") if info.get("headband_force_n") else v("headband_force_n"),
             "", ""],
        ], [30 * mm, 58 * mm, 32 * mm, 60 * mm]))
        if info["notes"]:
            elements.append(Spacer(1, 3))
            elements.append(Paragraph("<b>Notes:</b> " + pdf_text(info["notes"]).replace("\n", "<br/>"), small))

        # 2. Standards and method
        elements.append(Paragraph("2. Standards and Method", h2))
        std_rows = [["Standard", "Used for"]]
        for designation, _, use in data["standards"]:
            std_rows.append([designation, Paragraph(escape(use), cell)])
        std_table = Table(std_rows, colWidths=[38 * mm, 142 * mm])
        std_style = base_table_style() + [("ALIGN", (1, 1), (1, -1), "LEFT")]
        std_table.setStyle(TableStyle(std_style))
        elements.append(std_table)
        elements.append(Spacer(1, 3))
        elements.append(Paragraph(
            f"Method: the earphone output is measured in the {escape(v('coupler'))} with the measuring chain below. "
            f"The chain is referred to the sound calibrator at {REFERENCE_FREQUENCY} Hz. "
            "For each dial setting the expected sound pressure level is L(expected) = dial setting (dB HL) + "
            "RETSPL (ISO 389-1:2017); the deviation is L(measured) - L(expected).", small
        ))

        # 3. Reference equipment and conditions: only what was recorded (older sessions may carry these).
        elements.append(Paragraph("3. Reference Equipment and Conditions", h2))
        recorded = [(label, f"{info[key]}{unit}") for key, label, unit in [
            ("calibrator_model", "Sound calibrator", ""), ("calibrator_serial", "Calibrator S/N", ""),
            ("calibrator_certificate", "Certificate no.", ""), ("calibrator_valid_until", "Valid until", ""),
            ("meter_model", "Meter / microphone", ""), ("meter_serial", "Meter S/N", ""),
            ("temperature_c", "Temperature", " °C"), ("humidity_pct", "Relative humidity", " %"),
            ("pressure_kpa", "Static pressure", " kPa"), ("location", "Location", ""),
            ("meter_max_spl", "Max SPL of chain", " dB SPL"),
        ] if info.get(key)]
        recorded.insert(0, ("Coupler", info["coupler"]))
        if len(recorded) % 2:
            recorded.append(("", ""))
        elements.append(label_table(
            [[*recorded[i], *recorded[i + 1]] for i in range(0, len(recorded), 2)],
            [30 * mm, 58 * mm, 32 * mm, 60 * mm]))
        if len([r for r in recorded if r[0]]) == 1:
            elements.append(Spacer(1, 2))
            elements.append(Paragraph(
                "Sound calibrator, measuring chain and room conditions: see Notes in section 1.", small))

        # 4. Acceptance limits, uncertainty, decision rule
        with_u = data["uncertainty_entered"]
        criteria_block = [Paragraph("4. Acceptance Limits, Uncertainty and Decision Rule" if with_u
                                    else "4. Acceptance Limits and Decision Rule", h2)]
        crit_style = base_table_style()
        if with_u:
            crit_rows = [["Quantity", "Acceptance limit (±)", "Lab uncertainty U (k=2)", "Umax (Table 7)", "U <= Umax"]]
            for i, (key, label, unit, _) in enumerate(CRITERIA, start=1):
                c = data["criteria"][key]
                ok = None if c["u"] is None or c["umax"] is None else (PASS if c["u"] <= c["umax"] + 1e-9 else FAIL)
                crit_rows.append([label, f"{c['limit']:g} {unit}", number(c["u"], "{:g} " + unit),
                                  number(c["umax"], "{:g} " + unit), ok or "NOT SET"])
                crit_style += status_style(4, i, ok)
            widths = [44 * mm, 34 * mm, 38 * mm, 34 * mm, 30 * mm]
        else:
            crit_rows = [["Quantity", "Acceptance limit (±)"]]
            for key, label, unit, _ in CRITERIA:
                crit_rows.append([label, f"{data['criteria'][key]['limit']:g} {unit}"])
            widths = [90 * mm, 90 * mm]
        crit_table = Table(crit_rows, colWidths=widths)
        crit_table.setStyle(TableStyle(crit_style))
        criteria_block.append(crit_table)
        criteria_block.append(Spacer(1, 3))
        criteria_block.append(Paragraph(
            "<b>Level step limit:</b> " + pdf_text(STEP_RULE_REPORT[data["step_rule"]].format(
                cap=data["criteria"]["step"]["limit"], acc=ACCUMULATED_LIMIT_DB)), small))
        criteria_block.append(Paragraph(
            f"<b>Frequency limit:</b> ±{data['criteria']['frequency']['limit']:g} % for "
            f"{escape(data['audiometer_type'])} (IEC 60645-1:2017 6.2.2: ±1 % Type 1 and 2, ±2 % Type 3 and 4).",
            small))
        if data["step_rule"] == "level":
            criteria_block.append(Paragraph("<i>" + pdf_text(STEP_LEVEL_RULE_NOTE) + "</i>", small))
        criteria_block.append(Paragraph(
            "<b>Decision rule:</b> " + escape(CONFORMITY_RULE if with_u else SIMPLE_DECISION_RULE), small))
        elements.append(KeepTogether(criteria_block))

        # 4.1 Traceability: source and verification status of every value used
        trace_rows = [["Value", "Source", "Verification status"]]
        trace_style = base_table_style() + [("ALIGN", (0, 1), (1, -1), "LEFT")]
        for i, (key, trace) in enumerate(data["traceability"].items(), start=1):
            status = trace["status"]
            trace_rows.append([Paragraph(pdf_text(trace["label"]), cell), Paragraph(pdf_text(trace["source"]), cell),
                               Paragraph(pdf_text(VERIFICATION_STATUSES.get(status, status)), cell)])
            if status == "original":
                trace_style += status_style(2, i, PASS)
            elif status == "none":
                trace_style += status_style(2, i, FAIL)
        trace_table = Table(trace_rows, colWidths=[48 * mm, 92 * mm, 40 * mm], repeatRows=1)
        trace_table.setStyle(TableStyle(trace_style))
        trace_block = [Paragraph("4.1 Traceability of Values", h2), trace_table]
        if data["manual"]["retspl"] or data["manual"]["max_output"]:
            trace_block += [Spacer(1, 2), Paragraph(
                "Values marked * in section 5 were entered manually by the operator "
                "(e.g. from the audiometer manual) and are not covered by the source above.", small)]
        elements.append(KeepTogether(trace_block))

        # 5. Reference calibration (1 kHz) + RETSPL / correction per frequency
        cal_block = [Paragraph(f"5. Reference Calibration ({REFERENCE_FREQUENCY} Hz) and Corrections", h2)]
        cal_rows = [["Frequency (Hz)", "Measured (dB)", "Calibrator (dB)",
                     "Gain Correction (dB)", "Corrected (dB)", "Status"]]
        cal_style = base_table_style()
        p = data["reference_point"]
        if p is None:
            cal_rows.append([REFERENCE_FREQUENCY, "—", "—", "—", "—", "NOT CALIBRATED"])
            cal_style += status_style(5, 1, None)
        else:
            cal_rows.append([
                REFERENCE_FREQUENCY, f"{p['measured_db']:.2f}", f"{p['reference_db']:.2f}",
                f"{p['gain_correction_db']:+.2f}", f"{p['corrected_db']:.2f}", p["status"]
            ])
            cal_style += status_style(5, 1, p["status"])
        cal_table = Table(cal_rows, colWidths=[26 * mm, 28 * mm, 28 * mm, 34 * mm, 28 * mm, 36 * mm])
        cal_table.setStyle(TableStyle(cal_style))
        cal_block.append(cal_table)
        cal_block.append(Spacer(1, 4))

        freq_rows = [["Frequency (Hz)"] + [str(f) for f in IEC_FREQUENCIES]]
        manual = data["manual"]
        freq_rows.append(["RETSPL (dB re 20 µPa)"] + [
            f"{data['retspl'][f]:.1f}" + ("*" if f in manual["retspl"] else "") for f in IEC_FREQUENCIES])
        freq_rows.append([f"Max HL, {data['audiometer_type']} (dB HL)"] + [
            "n/r" if data["max_output"][f] is None
            else f"{data['max_output'][f]:.0f}" + ("*" if f in manual["max_output"] else "")
            for f in IEC_FREQUENCIES])
        freq_rows.append(["Mic response corr. (dB)"] + [
            "ref" if r["frequency"] == REFERENCE_FREQUENCY else f"{r['response_db']:+.2f}" for r in data["response"]
        ])
        freq_rows.append(["Total correction (dB)"] + [
            "—" if r["total_db"] is None else f"{r['total_db']:+.1f}" for r in data["response"]
        ])
        freq_table = Table(freq_rows, colWidths=[37 * mm] + [13 * mm] * len(IEC_FREQUENCIES))
        freq_table.setStyle(TableStyle(base_table_style() + [
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("FONTNAME", (0, 1), (0, -1), FONT_BOLD), ("ALIGN", (0, 1), (0, -1), "LEFT")
        ]))
        cal_block.append(freq_table)
        cal_block.append(Spacer(1, 2))
        cal_block.append(Paragraph(
            f"Gain correction = calibrator level - measured; the calibration passes when the corrected level equals the "
            f"calibrator level ({LEVEL_RESOLUTION_DB:g} dB resolution). Total correction = gain correction + microphone "
            "response correction, added to every raw reading at that frequency. RETSPL and maximum hearing "
            f"level sources: see 4.1. * = entered manually; n/r = not required for {data['audiometer_type']}.",
            small
        ))
        elements.append(KeepTogether(cal_block))

        # 6. Results, one table per test; planned points without a result show as MISSING
        elements.append(Paragraph("6. Measurement Results", h2))
        planned = set(data["coverage"])
        elements.append(Paragraph(
            "6.1 Output level and frequency accuracy (every frequency at 70 dB HL, or at the maximum "
            "output of the audiometer where that is lower)", small))
        elements.append(Spacer(1, 2))
        # Frequencies neither required for the type nor available: a row saying so, not MISSING.
        output_rows = sorted(data["output_points"] + [(f, None) for f in data["not_tested"]])
        elements.append(results_table(data, output_rows, with_step=False,
                                      not_required=f"Not required for {data['audiometer_type']}"))

        elements.append(Spacer(1, 6))
        elements.append(Paragraph(
            f"6.2 Hearing level control linearity at {data['linearity_frequency']} Hz (5 dB steps; step error = "
            "measured change between adjacent settings - 5 dB; step limit = min(0.3 × step, cap), see 4)", small))
        elements.append(Spacer(1, 2))
        elements.append(results_table(data, data["linearity_points"], with_step=True))
        elements.append(Spacer(1, 4))
        elements.append(Paragraph(
            f"Accumulated deviation from attenuator linearity (IEC 60645-1:2017 8.4.3): measured change from the "
            f"setting used for calibration ({data['linearity_reference_db']:.0f} dB HL) minus the dial change; "
            "limit 1.5 dB. NO REF. = the reference setting is not measured yet.", small))
        elements.append(Spacer(1, 2))
        elements.append(accumulated_table(data))

        elements.append(Spacer(1, 6))
        elements.append(Paragraph(
            "6.3 Maximum hearing level (dial at the maximum hearing level of the type, or the value entered from "
            "the audiometer manual; PASS when measured SPL >= RETSPL + MaxHL - level tolerance)", small))
        elements.append(Spacer(1, 2))
        elements.append(max_level_table(data))
        over_meter = [f"{f} Hz / {level:.0f} dB HL ({level + data['retspl'][f]:.1f} dB SPL)"
                      for f, level in sorted(set(data["max_points"]) | set(data["thd_points"]))
                      if data["meter_max_spl"] is not None and level + data["retspl"][f] > data["meter_max_spl"]]
        if over_meter:
            elements.append(Paragraph(
                f"Target SPL above the recorded measuring chain maximum ({data['meter_max_spl']:g} dB SPL): "
                + ", ".join(over_meter) + ".", small))

        elements.append(Spacer(1, 6))
        elements.append(Paragraph(
            "6.4 Total harmonic distortion (IEC 60645-1:2017 6.2.3 Table 3 and 13.5: air conduction, 75 dB HL at "
            "125-200 Hz, 90 dB HL at 250-400 Hz, 110 dB HL at 500-8000 Hz, or the maximum hearing level if lower; "
            "harmonics up to 16 kHz. THD is judged only at these points; elsewhere it is shown for information, "
            "marked —)", small))
        elements.append(Spacer(1, 2))
        elements.append(results_table(data, data["thd_points"], with_step=False))

        extra = [r for r in data["results"] if (r["frequency"], float(r["level_db"])) not in planned]
        if extra:
            elements.append(Spacer(1, 6))
            elements.append(Paragraph("6.5 Additional points (outside the test plan, not counted in the verdict)", small))
            elements.append(Spacer(1, 2))
            elements.append(results_table(
                data, sorted((r["frequency"], float(r["level_db"])) for r in extra), with_step=False,
                lookup={(r["frequency"], float(r["level_db"])): r for r in extra}))

        # 7. Statement of conformity
        statement = {
            PASS: "The audiometer CONFORMS to IEC 60645-1:2017 for the quantities and points tested." if with_u
            else "All tested points are within the IEC 60645-1:2017 acceptance limits. The measurement "
                 "uncertainty was not evaluated (see the decision rule in section 4).",
            FAIL: "The audiometer DOES NOT CONFORM to IEC 60645-1:2017: at least one tested point exceeds "
                  "its acceptance limit.",
            "INCOMPLETE": "No statement of conformity: the planned test points were not all measured.",
            "NOT DEMONSTRATED": "Conformity NOT DEMONSTRATED: all points are within the acceptance limits, but the "
                                "measurement uncertainty does not meet the IEC 60645-1:2017 requirement (U <= Umax).",
        }[verdict]
        verdict_table = Table([["Statement of conformity", verdict]], colWidths=[62 * mm, 118 * mm])
        verdict_table.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("FONTNAME", (0, 0), (-1, -1), FONT_BOLD),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
        ] + status_style(1, 0, verdict if verdict in (PASS, FAIL) else None)))
        conformity_block = [Paragraph("7. Statement of Conformity", h2), verdict_table, Spacer(1, 3),
                            Paragraph(escape(statement), small)]
        if data["conformity_reasons"]:
            conformity_block.append(Paragraph(
                "<br/>".join("• " + pdf_text(reason) for reason in data["conformity_reasons"]), small))
        conformity_block.append(Spacer(1, 3))
        conformity_block.append(Paragraph(
            f"Summary: {summary['measured']} of {summary['planned']} points measured, "
            f"{summary['passed']} PASS, {summary['failed']} FAIL, {summary['missing']} missing.", small))
        elements.append(KeepTogether(conformity_block))

        warnings = report_warnings(data)
        if warnings:
            elements.append(Spacer(1, 6))
            elements.append(Paragraph(
                "<b>Open items:</b><br/>" + "<br/>".join("• " + pdf_text(w) for w in warnings),
                ParagraphStyle("warn", parent=small, textColor=colors.HexColor("#8a5a00"),
                               backColor=colors.HexColor("#fff4d6"), borderPadding=4)
            ))

        elements.append(Spacer(1, 6))
        elements.append(Paragraph("<i>" + escape(DISCLAIMER) + "</i>", small))

        # Sign-off
        technician = info["technician"] or "____________________"
        sign_rows = [
            ["Calibrated by", "Signature", "Date"],
            [technician, "", data["report_date"]]
        ]
        sign_table = Table(sign_rows, colWidths=[60 * mm, 60 * mm, 50 * mm], rowHeights=[None, 18 * mm])
        sign_table.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("FONTNAME", (0, 0), (-1, -1), FONT),
            ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
            ("VALIGN", (0, 1), (-1, 1), "BOTTOM"),
        ]))
        elements.append(Spacer(1, 12))
        elements.append(KeepTogether([sign_table]))

        doc.build(elements)
