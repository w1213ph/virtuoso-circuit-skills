"""Independent OTA imports, archived measurements and native ADE evidence."""
import cmath
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/"skills/paper-to-virtuoso/scripts"
CASE = ROOT/"examples/smic18-ota-sizing"
sys.path[:0] = [str(SCRIPTS), str(CASE)]
from ade_history import check_design_variables, check_saved_outputs, evaluated_outputs, matches_options, options
from cadence_site import config_for_site
from native_drawing import pulse_levels, pulse_timing
from ota_ade import SAVED_OUTPUTS, settings, test_groups
from ota_measure import deck, unity
from smic18_conditions import STATES


class History(unittest.TestCase):
    def test_variables_are_top_level_and_not_keyed_by_a_particular_supply(self):
        local = "subckt block A B\nparameters VTOP=0 LEN=10u\nends block\n"
        declaration = "parameters RAMP=1u " + "\\" + "\n  VTOP = 1.7 // bench\n"
        required = dict(RAMP="1e-6", VTOP="1.7")
        check_design_variables(declaration+local, required)
        check_design_variables("parameters VTOP=1.7\nparameters RAMP=1u", required)
        for extra in ("parameters VTOP=1.7", "parameters OTHER=8", "parameters X=",
                      "subckt Z A B", "ends block", "parameters RAMP=4"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                check_design_variables(declaration+local+extra, required)
        with self.assertRaises(ValueError):
            check_design_variables(local, dict(VTOP="0", LEN="10u"))

    def test_probe_and_solver_settings(self):
        matrix = list(test_groups(STATES, ()))
        self.assertEqual(sum(len(tests) for _,_,_,tests in matrix), 15)
        for corner, state, level, tests in matrix:
            for mode, probe in (("dm", "PDM"), ("cm", "XDUT.PCM")):
                native = deck({"model_file":"local.lib"},state,"circuit",mode)
                self.assertIn("section=mim_"+corner, native)
                self.assertEqual(tests[mode][1]["BETA"], "1")
                self.assertEqual(settings(mode)[1]["probe"], "/"+probe.replace('.', '/'))
                actual = options(native,"stb stb")
                matches_options(actual, dict(probe=probe, stop="1e9", dec="60"))
                with self.assertRaises(ValueError):
                    matches_options(actual, dict(probe="wrong"))
        with self.assertRaises(ValueError):
            settings("unknown")

    def test_duplicate_options(self):
        for line in ("parameters BETA=0 BETA=1","parameters BETA = 1 BETA=1",
                     "parameters BETA=1\nparameters BETA=1"):
            with self.assertRaises(ValueError):
                options(line,"parameters")

    def test_rdb_row_is_unique_and_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"history.rdb"
            with self.assertRaises(sqlite3.OperationalError):
                evaluated_outputs(path)
            self.assertFalse(path.exists())
            db = sqlite3.connect(str(path))
            try:
                db.executescript("""
                    CREATE TABLE test(testID, name);
                    CREATE TABLE result(testID,resultID,name,expression);
                    CREATE TABLE resultValue(resultID,value,errorID);
                    INSERT INTO test VALUES (1,'SS_CM');
                    INSERT INTO result VALUES (1,2,'RETURN_DB','gain');
                    INSERT INTO resultValue VALUES (2,'wave',NULL);
                """)
                self.assertEqual(evaluated_outputs(path), {("SS_CM","RETURN_DB"):("wave",None,"gain")})
                db.execute("INSERT INTO resultValue VALUES (2,'wave',NULL)")
                db.commit()
                with self.assertRaises(ValueError):
                    evaluated_outputs(path)
            finally:
                db.close()

    def test_xml_rejects_changed_signal_even_if_label_matches(self):
        for expected in SAVED_OUTPUTS.values():
            test = ET.Element("Test", Name="X")
            for label, expr in expected.items():
                item = ET.SubElement(test,"field",Type="defstruct")
                ET.SubElement(item,"field",Name="name").text = json.dumps(label)
                field = ET.SubElement(item,"field",Name="expression")
                field.text = expr
            check_saved_outputs(test,expected)
            field.text = 'VF("/other")'
            with self.assertRaises(ValueError):
                check_saved_outputs(test,expected)
            ET.SubElement(item,"field",Name="expression").text = expr
            with self.assertRaises(ValueError):
                check_saved_outputs(test,expected)

    def test_original_log_interpolation_keeps_archive_precision(self):
        f = [1., 3010223., 3582123., 1e8]
        z = [100+0j, complex(-.84,-.77), complex(-.59,-.52), complex(-.001,-.0001)]
        a,b = [20*math.log10(abs(v)) for v in z[1:3]]
        t = a/(a-b)
        p,q = [math.degrees(cmath.phase(v)) for v in z[1:3]]
        actual = unity(f,z)
        self.assertEqual(actual["phase_margin_deg"], 180+p+t*(q-p))
        self.assertEqual(actual["crossings"][0]["frequency_Hz"], f[1]*(f[2]/f[1])**t)

    def test_archive_root_only_for_verify(self):
        for action, root in (("run",str(ROOT)), ("verify","relative"), ("verify",str(ROOT/".."))):
            result = subprocess.run([sys.executable,"-B",str(CASE/"ota.py"),action,
                                     "--config","unused","--out","unused","--recorded-out",root],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode,2)
            self.assertIn("--recorded-out requires",result.stderr)

    def test_site_rejects_mixed_experiment_parameters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"local.json"
            for extra in [{"pdk_revision":"your-installed-revision"},{"temp_C":40},{"corner":"ss"}]:
                path.write_text(json.dumps(dict({"pdk_revision":"local"},**extra)))
                with self.assertRaisesRegex(ValueError, "Supply the local"):
                    config_for_site(path)

    def test_step_notes_use_physical_units_and_direction(self):
        pulse = dict(v1="-50m",v2=".05",td="4u",pw="2u",tr="5n",tf="5n")
        self.assertEqual(pulse_levels(pulse), "+/-50 mV")
        self.assertEqual(pulse_timing(pulse), "4 / 6.005 us   5 ns edges")
        pulse.update(v1=".08",v2="0",td="700n",pw="1e-6",tf="10n")
        self.assertEqual(pulse_levels(pulse), "80 to 0 mV")
        self.assertEqual(pulse_timing(pulse), "0.7 / 1.705 us   5 / 10 ns rise/fall")
        with self.assertRaises(ValueError):
            pulse_timing(dict(pulse,pw="-1n"))
        with self.assertRaises(ValueError):
            pulse_levels(dict(pulse,v2="VAR"))
