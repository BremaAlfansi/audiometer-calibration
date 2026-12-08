import csv

from core.constants import (
    IEC_FREQUENCIES,
    REFERENCE_FREQUENCY,
    LEVEL_RESOLUTION_DB
)
from core.standards import (
    CRITERIA, CONFORMITY_RULE, SIMPLE_DECISION_RULE, EQUIPMENT_FIELDS, CONDITION_FIELDS, VERIFICATION_STATUSES,
    STEP_RULE_SOURCES, STEP_LEVEL_RULE_NOTE, criterion_for_level
)
from reports.report_data import report_warnings

DEVICE_LABELS = [
    ("brand", "Brand"),
    ("model", "Model / Type"),
    ("serial_number", "Serial number"),
    ("audiometer_type", "Audiometer type (IEC 60645-1)"),
    ("transducer", "Earphone"),
    ("earphone_side", "Earphone measured (right / left)"),
    ("earphone_serial", "Earphone serial number"),
    ("headband_force_n", "Headband static force (N)"),
    ("coupler", "Coupler / ear simulator"),
    ("calibration_date", "Calibration date"),
    ("technician", "Technician"),
    ("notes", "Notes"),
    ("report_date", "Report date")
]

CALIBRATION_HEADER = [
    "Frequency (Hz)",
    "Measured (dB)",
    "Calibrator level (dB)",
    "Gain Correction (dB) = Calibrator - Measured",
    "Corrected (dB) = Measured + Gain Correction",
    "Status",
    "Calibrated at"
]

FREQUENCY_HEADER = [
    "Frequency (Hz)",
    "RETSPL (dB re 20 uPa, ISO 389-1:2017)",
    "Max hearing level for the type (dB HL)",
    "Mic response correction (dB re 1 kHz)",
    "Total correction (dB) = Gain + Response"
]

RESULT_HEADER = [
    "Frequency (Hz)",
    "Dial setting (dB HL)",
    "RETSPL (dB)",
    "Expected (dB SPL) = HL + RETSPL",
    "Raw Level (dBFS)",
    "Total Correction (dB)",
    "Measured (dB SPL)",
    "Deviation (dB)",
    "Level limit (+/- dB)",
    "Level Status",
    "Step error (dB)",
    "Step limit (+/- dB)",
    "Step Status",
    "Accumulated deviation (dB)",
    "Accumulated limit (+/- dB)",
    "Accumulated Status",
    "Measured Frequency (Hz)",
    "Frequency Status",
    "THD (%)",
    "THD Status",
    "Overall",
    "Saved at"
]


MAX_HEADER = [
    "Frequency (Hz)",
    "MaxHL (dB HL)",
    "Required >= (dB SPL)",
    "Measured (dB SPL)",
    "Margin (dB)",
    "Max Status",
    "Measured Frequency (Hz)",
    "Frequency Status",
    "THD (%)",
    "THD Status",
    "Overall",
    "Target above measuring chain maximum"
]


def number(value):
    return "" if value is None else f"{value:g}"


def result_row(r):
    return [
        r["frequency"],
        f"{r['level_db']:.0f}",
        f"{r['retspl_db']:.1f}",
        f"{r['expected_spl_db']:.1f}",
        f"{r['measured_db']:.2f}",
        f"{r['gain_correction_db']:+.2f}",
        f"{r['calibrated_db']:.2f}",
        f"{r['level_deviation_db']:+.1f}",
        f"{r['level_limit_db']:g}",
        r["level_status"],
        "" if r.get("step_error_db") is None else f"{r['step_error_db']:+.1f}",
        "" if r.get("step_limit_db") is None else f"{r['step_limit_db']:.1f}",
        r.get("step_status", ""),
        "" if r.get("accumulated_deviation_db") is None else f"{r['accumulated_deviation_db']:+.1f}",
        "" if r.get("accumulated_limit_db") is None else f"{r['accumulated_limit_db']:.1f}",
        r.get("accumulated_status", ""),
        f"{r['measured_frequency']:.1f}",
        r["frequency_status"],
        f"{r['thd']:.2f}",
        r["thd_status"],
        r["overall_status"],
        r["timestamp"]
    ]


