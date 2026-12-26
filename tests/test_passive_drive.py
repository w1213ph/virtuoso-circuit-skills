import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"examples/smic18-mos-stages"))
from pga_views import resistor_string
from first_order_budget import divider_options
from settling_diagnosis import drive_response


class PassiveDrive(unittest.TestCase):
    def test_signed_charge_and_exact_response_on_uneven_grid(self):
        x = drive_response([0., .5, 2.], [1., 1., 1.], 2., .5)
        self.assertAlmostEqual(x["drop_V"][-1], 2*(1-math.exp(-2)))
        r = drive_response([0, .1, 1.], [0, -.1, -1.], 1., 1.)
        self.assertAlmostEqual(r["drop_V"][-1], -math.exp(-1))
        self.assertEqual(r["sink_A"], 1.)
        self.assertEqual(r["source_A"], 0.)
        self.assertAlmostEqual(r["charge_C"][-1], -.5)
        self.assertEqual(drive_response([0, 1], [2, -1], 3, 0)["drop_V"], [6, -3])
        self.assertAlmostEqual(drive_response([0, 1], [0, 0], 1, 1, initial_drop_V=.4)["drop_V"][1],
                               .4/math.e)
        for t, a in [([0, 0], [1, 2]), ([0, 1], [1]), ([0, 1], [0, math.nan])]:
            with self.assertRaises(ValueError):
                drive_response(t, a, 2, 1)

    def test_divider_geometry_and_series_counts(self):
        rows = divider_options([("a", 100, 2), ("b", 200, None), ("c", 300, 5), ("d", 200, 8)],
                               [3, 1], 1., 144)
        self.assertEqual([r["unit"] for r in rows], ["a", "b", "d"])
        self.assertEqual(rows[0]["total_um2"], 8)
        self.assertIsNone(rows[1]["total_um2"])
        self.assertEqual(rows[0]["open_V"], .25)
        self.assertEqual(rows[0]["static_uW"], 2500)
        self.assertEqual(rows[1]["rth_ohm"], 150)
        with self.assertRaises(ValueError):
            divider_options([("a", -1, None)], [1, 1], 1., 1.)

    def test_string_taps_follow_connections_and_keep_duplicate_units(self):
        path = dict(A4=("TOP", "HI"), R9=("HI", "CENTER"), A7=("CENTER", "LO"), Z3=("LO", "RETURN"))
        def draw(edges, taps=("LO", "HI")):
            return resistor_string("pdk", "BIAS", edges, "TOP", "RETURN", taps, ("rpposab", 1, 7))
        plan, ops = draw(dict(reversed(list(path.items()))))
        self.assertEqual((plan, ops), draw(path))
        self.assertGreater(plan["pins"]["HI"]["xy"][1], plan["pins"]["LO"]["xy"][1])
        self.assertGreater(plan["devices"]["A4"]["xy"][1], plan["devices"]["R9"]["xy"][1])
        self.assertEqual(plan["devices"]["Z3"]["terms"], dict(PLUS="LO", MINUS="RETURN"))
        for bad, taps in [(path, ["OUT"]), (dict(path, SHUNT=("HI", "RETURN")), ["HI"]),
                          (dict(path, A7=("LO", "CENTER")), ["LO"])]:
            with self.assertRaises(ValueError):
                draw(bad, taps)
