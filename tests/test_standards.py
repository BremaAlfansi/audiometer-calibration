"""Unit tests for the standard values, step limit rule, type presets and test plan.

Run from the project root:  python -m unittest discover tests
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.calibration_engine import CalibrationEngine
from core.constants import IEC_FREQUENCIES
from core.standards import (
    AUDIOMETER_TYPE_MAX_HL, CRITERIA, DEFAULT_AUDIOMETER_TYPE, TRANSDUCERS, TRACE_ITEMS, conformity_statement,
    required_frequencies, step_cap_for_level, step_limit
)
from database.db import CalibrationDatabase

# ISO 389-1, TDH-39 on the IEC 60318-3 coupler (verified via the Interacoustics AD226 manual
# and the FORCE Technology table).
ISO_389_1_TDH39 = {125: 45.0, 250: 25.5, 500: 11.5, 750: 7.5, 1000: 7.0, 1500: 6.5,
                   2000: 9.0, 3000: 10.0, 4000: 9.5, 6000: 15.5, 8000: 13.0}


class StepLimitFixedRuleTest(unittest.TestCase):
    """ANSI S3.6 rule: min(0.3 × step, cap), default cap 1.0 dB."""

    def test_one_db_step(self):
        self.assertAlmostEqual(step_limit(1), 0.3)

    def test_two_db_step(self):
        self.assertAlmostEqual(step_limit(2), 0.6)

    def test_five_db_step_is_capped(self):
        self.assertAlmostEqual(step_limit(5), 1.0)

    def test_cap_is_a_parameter(self):
        self.assertAlmostEqual(step_limit(5, "fixed", cap_db=0.8), 0.8)

    def test_descending_step_uses_its_size(self):
        self.assertAlmostEqual(step_limit(-2), 0.6)


class StepLimitLevelRuleTest(unittest.TestCase):
    """ČMI OOP-C064 / OIML R 104 caps: 1.5 (< 0), 1.4 (0 to < 45), 1.2 (>= 45) dB HL."""

    def test_caps_by_level(self):
        self.assertEqual(step_cap_for_level(-10), 1.5)
        self.assertEqual(step_cap_for_level(-5), 1.5)
        self.assertEqual(step_cap_for_level(20), 1.4)
        self.assertEqual(step_cap_for_level(44), 1.4)
        self.assertEqual(step_cap_for_level(80), 1.2)

    def test_boundaries_fall_in_the_stricter_band(self):
        self.assertEqual(step_cap_for_level(0), 1.4)
        self.assertEqual(step_cap_for_level(45), 1.2)

    def test_higher_setting_sets_the_cap_up_or_down(self):
        self.assertAlmostEqual(step_limit(5, "level", levels=(40, 45)), 1.2)
        self.assertAlmostEqual(step_limit(-5, "level", levels=(45, 40)), 1.2)
        self.assertAlmostEqual(step_limit(5, "level", levels=(-5, 0)), 1.4)
        self.assertAlmostEqual(step_limit(5, "level", levels=(-10, -5)), 1.5)

    def test_small_steps_still_limited_by_fraction(self):
        self.assertAlmostEqual(step_limit(1, "level", levels=(50, 51)), 0.3)
        self.assertAlmostEqual(step_limit(2, "level", levels=(10, 12)), 0.6)
        self.assertAlmostEqual(step_limit(5, "level", levels=(10, 15)), 1.4)


class TypePresetTest(unittest.TestCase):
    """Minimum maximum hearing level per type, ČMI OOP-C064 (OIML R 104)."""

    def test_type_1(self):
        self.assertEqual(AUDIOMETER_TYPE_MAX_HL["Type 1"],
                         {125: 70, 250: 90, 500: 120, 750: 120, 1000: 120, 1500: 120,
                          2000: 120, 3000: 120, 4000: 120, 6000: 110, 8000: 100})

    def test_type_2_does_not_require_750(self):
        self.assertEqual(AUDIOMETER_TYPE_MAX_HL["Type 2"],
                         {125: 60, 250: 80, 500: 110, 750: None, 1000: 110, 1500: 110,
                          2000: 110, 3000: 110, 4000: 110, 6000: 100, 8000: 90})

    def test_type_3(self):
        self.assertEqual(AUDIOMETER_TYPE_MAX_HL["Type 3"],
                         {125: None, 250: 70, 500: 100, 750: None, 1000: 100, 1500: None,
                          2000: 100, 3000: 100, 4000: 100, 6000: 90, 8000: 80})

    def test_type_4(self):
        self.assertEqual(AUDIOMETER_TYPE_MAX_HL["Type 4"],
                         {125: None, 250: 70, 500: 70, 750: None, 1000: 70, 1500: None,
                          2000: 70, 3000: 70, 4000: 70, 6000: 70, 8000: None})

    def test_not_required_is_blank_never_zero(self):
        for preset in AUDIOMETER_TYPE_MAX_HL.values():
            self.assertNotIn(0, preset.values())

    def test_required_frequencies(self):
        self.assertEqual(required_frequencies("Type 1"), IEC_FREQUENCIES)
        self.assertNotIn(750, required_frequencies("Type 2"))
        self.assertEqual(required_frequencies("Type 4"), [250, 500, 1000, 2000, 3000, 4000, 6000])

    def test_default_type(self):
        self.assertEqual(DEFAULT_AUDIOMETER_TYPE, "Type 1")


class RetsplTest(unittest.TestCase):
    def test_tdh39_matches_iso_389_1(self):
        self.assertEqual(TRANSDUCERS["TDH-39 / IEC 60318-3"]["retspl"], ISO_389_1_TDH39)

    def test_750_is_the_iso_value_not_ansi(self):
        self.assertEqual(TRANSDUCERS["TDH-39 / IEC 60318-3"]["retspl"][750], 7.5)


class EngineTest(unittest.TestCase):
    """Test plan, available frequencies, manual flags and migration on a temporary database."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = CalibrationDatabase(db_path=os.path.join(self.tmp.name, "test.db"))
        self.engine = CalibrationEngine(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def output_points(self):
        return [(f, level) for f, level, tests in self.engine.test_plan() if "output" in tests]

    def test_type_1_default_plan(self):
        self.assertEqual(self.engine.get_audiometer_type(), "Type 1")
        self.assertEqual(self.engine.get_max_output()[500], 120.0)
        self.assertEqual(self.output_points(), [(f, 70.0) for f in IEC_FREQUENCIES])

    def test_type_2_skips_750_unless_available(self):
        self.engine.apply_audiometer_type("Type 2")
        self.assertNotIn(750, [f for f, _ in self.output_points()])
        self.assertEqual(self.engine.not_tested_frequencies(), [750])
        self.assertIsNone(self.engine.get_max_output()[750])

        # The audiometer has 750 Hz: tested at 70 dB HL, no max-output requirement.
        self.engine.set_available_frequencies(self.engine.get_available_frequencies() + [750])
        self.assertIn((750, 70.0), self.output_points())
        self.assertEqual(self.engine.not_tested_frequencies(), [])
        self.assertIsNone(self.engine.get_max_output()[750])

    def test_required_frequencies_cannot_be_dropped(self):
        self.engine.apply_audiometer_type("Type 4")
        self.engine.set_available_frequencies([])
        self.assertEqual(self.engine.get_available_frequencies(), required_frequencies("Type 4"))

    def test_type_4_linearity_stops_at_its_maximum(self):
        self.engine.apply_audiometer_type("Type 4")
        self.assertEqual(self.engine.linearity_levels()[-1], 70.0)

    def test_manual_max_output_is_flagged_and_reset_by_type(self):
        self.engine.edit_max_output(125, 75)
        self.assertEqual(self.engine.get_max_output()[125], 75.0)
        self.assertEqual(self.engine.get_manual("max_output"), {125})
        self.engine.apply_audiometer_type("Type 1")
        self.assertEqual(self.engine.get_max_output()[125], 70.0)
        self.assertEqual(self.engine.get_manual("max_output"), set())

    def test_old_preset_copies_are_migrated(self):
        # Previous version stored the earphone max-output preset for every frequency.
        self.db.set_setting("manual.max_output", None)
        self.db.set_setting("max_output.500", 110)   # old preset value -> dropped
        self.db.set_setting("max_output.250", 85)    # differs -> user entry, kept
        engine = CalibrationEngine(self.db)
        self.assertEqual(engine.get_max_output()[500], 120.0)
        self.assertEqual(engine.get_max_output()[250], 85.0)
        self.assertEqual(engine.get_manual("max_output"), {250})

    def test_linearity_step_limits_follow_the_rule(self):
        gain = 100.0
        self.engine.calibrate(-30.0, 70.0)  # gain correction = 100 dB

        def save(level, spl):
            reading = {"frequency": 1000.0, "db": spl - gain, "thd": 0.1}
            self.engine.save_result(self.engine.evaluate(1000, float(level), reading, gain))

        for level in (40, 45, 50):
            save(level, level + 7.0)
        steps = {r["level_db"]: r for r in self.engine.get_results()}
        self.assertAlmostEqual(steps[45.0]["step_limit_db"], 1.0)

        self.engine.set_step_rule("level")
        steps = {r["level_db"]: r for r in self.engine.get_results()}
        self.assertAlmostEqual(steps[45.0]["step_limit_db"], 1.2)  # step 40 -> 45: cap of 45 dB HL
        self.assertAlmostEqual(steps[50.0]["step_limit_db"], 1.2)

    def test_every_standard_value_has_traceability(self):
        trace = self.engine.get_traceability()
        self.assertEqual(set(trace), {key for key, _, _, _ in TRACE_ITEMS})
        self.assertEqual(trace["retspl"]["status"], "secondary")
        self.assertEqual(trace["max_output"]["status"], "original")
        self.assertIn("IEC 60645-1:2017, Table 2", trace["max_output"]["source"])
        self.assertEqual(trace["step"]["status"], "original")
        self.assertIn("IEC 60645-1:2017, 8.4.3", trace["step"]["source"])
        self.assertEqual(trace["accumulated"]["status"], "original")
        self.assertEqual(trace["thd"]["status"], "original")
        self.assertIn("Table 3", trace["thd"]["source"])
        self.engine.set_step_rule("level")
        level_rule = self.engine.get_traceability()["step"]
        self.assertIn("OIML R 104", level_rule["source"])
        self.assertEqual(level_rule["status"], "none")  # not part of IEC 60645-1:2017


class PlanTestBase(unittest.TestCase):
    """Engine on a fresh database, calibrated with a 100 dB gain correction."""

    GAIN = 100.0

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = CalibrationDatabase(db_path=os.path.join(self.tmp.name, "test.db"))
        self.engine = CalibrationEngine(self.db)
        self.engine.calibrate(-30.0, 70.0)  # gain correction = 100 dB

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self):
        return {(f, level): tests for f, level, tests in self.engine.test_plan()}

    def measure(self, frequency, level, spl, save=True, thd=0.1):
        reading = {"frequency": float(frequency), "db": spl - self.GAIN, "thd": thd}
        result = self.engine.evaluate(frequency, float(level), reading, self.GAIN)
        if save:
            self.engine.save_result(result)
        return result


