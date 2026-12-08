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
# Source: IEC 60645-1:2017, Table 2 (air conduction); identical to the earlier ČMI OOP-C064 values.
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
#   "fixed": one cap for every setting: IEC 60645-1:2017 8.4.3, min(0.3 × interval, 1 dB)
#            for settings not more than 5 dB apart (default cap 1.0 dB).
#   "level": cap by hearing level, ČMI OOP-C064 / OIML R 104: 1.5 dB (-10 to 0 dB HL),
#            1.4 dB (0-45 dB HL), 1.2 dB (45 dB HL and above). NOT in IEC 60645-1:2017;
#            kept only for comparison with older calibrations.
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


# IEC 60645-1:2017 8.4.3: the accumulated deviation from attenuator linearity at any dial
# setting shall not exceed 1.5 dB from the referenced starting point, which is the setting
# used for calibration (13.7.2: tested at least at 1 kHz).
ACCUMULATED_LIMIT_DB = 1.5

# IEC 60645-1:2017 6.2.3, Table 3: maximum acoustic THD for air conduction, and the hearing
# level at which it is tested (13.5): the Table 3 level or the maximum hearing level of the
# audiometer, whichever is lower. Ranges are one-third-octave centre frequencies.
# Values are for supra-aural earphones; circumaural and insert earphones are tested 10 dB lower.
# (upper frequency of the range in Hz, test hearing level in dB HL)
THD_TEST_LEVELS = [(200, 75), (400, 90), (8000, 110)]
# Harmonics above 16 kHz need not be measured (13.5).
THD_MAX_HARMONIC_HZ = 16000.0


def thd_test_level(frequency, transducer_offset_db=0):
    """Hearing level (dB HL) of the Table 3 THD test at this frequency, before the cap at the
    audiometer maximum. `transducer_offset_db`: -10 for circumaural and insert earphones."""
    for upper, level in THD_TEST_LEVELS:
        if frequency <= upper:
            return level + transducer_offset_db
    return THD_TEST_LEVELS[-1][1] + transducer_offset_db


# Traceability of every value in the Standard tab: (key, label, default source, default status).
# Status: "original" = verified against the original standard text, "secondary" = verified
# via a secondary source, "none" = not verified.
VERIFICATION_STATUSES = {
    "original": "Verified (original standard)",
    "secondary": "Verified via secondary source",
    "none": "Not verified",
}

TRACE_ITEMS = [
    ("retspl", "RETSPL (dB re 20 µPa)",
     "ISO 389-1 (verified via Interacoustics AD226 manual and FORCE Technology table)", "secondary"),
    ("max_output", "Maximum hearing level per audiometer type (dB HL)",
     "IEC 60645-1:2017, Table 2 (air conduction)", "original"),
    ("level_low", "Acceptance limit: level 125–4000 Hz",
     "IEC 60645-1:2017, 8.3 (±3.0 dB, 125 Hz to 4 kHz; tested per 13.7.1)", "original"),
    ("level_high", "Acceptance limit: level 6000–8000 Hz",
     "IEC 60645-1:2017, 8.3 (±5.0 dB above 4 kHz up to 16 kHz; tested per 13.7.1)", "original"),
    ("step", "Acceptance limit: level step (linearity)", None, None),  # source and status follow the rule
    ("accumulated", "Acceptance limit: accumulated linearity deviation",
     "IEC 60645-1:2017, 8.4.3 (1.5 dB from the setting used for calibration; tested per 13.7.2)", "original"),
    ("frequency", "Acceptance limit: frequency",
     "IEC 60645-1:2017, 6.2.2 (±1 % for Type 1 and 2, ±2 % for Type 3 and 4)", "original"),
    ("thd", "Acceptance limit: total harmonic distortion",
     "IEC 60645-1:2017, 6.2.3 Table 3 (2.5 %, air conduction, at 75/90/110 dB HL or the maximum "
     "if lower; tested per 13.5)", "original"),
    ("umax", "Umax", "IEC 60645-1:2017, Table 7 (basic Umax; linearity value also used for the "
     "accumulated deviation)", "original"),
    ("u", "Laboratory uncertainty U", "Laboratory uncertainty budget", "none"),
]

STEP_RULE_SOURCES = {
    "fixed": "IEC 60645-1:2017, 8.4.3: min(0.3 × interval, 1 dB) for settings not more than 5 dB apart",
    "level": "ČMI OOP-C064 / OIML R 104: min(0.3 × step size, 1.5 / 1.4 / 1.2 dB by hearing level). "
             "Boundary rule is our conservative interpretation. "
             "Not part of IEC 60645-1:2017 (8.4.3 uses one 1 dB cap)",
}
STEP_RULE_STATUSES = {"fixed": "original", "level": "none"}

MANUAL_ENTRY_NOTE = "Entered manually by the operator (e.g. from the audiometer manual)"

# IEC 60645-1:2017 6.2.2: frequency acceptance limit of fixed-frequency audiometers, by type.
FREQUENCY_LIMIT_PCT = {"Type 1": 1.0, "Type 2": 1.0, "Type 3": 2.0, "Type 4": 2.0}

# IEC 60645-1:2017 Table 7: basic maximum permitted expanded uncertainty Umax, used as the
# default for each checked quantity (sound pressure level 125 Hz-4 kHz 0.7 dB, 5-8 kHz 1.2 dB,
# frequency 0.5 %, THD 0.5 %, linearity of the hearing level control 0.5 dB).
UMAX_DEFAULTS = {"level_low": 0.7, "level_high": 1.2, "step": 0.5, "frequency": 0.5, "thd": 0.5}

# IEC 60645-1:2017 13.7.1: the output is demonstrated on each individual earphone.
EARPHONE_SIDES = ["Right", "Left"]

# Acceptance limits and uncertainty, one row per checked quantity.
# limit = acceptance limit (±), u = laboratory expanded uncertainty (k = 2),
# umax = maximum permitted expanded uncertainty from IEC 60645-1:2017 Table 7.
# The frequency limit shown here is the Type 1/2 value; the engine uses FREQUENCY_LIMIT_PCT.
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


# Used when no laboratory uncertainty is entered: the verdict rests on the acceptance limits alone.
SIMPLE_DECISION_RULE = (
    "PASS when every measured deviation is within its acceptance limit (simple acceptance). "
    "The measurement uncertainty was not evaluated, so this is not the full IEC 60645-1:2017 "
    "decision rule (U <= Umax)."
)


def uncertainty_entered(criteria):
    """True once any laboratory uncertainty U is entered (e.g. carried by an older session)."""
    return any(c["u"] is not None for c in criteria.values())


def conformity_statement(summary, criteria):
    """Overall verdict for the report.

    Without uncertainty data: PASS / FAIL on the acceptance limits (simple acceptance).
    With uncertainty data: the IEC 60645-1:2017 rule, which also needs U <= Umax.
    """
    if not uncertainty_entered(criteria):
        if summary["missing"]:
            return "INCOMPLETE", ["Not all planned test points were measured"]
        return (FAIL if summary["failed"] else PASS), []
    ok, problems = uncertainty_status(criteria)
    if summary["missing"]:
        return "INCOMPLETE", ["Not all planned test points were measured"] + problems
    if summary["failed"]:
        return FAIL, problems
    if not ok:
        return "NOT DEMONSTRATED", problems
    return PASS, []
