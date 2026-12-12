"""Paired devices must follow saved nets even if names and ordering are unhelpful."""
import copy
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / name) for name in
                ("skills/paper-to-virtuoso/scripts", "examples/dynamic-comparator", "examples/smic18-ota-sizing")]
import audit_native
import schematic
from ota_sheets import INPUT_BRANCHES
from plan_mos import plan


INPUTS = ("INP", "INN")


def topology(rows):
    return {"devices": [dict(instance=name, type=kind, terminals=dict(zip("DGSB", terms)))
                        for name, (kind, terms) in rows.items()]}


class PlacementTests(unittest.TestCase):
    def test_order_names_and_sense_nets_do_not_control_the_columns(self):
        circ = copy.deepcopy(schematic.TOPOLOGY)
        orig = plan(circ, INPUTS)
        self.assertEqual(orig["columns"][1], ["MNINP", "MNQ_N", "MPQ_N"])
        self.assertEqual(orig["nets"]["outputs"], ["OUTN", "OUTP"])
        old = schematic.draw_latch(circ, "candidate", "pdk")[1]
        mapping = {}
        for i, dev in enumerate(reversed(circ["devices"])):
            mapping[dev["instance"]] = "M%02d" % i
            dev["instance"] = mapping[dev["instance"]]
            for t, n in dev["terminals"].items():
                dev["terminals"][t] = {"XP": "A", "XN": "B", "TAIL": "C"}.get(n, n)
        circ["devices"].reverse()
        new = plan(circ, INPUTS)
        self.assertEqual(new["nets"]["internal"], ["A", "B"])
        self.assertEqual(new["columns"], [[mapping[n] for n in col] for col in orig["columns"]])
        _, actual = schematic.draw_latch(circ, "candidate", "pdk", candidate_widths_um={"input_pair": 3.2})

        def relative(row, ref):
            x, y = row["xy"]
            return x-ref["xy"][0], y, row["orient"]

        for original, renamed in mapping.items():
            self.assertEqual(relative(old[original], old["MTAIL"]),
                             relative(actual[renamed], actual[mapping["MTAIL"]]))
            if original in orig["groups"]["input_pair"]:
                self.assertEqual(actual[renamed]["parameters"]["fw"], "1.6u")
            else:
                self.assertEqual(old[original]["parameters"], actual[renamed]["parameters"])

    def test_long_labels_keep_the_name_and_width_without_moving_the_body(self):
        circ = copy.deepcopy(schematic.TOPOLOGY)
        next(d for d in circ["devices"] if d["instance"] == "MPR_XR")["instance"] = "MRESET_INTERNAL_RIGHT"
        ops, inst = schematic.draw_latch(circ, "candidate", "pdk")
        self.assertIn("MRESET_INTERNAL_RIGHT", inst)
        text = [s for s in ops if s.startswith("dbCreateLabel")]
        lines = [s.split('"')[5] for s in text if "MRESET" in s or "RIGHT" in s]
        self.assertEqual("".join(reversed(lines)), "MRESET_INTERNAL_RIGHT  0.8u")
        self.assertLess(max(d["xy"][0] for d in inst.values()), 15)

    def test_removing_internal_precharge_keeps_outer_output_precharge(self):
        circ = copy.deepcopy(schematic.TOPOLOGY)
        exclude = plan(circ, INPUTS)["groups"]["internal_reset"]
        circ["devices"] = [d for d in circ["devices"] if d["instance"] not in exclude]
        self.assertEqual(plan(circ, INPUTS)["columns"][0], ["MPR_QL"])
        self.assertEqual(len(schematic.draw_latch(circ, "baseline", "pdk")[1]), 9)
        circ["devices"].pop()
        with self.assertRaises(ValueError):
            plan(circ, INPUTS)

    def test_reversed_polarity_is_not_compatible_with_the_bench(self):
        circ = copy.deepcopy(schematic.TOPOLOGY)
        for d in circ["devices"]:
            for t, n in d["terminals"].items():
                d["terminals"][t] = {"OUTP": "OUTN", "OUTN": "OUTP"}.get(n, n)
        self.assertEqual(plan(circ, INPUTS)["nets"]["outputs"], ["OUTP", "OUTN"])
        with self.assertRaisesRegex(ValueError, "polarity"):
            schematic.draw_latch(circ, "candidate", "pdk")

    def test_bad_latch_coupling_bulk_clock_or_input_stops_placement(self):
        for name, pin, net in (("MNQ_N", "G", "OUTN"), ("MPQ_N", "B", "VSS"),
                               ("MPR_XL", "G", "RST"), ("MNINN", "G", "INP"), ("MTAIL", "D", None)):
            circ = copy.deepcopy(schematic.TOPOLOGY)
            next(d for d in circ["devices"] if d["instance"] == name)["terminals"][pin] = net
            with self.subTest(name=name), self.assertRaises(ValueError):
                schematic.draw_latch(circ, "candidate", "pdk")

    def test_load_role_follows_gate_drain_connection_for_both_polarities(self):
        for mirrored in (False, True):
            circ = topology(INPUT_BRANCHES)
            if mirrored:
                for d in circ["devices"]:
                    d["type"] = {"NMOS": "PMOS", "PMOS": "NMOS"}[d["type"]]
                    for pin, net in d["terminals"].items():
                        d["terminals"][pin] = {"VDD": "VSS", "VSS": "VDD"}.get(net, net)
            self.assertEqual(plan(circ, INPUTS)["topology"], "common_gate_load")
            for d in circ["devices"][-2:]:
                d["terminals"]["G"] = "XN"
            load = plan(circ, INPUTS[::-1])
            self.assertEqual(load["topology"], "mirror_load")
            self.assertEqual(load["columns"], [["MINN", "MLN"], ["MTAIL"], ["MINP", "MLP"]])
            circ["devices"] = circ["devices"][:3]
            self.assertEqual(plan(circ, INPUTS)["topology"], "differential_pair")

    def test_mirror_from_snapshot_needs_known_masters_and_exactly_one_reference(self):
        def mos(name, drain):
            return dict(lib="test", cell="nf", name=name,
                        terms=[dict(name=p, net=n) for p, n in zip("DGSB", (drain, "G", "S", "S"))])

        data = dict(view="schematic", instances=[mos("M1", "O"), mos("M2", "G"),
                                                dict(lib="basic", cell="ipin")])
        masters = {"nf": "NMOS"}
        with self.assertRaisesRegex(ValueError, "master"):
            plan(data)
        self.assertEqual(plan(data, masters=masters)["columns"], [["M2"], ["M1"]])
        for bad in (mos("M3", "G"), mos("M3", "S"), mos("M2", "A")):
            with self.assertRaises(ValueError):
                plan(dict(data, instances=data["instances"]+[bad]), masters=masters)
        data["instances"][0]["terms"].append(dict(name="B", net="S"))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            plan(data, masters=masters)

    def test_symbol_and_parent_pin_coordinates_are_both_checked(self):
        pins = schematic.ANCHORS
        symbol = dict(ports=[dict(name=k, xy=list(xy), direction=schematic.PORTS[k]) for k, xy in pins.items()])
        inst = dict(xy=[5, 3], orient="R0", terms=[dict(name=k, xy=[5+x, 3+y]) for k, (x, y) in pins.items()])
        audit_native.check_interface(symbol, inst)
        for item in (inst["terms"][0], symbol["ports"][0]):
            item["xy"][0] += .0625
            with self.assertRaisesRegex(ValueError, "anchors"):
                audit_native.check_interface(symbol, inst)
            item["xy"][0] -= .0625


if __name__ == "__main__":
    unittest.main()
