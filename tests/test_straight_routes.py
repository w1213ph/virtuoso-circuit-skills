"""Shorter wires are useful only when an existing net can retain its terminals."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"skills/paper-to-virtuoso/scripts"))
from audit_schematic_geometry import audit
from straight_routes import cross_coupled_returns


class RegenerativePaths(unittest.TestCase):
    def test_returns_follow_nets_in_either_direction(self):
        for sign, side in ((1, "right"), (-1, "left")):
            a = ((8, 13), side, "ret"), ((8-2*sign, 10), "down", "sense")
            b = ((8, 2), side, "sense"), ((8-2*sign, 5), "up", "ret")
            routes = cross_coupled_returns([b, a], 1)
            self.assertEqual(routes["ret"], [(8+2*sign, 13), (8+2*sign, 6), (8-2*sign, 6), b[1][0]])
            self.assertEqual(routes["sense"][-1], a[1][0])
            self.assertEqual(routes, cross_coupled_returns([a, b], 1))
            with self.assertRaises(ValueError):
                cross_coupled_returns([a, b], 2)
            with self.assertRaises(ValueError):
                cross_coupled_returns([a, (b[0], (b[1][0], "up", "sense"))], 1)


def path(*points, net="Y"):
    return dict(lpp=["wire", "drawing"], type="line", net=net, points=list(map(list, points)))


def examples(vertical=False):
    def pt(x, y):
        return [y, x] if vertical else [x, y]

    def device(name, pin, x):
        return dict(name=name, terms=[dict(name=pin, net="Y", anchors=[pt(x, 1)])],
                    bbox=[pt(x-.125, .5), pt(x+.125, 1.5)])

    pts = [pt(1, 1), pt(1.5, 1), pt(1.5, 2), pt(3, 2), pt(3, 1), pt(5, 1)]
    lines = [path(a, b) for a, b in zip(pts, pts[1:])]
    label = dict(type="label", lpp=["wire", "label"], net="Y", text="Y",
                 bbox=[pt(4, 1), pt(4.25, 1.125)])
    return dict(cell="bench", view="schematic", dbu=160, ports=[],
                instances=[device("XA", "OUT", 1), device("CL", "PLUS", 5)], shapes=lines+[label])


def routes(data, directions=None):
    report = audit(data, directions, readability=True)
    return [f for f in report["readability"]["inspect"] if f["kind"] == "aligned_pin_detour"]


class StraightWires(unittest.TestCase):
    def test_find_horizontal_and_vertical_without_shape_order_assumptions(self):
        for vertical in (True, False):
            data = examples(vertical)
            data["shapes"][1]["points"].reverse()
            data["shapes"][0], data["shapes"][3] = data["shapes"][3], data["shapes"][0]
            candidate, = routes(data)
            self.assertEqual(candidate["terminals"], ["XA/OUT", "CL/PLUS"])
            self.assertEqual(candidate["saved_dbu"], 320)
            self.assertEqual(candidate["direct_dbu"], 640)
            self.assertEqual(candidate["label_shapes"], [5])
            self.assertFalse(audit(data)["issues"])
            data["shapes"] = [path(*candidate["at"]), data["shapes"][-1]]
            self.assertFalse(routes(data))

    def test_no_proposal_across_a_wire_label_pin_or_body(self):
        for obstacle in ("other", "label", "component", "pin", "touch", "unbound"):
            data = examples()
            if obstacle in ("other", "touch"):
                data["shapes"].append(path((2, .5), (2, 1.5 if obstacle == "other" else 1), net="ref"))
            if obstacle == "label":
                data["shapes"].append(dict(type="label", lpp=["text", "drawing"], net=None,
                                           bbox=[[1.75, .875], [2.5, 1.25]], text="1 pF"))
            if obstacle == "component":
                data["instances"].append(dict(name="X", terms=[], bbox=[[1.75, .5], [2.5, 1.25]]))
            if obstacle in ("pin", "unbound"):
                data["ports"].append(dict(name="P", net=None if obstacle == "unbound" else "P", anchors=[[2, 1]]))
            with self.subTest(obstacle=obstacle):
                self.assertFalse(routes(data))

    def test_branches_or_missing_segments_need_a_human(self):
        for extra in (path((1.5, 1), (1.5, .5)), path((6, 2), (7, 2)), path((1.5, 1), (1.5, 2)),
                      dict(path((2, 1.5), (3, 1.5)), type="path")):
            data = examples()
            data["shapes"].append(extra)
            self.assertFalse(routes(data))
        data = examples()
        data["ports"].append(dict(name="COPY", net="Y", anchors=[[3, 1]]))
        self.assertFalse(routes(data))
        data = examples()
        data["instances"][0]["terms"][0]["anchors"].append([1, 2])
        self.assertFalse(routes(data))

    def test_a_net_label_on_a_removed_stretch_or_a_bad_departure_blocks_the_hint(self):
        data = examples()
        data["shapes"][-1]["bbox"] = [[2, 2], [2.25, 2.125]]
        self.assertFalse(routes(data))
        data = examples()
        self.assertFalse(routes(data, {"XA": {"OUT": "up"}}))
        self.assertTrue(routes(data, {"XA": {"OUT": "right"}}))
        data["shapes"] = [path((1, 1), (1, 2), (1.5, 2), (2, 2), (2, 1), (5, 1))]
        self.assertFalse(routes(data))


if __name__ == "__main__":
    unittest.main()