class MaxHearingLevelTest(PlanTestBase):
    """Per-frequency maximum hearing level: PASS when SPL >= RETSPL + MaxHL - level tolerance."""

    def test_type_1_plans_every_frequency_at_its_maximum(self):
        plan = self.plan()
        for frequency, max_hl in AUDIOMETER_TYPE_MAX_HL["Type 1"].items():
            self.assertIn("max_output", plan[(frequency, float(max_hl))])
        self.assertEqual(plan[(125, 70.0)], {"output", "max_output", "thd"})  # THD: min(75, max 70)
        self.assertEqual(plan[(1000, 120.0)], {"linearity", "max_output"})  # top of the linearity test
        self.assertEqual(plan[(500, 120.0)], {"max_output"})

    def test_pass_threshold_is_retspl_plus_max_minus_tolerance(self):
        required = 11.5 + 120 - 3.0  # 500 Hz, Type 1: 128.5 dB SPL
        at = self.measure(500, 120, required, save=False)
        self.assertEqual(at["max_required_spl_db"], required)
        self.assertEqual(at["max_status"], "PASS")
        below = self.measure(500, 120, required - 0.1, save=False)
        self.assertEqual(below["max_status"], "FAIL")
        self.assertEqual(below["overall_status"], "FAIL")

    def test_max_only_point_is_one_sided(self):
        # 6 dB above the expected level: two-sided level fails, but the max test only asks
        # that the maximum is reached, so a max-only point passes.
        loud = self.measure(500, 120, 11.5 + 120 + 6, save=False)
        self.assertEqual(loud["level_status"], "FAIL")
        self.assertEqual(loud["max_status"], "PASS")
        self.assertEqual(loud["overall_status"], "PASS")

    def test_shared_point_keeps_two_sided_level(self):
        loud = self.measure(125, 70, 45.0 + 70 + 6, save=False)  # also the output-level point
        self.assertEqual(loud["max_status"], "PASS")
        self.assertEqual(loud["overall_status"], "FAIL")

    def test_level_tolerance_follows_frequency(self):
        result = self.measure(8000, 100, 13.0 + 100 - 5.0, save=False)  # ±5 dB above 4 kHz
        self.assertEqual(result["max_status"], "PASS")

    def test_not_required_frequency_skipped_unless_entered(self):
        self.engine.apply_audiometer_type("Type 2")
        self.engine.set_available_frequencies(self.engine.get_available_frequencies() + [750])
        plan = self.plan()
        self.assertEqual(plan[(750, 70.0)], {"output"})
        self.assertFalse(any("max_output" in t for (f, _), t in plan.items() if f == 750))

        self.engine.edit_max_output(750, 100)  # from the audiometer manual
        self.assertEqual(self.plan()[(750, 100.0)], {"max_output", "thd"})  # THD: min(110, 100)

    def test_unavailable_frequency_is_not_tested_even_with_a_value(self):
        self.engine.apply_audiometer_type("Type 2")
        self.engine.edit_max_output(750, 100)
        self.assertNotIn(750, [f for f, _ in self.plan()])

    def test_measuring_chain_warning(self):
        self.assertIsNone(self.engine.exceeds_meter(1000, 120))  # no limit recorded
        self.db.save_device_info({"meter_max_spl": "125"})
        self.assertEqual(self.engine.exceeds_meter(1000, 120), 127.0)   # 7.0 + 120
        self.assertEqual(self.engine.exceeds_meter(500, 120), 131.5)    # 11.5 + 120
        self.assertIsNone(self.engine.exceeds_meter(250, 90))            # 115.5 <= 125
        self.assertIsNone(self.engine.exceeds_meter(1000, 118))          # exactly 125

    def test_summary_counts_max_points(self):
        plan = self.engine.test_plan()
        for f, level, _ in plan:
            self.measure(f, level, level + self.engine.get_retspl()[f])
        summary = self.engine.summary()
        self.assertEqual(summary["planned"], len(plan))
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(summary["missing"], 0)


