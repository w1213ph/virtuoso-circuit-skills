"""Controls for FD-01 and for unrelated names, polarities and edge timing."""
import copy
import json
import math
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT/"examples/smic18-ota-sizing"
sys.path.insert(0, str(ROOT/"skills/paper-to-virtuoso/scripts"))
from first_order_budget import miller_zero
from plan_mos import miller_paths
from settling_diagnosis import settling_window


class Compensation(unittest.TestCase):
    def test_drawing_labels_follow_callbacks_and_leave_devices_unchanged(self):
        from ota_views import sources
        sizes = dict(length_um=1, input=1.15, tail=2.35, load=4.65, driver=13.45, sink=3.55,
                     reference=1.2, bias_ohm=800000, null_ohm=14600, plate_um=28.5)
        script, devices = sources("test", sizes)
        archived, old = sources("test", dict(sizes, legacy_measurement_notes=True))
        self.assertEqual(devices, old)
        self.assertIn('"-Av"', script)
        self.assertIn("4 / 6.005 us   5 ns edges", script)
        self.assertNotIn("Check paired values", archived)
        for pair in ('"CCP" "CCN"', '"RZP" "RZN"'):
            self.assertIn("list(" + pair + ")", script)
        self.assertEqual(script.count("Check paired values"), 2)

    def test_names_order_terminal_direction_and_taps(self):
        stage = json.loads((CASE/"fd01"/"stage.json").read_text(encoding="utf-8"))
        for seed in range(8):
            rng = random.Random(seed)
            rows = copy.deepcopy(stage["devices"])
            labels = sorted({v for r in rows for v in r["terminals"].values()} | {r["instance"] for r in rows})
            names = dict(zip(labels, map(str, rng.sample(range(100, 999), len(labels)))))
            rng.shuffle(rows)
            for row in rows:
                row["instance"] = names[row["instance"]]
                t = row["terminals"]
                if "PLUS" in t and rng.randrange(2):
                    t["PLUS"], t["MINUS"] = t["MINUS"], t["PLUS"]
                row["terminals"] = {k: names[v] for k,v in t.items()}
            traced = miller_paths({"devices": rows})
            self.assertEqual({(p["device"], *p["via"], *p["nets"]) for p in traced},
                             {tuple(names[k+side] for k in ("MO","CC","RZ","X","Z","OUT")) for side in "PN"})
        stage["ports"]["ZP"] = "inputOutput"
        self.assertEqual([p["device"] for p in miller_paths(stage)], ["MON"])
        stage["devices"].append(dict(instance="tap", type="C", terminals={"PLUS":"ZN", "MINUS":"VSS"}))
        self.assertEqual(miller_paths(stage), [])

    def test_saved_stage_different_masters_and_resistor_first(self):
        def part(name, master, **nets):
            return dict(name=name, cell=master, lib="other", terms=[dict(name=k, net=v) for k,v in nets.items()])
        stage = dict(view="schematic", instances=[part("q","nf",D="b",G="a",S="src",B="body"),
                    part("u","m",PLUS="b",MINUS="x"), part("s","poly",PLUS="x",MINUS="a")])
        models = {"nf":"NMOS", "m":"C", "poly":"R"}
        self.assertEqual(miller_paths(stage, models)[0]["via"], ["s", "u"])
        stage["instances"][1] = part("u","m",PLUS="a",MINUS="b")
        self.assertIsNone(miller_paths(stage, models)[0]["resistor"])
        stage["instances"][1] = part("u","m",PLUS="src",MINUS="b")
        self.assertEqual(miller_paths(stage, models), [])
        with self.assertRaises(ValueError):
            miller_paths(stage)

    def test_zero_is_an_estimate_and_can_change_side(self):
        for r, side in [(0, "RHP"), (2000, "LHP")]:
            z = miller_zero(.001, r, 1e-12)
            self.assertEqual(z["side"], side)
            self.assertAlmostEqual(z["frequency_Hz"]*1e-9, 1/(2*math.pi))
        self.assertIsNone(miller_zero(.001, 1000, 1e-12)["frequency_Hz"])
        for values in [(0,0,1), (1,-1,1), (1,0,0), (math.inf,1,1)]:
            with self.assertRaises(ValueError):
                miller_zero(*values)


class Diagnosis(unittest.TestCase):
    def test_skipped_band_late_exit_and_wrong_direction(self):
        for sign, direction in [(1, "rising"), (-1, "falling")]:
            s = settling_window(range(6), [x*sign for x in (0,13,10,9,6,10)], sign*10, 1, 0, 5,
                                deadline_s=3, direction=direction)
            self.assertEqual((s["overshoot"], s["overshoot_time_s"], s["first_entry_s"]), (3,1,2))
            self.assertEqual((s["permanent_entry_s"], s["exits_after_entry"]), (5,1))
        s = settling_window([0,1], [0,7], 10, 1, 0, 1, direction="rising")
        self.assertEqual(s["overshoot"], 0)
        self.assertIsNone(s["overshoot_time_s"])
        self.assertIsNone(s["permanent_entry_s"])
        with self.assertRaises(ValueError):
            settling_window([0,1], [0,7], 10, 1, 0, 1, direction="auto")


    def test_reverse_kick_is_measured_from_the_start_and_separate_from_peak(self):
        s = settling_window([0,1,2,3], [5,9,0,-1], 0, .1, 0, 3, direction="falling", initial=5)
        self.assertEqual((s["reverse_excursion"], s["overshoot"]), (4, 1))
        for initial in (0, -1, math.nan):
            with self.assertRaises(ValueError):
                settling_window([0,1], [1,0], 0, .1, 0, 1, direction="falling", initial=initial)
