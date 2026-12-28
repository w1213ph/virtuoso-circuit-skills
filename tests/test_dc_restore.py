"""Distinguish a floating input plate from a grounded sample capacitor."""
import copy
import json
from pathlib import Path
import random
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]/"examples/smic18-mos-stages"
sys.path.insert(0, str(HERE))
from stage_views import sources
from stage_audit import check_plate
from settling_diagnosis import step_transfer


class Restorer(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((HERE/"clamp.json").read_bytes())
        self.inputs = ["VIN","RST","VR"]

    def test_plate_and_switch_order_follow_supplied_pins(self):
        for seed in range(16):
            rng = random.Random(seed)
            d = copy.deepcopy(self.d)
            rng.shuffle(d["devices"])
            rename = dict(zip([*d["ports"],"RB"],["X"+str(i) for i in rng.sample(range(100),7)]))
            d["ports"] = {rename[k]:v for k,v in d["ports"].items()}
            for i,row in enumerate(d["devices"]):
                t = row["terminals"]
                if "VR" in t.values() and rng.getrandbits(1):
                    t["D"], t["S"] = t["S"], t["D"]
                if "PLUS" in t:
                    cap = "Z"+str(i)
                    if seed % 2:
                        t["PLUS"], t["MINUS"] = t["MINUS"], t["PLUS"]
                row.update(instance="Z"+str(i), terminals={k:rename[v] for k,v in t.items()})
            if seed % 2:
                d["bench"].update(low_v=1.1,high_v=.55,load_fF=150)
            _,ex = sources(d,[rename[n] for n in self.inputs],"example")
            self.assertEqual(ex["plan"]["topology"],"dc_restore")
            self.assertEqual(ex["plan"]["groups"]["hold"],[cap])
            self.assertEqual(ex["devices"][cap]["terms"]["PLUS"],rename["VIN" if seed%2 else "VO"])
            for part,net in [("VREF","VR"),("CL0","VO"),("VC0","RST")]:
                self.assertEqual(ex["bench"][part]["terms"]["PLUS"],rename[net])

    def test_one_wrong_terminal(self):
        for i,row in enumerate(self.d["devices"]):
            for key,value in row["terminals"].items():
                for n in [*self.d["ports"],"RB","OPEN"]:
                    if value != n:
                        d = copy.deepcopy(self.d)
                        d["devices"][i]["terminals"][key] = n
                        with self.assertRaises(ValueError, msg=str((i,key,n))):
                            sources(d,self.inputs,"example")

    def test_wrong_order_or_overlap(self):
        with self.assertRaises(ValueError):
            sources(self.d, self.inputs[::-1], "example")
        for edit in [dict(step_ns=24),dict(read_ns=40),dict(reference_v=2),dict(high_v=.5)]:
            with self.assertRaises(ValueError):
                sources(dict(self.d,bench={**self.d["bench"],**edit}),self.inputs,"example")

    def test_signed_transfer(self):
        for sign in (-1,1):
            r = step_transfer([.5,.5,.8],[.5+sign,.5+.5*sign,.8-.25*sign],
                              reference=.81,min_step=.001)
            self.assertEqual(r["source_fraction"],.5)
            self.assertEqual(r["pin_gain"],-.5)
            self.assertEqual(r["transfer"],-.25)
        self.assertIsNone(step_transfer([0]*3,[1,0,.5],reference=0,min_step=.01)["pin_gain"])
        for x in [0,1e-7,float("nan")]:
            with self.assertRaises(ValueError):
                step_transfer([0]*3,[x,.5,.5],reference=0,min_step=.001)
