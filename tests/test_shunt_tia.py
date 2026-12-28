"""Port order, passive paths, setup mistakes and no-change controls."""
import copy
import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT/"examples/smic18-mos-stages"
sys.path.insert(0, str(HERE))
from stage_views import sources
from plan_mos import plan
from transfer_measure import lowpass, refer_gain, current_planes


class ShuntFeedback(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((HERE/"photo-tia.json").read_bytes())

    def test_renamed_and_shuffled(self):
        for seed in range(8):
            rng = random.Random(seed)
            d = copy.deepcopy(self.data)
            rename = {key:"W"+str(n) for key,n in zip(d["ports"],rng.sample(range(100,999),6))}
            d["ports"] = {rename[k]:v for k,v in d["ports"].items()}
            for k in ("devices","resistors"):
                rng.shuffle(d[k])
                for r in d[k]:
                    r["instance"] = "U"+str(rng.randrange(10000,99999))
                    terms = r["terminals"]
                    if "PLUS" in terms and rng.randrange(2):
                        terms["PLUS"],terms["MINUS"] = terms["MINUS"],terms["PLUS"]
                    r["terminals"] = {pin:rename[n] for pin,n in terms.items()}
            for inputs, outputs in [(("IP","IN"),("OP","ON")), (("IN","IP"),("ON","OP"))]:
                _, table = sources(d, [rename[k] for k in inputs],"example")
                self.assertEqual(table["plan"]["outputs"], [rename[k] for k in outputs])
                for j,name in enumerate(table["plan"]["groups"]["compensation"]):
                    self.assertEqual(set(table["devices"][name]["terms"].values()),
                                     {rename[inputs[j]],rename[outputs[j]]})
                self.assertEqual(table["bench"]["JP"]["terms"]["PLUS"],rename[inputs[0]])

    def test_reject_every_single_terminal_substitution(self):
        for r in self.data["devices"]+self.data["resistors"]:
            for pin,net in list(r["terminals"].items()):
                for other in self.data["ports"]:
                    if other != net:
                        r["terminals"][pin] = other
                        with self.assertRaises(ValueError):
                            plan(self.data, ["IP","IN"])
                        r["terminals"][pin] = net

    def test_one_channel(self):
        for k in ("devices","resistors"):
            self.data[k] = [r for r in self.data[k] if r["instance"].endswith("P")]
        for name in ("IN","ON"):
            del self.data["ports"][name]
        _, table = sources(self.data, ["IP"],"example")
        self.assertEqual(table["plan"]["outputs"], ["OP"])
        self.assertNotIn("JN", table["bench"])

    def test_fixture_changes_follow_drive_order(self):
        self.data["bench"].update(ac_uA=1.2, step_uA=3.3, junction_pF=1.1, load_pF=.55)
        _, table = sources(self.data, ["IN","IP"],"example")
        bench = table["bench"]
        self.assertEqual(bench["JP"]["terms"]["PLUS"], "IN")
        self.assertEqual(bench["CLP"]["terms"]["PLUS"], "ON")
        for node,attr,value in [("JP","acm","1.2u"),("JP","i2","4.8u"),("JN","acm","0"),
                                ("CDP","c","1.1p"),("CLN","c","0.55p")]:
            self.assertEqual(bench[node]["parameters"][attr],value)


    def test_probe_direction_and_fixture_cut(self):
        d = json.loads((HERE/"photo-port.json").read_bytes())
        for pair in (["IP","IN"], ["IN","IP"]):
            _,table = sources(d, pair, "example")
            bench = table["bench"]
            for i,side in enumerate("PN"):
                bus = "PD"+side
                self.assertEqual(bench["P"+side]["terms"],{"PLUS":pair[i],"MINUS":bus})
                for part in ("J","CD","RS"):
                    self.assertEqual(bench[part+side]["terms"]["PLUS"], bus)
                self.assertEqual(bench["RS"+side]["terms"]["MINUS"],bench["VR"+side]["terms"]["PLUS"])
        for k in ("return_v","shunt_kohm","sense_current"):
            broken = copy.deepcopy(d)
            del broken["bench"][k]
            with self.assertRaises(ValueError):
                sources(broken, ["IP","IN"], "example")


class Transfer(unittest.TestCase):

    def test_signed_balance_rejects_magnitude_only_and_missing_branches(self):
        pin = [.8-.2j, .4-.4j]
        bypass = [.2+.2j,.6+.4j]
        def run(p,b):
            return current_planes([1,10], [2*x for x in pin], [1,1], p, bypass=b)
        self.assertAlmostEqual(run(pin,bypass)["device"]["real"],2)
        for p,b in [([-x for x in pin],bypass),(list(map(abs,pin)),bypass),
                    (pin,[0,0]),(pin,[.2+.2j]),(pin,[.2+.2j,float("nan")])]:
            with self.assertRaises(ValueError):
                run(p,b)


    def test_phase_and_amplitude_are_preserved(self):
        result = lowpass([1,10,100,1000], [-2j,-1,4j,-.2], [1j,1,2j,1])
        self.assertEqual(result["real"], -2)
        self.assertEqual(len(result["falling_half_power_Hz"]), 2)
        self.assertEqual(lowpass([1,2],[1,2],[1,1])["falling_half_power_Hz"], [])
        self.assertAlmostEqual(refer_gain(29.5683,1.2,1.5)["scale"], .8)

    def test_unusable_inputs(self):
        for f,v,u in [([1,1],[1,1],[1,1]),([1,2],[1,2],[0,1]),([1,2],[0,1],[1,1]),
                      ([1,2],[1,2],[1]),([1,2],[1,float("nan")],[1,1])]:
            with self.assertRaises(ValueError):
                lowpass(f,v,u)
