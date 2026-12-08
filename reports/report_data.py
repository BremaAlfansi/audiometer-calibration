import re
from datetime import date, datetime

from core.constants import IEC_FREQUENCIES, LINEARITY_FREQUENCY
from core.standards import (
    STANDARDS, TRANSDUCERS, DEFAULT_TRANSDUCER, conformity_statement, uncertainty_entered, uncertainty_status
)

REQUIRED_DEVICE_FIELDS = {
    "brand": "Brand",
    "model": "Model / Type",
    "serial_number": "Serial number",
    "earphone_side": "Earphone measured (right / left)",
    "technician": "Technician"
}


def missing_device_fields(info):
    return [label for key, label in REQUIRED_DEVICE_FIELDS.items() if not info.get(key)]


def collect_report_data(engine):
    point = engine.get_reference_point()
    corrections = engine.get_response_corrections()
    info = engine.database.get_device_info()
    # The fixed configuration (no settings tab): blank fields mean the defaults.
    info["audiometer_type"] = engine.get_audiometer_type()
    info["transducer"] = info["transducer"] if info["transducer"] in TRANSDUCERS else DEFAULT_TRANSDUCER
    info["coupler"] = info["coupler"] or TRANSDUCERS[info["transducer"]]["coupler"]
    criteria = engine.get_criteria()
    summary = engine.summary()
    verdict, verdict_reasons = conformity_statement(summary, criteria)
    return {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "report_date": info["report_date"] or date.today().isoformat(),
        "device_info": info,
        "standards": STANDARDS,
        "criteria": criteria,
        "retspl": engine.get_retspl(),
        # PASS, FAIL or INCOMPLETE; NOT DEMONSTRATED only when uncertainty data is entered and U > Umax.
        "conformity": verdict,
        "uncertainty_entered": uncertainty_entered(criteria),
        "conformity_reasons": verdict_reasons,
        "reference_point": point,
        # Per-frequency corrections; total is None until the 1 kHz calibration exists.
        "response": [
            {
                "frequency": f,
                "response_db": corrections[f],
                "total_db": None if point is None else point["gain_correction_db"] + corrections[f]
            }
            for f in IEC_FREQUENCIES
        ],
        "results": engine.get_results(),
        "coverage": engine.coverage(),
        "missing": engine.missing_points(),
        "summary": summary,
        "max_output": engine.get_max_output(),
        # Planned points per test: output level at every frequency, linearity at 1 kHz.
        "output_points": [(f, level) for f, level, tests in engine.test_plan() if "output" in tests],
        "linearity_points": [(f, level) for f, level, tests in engine.test_plan() if "linearity" in tests],
        "max_points": [(f, level) for f, level, tests in engine.test_plan() if "max_output" in tests],
        # THD at the IEC 60645-1:2017 Table 3 level (or the maximum, if lower), one per frequency.
        "thd_points": [(f, level) for f, level, tests in engine.test_plan() if "thd" in tests],
        "linearity_reference_db": engine.linearity_reference_level(),
        "meter_max_spl": engine.meter_max_spl(),
        "linearity_frequency": LINEARITY_FREQUENCY,
        "audiometer_type": engine.get_audiometer_type(),
        # Not required for the type and not available on the audiometer: reported as such,
        # not as missing or failed.
        "not_tested": engine.not_tested_frequencies(),
        "step_rule": engine.get_step_rule(),
        "traceability": engine.get_traceability(),
        "manual": {"retspl": engine.get_manual("retspl"), "max_output": engine.get_manual("max_output")},
    }


def file_slug(text):
    """Make text safe for a file name: 'Interacoustics AD 629' -> 'Interacoustics-AD-629'."""
    return re.sub(r"[^A-Za-z0-9.]+", "-", text).strip("-.")


def report_file_name(engine, extension, kind="Report"):
    """e.g. AudiometerCalibration_Report_Interacoustics-AD629_SN123_2026-10-07_PASS.pdf"""
    info = engine.database.get_device_info()
    result, _ = conformity_statement(engine.summary(), engine.get_criteria())
    result = result.replace(" ", "-")

    serial = file_slug(info["serial_number"])
    if serial and not serial.upper().startswith("SN"):
        serial = "SN" + serial

    parts = [
        "AudiometerCalibration",
        kind,
        file_slug(f"{info['brand']} {info['model']}"),
        serial,
        # One report per earphone (IEC 60645-1:2017 13.7.1): the side keeps the two apart.
        file_slug(info.get("earphone_side", "")),
        info["report_date"] or date.today().isoformat(),
        result if kind == "Report" else datetime.now().strftime("%H%M"),
    ]
    return "_".join(p for p in parts if p) + extension


def _identity(text):
    return text


def missing_points_text(missing):
    """Group missing (frequency, level) pairs per frequency: '125 Hz: 70 dB HL; 1000 Hz: 20, 25 dB HL'."""
    by_freq = {}
    for f, level in missing:
        by_freq.setdefault(f, []).append(level)
    return "; ".join(
        f"{f} Hz: " + ", ".join(f"{l:.0f}" for l in sorted(by_freq[f])) + " dB HL"
        for f in IEC_FREQUENCIES if f in by_freq
    )


def report_warnings(data, tr=_identity):
    """Human-readable issues. `tr` translates for the UI; reports stay in English."""
    warnings = []

    missing_fields = missing_device_fields(data["device_info"])
    if missing_fields:
        warnings.append(tr("Device information incomplete: {fields}").format(
            fields=", ".join(tr(f) for f in missing_fields)))

    if data["uncertainty_entered"]:
        warnings.extend(uncertainty_status(data["criteria"], tr)[1])

    if not data["device_info"].get("headband_force_n"):
        warnings.append(tr("Headband static force not stated (IEC 60645-1:2017 clause 10)"))

    if data["reference_point"] is None:
        warnings.append(tr("Not calibrated: no 1 kHz calibrator measurement"))

    if data["missing"]:
        summary = data["summary"]
        warnings.append(tr("{missing} of {planned} test points not measured — {list}").format(
            missing=summary["missing"], planned=summary["planned"],
            list=missing_points_text(data["missing"])))

    failed = data["summary"]["failed"]
    if failed:
        warnings.append(tr("{n} test point(s) FAIL — retake them or note the reason").format(n=failed))

    return warnings
