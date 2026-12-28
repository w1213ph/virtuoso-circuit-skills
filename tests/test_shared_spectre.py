"""PSF ASCII completeness, native generator inputs and isolated replay."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/"skills/paper-to-virtuoso"
CMP = ROOT/"examples/dynamic-comparator"
sys.path.insert(0,str(SKILL/"scripts"))
import native_drawing as native
import spectre_psf as psf
from plan_mos import map_master
from straight_routes import bulk_lead

TRACE = 'HEADER\nVALUE\n"time" 0\n"out" 1.8\n"time" 2e-9\n"out" 0.1\nEND\n'


class NativeReuse(unittest.TestCase):
    def test_band_edges(self):
        from transfer_measure import lowpass
        f = [1, 10, 100, 1000]
        drive = [1, 2j, -1, .1j]
        output = [a * 10**(db/20) for a, db in zip(drive, [2, 2.1, 0, -40])]
        r = lowpass(f, output, drive, passband_Hz=10**1.5, stopband_Hz=10**2.5)
        self.assertAlmostEqual(r["passband_max_abs_dB"], .95)
        self.assertAlmostEqual(r["stopband_point_dB"], -22)
        self.assertAlmostEqual(lowpass(f, output, drive, passband_Hz=10)["passband_end_dB"], .1)
        for p, t in [(.9, 100), (10, 1001), (10, 10)]:
            with self.assertRaises(ValueError):
                lowpass(f, output, drive, passband_Hz=p, stopband_Hz=t)

    def test_reused_sheet(self):
        from native_si import cell_counts
        card = (["n"], "tile", {})
        defs = {"side":(["a"], {"l":card, "r":card}), "tile":(["x"], {})}
        top = {k:(["n"], "side", {}) for k in ("a", "b")}
        self.assertEqual(cell_counts(defs, top, defs), {"side":2, "tile":4})
        defs["tile"][1]["loop"] = card
        with self.assertRaises(ValueError):
            cell_counts(defs, top, defs)

    def test_probe_pulse_by_polarity(self):
        from native_si import pulse_at
        values = dict(type="pulse", val0="-5m", val1="5m", delay="2u", rise="7n",
                      fall="11n", width="4u", period="9u")
        source = (["src", "ref"], "vsource", values)
        top = {"VX":source, "junk":(["a","ref"],"vsource", {})}
        name, p = pulse_at(top, "src", "ref")
        self.assertEqual(name, "VX")
        self.assertIn("6.007", native.pulse_timing(p))
        self.assertEqual(native.pulse_levels(p), "+/-5 mV")
        with self.assertRaises(ValueError):
            pulse_at(top, "ref", "src")
        with self.assertRaises(ValueError):
            pulse_at(dict(top, other=source), "src", "ref")
        values["period"] = "4u"
        with self.assertRaises(ValueError):
            pulse_at(top, "src", "ref")

    def test_effective_role_caption(self):
        text = native.matched_value_note(1, 2, ("a","b"), "tc", 1e12, "pF", prefix="Fixed")
        self.assertIn('strcat("Fixed"', text)
        self.assertIn('equal(car(values) cadr(values))', text)


class Reader(unittest.TestCase):
    def test_incomplete_and_concatenated(self):
        self.assertEqual(psf.scalar_sweep(TRACE,"time",["out"])["out"],[1.8,.1])
        for text in (TRACE[:-4], TRACE+TRACE, TRACE.replace("END","FRIEND"),
                     TRACE.replace("VALUE","VALUE\nbad row"), TRACE.replace("VALUE",""),
                     TRACE.replace('"out" 0.1','"out" NaN'), TRACE.replace("2e-9","0"),
                     TRACE.replace('"out" 1.8','"out" 1.8\n"out" 1.8'),
                     TRACE.replace('"out" 1.8','"other" 1.8'),
                     TRACE.replace('"time" 0','"out" 0\n"time" 0')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                psf.scalar_sweep(text,"time",["out"])

    def test_op_properties_do_not_become_samples(self):
        text = 'VALUE\n"M1:gm" "S" 2e-3 PROP(\n"units" "S"\n)\n"OUT" "V" 0.85\nEND\n'
        self.assertEqual(psf.read_columns(iter(text.splitlines()),None,["M1:gm","OUT"]),
                         {"M1:gm":[.002],"OUT":[.85]})
        for bad in (text.replace(")\n",""),text.replace('"units" "S"','END'),
                    text.replace("2e-3","inf")):
            with self.assertRaises(ValueError):
                psf.read_columns(io.StringIO(bad),None,["M1:gm"])

    def test_complex_and_real_modes(self):
        raw = 'VALUE\n"freq" 1e-2\n"L" (1 0)\n"freq" 0.1\n"L" (-1 -2)\nEND'
        def ac(text):
            return psf.read_columns(io.StringIO(text),"freq",["L"],allow_complex=True)
        self.assertEqual(ac(raw)["L"],[1+0j,-1-2j])
        for bad in ("(1)","(1 2 3)","(0 nan)"):
            with self.assertRaises(ValueError):
                ac(raw.replace("(1 0)",bad))
        with self.assertRaises(ValueError):
            ac(raw.replace("1e-2","(0 0)"))
        with self.assertRaises(ValueError):
            psf.scalar_sweep(raw,"freq",["L"])

    def test_legacy_mismatch_replay_at_original_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/"batch").write_text("#1\n0 1\n#2\n-0.2 3.4\n")
            (d/"repeat").write_text("#2\n-0.2 3.4\n")
            code = ("import sys\nfrom pathlib import Path\n"
                    "sys.path.insert(0, sys.argv[1])\nfrom spectre_run import _draws\n"
                    "assert _draws(Path('batch'),2)[2] == _draws(Path('repeat'),1,2)[2] == (-0.2,3.4)")
            subprocess.run([sys.executable,"-E","-S","-B","-c",code,str(CMP)],cwd=d,check=True)

    def test_archived_comparator_and_isolated_ota(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for src in (SKILL/"scripts/spectre_psf.py", CMP/"measure_psf.py"):
                shutil.copyfile(src,d/src.name)
            def isolated(code):
                subprocess.run([sys.executable,"-E","-S","-B","-c",code],cwd=d,check=True)
            isolated("from measure_psf import scalar_sweep\n"
                     f"assert scalar_sweep({TRACE!r},'time',['out'])['out']==[1.8,0.1]")
            ota = d/"examples/ota"
            ota.mkdir(parents=True)
            shutil.copy(ROOT/"examples/smic18-ota-sizing/ota_measure.py",ota)
            for name in ("spectre_psf","transfer_measure","spectre_backend"):
                dst = d/"skills/paper-to-virtuoso/scripts"
                dst.mkdir(parents=True,exist_ok=True)
                shutil.copy(SKILL/"scripts"/(name+".py"),dst)
            (d/"trace").write_text(TRACE)
            isolated("from examples.ota.ota_measure import samples\nfrom pathlib import Path\n"
                     "assert samples(Path('trace'),'time',['out'],expected_grid=[0,2e-9])['out']==[1.8,.1]")


class MasterProfile(unittest.TestCase):
    def setUp(self):
        self.table = json.loads((SKILL/"assets/mos-masters.json").read_bytes())

    def test_custom_aliases(self):
        entry = self.table["smic18mmrf/n18"]
        entry["terminals"] = dict(D="drain",G="gate",S="source",B="bulk")
        entry["cdf"] = ["width","length"]
        table = {"process/nch":entry}
        check = native.runtime(table)
        self.assertIn('list("source" list(0.25 -0.1875))',check)
        self.assertIn('list("width" "length")',check)
        self.assertNotIn('equal(cell "n18")',check)
        pins = [{"name":v,"net":k+"1"} for k,v in entry["terminals"].items()]
        _,terms = map_master(dict(lib="process",cell="nch",terms=pins,name="M"),table)
        self.assertEqual(terms["S"],"S1")
        self.assertIn("DBUPerUU==1000",native.view_procedure("build","A","symbol",[],"L",dbu=1000))

    def test_ambiguous_or_off_grid(self):
        entry = self.table["smic18mmrf/p18"]
        for key,value in [("dbu",True),("cdf",[]),("cdf",["w","w"]),
                          ("anchors",dict(entry["anchors"],D=[0,.0001])),
                          ("terminals",dict(entry["terminals"],S="D"))]:
            with self.assertRaises(ValueError):
                native.master_check({"demo/fet":dict(entry,**{key:value})})


class BodyRouting(unittest.TestCase):
    def test_lead_tracks_gate_side_and_parameter_extent(self):
        for sign in (-1,1):
            for rotate in (True,False):
                def point(x,y):
                    return [y,x*sign] if rotate else [x*sign,y]
                gate,body,tap = point(0,0),point(.25,0),point(.25,-.5)
                first,last = point(-.425,-.35),point(.8,.25)
                box = [list(map(min,first,last)),list(map(max,first,last))]
                kwargs = dict(grid=.0625,clearance=.125)
                stub = bulk_lead(gate,body,box,**kwargs)
                self.assertEqual(stub,[body,point(.9375,0)])
                loop = bulk_lead(gate,body,box,return_to=tap,**kwargs)
                self.assertEqual(loop,stub+[point(.9375,-.5),tap])

    def test_invalid_bulk_or_rail_tap(self):
        box = [[-.5,-.375],[.875,.375]]
        for gate,body,tap in [([0,0],[.25,0],[.25,-.25]),
                             ([0,0],[.25,0],[.5,-.75]),
                             ([0,.125],[.25,0],None),([0,0],[.21,0],None),
                             ([0,0],[.25,0],[.25,-.51])]:
            with self.assertRaises(ValueError):
                bulk_lead(gate,body,box,grid=.0625,clearance=.125,return_to=tap)
