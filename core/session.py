"""Save / open a whole calibration session as one file (*.audical, JSON inside).

A session holds device info, the 1 kHz calibration, the microphone response
corrections and every measurement result, so unfinished work can be stored,
moved to another PC and continued later.
"""

import json
from datetime import datetime

from core.standards import DEFAULT_STEP_RULE

SESSION_EXTENSION = ".audical"
SESSION_FORMAT = "AudiCalPro session"
# 2: adds RETSPL, maximum output and acceptance limits / uncertainties (IEC 60645-1:2017,
#    ISO 389-1:2017).
# 3: maximum output per audiometer type, available frequencies, manual-entry flags, step
#    limit rule and the source / verification status of every Standard-tab value.
SESSION_VERSION = 3


RESULT_FIELDS = {
    "timestamp", "frequency", "level_db", "measured_frequency", "frequency_status",
    "measured_db", "gain_correction_db", "calibrated_db", "level_status",
    "thd", "thd_status", "overall_status",
}


class SessionError(Exception):
    pass


def save_session(path, engine):
    db = engine.database
    data = {
        "format": SESSION_FORMAT,
        "version": SESSION_VERSION,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "device_info": db.get_device_info(),
        "reference_point": engine.get_reference_point(),
        "response_corrections": {str(f): c for f, c in engine.get_response_corrections().items()},
        "retspl": {str(f): v for f, v in engine.get_retspl().items()},
        "max_output": {str(f): v for f, v in engine.get_max_output().items()},
        "available_frequencies": engine.get_available_frequencies(),
        "manual": {"retspl": sorted(engine.get_manual("retspl")),
                   "max_output": sorted(engine.get_manual("max_output"))},
        "step_rule": engine.get_step_rule(),
        # Only what the user set; defaults (e.g. the step source, which follows the rule) stay live.
        "traceability": engine.database.get_settings("trace."),
        "criteria": engine.get_criteria(),
        # Only the measured data: ids are internal and statuses are re-judged on load.
        "results": [{k: v for k, v in r.items() if k in RESULT_FIELDS} for r in engine.get_results()],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_session(path, engine):
    """Replace all current data with the session in `path`."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise SessionError(str(e)) from e

    if not isinstance(data, dict) or data.get("format") != SESSION_FORMAT:
        raise SessionError("Not an AudiCalPro session file.")
    if data.get("version", 0) > SESSION_VERSION:
        raise SessionError("This session was saved by a newer version of the software.")

    db = engine.database
    db.clear_calibration_points()
    db.clear_verification_results()
    db.clear_response_corrections()

    db.save_device_info({k: data.get("device_info", {}).get(k, "") for k in db.DEVICE_FIELDS})

    point = data.get("reference_point")
    if point:
        db.upsert_calibration_point(point)

    for frequency, correction in data.get("response_corrections", {}).items():
        engine.set_response_correction(int(frequency), float(correction))

    # Version 1 files have no RETSPL / criteria: the current settings stay in place.
    for key, values in data.get("criteria", {}).items():
        for field, value in values.items():
            engine.set_criterion(key, field, value)

    if data.get("version", 1) >= 3:
        # Only manual RETSPL entries are stored; the rest follow the earphone preset.
        manual_retspl = {int(f) for f in data.get("manual", {}).get("retspl", [])}
        engine.set_retspl({int(f): float(v) for f, v in data.get("retspl", {}).items()
                           if int(f) in manual_retspl})
        # Only manually entered maximum levels are stored; the rest follow the type preset.
        manual_max = set(data.get("manual", {}).get("max_output", []))
        for frequency in engine.IEC_FREQUENCIES:
            value = data.get("max_output", {}).get(str(frequency))
            engine.set_max_output(frequency, float(value) if frequency in manual_max and value is not None
                                  else None)
        engine.set_available_frequencies(data.get("available_frequencies", []))
        for table, frequencies in data.get("manual", {}).items():
            engine.set_manual(table, set(frequencies))
        engine.set_step_rule(data.get("step_rule", DEFAULT_STEP_RULE))
        for key in engine.database.get_settings("trace."):
            engine.database.set_setting(key, None)
        for key, value in data.get("traceability", {}).items():
            if key.startswith("trace."):
                engine.database.set_setting(key, value)
    else:
        # Version 1/2 stored full copies of the old presets: keep only values that differ from
        # them (user entries), exactly like the database migration, and tell the user once.
        if "retspl" in data:
            engine.set_retspl({int(f): float(v) for f, v in data["retspl"].items()})
            engine.database.set_setting("manual.retspl", None)
            engine.migrate_retspl()
        for frequency in engine.IEC_FREQUENCIES:
            engine.set_max_output(frequency, None)
        for frequency, value in data.get("max_output", {}).items():
            engine.set_max_output(int(frequency), float(value))
        engine.database.set_setting("manual.max_output", None)
        engine.migrate_max_output()

    for result in data.get("results", []):
        db.upsert_verification_result(result)

    return data.get("saved_at", "")
