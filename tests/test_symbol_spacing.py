"""Visible graphics in a saved parent use the master's transformed pin registration."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts"
sys.path.insert(0, str(TOOLS))
from audit_schematic_geometry import audit
from symbol_spacing import box_distance, nearest, through_box


def shape(kind, layer, **kw):
    return dict(type=kind, lpp=layer.split("/"), **kw)


def wire(net, *points):
    return shape("line", "wire/drawing", net=net, points=list(map(list, points)))


def sample():
    sym = dict(library="cells", cell="cmp", view="symbol", dbu=160,
               ports=[dict(name="P", anchors=[[2, 1]])],
               shapes=[
                   shape("line", "device/drawing", points=[[0, 0], [1.5, 1], [0, 2], [0, 0]]),
                   shape("line", "device/drawing", points=[[1.5, 1], [2, 1]]),
                   shape("rect", "pin/drawing", bbox=[[1.9875, .9875], [2.0125, 1.0125]]),
                   shape("label", "pin/label", bbox=[[1.625, 1.125], [1.875, 1.25]], text="P"),
                   shape("rect", "instance/drawing", bbox=[[0, 0], [2, 2]]),
                   shape("label", "instance/label", text="[@instanceName]", bbox=[[1.5, 2], [4, 2.5]])])
    parent = dict(cell="bench", view="schematic", dbu=160, shapes=[wire("q", (5, 5), (6, 5))],
                  instances=[dict(name="X", lib="cells", cell="cmp", xy=[3, 4], orient="R0",
                                  terms=[dict(name="P", net="q", anchors=[[5, 5]])])])
    return parent, sym


class SymbolClearance(unittest.TestCase):
    def test_straight_lead_and_empty_portion_of_selection_box_are_clear(self):
        data, sym = sample()
        data["shapes"].append(wire("aux", (4.5, 5.75), (5.5, 5.75)))
        data["shapes"].append(wire("vdd", (5, 6), (5, 7)))
        before = deepcopy((data, sym))
        report = audit(data, symbols=[sym], clearance_dbu=10)
        hints = report.pop("readability")
        self.assertEqual([], hints["inspect"])
        self.assertEqual(hints["symbols"]["checked"][0]["dynamic_labels"][0]["expression"], "[@instanceName]")
        self.assertEqual(report, audit(data))
        self.assertEqual((data, sym), before)

    def test_turn_near_pin_after_good_departure_is_not_exempt(self):
        data, sym = sample()
        data["shapes"] = [wire("q", (5, 5), (5.0625, 5), (5.0625, 4))]
        self.assertEqual([], audit(data, {"X": {"P": "right"}})["issues"])
        report = audit(data, symbols=[sym], clearance_dbu=10)
        row, = report["readability"]["inspect"]
        self.assertEqual((row["kind"], row["feature"], row["distance_dbu"]), ("wire_near_symbol", "pin", 8))
        self.assertEqual([], audit(data, symbols=[sym], clearance_dbu=8)["readability"]["inspect"])

    def test_foreign_net_pin_crossing_sloped_edge_and_static_text(self):
        for segment, feature in ((wire("r", (5, 5), (6, 5)), "stroke"),
                                 (wire("q", (5, 5), (4.75, 5)), "stroke"),
                                 (wire("z", (3.75, 4), (3.75, 4.75)), "stroke"),
                                 (wire("z", (4.75, 5.15), (4.75, 5.5)), "label")):
            with self.subTest(segment=segment):
                data, sym = sample()
                data["shapes"] = [segment]
                row, = audit(data, symbols=[sym])["readability"]["inspect"]
                self.assertEqual((row["kind"], row["feature"]), ("wire_on_symbol", feature))

    def test_trim_line_at_ground_tip_can_look_connected_without_a_net_crossing(self):
        # A saved ground glyph extends below its terminal. Its triangle can
        # touch a signal even when the two electrical segments never meet.
        data, sym = sample()
        sym["shapes"] = [shape("line", "device/drawing", points=[[2, 1], [2, .875]]),
                         shape("polygon", "device/drawing", points=[[1.875, .875], [2.125, .875], [2, .75]])]
        data["shapes"] = [wire("q", (5, 5.5), (5, 5)), wire("T3", (4, 4.75), (6, 4.75))]
        self.assertFalse(audit(data)["issues"])
        row, = audit(data, symbols=[sym])["readability"]["inspect"]
        self.assertEqual((row["net"], row["at"]), ("T3", [5, 4.75]))
        data["shapes"][-1] = wire("T3", (4, 4.5), (6, 4.5))
        self.assertFalse(audit(data, symbols=[sym], clearance_dbu=20)["readability"]["inspect"])

    def test_long_bias_labels_and_stubs_are_checked_inside_the_master(self):
        parent, master = sample()
        master["shapes"].extend([
            shape("label", "pin/label", bbox=[[.25, .9375], [1, 1.0625]], text="IREF_TAIL"),
            shape("label", "pin/label", bbox=[[.875, .9375], [1.375, 1.0625]], text="VLOAD"),
            shape("line", "device/drawing", points=[[.5, 0], [.5, 1.25]])])
        result = audit(parent, symbols=[master])
        self.assertFalse(result["issues"])
        overlap, stroke = result["readability"]["inspect"]
        self.assertEqual(overlap["kind"], "symbol_text_overlap")
        self.assertEqual(overlap["text"], ["IREF_TAIL", "VLOAD"])
        self.assertEqual(overlap["bboxes"][0], [[3.25, 4.9375], [4, 5.0625]])
        self.assertEqual((stroke["kind"], stroke["strokes"]), ("symbol_stroke_through_text", [8]))
        # Same two labels, with reversed box corners after reflection.
        parent["instances"][0].update(orient="MY", xy=[7, 4])
        parent["shapes"] = [wire("q", (5, 5), (4, 5))]
        overlap, stroke = audit(parent, symbols=[master])["readability"]["inspect"]
        self.assertEqual(overlap["bboxes"][0], [[6, 4.9375], [6.75, 5.0625]])

    def test_text_inside_a_sloped_outline_is_not_assumed_to_collide(self):
        for a, b in (((0, 0), (20, 20)), ((20, 20), (0, 0)), ((10, 10), (11, 11))):
            self.assertTrue(through_box(a, b, (4, 4), (16, 16)))
        self.assertFalse(through_box((0, 0), (20, 20), (0, 12), (10, 22)))
        self.assertFalse(through_box((0, 0), (20, 0), (5, 0), (15, 10)))

    def test_all_transforms_use_real_parent_anchor(self):
        # Independent expected positions for local (2,1) at origin (3,4).
        for rot, anchor in {"R0": [5, 5], "R90": [2, 6], "R180": [1, 3], "R270": [4, 2],
                            "MX": [5, 3], "MY": [1, 5], "MXR90": [4, 6], "MYR90": [2, 2]}.items():
            with self.subTest(rot=rot):
                data, sym = sample()
                inst = data["instances"][0]
                inst["orient"] = rot
                inst["terms"][0]["anchors"] = [anchor]
                data["shapes"] = [wire("s", anchor, (anchor[0]+.5, anchor[1]))]
                result = audit(data, symbols=[sym])["readability"]
                self.assertEqual(result["inspect"][0]["distance_dbu"], 0)
                inst["xy"][1] += .0625
                with self.assertRaisesRegex(ValueError, "anchors"):
                    audit(data, symbols=[sym])

    def test_do_not_accept_unmatched_or_missing_geometry(self):
        data, sym = sample()
        for options in (dict(symbols=[dict(sym, library="wrong")]), dict(symbols=[sym, sym]),
                        dict(symbols=[dict(sym, view="schematic")]), dict(symbols=[dict(sym, shapes=[])]),
                        dict(symbols=[sym], clearance_dbu=-1), dict(clearance_dbu=10)):
            with self.subTest(options=list(options)), self.assertRaises(ValueError):
                audit(data, **options)

    def test_distance_to_ink_is_independent_of_segment_order(self):
        for f, a, b, c, d, expected in (
                (box_distance, (0, 2), (1, 2), (4, 6), (6, 8), 5),
                (box_distance, (1, 2), (1, 6), (0, 3), (2, 4), 0),
                (nearest, (0, 3), (1, 3), (0, 0), (4, 4), 2**.5),
                (nearest, (1, 1), (3, 1), (2, 1), (5, 1), 0),
                (nearest, (2, 3), (3, 3), (1, 0), (1, 5), 1)):
            for start, end in ((a, b), (b, a)):
                for p, q in ((c, d), (d, c)):
                    self.assertAlmostEqual(f(start, end, p, q)[0], expected)

    def test_cli_keeps_display_advice_separate_from_wire_errors(self):
        data, sym = sample()
        data["shapes"] = [wire("aux", (3.75, 4), (3.75, 4.75))]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, content in (("parent", data), ("sym", sym)):
                (root/name).write_text(json.dumps(content), encoding="utf-8")
            cmd = [sys.executable, str(TOOLS/"audit_schematic_geometry.py"), "--snapshot", "parent", "--symbol", "sym"]
            report = json.loads(subprocess.check_output(cmd, cwd=tmp))
            self.assertEqual("wire_on_symbol", report["readability"]["inspect"][0]["kind"])
            data["shapes"].append(wire("q", (3, 4.5), (5, 4.5)))
            (root/"parent").write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(1, subprocess.run(cmd, cwd=tmp, stdout=subprocess.PIPE).returncode)
            bad = subprocess.run(cmd+["--symbol", "parent"], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(2, bad.returncode)


if __name__ == "__main__":
    unittest.main()