class ThdTest(PlanTestBase):
    """IEC 60645-1:2017 6.2.3 Table 3 / 13.5: THD is judged only at its own hearing level."""

    def test_type_1_thd_levels(self):
        plan = self.plan()
        thd = {f: level for (f, level), tests in plan.items() if "thd" in tests}
        self.assertEqual(thd, {125: 70.0, 250: 90.0, 500: 110.0, 750: 110.0, 1000: 110.0, 1500: 110.0,
                               2000: 110.0, 3000: 110.0, 4000: 110.0, 6000: 110.0, 8000: 100.0})
        self.assertEqual(plan[(500, 110.0)], {"thd"})                 # new point between 70 and 120
        self.assertEqual(plan[(1000, 110.0)], {"linearity", "thd"})
        self.assertEqual(plan[(6000, 110.0)], {"max_output", "thd"})   # Table 3 level = maximum

    def test_type_4_thd_capped_at_maximum(self):
        self.engine.apply_audiometer_type("Type 4")
        thd = {f: level for (f, level), tests in self.plan().items() if "thd" in tests}
        self.assertTrue(all(level == 70.0 for level in thd.values()))

    def test_thd_judged_only_at_table_3_level(self):
        info = self.measure(500, 70, 11.5 + 70, save=False, thd=5.0)
        self.assertEqual(info["thd_status"], "—")
        self.assertEqual(info["overall_status"], "PASS")
        judged = self.measure(500, 110, 11.5 + 110, save=False, thd=5.0)
        self.assertEqual(judged["thd_status"], "FAIL")
        self.assertEqual(judged["overall_status"], "FAIL")
        ok = self.measure(500, 110, 11.5 + 110, save=False, thd=2.5)
        self.assertEqual(ok["thd_status"], "PASS")