def report_rows(data):
    """All report sections as rows; shared by the CSV and Excel exports."""
    info = data["device_info"]
    rows = [["Audiometer Calibration Report (IEC 60645-1:2017 / ISO 389-1:2017)"],
            ["Generated", data["generated"]], []]

    rows.append(["AUDIOMETER UNDER TEST"])
    for key, label in DEVICE_LABELS:
        rows.append([label, info.get(key, "")])
    rows.append([])

    rows.append(["STANDARDS"])
    for designation, title, use in data["standards"]:
        rows.append([designation, title, use])
    rows.append([])

    rows.append(["REFERENCE EQUIPMENT AND CONDITIONS"])
    # Only what was recorded (older sessions may carry these); otherwise they are in the notes.
    recorded = [(label, info.get(key)) for key, label, _ in EQUIPMENT_FIELDS] + [
        ("Calibrator certificate valid until", info.get("calibrator_valid_until"))] + [
        (label, info.get(key)) for key, label in CONDITION_FIELDS] + [
        ("Location", info.get("location")),
        ("Max SPL of microphone / measuring chain (dB SPL)", info.get("meter_max_spl"))]
    recorded = [[label, value] for label, value in recorded if value]
    rows.extend(recorded or [["Calibrator, measuring chain and room conditions", "see Notes"]])
    rows.append([])

    with_u = data["uncertainty_entered"]
    rows.append(["ACCEPTANCE LIMITS AND UNCERTAINTY (k = 2)" if with_u else "ACCEPTANCE LIMITS"])
    if with_u:
        rows.append(["Quantity", "Unit", "Acceptance limit (+/-)", "Lab uncertainty U",
                     "Umax (IEC 60645-1:2017 Table 7)"])
    else:
        rows.append(["Quantity", "Unit", "Acceptance limit (+/-)"])
    for key, label, unit, _ in CRITERIA:
        c = data["criteria"][key]
        rows.append([label, unit, number(c["limit"])] + ([number(c["u"]), number(c["umax"])] if with_u else []))
    rows.append(["Level step limit rule", data["step_rule"],
                 STEP_RULE_SOURCES[data["step_rule"]]])
    if data["step_rule"] == "level":
        rows.append(["Level step boundary rule", STEP_LEVEL_RULE_NOTE])
    rows.append(["Decision rule", CONFORMITY_RULE if with_u else SIMPLE_DECISION_RULE])
    rows.append(["Calibration (1 kHz)", f"corrected level equals calibrator level ({LEVEL_RESOLUTION_DB:g} dB resolution)"])
    rows.append([])

    rows.append(["TRACEABILITY OF VALUES"])
    rows.append(["Value", "Source", "Verification status"])
    for trace in data["traceability"].values():
        rows.append([trace["label"], trace["source"], VERIFICATION_STATUSES.get(trace["status"], trace["status"])])
    if data["manual"]["retspl"] or data["manual"]["max_output"]:
        rows.append(["* = entered manually by the operator (e.g. from the audiometer manual), not covered by the "
                     "source above"])
    rows.append([])

    rows.append([f"REFERENCE CALIBRATION ({REFERENCE_FREQUENCY} Hz, ACOUSTIC CALIBRATOR)"])
    rows.append(CALIBRATION_HEADER)
    p = data["reference_point"]
    if p is None:
        rows.append([REFERENCE_FREQUENCY, "", "", "", "", "NOT CALIBRATED", ""])
    else:
        rows.append([
            REFERENCE_FREQUENCY,
            f"{p['measured_db']:.2f}",
            f"{p['reference_db']:.2f}",
            f"{p['gain_correction_db']:+.2f}",
            f"{p['corrected_db']:.2f}",
            p["status"],
            p["timestamp"]
        ])
    rows.append([])

    rows.append(["RETSPL AND CORRECTIONS PER FREQUENCY"])
    rows.append(FREQUENCY_HEADER)
    manual = data["manual"]
    not_required = f"Not required for {data['audiometer_type']}"
    for r in data["response"]:
        f = r["frequency"]
        max_hl = data["max_output"][f]
        rows.append([
            f,
            f"{data['retspl'][f]:.1f}" + ("*" if f in manual["retspl"] else ""),
            not_required if max_hl is None else f"{max_hl:.0f}" + ("*" if f in manual["max_output"] else ""),
            f"{r['response_db']:+.2f}",
            "" if r["total_db"] is None else f"{r['total_db']:+.2f}"
        ])
    rows.append([])

    # Every planned point is listed per test; missing ones are left blank so gaps are visible.
    # Frequencies the type does not require (and the audiometer lacks) say so instead.
    sections = [
        ("MEASUREMENT RESULTS - OUTPUT LEVEL (70 dB HL or maximum output)",
         sorted(data["output_points"] + [(f, None) for f in data["not_tested"]])),
        (f"MEASUREMENT RESULTS - HEARING LEVEL CONTROL LINEARITY ({data['linearity_frequency']} Hz, 5 dB steps; "
         f"accumulated deviation from {data['linearity_reference_db']:.0f} dB HL, limit 1.5 dB)",
         data["linearity_points"]),
        ("MEASUREMENT RESULTS - TOTAL HARMONIC DISTORTION (IEC 60645-1:2017 Table 3: 75 / 90 / 110 dB HL "
         "or the maximum if lower; THD is judged only at these points)",
         data["thd_points"]),
    ]
    for title, points in sections:
        rows.append([title])
        rows.append(RESULT_HEADER)
        for f, level in points:
            if level is None:
                rows.append([f, not_required])
                continue
            r = data["coverage"][(f, level)]
            rows.append([f, f"{level:.0f}"] + [""] * (len(RESULT_HEADER) - 4) + ["MISSING", ""]
                        if r is None else result_row(r))
        rows.append([])

    # Maximum hearing level: PASS when measured SPL >= RETSPL + MaxHL - level tolerance.
    rows.append(["MEASUREMENT RESULTS - MAXIMUM HEARING LEVEL (measured SPL >= RETSPL + MaxHL - level tolerance)"])
    rows.append(MAX_HEADER)
    planned = dict(data["max_points"])
    meter_max = data["meter_max_spl"]
    for f in IEC_FREQUENCIES:
        if f not in planned:
            rows.append([f, not_required])
            continue
        level = planned[f]
        required = data["retspl"][f] + level - data["criteria"][criterion_for_level(f)]["limit"]
        target = level + data["retspl"][f]
        over = "yes" if meter_max is not None and target > meter_max else ""
        max_text = f"{level:.0f}" + ("*" if f in manual["max_output"] else "")
        r = data["coverage"].get((f, level))
        if r is None:
            rows.append([f, max_text, f"{required:.1f}", "", "", "", "", "", "", "", "MISSING", over])
            continue
        rows.append([f, max_text, f"{required:.1f}", f"{r['calibrated_db']:.2f}", f"{r['max_margin_db']:+.1f}",
                     r["max_status"], f"{r['measured_frequency']:.1f}", r["frequency_status"],
                     f"{r['thd']:.2f}", r["thd_status"], r["overall_status"], over])
    rows.append([])

    summary = data["summary"]
    rows.append(["SUMMARY"])
    rows.append(["Planned points", summary["planned"]])
    rows.append(["Measured", summary["measured"]])
    rows.append(["PASS", summary["passed"]])
    rows.append(["FAIL", summary["failed"]])
    rows.append(["Missing", summary["missing"]])
    rows.append(["Statement of conformity (IEC 60645-1:2017)", data["conformity"]])
    for reason in data["conformity_reasons"]:
        rows.append(["", reason])

    warnings = report_warnings(data)
    if warnings:
        rows.append([])
        rows.append(["OPEN ITEMS"])
        rows.extend([w] for w in warnings)

    return rows


def export_csv(path, data):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(report_rows(data))


def export_xlsx(path, data):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Calibration Report"
    for row in report_rows(data):
        ws.append(row)
    wb.save(path)
