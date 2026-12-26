"""Check the public controls and make sure a constant sign cannot pass."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import benchmark_drawing as bench


class DrawingBenchmarkTest(unittest.TestCase):
    def test_each_edit_counted_once_even_with_two_seeds(self):
        rows = bench.run(2)
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r["valid"] for r in rows))
        self.assertEqual(sum(r.get("polarity", False) for r in rows), 6)
        sweeps = [r["rewiring"] for r in rows if "rewiring" in r]
        self.assertEqual([s["attempts"] for s in sweeps], [240, 616, 396, 252])
        self.assertFalse(any(s["accepted"] for s in sweeps))

    def test_an_unchanged_pair_fails_the_polarity_control(self):
        with patch.object(bench, "polarity_swap", side_effect=lambda data, order: data), \
                patch.object(bench, "sweep", return_value={}):
            rows = bench.run(1)
        self.assertTrue(all(r["valid"] for r in rows))
        self.assertEqual([r.get("polarity") for r in rows], [False, False, False, None])

    def test_failed_baseline_has_no_credit_for_rejecting_edits(self):
        with patch.object(bench, "sources", side_effect=ValueError("invalid control")):
            rows = bench.run(1)
        self.assertTrue(all("error" in r and "rewiring" not in r for r in rows))
