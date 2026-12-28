"""Exercise the read-only audit entry point and geometry issues missed by electrical snapshots."""
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts"
sys.path.insert(0, str(SCRIPTS))

from audit_electrical import canonical
from audit_schematic_geometry import audit
from emit_audit_skill import emit, skill_string


def wire(net, *points):
    return dict(type="line", lpp=["wire", "drawing"], net=net, points=list(map(list, points)))


def snapshot(shapes):
    return dict(cell="bench", view="schematic", dbu=160, shapes=shapes, ports=[],
                instances=[dict(name="DUT", lib="design", cell="core", props=[],
                                terms=[dict(name="IN", net="input", anchors=[[2, 1]]),
                                       dict(name="VSS", net="ground", anchors=[[3, 0]])])])


class NativeGeometryTest(unittest.TestCase):
    def test_export_source_opens_saved_view_for_reading(self):
        program = emit("test_lib", "test_cell", "schematic", r'a\b"c.json', True)
        self.assertIn('dbOpenCellViewByType(lib cell view "" "r")', program)
        self.assertTrue(program.endswith('vcsAuditSnapshot("test_lib" "test_cell" "schematic" "a\\\\b\\"c.json" t)\n'))
        self.assertLess(program.index("isFile(path)"),program.index("dbOpenCellViewByType("))
        self.assertLess(program.index("unwindProtect("),program.index("outfile(path)"))
        self.assertIn("unwindProtect(when(out close(out)) dbClose(cv))",program)
        self.assertEqual(program.count("dbClose("),1)
        for write in ("dbSave(", "schCheck(", "dbPurge(", "geClose(", "dbCreate"):
            self.assertNotIn(write, program)
        with self.assertRaises(ValueError):
            skill_string("ordered\nescape")

    def test_parent_pin_side_and_electrical_fields_are_independent(self):
        data = snapshot([wire("input", (0, 1), (2, 1)), wire("ground", (3, 0), (3, -1)),
                         dict(type="ellipse", lpp=["wire", "drawing"], net=None, points=None)])
        before = canonical(data)
        correct = audit(data, {"DUT": {"IN": "left", "VSS": "down"}})
        self.assertEqual([], correct["issues"])
        self.assertEqual(2, len(correct["parent_leads"]))
        wrong = audit(data, {"DUT": {"IN": "right", "VSS": "up"}})
        self.assertEqual(["wrong_parent_lead_direction"] * 2, [issue["kind"] for issue in wrong["issues"]])
        self.assertEqual(before, canonical(data))

    def test_different_net_crossing_overlap_contact_and_diagonal(self):
        result = audit(snapshot([wire("h", (0, 0), (4, 0)), wire("v", (2, -1), (2, 1)),
                                 wire("contact", (4, 0), (4, 1)), wire("overlap", (0, 0), (1, 0)),
                                 wire("diag", (4, 2), (5, 3))]))
        self.assertEqual(4, result["checked_segments"])
        self.assertEqual({"different_net_crossing", "different_net_contact", "different_net_overlap", "diagonal_wire"},
                         {issue["kind"] for issue in result["issues"]})

    def test_crossing_location_reports_dot_boxes_without_waiving_the_issue(self):
        for bbox, indices, distance in ((None, [], None), ([[1.875, -.125], [2.125, .125]], [2], 0),
                                        ([[2.875, -.125], [3.125, .125]], [], 160)):
            dot = dict(type="ellipse", lpp=["wire", "drawing"], bbox=bbox)
            data = snapshot([wire("P", (0, 0), (4, 0)), wire("N", (2, -1), (2, 1)), dot])
            report = audit(data, readability=True)
            self.assertEqual(report["issues"], audit(data)["issues"])
            self.assertEqual(report["issues"][0]["kind"], "different_net_crossing")
            where, = report["readability"]["crossings"]
            self.assertEqual(where["at"], [2, 0])
            self.assertEqual(where["dot_boxes_here"], indices)
            self.assertEqual(where["nearest_dot_center_dbu"], distance)

    def test_bad_inputs_and_unconnected_terminal(self):
        with self.assertRaisesRegex(ValueError, "DBU grid"):
            audit(snapshot([wire("input", (0, 1.001), (2, 1))]))
        with self.assertRaisesRegex(ValueError, "schematic snapshot"):
            audit(dict(snapshot([]), view="symbol"))
        result = audit(snapshot([wire(None, (0, 1), (2, 1))]), {"DUT": {"IN": "left"}})
        self.assertEqual(["missing_wire_net", "missing_parent_lead"], [issue["kind"] for issue in result["issues"]])

    def test_reading_hints_are_optional_and_leave_electrical_checks_intact(self):
        label = dict(type="label", lpp=["wire", "label"], net="a", text="a", bbox=[[1, 1], [3, 1.5]])
        note = dict(type="label", lpp=["text", "drawing"], net=None, text="gain", bbox=[[2.5, 1.25], [4, 2]])
        data = dict(snapshot([label, note, wire("a", (1, 1.25), (2, 1.25)),
                              wire("edge", (1, 1), (3, 1)), wire("b", (2, .5), (2, 2))]),
                    bbox=[[0, 0], [10, 5]])
        original = audit(data)
        extra = audit(data, viewport=(600, 200))
        hints = extra.pop("readability")
        self.assertEqual(extra, original)
        self.assertEqual(2, hints["checked_labels"])
        self.assertEqual(["wire_through_text_box", "text_boxes_overlap"],
                         [row["kind"] for row in hints["inspect"]])
        self.assertEqual("b", hints["inspect"][0]["net"])
        self.assertEqual(20, hints["fit_estimates"][0]["short_side_px"])
        with self.assertRaisesRegex(ValueError, "Viewport"):
            audit(data, viewport=(0, 100))

    def test_path_centerline_can_flag_text_but_does_not_clear_unsupported_wire(self):
        path = dict(wire("bus", (0, 1), (3, 1)), type="path")
        label = dict(type="label", lpp=["text", "drawing"], text="sense", bbox=[[1, .5], [2, 1.5]])
        data = snapshot([path, label, dict(label, bbox=None)])
        result = audit(data, readability=True)
        self.assertEqual("unsupported_wire_shape", result["issues"][0]["kind"])
        hints = result["readability"]
        self.assertEqual(1, hints["missing_boxes"])
        self.assertEqual(1, hints["path_center_segments"])
        self.assertEqual(["sense"], [row["text"] for row in hints["inspect"]])
