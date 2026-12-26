"""Smoke tests for the same offline commands as the getting-started guides."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class DemoTest(unittest.TestCase):
    def run_demo(self, *args, success=True):
        result = subprocess.run([sys.executable, "-B", "-S", str(self.demo), *args],
                                capture_output=True, cwd=self.folder)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout

    def setUp(self):
        self.demo = Path(__file__).resolve().parents[1]/"demo.py"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_drafts_and_symbol_preview(self):
        menu = json.loads(self.run_demo("--json"))
        self.assertEqual(set(menu), {"symbols", "bias", "mixer", "ota", "ldo", "sar"})
        self.run_demo("symbols")
        self.assertEqual(len(list((self.folder/"build/symbols").glob("*.svg"))), 18)
        for name in ("ota", "bias", "mixer"):
            self.run_demo(name, "--out", name)
            self.assertTrue((self.folder/name/"build.il").is_file())
            self.assertTrue(json.loads((self.folder/name/"drawing.json").read_bytes()))
        self.run_demo("mixer", "--out", "bias", success=False)

    def test_replays_are_read_only(self):
        ldo = json.loads(self.run_demo("ldo", "--json"))
        self.assertAlmostEqual(ldo["direct_noise_recomputed_uV_RMS"]["value"], 162.317, places=3)
        sar = json.loads(self.run_demo("sar", "--json"))
        self.assertEqual((sar["frame"], sar["error_lsb"]), (15988, 4))
        self.assertEqual(list(self.folder.iterdir()), [])
