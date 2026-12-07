"""Standards the calibration follows, and the values taken from them.

Editions were checked against the IEC/ISO catalogues (Dec 2026): each is the
current edition. Numeric limits and RETSPLs live in tables of the paid standards;
the defaults below must be checked against a licensed copy, which is why every
value is editable and printed in the report.
"""

from core.constants import IEC_FREQUENCIES, PASS, FAIL

# (designation, title, what the software uses it for)
STANDARDS = [
    ("IEC 60645-1:2017",
     "Electroacoustics – Audiometric equipment – Part 1: Equipment for pure-tone and speech audiometry",
     "Requirements, acceptance limits, Umax and conformity rule"),
    ("ISO 389-1:2017",
     "Acoustics – Reference zero for the calibration of audiometric equipment – Part 1: "
     "RETSPLs for pure tones and supra-aural earphones",
     "dB HL to dB SPL conversion (RETSPL)"),
    ("ISO 8253-1:2010",
     "Acoustics – Audiometric test methods – Part 1: Pure-tone air and bone conduction audiometry",
     "Audiometric test method and maintenance/calibration of audiometric equipment"),
    ("IEC 60942:2017",
     "Electroacoustics – Sound calibrators",
     "Class of the acoustic calibrator used as the 1 kHz reference"),
    ("IEC 60318-3",
     "Electroacoustics – Simulators of human head and ear – Part 3: Acoustic coupler for the "
     "calibration of supra-aural earphones used in audiometry",
     "Coupler for the earphone measurement"),
    ("IEC 61672-1",
     "Electroacoustics – Sound level meters – Part 1: Specifications",
     "Measuring instrument / measurement microphone chain"),
]

# IEC 60645-1:2017, Introduction: the conformity rule, quoted.
CONFORMITY_RULE = (
    "Conformance to the performance specification is demonstrated when a measured deviation "
    "from a design goal equals or does not exceed the corresponding acceptance limit(s), and the "
    "laboratory has demonstrated that the associated uncertainty of measurement equals or does "
    "not exceed the maximum permitted uncertainty specified in this standard. (IEC 60645-1:2017)"
)

# The standard market audiometer: a diagnostic audiometer with TDH-39 earphones
# (MX-41/AR cushion), measured on the IEC 60318-3 coupler.
#
# retspl: model-specific RETSPL, dB re 20 µPa, ISO 389-1. 125-1000 Hz were checked against a
#   manufacturer's table citing ISO 389-1; the other frequencies are the widely published
#   values and still need checking against ISO 389-1:2017.
# max_output: typical maximum dial setting (dB HL) of such an audiometer with TDH-39. Set
#   it from the audiometer's own manual; it caps the test levels.
TRANSDUCERS = {
    "TDH-39 / IEC 60318-3": {
        "coupler": "IEC 60318-3 acoustic coupler (6 cm³)",
        "retspl": {125: 45.0, 250: 25.5, 500: 11.5, 750: 8.0, 1000: 7.0, 1500: 6.5,
                   2000: 9.0, 3000: 10.0, 4000: 9.5, 6000: 15.5, 8000: 13.0},
        "max_output": {125: 70, 250: 90, 500: 110, 750: 120, 1000: 120, 1500: 120,
                       2000: 120, 3000: 120, 4000: 120, 6000: 110, 8000: 100},
    },
    "Custom": {
        "coupler": "",
        "retspl": {f: 0.0 for f in IEC_FREQUENCIES},
        "max_output": {f: 100 for f in IEC_FREQUENCIES},
    },
}
DEFAULT_TRANSDUCER = "TDH-39 / IEC 60318-3"

AUDIOMETER_TYPES = ["Type 1", "Type 2", "Type 3", "Type 4"]
CALIBRATOR_CLASSES = ["LS", "1", "2"]  # IEC 60942:2017 classes

# Acceptance limits and uncertainty, one row per checked quantity.
# limit = acceptance limit (±), u = laboratory expanded uncertainty (k = 2),
# umax = maximum permitted expanded uncertainty from IEC 60645-1:2017 Table 7.
CRITERIA = [
    ("level_low", "Level 125–4000 Hz", "dB", 3.0),
    ("level_high", "Level 6000–8000 Hz", "dB", 5.0),
    # Hearing level control: measured change between adjacent 5 dB settings vs. the dial change.
    ("step", "Level step (linearity)", "dB", 1.0),
    ("frequency", "Frequency", "%", 1.0),
    ("thd", "Total harmonic distortion", "%", 2.5),
]


# Traceability of the measuring chain (ISO/IEC 17025-style reporting): key, label, placeholder
EQUIPMENT_FIELDS = [
    ("calibrator_model", "Sound calibrator (model)", "e.g. B&K 4231"),
    ("calibrator_serial", "Calibrator serial number", ""),
    ("calibrator_certificate", "Calibrator certificate no.", "traceable calibration certificate"),
    ("meter_model", "Sound level meter / microphone (model)", "e.g. class 1 per IEC 61672-1"),
    ("meter_serial", "Meter / microphone serial number", ""),
]

# The actual environmental conditions at the time of calibration are reported.
CONDITION_FIELDS = [
    ("temperature_c", "Temperature (°C)"),
    ("humidity_pct", "Relative humidity (%)"),
    ("pressure_kpa", "Static pressure (kPa)"),
]


def standard_problems(info, criteria, tr=None):
    """Missing traceability / condition / uncertainty data that a defensible report needs."""
    tr = tr or _identity
    missing = [tr(label) for key, label, _ in EQUIPMENT_FIELDS if not info.get(key)]
    if not info.get("calibrator_valid_until"):
        missing.append(tr("Certificate valid until"))
    missing += [tr(label) for key, label in CONDITION_FIELDS if not info.get(key)]
    problems = [tr("Missing: {fields}").format(fields=", ".join(missing))] if missing else []

    # A traceable reference must be within its certificate on the calibration date (ISO dates compare as text).
    valid_until, used_on = info.get("calibrator_valid_until"), info.get("calibration_date")
    if valid_until and used_on and valid_until < used_on:
        problems.append(tr("Calibrator certificate expired on {date}").format(date=valid_until))
    _, uncertainty_problems = uncertainty_status(criteria, tr)
    return problems + uncertainty_problems


def criterion_for_level(frequency):
    return "level_low" if frequency <= 4000 else "level_high"


def _identity(text):
    return text


def uncertainty_status(criteria, tr=_identity):
    """(ok, problems): ok only when every U is entered, every Umax is entered and U <= Umax.

    `tr` translates for the UI; reports stay in English.
    """
    problems = []
    for key, label, unit, _ in CRITERIA:
        c = criteria[key]
        if c["u"] is None:
            problems.append(tr("{quantity}: laboratory uncertainty U not entered").format(quantity=tr(label)))
        elif c["umax"] is None:
            problems.append(tr("{quantity}: Umax (IEC 60645-1:2017 Table 7) not entered").format(quantity=tr(label)))
        elif c["u"] > c["umax"] + 1e-9:
            problems.append(tr("{quantity}: U = {u:g} {unit} exceeds Umax = {umax:g} {unit}").format(
                quantity=tr(label), u=c["u"], umax=c["umax"], unit=unit))
    return not problems, problems


def conformity_statement(summary, criteria):
    """Overall verdict for the report, following the IEC 60645-1:2017 rule."""
    ok, problems = uncertainty_status(criteria)
    if summary["missing"]:
        return "INCOMPLETE", ["Not all planned test points were measured"] + problems
    if summary["failed"]:
        return FAIL, problems
    if not ok:
        return "NOT DEMONSTRATED", problems
    return PASS, []