class AccumulatedDeviationTest(PlanTestBase):
    """IEC 60645-1:2017 8.4.3: accumulated deviation from the setting used for calibration."""

    def linearity(self, error_per_step_above_reference):
        reference = self.engine.linearity_reference_level()
        for level in self.engine.linearity_levels():
            steps_above = max(0, (level - reference) / 5)
            self.measure(1000, level, 7.0 + level + error_per_step_above_reference * steps_above)
        return {r["level_db"]: r for r in self.engine.get_results() if r["frequency"] == 1000}

    def test_reference_is_output_setting(self):
        self.assertEqual(self.engine.linearity_reference_level(), 70.0)

    def test_small_steps_add_up_to_a_failure(self):
        # +0.4 dB at every 5 dB step above 70 dB HL: each step passes (limit 1.0 dB),
        # but from 90 dB HL on the accumulated deviation exceeds 1.5 dB.
        results = self.linearity(0.4)
        self.assertEqual(results[75.0]["step_status"], "PASS")
        self.assertEqual(results[100.0]["step_status"], "PASS")
        self.assertAlmostEqual(results[85.0]["accumulated_deviation_db"], 1.2)
        self.assertEqual(results[85.0]["accumulated_status"], "PASS")
        self.assertAlmostEqual(results[90.0]["accumulated_deviation_db"], 1.6)
        self.assertEqual(results[90.0]["accumulated_status"], "FAIL")
        self.assertEqual(results[90.0]["overall_status"], "FAIL")
        self.assertAlmostEqual(results[70.0]["accumulated_deviation_db"], 0.0)
        self.assertAlmostEqual(results[20.0]["accumulated_deviation_db"], 0.0)

    def test_no_reference_no_accumulated_verdict(self):
        self.measure(1000, 75, 7.0 + 75)
        self.measure(1000, 80, 7.0 + 80)
        results = {r["level_db"]: r for r in self.engine.get_results()}
        self.assertNotIn("accumulated_status", results[80.0])


