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
# retspl: model-specific RETSPL, dB re 20 µPa, ISO 389-1 (IEC 60318-3 coupler). 750 Hz is
#   7.5 dB per ISO 389-1; 8.0 dB is the ANSI S3.6 value for the NBS 9-A coupler.
TRANSDUCERS = {
    "TDH-39 / IEC 60318-3": {
        "coupler": "IEC 60318-3 acoustic coupler (6 cm³)",
        "retspl": {125: 45.0, 250: 25.5, 500: 11.5, 750: 7.5, 1000: 7.0, 1500: 6.5,
                   2000: 9.0, 3000: 10.0, 4000: 9.5, 6000: 15.5, 8000: 13.0},
    },
    "Custom": {
        "coupler": "",
        "retspl": {f: 0.0 for f in IEC_FREQUENCIES},
    },
}
DEFAULT_TRANSDUCER = "TDH-39 / IEC 60318-3"

# Minimum maximum hearing level (dB HL) an audiometer of each type must reach, air
# conduction. None = frequency not required for that type (left blank, never 0).
# Source: ČMI OOP-C064 (based on OIML R 104), per IEC 60645-1 edition 2001.
AUDIOMETER_TYPE_MAX_HL = {
    "Type 1": {125: 70, 250: 90, 500: 120, 750: 120, 1000: 120, 1500: 120,
               2000: 120, 3000: 120, 4000: 120, 6000: 110, 8000: 100},
    "Type 2": {125: 60, 250: 80, 500: 110, 750: None, 1000: 110, 1500: 110,
               2000: 110, 3000: 110, 4000: 110, 6000: 100, 8000: 90},
    "Type 3": {125: None, 250: 70, 500: 100, 750: None, 1000: 100, 1500: None,
               2000: 100, 3000: 100, 4000: 100, 6000: 90, 8000: 80},
    "Type 4": {125: None, 250: 70, 500: 70, 750: None, 1000: 70, 1500: None,
               2000: 70, 3000: 70, 4000: 70, 6000: 70, 8000: None},
}
AUDIOMETER_TYPES = list(AUDIOMETER_TYPE_MAX_HL)
DEFAULT_AUDIOMETER_TYPE = "Type 1"


def required_frequencies(audiometer_type):
    """Frequencies the type must provide (those with a maximum hearing level requirement)."""
    preset = AUDIOMETER_TYPE_MAX_HL.get(audiometer_type, AUDIOMETER_TYPE_MAX_HL[DEFAULT_AUDIOMETER_TYPE])
    return [f for f, level in preset.items() if level is not None]


CALIBRATOR_CLASSES = ["LS", "1", "2"]  # IEC 60942:2017 classes

# Hearing level control step (attenuator linearity): limit = min(0.3 × step size, cap).
#   "fixed": one cap for every setting (ANSI S3.6 rule, default 1.0 dB).
#   "level": cap by hearing level, ČMI OOP-C064 / OIML R 104: 1.5 dB (-10 to 0 dB HL),
#            1.4 dB (0-45 dB HL), 1.2 dB (45 dB HL and above).
# Not yet verified directly against IEC 60645-1:2017 clause 8.4.3.
STEP_RULES = ["fixed", "level"]
DEFAULT_STEP_RULE = "fixed"
STEP_FRACTION = 0.3
STEP_LEVEL_RULE_NOTE = (
    "ČMI OOP-C064 does not define which setting of a step sets the cap, nor which band the "
    "boundaries 0 and 45 dB HL belong to. Conservative interpretation used here: the cap of the "
    "higher of the two settings applies (L < 0: 1.5 dB, 0 <= L < 45: 1.4 dB, L >= 45: 1.2 dB), "
    "so 0 and 45 dB HL fall in the stricter band."
)


def step_cap_for_level(level_db):
    """Level-dependent cap (ČMI OOP-C064 / OIML R 104); boundaries go to the stricter band."""
    if level_db < 0:
        return 1.5
    if level_db < 45:
        return 1.4
    return 1.2


def step_limit(step_db, rule=DEFAULT_STEP_RULE, cap_db=1.0, levels=()):
    """± limit for the change between two adjacent hearing level settings.

    `levels` are the two dial settings of the step (in any order, the step may go up or
    down); with the "level" rule the cap of the higher setting applies, as that is the
    strictest of the two.
    """
    if rule == "level":
        cap_db = step_cap_for_level(max(levels))
    return min(STEP_FRACTION * abs(step_db), cap_db)


# Traceability of every value in the Standard tab: (key, label, default source, default status).
# Status: "original" = verified against the original standard text, "secondary" = verified
# via a secondary source, "none" = not verified.
VERIFICATION_STATUSES = {
    "original": "Verified (original standard)",
    "secondary": "Verified via secondary source",
    "none": "Not verified",
}

UNVERIFIED_LIMIT_SOURCE = "Commonly published audiometer specification (not checked against IEC 60645-1:2017)"

TRACE_ITEMS = [
    ("retspl", "RETSPL (dB re 20 µPa)",
     "ISO 389-1 (verified via Interacoustics AD226 manual and FORCE Technology table)", "secondary"),
    ("max_output", "Maximum hearing level per audiometer type (dB HL)",
     "Minimum hearing level per type table, ČMI OOP-C064 (based on OIML R 104), per IEC 60645-1 "
     "edition 2001", "secondary"),
    ("level_low", "Acceptance limit: level 125–4000 Hz", UNVERIFIED_LIMIT_SOURCE, "none"),
    ("level_high", "Acceptance limit: level 6000–8000 Hz", UNVERIFIED_LIMIT_SOURCE, "none"),
    ("step", "Acceptance limit: level step (linearity)", None, "none"),  # source follows the rule
    ("frequency", "Acceptance limit: frequency", UNVERIFIED_LIMIT_SOURCE, "none"),
    ("thd", "Acceptance limit: total harmonic distortion", UNVERIFIED_LIMIT_SOURCE, "none"),
    ("umax", "Umax", "Entered by the laboratory from IEC 60645-1:2017 Table 7", "none"),
    ("u", "Laboratory uncertainty U", "Laboratory uncertainty budget", "none"),
]

STEP_RULE_SOURCES = {
    "fixed": "ANSI S3.6: min(0.3 × step size, cap); default cap 1.0 dB. "
             "Not yet verified directly against IEC 60645-1:2017 clause 8.4.3",
    "level": "ČMI OOP-C064 / OIML R 104: min(0.3 × step size, 1.5 / 1.4 / 1.2 dB by hearing level). "
             "Boundary rule is our conservative interpretation. "
             "Not yet verified directly against IEC 60645-1:2017 clause 8.4.3",
}

MANUAL_ENTRY_NOTE = "Entered manually by the operator (e.g. from the audiometer manual)"

# Acceptance limits and uncertainty, one row per checked quantity.
# limit = acceptance limit (±), u = laboratory expanded uncertainty (k = 2),
# umax = maximum permitted expanded uncertainty from IEC 60645-1:2017 Table 7.
CRITERIA = [
    ("level_low", "Level 125–4000 Hz", "dB", 3.0),
    ("level_high", "Level 6000–8000 Hz", "dB", 5.0),
    # Hearing level control step: the limit column holds the cap of the "fixed" step rule;
    # the applied limit per step is min(0.3 × step, cap), see step_limit().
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
