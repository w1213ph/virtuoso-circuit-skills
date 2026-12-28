"""Topology invariance and timing errors for an interleaved acquisition."""
import copy
import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT/"examples/smic18-mos-stages"
sys.path.insert(0,str(HERE))
from stage_views import sources
from plan_mos import plan
from settling_diagnosis import track_hold, sampled_transfer
from native_drawing import sampling_notes


class Bank(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((HERE/"dual-hold.json").read_bytes())
        self.inputs = ["VIN","CKA","CKB"]

    def test_clock_first_identification(self):
        for seed in range(8):
            rng = random.Random(seed)
            d = copy.deepcopy(self.d)
            names = sorted({net for r in d["devices"] for net in r["terminals"].values()})
            nets = dict(zip(names, ["X"+str(n) for n in rng.sample(range(10,90),len(names))]))
            d["ports"] = {nets[k]:v for k,v in d["ports"].items()}
            rng.shuffle(d["devices"])
            for i,r in enumerate(d["devices"]):
                t = r["terminals"]
                if "PLUS" in t and rng.getrandbits(1):
                    t["PLUS"],t["MINUS"] = t["MINUS"],t["PLUS"]
                if "SW" in r["instance"] and rng.getrandbits(1):
                    t["D"],t["S"] = t["S"],t["D"]
                r.update(instance="Z"+str(i),terminals={k:nets[v] for k,v in t.items()})
            for order in ("AB","BA"):
                ins = [nets["VIN"]]+[nets["CK"+c] for c in order]
                _,exp = sources(d,ins,"example")
                self.assertEqual(exp["plan"]["outputs"],[nets["H"+c] for c in order])
                for i,c in enumerate(order):
                    self.assertEqual(exp["bench"]["VC"+str(i)]["terms"]["PLUS"],nets["CK"+c])
                    self.assertEqual(exp["bench"]["CL"+str(i)]["terms"]["PLUS"],nets["H"+c])
                    m = exp["plan"]["groups"]["pass_p"][i]
                    self.assertEqual(exp["devices"][m]["terms"]["G"],nets["B"+c])

    def test_each_redirect(self):
        nodes = {n for r in self.d["devices"] for n in r["terminals"].values()}
        count = 0
        for row in self.d["devices"]:
            terms = row["terminals"]
            for key,node in list(terms.items()):
                for alt in nodes-{node}:
                    terms[key] = alt
                    with self.assertRaises(ValueError):
                        plan(self.d,self.inputs)
                    count += 1
                terms[key] = node
        self.assertEqual(count,288)

    def test_single_channel(self):
        self.d["devices"] = self.d["devices"][:5]
        for k in ("CKB","HB"):
            del self.d["ports"][k]
        _,expected = sources(self.d,self.inputs[:2],"example")
        self.assertEqual(expected["plan"]["outputs"],["HA"])
        self.assertNotIn("VC1",expected["bench"])

    def test_invalid_drive(self):
        for k,v in (("period_ns",30),("low_v",1.4),("source_ohm",0),("high_v",2),
                    ("read_ns",.1),("read_ns",70)):
            d = copy.deepcopy(self.d)
            d["bench"][k] = v
            with self.assertRaises(ValueError):
                sources(d,self.inputs,"example")


class Window(unittest.TestCase):
    def setUp(self):
        self.t = [i*1e-9 for i in range(13)]
        self.c = [0]*2+[1]*5+[0]*6
        self.bar = [1-v for v in self.c]
        self.h = [0]*3+[.98]*4+[1.003]*4+[1.007]*2

    def read(self):
        return track_hold(self.t,[1]*13,[.995]*13,self.h,self.c,threshold=.5,
                          guard_s=1e-9,read_s=2e-9,stop_s=5e-9,max_interval=1e-9,
                          tolerance=.001,complement=self.bar)

    def test_moving_reference_and_actual_complement(self):
        x = [.01*i for i in range(13)]
        pin = [v+.002 for v in x]
        args = dict(threshold=.5, guard_s=1e-9, read_s=2e-9, stop_s=5e-9,
                    max_interval=1e-9, complement=self.bar)
        result = sampled_transfer(self.t,x,pin,self.h,self.c,**args)
        self.assertAlmostEqual(result["reference_motion_V"],.01)
        self.assertAlmostEqual(result["pin_disturbance_V"],.002)
        self.assertAlmostEqual(result["read_error_V"],1.003-.065)
        self.assertAlmostEqual(result["hold_drift_V"],.004)
        self.assertAlmostEqual(result["tracking_error_V"]+result["pin_disturbance_V"]
                               +result["edge_change_V"]-result["reference_motion_V"],
                               result["read_error_V"])
        with self.assertRaises(ValueError):
            track_hold(self.t,x,pin,self.h,self.c,tolerance=.001,**args)
        for invalid in [dict(complement=self.c),dict(read_s=6e-9),
                        dict(max_interval=.8e-9),dict(complement=[1]*13)]:
            with self.assertRaises(ValueError):
                sampled_transfer(self.t,x,pin,self.h,self.c,**dict(args,**invalid))

    def test_midpoint_duty_and_read_label(self):
        p = dict(tr="4n",pw="16n",tf="2n",per="25n")
        self.assertEqual(sampling_notes(p,3e-9),("Track 19 / 25 ns","Read +3 ns after 50% fall"))
        for read in [.5e-9,5e-9,float("nan")]:
            with self.assertRaises(ValueError):
                sampling_notes(p,read)

    def test_signed_error_and_late_hold_drift(self):
        x = self.read()
        self.assertAlmostEqual(x["release_s"]*1e9,6.5)
        self.assertAlmostEqual(x["pin_drop_V"],-.005)
        self.assertAlmostEqual(x["tracking_error_V"],-.015)
        self.assertAlmostEqual(x["edge_change_V"],.023)
        self.assertAlmostEqual(x["read_error_V"],.003)
        self.assertAlmostEqual(x["worst_hold_error_V"],.007)
        self.assertAlmostEqual(x["hold_drift_V"],.004)
        self.assertIsNone(x["acquisition_s"])

    def test_reject_extra_pulse_missing_sample_or_bad_complement(self):
        self.c[9] = 1
        with self.assertRaises(ValueError):
            self.read()
        self.c[9] = 0
        self.bar[7:10] = [0]*3
        with self.assertRaises(ValueError):
            self.read()
        self.bar = [1-v for v in self.c]
        self.t[8] += .3e-9
        with self.assertRaises(ValueError):
            self.read()