class ThdCalculationTest(unittest.TestCase):
    """IEC 60645-1:2017 13.5: all harmonics up to 16 kHz."""

    def thd(self, f0, amplitudes):
        import numpy as np
        from core.signal_analysis import SignalAnalyzer
        fs, n = 48000, 4096
        t = np.arange(n) / fs
        x = np.sin(2 * np.pi * f0 * t)
        for k, a in amplitudes.items():
            x = x + a * np.sin(2 * np.pi * k * f0 * t)
        return SignalAnalyzer().analyze(x, fs)["thd"]

    def test_counts_harmonics_beyond_the_fifth(self):
        # Only the 8th harmonic: the old 2nd-5th harmonic sum read 0 %.
        self.assertAlmostEqual(self.thd(250, {8: 0.02}), 2.0, delta=0.05)

    def test_ignores_harmonics_above_16_khz(self):
        # 6 kHz: the 3rd harmonic (18 kHz) is not measured.
        self.assertAlmostEqual(self.thd(6000, {2: 0.01, 3: 0.01}), 1.0, delta=0.05)

    def test_off_bin_fundamental(self):
        self.assertAlmostEqual(self.thd(186.9, {2: 0.03, 3: 0.04}), 5.0, delta=0.1)


class TypeAndUncertaintyDefaultsTest(PlanTestBase):
    """IEC 60645-1:2017 6.2.2 (frequency limit by type) and Table 7 (Umax defaults)."""

    def test_frequency_limit_follows_type(self):
        self.assertEqual(self.engine.get_criteria()["frequency"]["limit"], 1.0)  # Type 1
        self.engine.apply_audiometer_type("Type 3")
        self.assertEqual(self.engine.get_criteria()["frequency"]["limit"], 2.0)
        # 1.5 % off: FAIL for Type 1/2, PASS for Type 3/4.
        reading = {"frequency": 1015.0, "db": 7.0 + 70 - self.GAIN, "thd": 0.1}
        self.assertEqual(self.engine.evaluate(1000, 70.0, reading, self.GAIN)["frequency_status"], "PASS")
        self.engine.apply_audiometer_type("Type 2")
        self.assertEqual(self.engine.evaluate(1000, 70.0, reading, self.GAIN)["frequency_status"], "FAIL")

    def test_user_value_overrides_type_default(self):
        self.engine.apply_audiometer_type("Type 4")
        self.engine.set_criterion("frequency", "limit", 1.0)
        self.assertEqual(self.engine.get_criteria()["frequency"]["limit"], 1.0)

    def test_umax_defaults_from_table_7(self):
        criteria = self.engine.get_criteria()
        self.assertEqual({k: c["umax"] for k, c in criteria.items()},
                         {"level_low": 0.7, "level_high": 1.2, "step": 0.5, "frequency": 0.5, "thd": 0.5})
        self.assertTrue(all(c["u"] is None for c in criteria.values()))  # U stays the lab's own


