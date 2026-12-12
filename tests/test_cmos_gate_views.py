import itertools
import json
from pathlib import Path
import sys
import unittest


CASE = Path(__file__).resolve().parents[1] / "examples/smic18-mos-stages"
sys.path.insert(0, str(CASE))
from stage_views import sources
from gate_views import draw_outline
from plan_mos import plan
from stage_audit import check_view
from symbol_spacing import inspect_outline


def example(key):
    return json.loads((CASE/(key+".json")).read_text(encoding="utf-8"))


class GatePlacement(unittest.TestCase):
    def test_gate_type_and_table_come_from_conducting_paths(self):
        for key, kind, result in (("inv", "inverter", [1, 0]), ("nand", "nand2", [1, 1, 1, 0]),
                                  ("nor", "nor2", [1, 0, 0, 0])):
            data = example(key)
            signals = list(data["bench"]["drive"])
            for ordering in itertools.permutations(data["devices"]):
                data["devices"] = list(ordering)
                parsed = plan(data, signals)
                self.assertEqual(parsed["topology"], kind)
                self.assertEqual([row[-1] for row in parsed["ideal_table"]], result)
            self.assertEqual(plan(data, signals[::-1])["groups"], parsed["groups"])

    def test_input_sources_marker_and_output_bubble_for_every_drive(self):
        for key in ("inv", "nand", "nor"):
            data = example(key)
            signals = list(data["bench"]["drive"])
            for code, values in enumerate(itertools.product((0, 1), repeat=len(signals))):
                data["bench"]["drive"] = dict(zip(signals, values))
                script, expected = sources(data, signals, "smic18mmrf")
                self.assertIn('list(0.9375 {:g}) ">"'.format(3.25-(code+2)*.375), script)
                self.assertIn('"CL = 50 fF"', script)
                self.assertIn('stageReadEffective("STAGE18_DEMO"', script)
                self.assertEqual(script.count('dbCreateEllipse(cv list("device" "drawing")'), 1)
                for i, net in enumerate(signals):
                    src = expected["bench"]["VIN"+str(i+1)]
                    self.assertEqual(src["terms"]["PLUS"], net)
                    self.assertAlmostEqual(float(src["parameters"]["vdc"]), 1.8*values[i])
                self.assertEqual(expected["pins"]["VSS"]["side"], "down")
                self.assertEqual(expected["pins"]["VDD"]["side"], "up")

    def test_reject_disconnected_inverted_or_short_branches_and_bad_drive(self):
        for key, value in (("G", "A"), ("B", "VDD"), ("D", "Y"), ("S", "NET_N")):
            data = example("nand")
            data["devices"][-1]["terminals"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(data, ["A", "B"])
        for vector in ({"A": 1}, {"A": 1, "B": True}, {"A": 2, "B": 0}):
            data = example("nand")
            data["bench"]["drive"] = vector
            with self.assertRaises(ValueError):
                sources(data, ["A", "B"], "smic18mmrf")

    def test_native_default_is_not_guessed_when_an_explicit_property_is_missing(self):
        inst = dict(name="MP", xy=[1, 2], lib="pdk", cell="p18", orient="R0", terms=[], props=[])
        wanted = dict(xy=[1, 2], lib="pdk", cell="p18", orient="R0", terms={},
                      parameters=dict(fw="1u", l=".18u", fingers="2", m="1"))
        cdf = dict(fw="1u", w="2u", l="180n", fingers="2", m="1")
        def check(effective):
            check_view(dict(ports=[], instances=[inst], cell="C"), {}, {"MP": wanted}, {"MP": effective})
        check(cdf)
        for k in cdf:
            with self.subTest(key=k), self.assertRaises(ValueError):
                check(dict(cdf, **{k: "7"}))
        inst["props"] = [["l", "string", "360n"]]
        with self.assertRaises(ValueError):
            check(cdf)

    def test_gate_contours_close_at_the_power_and_input_leads(self):
        for kind in ("inverter", "nand2", "nor2"):
            paths, circles = [], []
            def add(*points):
                paths.append(points)
            def bubble(x, y, radius):
                circles.append(((x-radius, y-radius), (x+radius, y+radius)))
            inputs, (x, y) = draw_outline(kind, 1, add, bubble)
            add((x, 3), (x, y))
            add((x, 0), (x, 3-y))
            for a, b in inputs:
                add((0, b), (a, b))
            self.assertEqual(paths[0][0], paths[0][-1])
            self.assertEqual(len(circles), 1)
            self.assertEqual(max(x for x, _ in paths[0]), circles[0][0][0])
            def grid(pt):
                return tuple(round(v*160) for v in pt)
            strokes = [(i, "stroke", grid(a), grid(b), None) for i, pts in enumerate(paths)
                       for a, b in zip(pts, pts[1:])]
            pins = {grid(p[0]): {("P", "P")} for p in paths[1:]}
            self.assertFalse(list(inspect_outline("X", pins, strokes, 160)))

    def test_outline_crossing_and_detached_lead_are_independent_visual_hints(self):
        # A reordered curve can fold across its own body without changing a single pin.
        points = [(0, 0), (120, 80), (0, 80), (120, 0), (0, 0)]
        strokes = [(0, "stroke", a, b, None) for a, b in zip(points, points[1:])]
        strokes.append((4, "stroke", (60, -48), (60, -16), None))
        hints = list(inspect_outline("X", {(60, -48): {("VSS", "gnd!")}}, strokes, 160))
        self.assertEqual([h["kind"] for h in hints], ["symbol_outline_crossing", "symbol_lead_gap"])
        self.assertEqual(hints[0]["at"], [[.375, .25]])
        self.assertEqual(hints[1]["terminals"], ["VSS"])


if __name__ == "__main__":
    unittest.main()
