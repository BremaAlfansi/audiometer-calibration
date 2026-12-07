from core.constants import (
    IEC_FREQUENCIES,
    REFERENCE_FREQUENCY,
    LEVEL_RESOLUTION_DB,
    OUTPUT_TEST_LEVEL_DB,
    LINEARITY_FREQUENCY,
    LINEARITY_START_DB,
    LINEARITY_STEP_DB,
    PASS,
    FAIL
)
from core.standards import CRITERIA, TRANSDUCERS, DEFAULT_TRANSDUCER, criterion_for_level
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
        """key -> {"limit", "u", "umax"}; limit defaults from core.standards, U and Umax start empty."""
        stored = self.database.get_settings("criterion.")
        criteria = {}
        for key, _, _, default_limit in CRITERIA:
            def value(field, default=None):
                text = stored.get(f"criterion.{key}.{field}")
                return default if text is None else float(text)
            criteria[key] = {"limit": value("limit", default_limit), "u": value("u"), "umax": value("umax")}
        return criteria

    def set_criterion(self, key, field, value):
        self.database.set_setting(f"criterion.{key}.{field}", value)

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

    def get_max_output(self):
        """Maximum dial setting per frequency (dB HL), from the audiometer manual; caps the test plan."""
        max_output = dict(self.transducer_preset()["max_output"])
        for key, value in self.database.get_settings("max_output.").items():
            frequency = int(key.split(".")[1])
            if frequency in max_output:
                max_output[frequency] = float(value)
        return max_output

    def set_max_output(self, frequency, value):
        self.database.set_setting(f"max_output.{frequency}", value)

    def apply_transducer_preset(self, name):
        preset = TRANSDUCERS[name]
        self.database.save_device_info({"transducer": name, "coupler": preset["coupler"]})
        self.database.set_retspl(preset["retspl"])
        for frequency, value in preset["max_output"].items():
            self.set_max_output(frequency, value)

    # Test plan (see core/constants.py)

    @staticmethod
    def round_down_to_step(level):
        return int(level // LINEARITY_STEP_DB) * LINEARITY_STEP_DB

    def output_test_level(self, frequency, max_output=None):
        max_output = max_output or self.get_max_output()
        return float(min(OUTPUT_TEST_LEVEL_DB, self.round_down_to_step(max_output[frequency])))

    def linearity_levels(self, max_output=None):
        max_output = max_output or self.get_max_output()
        top = self.round_down_to_step(max_output[LINEARITY_FREQUENCY])
        return [float(level) for level in range(LINEARITY_START_DB, top + 1, LINEARITY_STEP_DB)]

    def test_plan(self):
        """Ordered planned points: [(frequency, level_db, tests)], tests ⊆ {"output", "linearity"}."""
        max_output = self.get_max_output()
        points = {}
        for f in IEC_FREQUENCIES:
            points.setdefault((f, self.output_test_level(f, max_output)), set()).add("output")
        for level in self.linearity_levels(max_output):
            points.setdefault((LINEARITY_FREQUENCY, level), set()).add("linearity")
        return [(f, level, tests) for (f, level), tests in sorted(points.items())]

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

    def judge(self, result, criteria=None, retspl=None):
        """(Re)compute expected SPL and every status from the stored measurement."""
        criteria = criteria or self.get_criteria()
        retspl = retspl or self.get_retspl()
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
        result["thd_status"] = PASS if result["thd"] <= criteria["thd"]["limit"] + 1e-9 else FAIL
        statuses = (result["frequency_status"], result["level_status"], result["thd_status"])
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

    def judge_linearity(self, results, criteria):
        """Hearing level control at 1 kHz: each measured change between adjacent dial
        settings must match the dial change within the step limit."""
        limit = criteria["step"]["limit"]
        steps = sorted((r for r in results if r["frequency"] == LINEARITY_FREQUENCY),
                       key=lambda r: r["level_db"])
        for lower, upper in zip(steps, steps[1:]):
            if upper["level_db"] - lower["level_db"] != LINEARITY_STEP_DB:
                continue  # a setting in between is missing: no adjacent step to compare
            measured_step = upper["calibrated_db"] - lower["calibrated_db"]
            error = round((measured_step - LINEARITY_STEP_DB) / LEVEL_RESOLUTION_DB) * LEVEL_RESOLUTION_DB
            upper["step_error_db"] = error
            upper["step_limit_db"] = limit
            upper["step_status"] = PASS if abs(error) <= limit + 1e-9 else FAIL
            if upper["step_status"] == FAIL:
                upper["overall_status"] = FAIL

    def get_results(self):
        # Judged on read, so statuses always match the limits and RETSPL printed in the report.
        criteria, retspl = self.get_criteria(), self.get_retspl()
        results = [self.judge(r, criteria, retspl) for r in self.database.get_verification_results()]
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