class EarphoneFieldsTest(unittest.TestCase):
    def test_fields_are_stored_and_named_in_the_file(self):
        from reports.report_data import report_file_name, missing_device_fields
        with tempfile.TemporaryDirectory() as tmp:
            db = CalibrationDatabase(db_path=os.path.join(tmp, "t.db"))
            engine = CalibrationEngine(db)
            self.assertIn("Earphone measured (right / left)", missing_device_fields(db.get_device_info()))
            db.save_device_info({"brand": "Acme", "model": "A1", "serial_number": "7", "technician": "T",
                                 "earphone_side": "Left", "earphone_serial": "E-9", "headband_force_n": "4.5"})
            info = db.get_device_info()
            self.assertEqual((info["earphone_side"], info["earphone_serial"], info["headband_force_n"]),
                             ("Left", "E-9", "4.5"))
            self.assertEqual(missing_device_fields(info), [])
            self.assertIn("_Left_", report_file_name(engine, ".pdf"))


class MigrationNoticeTest(unittest.TestCase):
    """Old databases stored preset copies; the migration lists every change once."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = CalibrationDatabase(db_path=os.path.join(self.tmp.name, "old.db"))
        # What the previous version left behind: full preset copies, no manual flags.
        old_retspl = dict(CalibrationEngine.OLD_TDH39_RETSPL)
        old_retspl[2000] = 9.5  # a value the user had typed
        self.db.set_retspl(old_retspl)
        for frequency, value in CalibrationEngine.OLD_TDH39_MAX_OUTPUT.items():
            self.db.set_setting(f"max_output.{frequency}", value)
        self.db.set_setting("max_output.250", 85)  # a value the user had typed

    def tearDown(self):
        self.tmp.cleanup()

    def test_values_are_corrected_and_listed_once(self):
        engine = CalibrationEngine(self.db)
        self.assertEqual(engine.get_retspl()[750], 7.5)
        self.assertEqual(engine.get_retspl()[2000], 9.5)
        self.assertEqual(engine.get_manual("retspl"), {2000})
        self.assertEqual(engine.get_max_output()[500], 120.0)
        self.assertEqual(engine.get_max_output()[250], 85.0)
        self.assertEqual(engine.get_manual("max_output"), {250})

        notice = engine.pop_migration_notice()
        changed = {(c["item"], c["frequency"]): (c["old"], c["new"], c.get("kept", False)) for c in notice}
        self.assertEqual(changed[("retspl", 750)], (8.0, 7.5, False))
        self.assertEqual(changed[("retspl", 2000)], (9.5, 9.5, True))
        self.assertEqual(changed[("max_output", 500)], (110.0, 120.0, False))
        self.assertEqual(changed[("max_output", 250)], (85.0, 85.0, True))
        self.assertNotIn(("max_output", 1000), changed)  # 120 -> 120: nothing changed
        self.assertEqual(engine.pop_migration_notice(), [])

    def test_migration_runs_only_once(self):
        CalibrationEngine(self.db).pop_migration_notice()
        self.assertEqual(CalibrationEngine(self.db).pop_migration_notice(), [])


class LimitSourceTest(unittest.TestCase):
    def test_level_and_frequency_limit_sources(self):
        sources = {key: (source, status) for key, _, source, status in TRACE_ITEMS}
        for key in ("level_low", "level_high"):
            source, status = sources[key]
            self.assertIn("IEC 60645-1:2017, 8.3", source)
            self.assertEqual(status, "original")
        source, status = sources["frequency"]
        self.assertIn("IEC 60645-1:2017, 6.2.2", source)
        self.assertEqual(status, "original")


class ConformityWithoutUncertaintyTest(unittest.TestCase):
    """No settings tab: without uncertainty data the verdict rests on the acceptance limits."""

    def criteria(self, u=None, umax=None):
        return {key: {"limit": limit, "u": u, "umax": umax} for key, _, _, limit in CRITERIA}

    def test_pass_and_fail_on_limits_only(self):
        done = {"missing": 0, "failed": 0}
        self.assertEqual(conformity_statement(done, self.criteria()), ("PASS", []))
        self.assertEqual(conformity_statement(dict(done, failed=1), self.criteria())[0], "FAIL")
        self.assertEqual(conformity_statement(dict(done, missing=2), self.criteria())[0], "INCOMPLETE")

    def test_uncertainty_rule_still_applies_when_entered(self):
        done = {"missing": 0, "failed": 0}
        self.assertEqual(conformity_statement(done, self.criteria(u=1.0, umax=1.0))[0], "PASS")
        self.assertEqual(conformity_statement(done, self.criteria(u=1.5, umax=1.0))[0], "NOT DEMONSTRATED")


class NewSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = CalibrationEngine(CalibrationDatabase(os.path.join(self.tmp.name, "t.db")))

    def test_clears_the_audiometer_and_keeps_the_equipment(self):
        e = self.engine
        db = e.database
        db.save_device_info({"brand": "Interacoustics", "model": "AD629", "serial_number": "123",
                             "technician": "Tech", "notes": "x", "earphone_side": "Right",
                             "calibrator_model": "B&K 4231", "meter_model": "B&K 2250"})
        e.apply_audiometer_type("Type 4")
        e.edit_retspl(1000, 8.0)
        e.set_response_correction(2000, 1.5)
        e.set_criterion("level_low", "u", 0.4)
        db.upsert_calibration_point({"frequency": 1000, "measured_db": 93.0, "reference_db": 94.0,
                                     "gain_correction_db": 1.0, "corrected_db": 94.0, "status": "PASS",
                                     "timestamp": "t"})

        e.new_session()

        info = db.get_device_info()
        for field in ("brand", "model", "serial_number", "notes", "earphone_side"):
            self.assertEqual(info[field], "", field)
        self.assertEqual(info["technician"], "Tech")
        self.assertEqual(info["calibrator_model"], "B&K 4231")
        self.assertEqual(info["meter_model"], "B&K 2250")
        self.assertEqual(e.get_audiometer_type(), DEFAULT_AUDIOMETER_TYPE)
        self.assertEqual(e.get_retspl()[1000], ISO_389_1_TDH39[1000])
        self.assertEqual(e.get_manual("retspl"), set())
        self.assertFalse(e.is_calibrated())
        self.assertEqual(e.get_results(), [])
        self.assertEqual(e.get_response_corrections()[2000], 1.5)   # belongs to the microphone
        self.assertEqual(e.get_criteria()["level_low"]["u"], 0.4)   # laboratory uncertainty


if __name__ == "__main__":
    unittest.main()
