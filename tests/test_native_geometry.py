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
        for write in ("dbSave(", "schCheck(", "dbClose(", "geClose(", "dbCreate"):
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

    def test_bad_inputs_and_unconnected_terminal(self):
        with self.assertRaisesRegex(ValueError, "DBU grid"):
            audit(snapshot([wire("input", (0, 1.001), (2, 1))]))
        with self.assertRaisesRegex(ValueError, "schematic snapshot"):
            audit(dict(snapshot([]), view="symbol"))
        result = audit(snapshot([wire(None, (0, 1), (2, 1))]), {"DUT": {"IN": "left"}})
        self.assertEqual(["missing_wire_net", "missing_parent_lead"], [issue["kind"] for issue in result["issues"]])
