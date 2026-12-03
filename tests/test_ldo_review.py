"""Verify archived operating conditions and direction-specific LDO comparisons."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

LDO = Path(__file__).resolve().parents[1] / "examples/sky130-ldo"
sys.path.insert(0, str(LDO))
spec = importlib.util.spec_from_file_location("ldo_review", LDO / "review.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class LdoReview(unittest.TestCase):
    def setUp(self):
        self.reports = json.loads((LDO / "development-review.json").read_bytes())

    def test_load_direction_keeps_passes_even_when_the_other_direction_regresses(self):
        result = review.compare(self.reports, "direct")["checks"]
        self.assertEqual(result["ac"]["lost_pass"], 324)
        self.assertEqual(result["load"]["kept_pass"], 15)
        self.assertEqual(result["load"]["lost_pass"], 9)
        self.assertIn("load/tt_27C_1.8V_10uA_22nF_0.1ohm/down", result["load"]["lost_keys"])
        self.assertNotIn("load/tt_27C_1.8V_10uA_22nF_0.1ohm/up", result["load"]["lost_keys"])

    def test_matching_folders_do_not_hide_different_electrical_conditions(self):
        self.reports["direct"]["cases"]["ac"][0]["cap_nF"] = 100
        with self.assertRaisesRegex(ValueError, "operating conditions or checks differ in ac"):
            review.compare(self.reports, "buffered")


if __name__ == "__main__":
    unittest.main()
