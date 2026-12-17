import json

from core.constants import (
    IEC_FREQUENCIES,
    REFERENCE_FREQUENCY,
    LEVEL_RESOLUTION_DB,
    OUTPUT_TEST_LEVEL_DB,
    LINEARITY_FREQUENCY,
    LINEARITY_START_DB,
    LINEARITY_STEP_DB,
    PASS,
    FAIL,
    NOT_JUDGED
)
from core.standards import (
    CRITERIA, TRANSDUCERS, DEFAULT_TRANSDUCER, AUDIOMETER_TYPE_MAX_HL, DEFAULT_AUDIOMETER_TYPE,
    FREQUENCY_LIMIT_PCT, UMAX_DEFAULTS,
    STEP_RULES, DEFAULT_STEP_RULE, STEP_RULE_SOURCES, STEP_RULE_STATUSES, TRACE_ITEMS,
    ACCUMULATED_LIMIT_DB, criterion_for_level, required_frequencies, step_limit, thd_test_level
)
from database.db import CalibrationDatabase


def levels_match(a, b):
    """True when two levels are identical at the displayed resolution."""
    return round(a / LEVEL_RESOLUTION_DB) == round(b / LEVEL_RESOLUTION_DB)


def gain_correction(measured_db, reference_db):
    """Gain correction = Reference - Measured.

    Adding it to a measured reading gives the reference-scale level:
    calibrated = measured + correction.
    """
    return reference_db - measured_db


