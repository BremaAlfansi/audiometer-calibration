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
    AUDIOMETER_TYPE_MAX_HL, DEFAULT_AUDIOMETER_TYPE, TRANSDUCERS, TRACE_ITEMS,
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
        self.assertEqual(trace["max_output"]["status"], "secondary")
        self.assertEqual(trace["step"]["status"], "none")
        self.assertIn("ANSI S3.6", trace["step"]["source"])
        self.engine.set_step_rule("level")
        self.assertIn("OIML R 104", self.engine.get_traceability()["step"]["source"])


if __name__ == "__main__":
    unittest.main()