class CalibrationEngine:
    IEC_FREQUENCIES = IEC_FREQUENCIES

    def __init__(self, database=None):
        self.database = database or CalibrationDatabase()
        self.migrate_retspl()
        self.migrate_max_output()

    # Earlier versions stored a copy of the earphone preset for every frequency. Those copies
    # would now hide the corrected presets (RETSPL 750 Hz 8.0 -> 7.5 dB; maximum hearing level
    # from the audiometer type, e.g. Type 1 500 Hz 110 -> 120 dB HL). Copies equal to the old
    # preset are dropped; values a user had changed are kept and flagged as manual. Every change
    # is recorded once for the user (see pop_migration_notice).
    OLD_TDH39_RETSPL = {125: 45.0, 250: 25.5, 500: 11.5, 750: 8.0, 1000: 7.0, 1500: 6.5,
                        2000: 9.0, 3000: 10.0, 4000: 9.5, 6000: 15.5, 8000: 13.0}
    OLD_TDH39_MAX_OUTPUT = {125: 70, 250: 90, 500: 110, 750: 120, 1000: 120, 1500: 120,
                            2000: 120, 3000: 120, 4000: 120, 6000: 110, 8000: 100}

    def migrate_retspl(self):
        if self.database.get_setting("manual.retspl") is not None:
            return
        stored = self.database.get_retspl()
        uses_tdh39 = (self.database.get_device_info()["transducer"] or DEFAULT_TRANSDUCER) == DEFAULT_TRANSDUCER
        keep, changes = {}, []
        for frequency, value in stored.items():
            if uses_tdh39 and float(value) == self.OLD_TDH39_RETSPL.get(frequency):
                new = self.transducer_preset()["retspl"].get(frequency)
                if new != float(value):
                    changes.append({"item": "retspl", "frequency": frequency, "old": float(value), "new": new})
            else:
                keep[frequency] = float(value)
                if uses_tdh39:
                    changes.append({"item": "retspl", "frequency": frequency, "old": float(value),
                                    "new": float(value), "kept": True})
        if keep != stored:
            self.database.set_retspl(keep)
        # Custom earphones have no preset: whatever was stored was typed by the user.
        self.set_manual("retspl", set(keep))
        self.add_migration_notice(changes)

    def migrate_max_output(self):
        if self.database.get_setting("manual.max_output") is not None:
            return
        stored = self.database.get_settings("max_output.")
        manual, changes = set(), []
        for key, value in stored.items():
            frequency = int(key.split(".")[1])
            if float(value) == self.OLD_TDH39_MAX_OUTPUT.get(frequency):
                self.database.set_setting(key, None)
            else:
                manual.add(frequency)
        self.set_manual("max_output", manual)
        new_values = self.get_max_output()
        for key, value in stored.items():
            frequency = int(key.split(".")[1])
            if frequency in manual:
                changes.append({"item": "max_output", "frequency": frequency, "old": float(value),
                                "new": float(value), "kept": True})
            elif new_values.get(frequency) != float(value):
                changes.append({"item": "max_output", "frequency": frequency, "old": float(value),
                                "new": new_values.get(frequency)})
        self.add_migration_notice(changes)

    def add_migration_notice(self, changes):
        if not changes:
            return
        pending = json.loads(self.database.get_setting("migration.notice") or "[]")
        self.database.set_setting("migration.notice", json.dumps(pending + changes))

    def pop_migration_notice(self):
        """Changes made by a migration, returned once and then cleared."""
        pending = json.loads(self.database.get_setting("migration.notice") or "[]")
        self.database.set_setting("migration.notice", None)
        return sorted(pending, key=lambda c: (c["item"], c["frequency"]))

    # Step 2: calibration
    #   Gain at 1 kHz from the calibrator, plus a per-frequency microphone
    #   response correction (dB relative to 1 kHz, entered manually).
    #   Total correction(f) = gain correction + response correction(f).

    @staticmethod
    def with_corrected_level(point):
        """Add the corrected level and judge it: PASS when Measured + Correction equals Reference."""
        point["corrected_db"] = point["measured_db"] + point["gain_correction_db"]
        point["status"] = PASS if levels_match(point["corrected_db"], point["reference_db"]) else FAIL
        return point

    def calibrate(self, measured_db, reference_db):
        point = self.with_corrected_level({
            "frequency": REFERENCE_FREQUENCY,
            "measured_db": measured_db,
            "reference_db": reference_db,
            "gain_correction_db": gain_correction(measured_db, reference_db)
        })
        self.database.upsert_calibration_point(point)
        return point

    def get_reference_point(self):
        """The 1 kHz calibrator measurement, or None if not calibrated yet."""
        for p in self.database.get_calibration_points():
            if p["frequency"] == REFERENCE_FREQUENCY:
                # Status is recomputed on read so points saved under an older rule are judged the same way.
                return self.with_corrected_level(p)
        return None

    def is_calibrated(self):
        return self.get_reference_point() is not None

    def delete_reference_point(self):
        self.database.delete_calibration_point(REFERENCE_FREQUENCY)

    def get_response_corrections(self):
        """Correction per frequency in dB relative to 1 kHz; 0.0 where none was entered."""
        stored = self.database.get_response_corrections()
        return {
            f: 0.0 if f == REFERENCE_FREQUENCY else float(stored.get(f, 0.0))
            for f in IEC_FREQUENCIES
        }

    def set_response_correction(self, frequency, correction_db):
        if frequency != REFERENCE_FREQUENCY:
            self.database.set_response_correction(frequency, float(correction_db))

    def get_correction(self, frequency):
        """Total correction added to raw readings at this frequency, or None if not calibrated."""
        point = self.get_reference_point()
        if point is None:
            return None
        return point["gain_correction_db"] + self.get_response_corrections()[frequency]

    # Standard settings: acceptance limits, uncertainty and RETSPL (IEC 60645-1:2017, ISO 389-1:2017)

    def get_criteria(self):
        """key -> {"limit", "u", "umax"}. Defaults: limits from core.standards (the frequency
        limit by audiometer type, IEC 60645-1:2017 6.2.2), Umax from Table 7; U starts empty.
        A value stored by the user overrides the default."""
        stored = self.database.get_settings("criterion.")
        audiometer_type = self.get_audiometer_type()
        criteria = {}
        for key, _, _, default_limit in CRITERIA:
            if key == "frequency":
                default_limit = FREQUENCY_LIMIT_PCT.get(audiometer_type, default_limit)

            def value(field, default=None):
                text = stored.get(f"criterion.{key}.{field}")
                return default if text is None else float(text)
            criteria[key] = {"limit": value("limit", default_limit), "u": value("u"),
                             "umax": value("umax", UMAX_DEFAULTS.get(key))}
        return criteria

    def set_criterion(self, key, field, value):
        self.database.set_setting(f"criterion.{key}.{field}", value)

    def get_step_rule(self):
        rule = self.database.get_setting("step_rule")
        return rule if rule in STEP_RULES else DEFAULT_STEP_RULE

    def set_step_rule(self, rule):
        self.database.set_setting("step_rule", rule)

    # Values entered by hand instead of coming from a preset are flagged per frequency, so the
    # report can mark them: they are not covered by the preset's source.

    def get_manual(self, table):
        text = self.database.get_setting(f"manual.{table}") or ""
        return {int(f) for f in text.split(",") if f}

    def set_manual(self, table, frequencies):
        # "," marks "none": an empty value would delete the setting (and re-run the migration).
        self.database.set_setting(f"manual.{table}", ",".join(str(f) for f in sorted(frequencies)) or ",")

    def transducer_preset(self):
        name = self.database.get_device_info()["transducer"] or DEFAULT_TRANSDUCER
        return TRANSDUCERS.get(name, TRANSDUCERS[DEFAULT_TRANSDUCER])

    def get_retspl(self):
        """RETSPL per frequency (dB re 20 µPa): the transducer preset, overridden by edited values."""
        retspl = {f: float(v) for f, v in self.transducer_preset()["retspl"].items()}
        retspl.update({f: float(v) for f, v in self.database.get_retspl().items() if f in retspl})
        return retspl

    def set_retspl(self, values):
        self.database.set_retspl(values)

    def edit_retspl(self, frequency, value):
        # Only manual entries are stored; everything else is read from the preset, so a
        # corrected preset reaches existing databases.
        stored = self.database.get_retspl()
        stored[frequency] = value
        self.set_retspl(stored)
        self.set_manual("retspl", self.get_manual("retspl") | {frequency})

    def apply_transducer_preset(self, name):
        preset = TRANSDUCERS[name]
        self.database.save_device_info({"transducer": name, "coupler": preset["coupler"]})
        self.database.set_retspl({})
        self.set_manual("retspl", set())

    # Audiometer type: maximum hearing level requirement and available frequencies

    def get_audiometer_type(self):
        name = self.database.get_device_info()["audiometer_type"]
        return name if name in AUDIOMETER_TYPE_MAX_HL else DEFAULT_AUDIOMETER_TYPE

    def required_frequencies(self):
        return required_frequencies(self.get_audiometer_type())

    def get_max_output(self):
        """Maximum hearing level per frequency (dB HL): the type preset, overridden by values
        entered from the audiometer manual. None = not required and not entered."""
        max_output = dict(AUDIOMETER_TYPE_MAX_HL[self.get_audiometer_type()])
        for key, value in self.database.get_settings("max_output.").items():
            frequency = int(key.split(".")[1])
            if frequency in max_output:
                max_output[frequency] = float(value)
        return {f: None if v is None else float(v) for f, v in max_output.items()}

    def set_max_output(self, frequency, value):
        """Store a value (None removes it, falling back to the type preset)."""
        self.database.set_setting(f"max_output.{frequency}", value)

    def edit_max_output(self, frequency, value):
        self.set_max_output(frequency, value)
        manual = self.get_manual("max_output")
        self.set_manual("max_output", manual | {frequency} if value is not None else manual - {frequency})

    def get_available_frequencies(self):
        """Frequencies the audiometer under test provides; required ones are always included."""
        stored = self.database.get_setting("available_frequencies")
        available = set(self.required_frequencies())
        if stored:
            available |= {int(f) for f in stored.split(",") if f}
        return [f for f in IEC_FREQUENCIES if f in available]

    def set_available_frequencies(self, frequencies):
        self.database.set_setting("available_frequencies", ",".join(str(f) for f in sorted(frequencies)))

    def apply_audiometer_type(self, name):
        """Select a type: its maximum hearing levels and required frequencies become the defaults."""
        self.database.save_device_info({"audiometer_type": name})
        for frequency in IEC_FREQUENCIES:
            self.set_max_output(frequency, None)
        self.set_manual("max_output", set())
        self.set_available_frequencies(required_frequencies(name))

    def not_tested_frequencies(self):
        """Frequencies neither required for the type nor available on the audiometer."""
        available = set(self.get_available_frequencies())
        return [f for f in IEC_FREQUENCIES if f not in available]

    # Traceability: source and verification status of every value in the Standard tab

    def get_traceability(self):
        rule = self.get_step_rule()
        stored = self.database.get_settings("trace.")
        trace = {}
        for key, label, source, status in TRACE_ITEMS:
            default_source = STEP_RULE_SOURCES[rule] if key == "step" else source
            default_status = STEP_RULE_STATUSES[rule] if key == "step" else status
            trace[key] = {
                "label": label,
                "source": stored.get(f"trace.{key}.source") or default_source,
                "status": stored.get(f"trace.{key}.status") or default_status,
            }
        return trace

    def set_trace(self, key, field, value):
        self.database.set_setting(f"trace.{key}.{field}", value)

    # Test plan (see core/constants.py)

    @staticmethod
    def round_down_to_step(level):
        return int(level // LINEARITY_STEP_DB) * LINEARITY_STEP_DB

    def output_test_level(self, frequency, max_output=None):
        """70 dB HL, or the maximum hearing level when that is lower. A frequency without a
        maximum requirement (not required for the type, none entered) is tested at 70 dB HL."""
        max_output = max_output or self.get_max_output()
        if max_output[frequency] is None:
            return float(OUTPUT_TEST_LEVEL_DB)
        return float(min(OUTPUT_TEST_LEVEL_DB, self.round_down_to_step(max_output[frequency])))

    def thd_level(self, frequency, max_output=None):
        """IEC 60645-1:2017 13.5: THD is tested at the Table 3 hearing level (75 / 90 / 110 dB HL,
        supra-aural earphones) or at the maximum hearing level of the audiometer, whichever is
        lower. A frequency without a maximum is tested at the Table 3 level."""
        max_output = max_output or self.get_max_output()
        level = thd_test_level(frequency)
        if max_output[frequency] is not None:
            level = min(level, self.round_down_to_step(max_output[frequency]))
        return float(level)

    def linearity_reference_level(self, max_output=None):
        """IEC 60645-1:2017 8.4.3: linearity is referred to the setting used for calibration,
        i.e. the output level test setting at 1 kHz (70 dB HL, or the maximum if lower)."""
        return self.output_test_level(LINEARITY_FREQUENCY, max_output)

    def linearity_levels(self, max_output=None):
        max_output = max_output or self.get_max_output()
        top = max_output[LINEARITY_FREQUENCY]  # 1 kHz is required for every type
        top = self.round_down_to_step(top if top is not None else OUTPUT_TEST_LEVEL_DB)
        return [float(level) for level in range(LINEARITY_START_DB, top + 1, LINEARITY_STEP_DB)]

    def test_plan(self):
        """Ordered planned points: [(frequency, level_db, tests)],
        tests ⊆ {"output", "linearity", "max_output", "thd"}.

        Only frequencies the audiometer provides (required ones always) are planned. The
        maximum hearing level test runs at every available frequency that has a maximum level:
        required by the type, or entered manually for a frequency the type does not require.
        THD is judged only at its own points (IEC 60645-1:2017 13.5, Table 3); at the other
        points it is measured and shown for information.
        """
        max_output = self.get_max_output()
        points = {}
        for f in self.get_available_frequencies():
            points.setdefault((f, self.output_test_level(f, max_output)), set()).add("output")
            if max_output[f] is not None:
                points.setdefault((f, float(max_output[f])), set()).add("max_output")
            points.setdefault((f, self.thd_level(f, max_output)), set()).add("thd")
        for level in self.linearity_levels(max_output):
            points.setdefault((LINEARITY_FREQUENCY, level), set()).add("linearity")
        return [(f, level, tests) for (f, level), tests in sorted(points.items())]

    def plan_tests(self):
        return {(f, level): tests for f, level, tests in self.test_plan()}

    def meter_max_spl(self):
        """Highest SPL the microphone / measuring chain handles (dB SPL), or None if not recorded."""
        text = self.database.get_device_info()["meter_max_spl"]
        try:
            return float(text)
        except ValueError:
            return None

    def exceeds_meter(self, frequency, level_db):
        """Target SPL of a point if it is above the recorded measuring-chain maximum, else None."""
        limit = self.meter_max_spl()
        target = level_db + self.get_retspl()[frequency]
        return target if limit is not None and target > limit + 1e-9 else None

    def planned_levels(self, frequency):
        return [level for f, level, _ in self.test_plan() if f == frequency]

    # Step 3: verification (per-parameter pass/fail, IEC 60645-1:2017 acceptance limits)

    def frequency_ok(self, target_hz, measured_hz, criteria=None):
        limit = (criteria or self.get_criteria())["frequency"]["limit"]
        return abs(measured_hz - target_hz) <= target_hz * limit / 100 + 1e-9

    @staticmethod
    def level_deviation(calibrated_db, expected_spl_db):
        # Rounded to the display resolution so 3.04 dB off reads as 3.0 and passes a 3 dB limit.
        return round((calibrated_db - expected_spl_db) / LEVEL_RESOLUTION_DB) * LEVEL_RESOLUTION_DB

    def judge(self, result, criteria=None, retspl=None, tests=None):
        """(Re)compute expected SPL and every status from the stored measurement.
        `tests`: the planned tests at this point (None = look them up in the test plan)."""
        criteria = criteria or self.get_criteria()
        retspl = retspl or self.get_retspl()
        if tests is None:
            tests = self.plan_tests().get((result["frequency"], float(result["level_db"])), set())
        frequency = result["frequency"]

        expected = result["level_db"] + retspl[frequency]
        deviation = self.level_deviation(result["calibrated_db"], expected)
        level_limit = criteria[criterion_for_level(frequency)]["limit"]

        result["retspl_db"] = retspl[frequency]
        result["expected_spl_db"] = expected
        result["level_deviation_db"] = deviation
        result["level_limit_db"] = level_limit
        result["frequency_limit_pct"] = criteria["frequency"]["limit"]
        result["thd_limit_pct"] = criteria["thd"]["limit"]

        result["frequency_status"] = PASS if self.frequency_ok(frequency, result["measured_frequency"], criteria) else FAIL
        result["level_status"] = PASS if abs(deviation) <= level_limit + 1e-9 else FAIL
        if "thd" in tests:
            result["thd_status"] = PASS if result["thd"] <= criteria["thd"]["limit"] + 1e-9 else FAIL
        else:
            # Not a Table 3 point: THD is shown for information and does not decide the verdict.
            result["thd_status"] = NOT_JUDGED
        statuses = [result["frequency_status"]] + ([result["thd_status"]] if "thd" in tests else [])

        if "max_output" in tests:
            # The audiometer must reach its maximum hearing level: one-sided,
            # measured SPL >= RETSPL + MaxHL - level tolerance.
            required = expected - level_limit
            margin = self.level_deviation(result["calibrated_db"], required)
            result["max_required_spl_db"] = required
            result["max_margin_db"] = margin
            result["max_status"] = PASS if margin >= -1e-9 else FAIL
            statuses.append(result["max_status"])
        # A point that only checks the maximum is judged one-sided; any other test there
        # (output level, linearity, THD) still needs the two-sided level accuracy (8.3 applies
        # at any setting of the hearing level dial).
        if not tests <= {"max_output"}:
            statuses.append(result["level_status"])

        result["tests"] = sorted(tests)
        result["overall_status"] = PASS if all(s == PASS for s in statuses) else FAIL
        return result

    def evaluate(self, frequency, level_db, reading, correction_db):
        """`level_db` is the audiometer dial setting in dB HL."""
        reading = {key: float(reading[key]) for key in ("frequency", "db", "thd")}
        return self.judge({
            "frequency": frequency,
            "level_db": level_db,
            "measured_frequency": reading["frequency"],
            "measured_db": reading["db"],
            "gain_correction_db": correction_db,
            "calibrated_db": reading["db"] + correction_db,
            "thd": reading["thd"],
        })

    def save_result(self, result):
        self.database.upsert_verification_result(result)

    def has_result(self, frequency, level_db):
        return self.database.has_verification_result(frequency, level_db)

    def delete_result(self, frequency, level_db):
        self.database.delete_verification_result(frequency, level_db)

    def judge_linearity(self, results, criteria, rule=None, reference_level=None):
        """Hearing level control at 1 kHz (IEC 60645-1:2017 8.4.3, tested per 13.7.2):
        - each measured change between adjacent dial settings must match the dial change within
          min(0.3 × step, cap), see step_limit();
        - the accumulated deviation at every setting, measured from the setting used for
          calibration, must not exceed 1.5 dB."""
        rule = rule or self.get_step_rule()
        reference_level = self.linearity_reference_level() if reference_level is None else reference_level
        cap = criteria["step"]["limit"]
        steps = sorted((r for r in results if r["frequency"] == LINEARITY_FREQUENCY),
                       key=lambda r: r["level_db"])
        for lower, upper in zip(steps, steps[1:]):
            dial_step = upper["level_db"] - lower["level_db"]
            if dial_step != LINEARITY_STEP_DB:
                continue  # a setting in between is missing: no adjacent step to compare
            measured_step = upper["calibrated_db"] - lower["calibrated_db"]
            error = round((measured_step - dial_step) / LEVEL_RESOLUTION_DB) * LEVEL_RESOLUTION_DB
            limit = step_limit(dial_step, rule, cap, (lower["level_db"], upper["level_db"]))
            upper["step_error_db"] = error
            upper["step_limit_db"] = limit
            upper["step_status"] = PASS if abs(error) <= limit + 1e-9 else FAIL
            if upper["step_status"] == FAIL:
                upper["overall_status"] = FAIL
        reference = next((r for r in steps if float(r["level_db"]) == float(reference_level)), None)
        if reference is None:
            return  # reference setting not measured yet: accumulated deviation cannot be judged
        for r in steps:
            if "linearity" not in r.get("tests", []):
                continue
            measured_change = r["calibrated_db"] - reference["calibrated_db"]
            dial_change = r["level_db"] - reference["level_db"]
            deviation = round((measured_change - dial_change) / LEVEL_RESOLUTION_DB) * LEVEL_RESOLUTION_DB
            r["accumulated_reference_db"] = float(reference_level)
            r["accumulated_deviation_db"] = deviation
            r["accumulated_limit_db"] = ACCUMULATED_LIMIT_DB
            r["accumulated_status"] = PASS if abs(deviation) <= ACCUMULATED_LIMIT_DB + 1e-9 else FAIL
            if r["accumulated_status"] == FAIL:
                r["overall_status"] = FAIL

    def get_results(self):
        # Judged on read, so statuses always match the limits and RETSPL printed in the report.
        criteria, retspl, plan = self.get_criteria(), self.get_retspl(), self.plan_tests()
        results = [self.judge(r, criteria, retspl, plan.get((r["frequency"], float(r["level_db"])), set()))
                   for r in self.database.get_verification_results()]
        self.judge_linearity(results, criteria)
        return results

    def coverage(self):
        """Map every planned (frequency, level) pair to its result, or None (plan order)."""
        measured = {(r["frequency"], float(r["level_db"])): r for r in self.get_results()}
        return {(f, level): measured.get((f, level)) for f, level, _ in self.test_plan()}

    def missing_points(self):
        return [key for key, r in self.coverage().items() if r is None]

    def summary(self):
        """Counts over the planned points; extra points outside the plan are listed but not counted."""
        coverage = self.coverage()
        measured = [r for r in coverage.values() if r is not None]
        passed = sum(1 for r in measured if r["overall_status"] == PASS)
        failed = len(measured) - passed
        missing = len(coverage) - len(measured)

        return {
            "planned": len(coverage),
            "measured": len(measured),
            "passed": passed,
            "failed": failed,
            "missing": missing,
            "overall": PASS if failed == 0 and missing == 0 and measured else FAIL
        }

    def clear_all(self):
        """Start over. Microphone response corrections are kept: they belong to the microphone."""
        self.database.clear_calibration_points()
        self.database.clear_verification_results()

    # Carried over to a new session: who measures and with which reference equipment.
    SESSION_CARRY_OVER = {
        "technician", "calibrator_model", "calibrator_serial", "calibrator_class",
        "calibrator_certificate", "calibrator_valid_until", "meter_model", "meter_serial",
        "meter_max_spl", "location",
    }

    def new_session(self):
        """Start on another audiometer: its details, type, earphone, the 1 kHz calibration and
        all results are cleared. The technician, reference equipment, microphone response
        corrections and laboratory uncertainty stay."""
        self.clear_all()
        self.database.save_device_info({field: "" for field in self.database.DEVICE_FIELDS
                                        if field not in self.SESSION_CARRY_OVER})
        self.apply_transducer_preset(DEFAULT_TRANSDUCER)
        self.apply_audiometer_type(DEFAULT_AUDIOMETER_TYPE)
