"""A native capture must identify its actual child, bound parent and complete images."""
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts"
sys.path.insert(0, str(SCRIPTS))
from review_views import book, changed, inventory, loaded, page, png_url, prepare, roles


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def put(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def fixture(folder, detail="M1", cdf=()):
    prepare(folder, "DEMO/C", "TEST/TB/X", detail, cdf=cdf)
    target = json.loads((folder/"target.json").read_text(encoding="utf-8"))
    (folder/"READY").write_text(target["token"], encoding="utf-8")
    for role in roles(target):
        (folder/(role+".png")).write_bytes(PNG)
    wire = dict(type="line", lpp=["wire", "drawing"], net="o", points=[[2, 0], [3, 0]])
    port = dict(name="OUT", direction="output", net="OUT", xy=[1, 0], anchors=[[1, 0]])
    stage = dict(library="DEMO", cell="C", dbu=160, view="schematic", ports=[port], shapes=[wire],
                 instances=[dict(name="M1", cell="n18", terms=[], props=[["l", "string", "1u"]], orient="R0")])
    put(folder/"core.json", stage)
    put(folder/"symbol.json", dict(stage, view="symbol", instances=[], shapes=[
        dict(type="line", lpp=["device", "drawing"], points=[[0, 0], [1, 0]])]))
    pin = dict(name="OUT", net="o", xy=[2, 0], anchors=[[2, 0]])
    placed = dict(name="X", lib="DEMO", cell="C", orient="R0", xy=[1, 0], terms=[pin])
    put(folder/"parent.json", dict(stage, library="TEST", cell="TB", instances=[placed], ports=[]))


class Reader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.d = self.root/"demo"

    def test_remote_cad_directory_is_not_resolved_on_client(self):
        prepare(self.d, "A/C", "B/TB/X", "foo", ["analogLib/gnd"], ["w"], cad_dir="/project/capture 4")
        code = (self.d/"capture.il").read_text(encoding="utf-8")
        for name in ("core.json","core-cdf.json","parent.png","READY","neighbor-0.json","detail.png"):
            self.assertIn("/project/capture 4/"+name,code)
        self.assertNotIn(str(self.root),code)
        for invalid in ("D:/foo","/","../x","/desk/../x","//foo","/x\\test","/x\nz"):
            with self.assertRaises(ValueError):
                prepare(self.root/"bad","A/C","B/TB/X",None,cad_dir=invalid)

    def test_large_capture_resizes_the_live_read_only_view_before_zoom(self):
        prepare(self.d, "A/C", "B/TB/X", None, large=True)
        code = (self.d/"capture.il").read_text(encoding="utf-8")
        self.assertLess(code.index("2940:1860"), code.index("hiZoomIn(w"))
        self.assertIn("?width 2960", code)
        self.assertEqual(code.count('?mode "r"'), 3)

    def test_read_only_program_and_explicit_neighbors(self):
        prepare(self.d, "A/C", "B/TB/X", 'M"2', ["analogLib/gnd"])
        text = (self.d/"capture.il").read_text(encoding="utf-8")
        self.assertIn("?width 1580", text)
        self.assertEqual(text.count('?mode "r"'), 3)
        self.assertIn(r'M\"2', text)
        self.assertIn('vcsAuditSnapshot("analogLib" "gnd" "symbol"', text)
        for forbidden in ("dbSave(", "exit(", "dbDelete", "?mode \"a\""):
            self.assertNotIn(forbidden, text)
        with self.assertRaises(FileExistsError):
            prepare(self.d, "A/C", "B/TB/X", None)
        with self.assertRaises(ValueError):
            prepare(self.root/"bad", "A/C", "B/TB", None)
        with self.assertRaises(ValueError):
            prepare(self.root/"bad", "A/C", "B/TB/X", None, ["A/C"])

    def test_pack_both_versions_and_escape_untrusted_labels(self):
        other, output = self.root/"after", self.root/"page.html"
        fixture(self.d)
        fixture(other)
        obj = loaded(other)
        self.assertEqual(len(obj["images"]), 5)
        self.assertEqual(obj["focus"]["params"], [["l", "1u"]])
        self.assertEqual(obj["pins"][0]["net"], "o")
        page(other, self.d, "</script><script>alert(1)</script>", output)
        text = output.read_text(encoding="utf-8")
        self.assertNotIn("</script><script>alert(1)", text)
        self.assertEqual(text.count("data:image/png;base64,"), 10)
        self.assertNotIn(str(self.d), text)
        with self.assertRaises(FileExistsError):
            page(other, None, None, output)

    def test_effective_cdf_includes_defaults_and_compares_both_scopes(self):
        fixture(self.d, cdf=("l", "w", "vdc"))
        text = (self.d/"capture.il").read_text(encoding="utf-8")
        self.assertIn("cdfGetInstCDF(inst)", text)
        self.assertEqual(text.count("vcsViewParams(w~>cellView"), 2)
        put(self.d/"core-cdf.json", {"M1": {"l": "180n", "w": "800n"}})
        put(self.d/"parent-cdf.json", {"X": {"vdc": "0"}})
        old = loaded(self.d)
        self.assertEqual(old["focus"]["params"], [["l", "180n"], ["w", "800n"]])
        put(self.d/"core-cdf.json", {"M1": {"l": "180n", "w": "1u"}})
        put(self.d/"parent-cdf.json", {"X": {"vdc": "1.8"}})
        self.assertEqual(changed(old, loaded(self.d)), [
            ["core", "M1", "参数 w", "800n", "1u"],
            ["parent", "X", "参数 vdc", "0", "1.8"]])
        other = self.root/"old"
        fixture(other)
        with self.assertRaisesRegex(ValueError, "same CDF keys"):
            page(self.d, other, None, self.root/"bad.html")
        self.assertFalse((self.root/"bad.html").exists())

    def test_partial_or_mismatched_instance_snapshot_is_not_a_parameter_comparison(self):
        for cdf in (["w", "w"], [" "], ["w "]):
            with self.assertRaises(ValueError):
                prepare(self.d, "A/C", "B/TB/X", None, cdf=cdf)
        fixture(self.d, cdf=["w"])
        put(self.d/"parent-cdf.json", {"X": {}})
        with self.assertRaises(FileNotFoundError):
            loaded(self.d)
        for wrong in ({}, {"other": {}}, {"M1": {"l": "1u"}}, {"M1": []}):
            put(self.d/"core-cdf.json", wrong)
            with self.assertRaisesRegex(ValueError, "CDF"):
                loaded(self.d)

    def test_sine_sources_with_the_same_dc_can_reverse_the_lo(self):
        def view(level):
            source = dict(name="V1", lib="analogLib", cell="vsin", terms=[],
                          props=[(k, "string", v) for k, v in
                                 (("vdc", "1.17"), ("vo", "1.17"), ("va", level), ("freq", "1e7"))])
            return dict(parts=dict(core={}, parent=inventory(dict(instances=[source]))))
        self.assertEqual(changed(view(".28"), view("-.28")), [["parent", "V1", "参数 va", ".28", "-.28"]])

    def test_distinguish_new_wiring_from_new_positions(self):
        fixture(self.d)
        old = loaded(self.d)
        data = json.loads((self.d/"core.json").read_text(encoding="utf-8"))
        data["instances"][0].update(orient="R90", xy=[5, 4])
        data["instances"].append(dict(lib="basic", name="PIN", cell="ipin", terms=[]))
        other = loaded(self.d)
        other["parts"]["core"] = inventory(data)
        self.assertEqual(changed(old, other), [])
        other["parts"]["parent"]["X"]["nets"]["OUT"] = "other"
        del other["parts"]["core"]["M1"]["params"]["l"]
        self.assertEqual(changed(old, other), [
            ["core", "M1", "参数 l", "1u", "无此项"],
            ["parent", "X", "端子 OUT", "o", "other"]])

    def test_book_embeds_reading_questions_and_names_both_versions(self):
        fixture(self.d)
        other = self.root/"after"
        fixture(other)
        items = [{"title": "A", "after": "demo", "guide": "</script><b>X"},
                 {"title": "B", "after": "after", "before": "demo", "start": "symbol",
                  "labels": ["trial", "candidate"]}]
        index, out = self.root/"list.json", self.root/"review.html"
        put(index, items)
        book(index, out)
        raw = out.read_text(encoding="utf-8")
        self.assertEqual(raw.count("data:image/png;base64,"), 15)
        self.assertNotIn("</script><b>X", raw)
        self.assertIn('"labels":["trial","candidate"]', raw)
        self.assertNotIn(str(self.root), raw)
        with self.assertRaises(FileExistsError):
            book(index, out)

    def test_book_refuses_incomplete_comparisons_and_unavailable_views(self):
        fixture(self.d, None)
        item = dict(title="A", after="demo")
        index, out = self.root/"list.json", self.root/"review.html"
        for bad in ([], [item, item], [dict(item, start="detail")], [dict(item, label="x")],
                    [dict(item, labels=["a", "b"])], [dict(item, before="demo", labels=["a", "a"])]):
            put(index, bad)
            with self.assertRaises(ValueError):
                book(index, out)
            self.assertFalse(out.exists())

    def test_missing_or_mixed_capture_and_damaged_png(self):
        fixture(self.d, None)
        self.assertEqual(len(loaded(self.d)["images"]), 4)
        bad = self.d/"core.png"
        for data in (PNG[:-9], b"not a PNG", PNG[:25]+b"x"+PNG[26:]):
            bad.write_bytes(data)
            with self.assertRaises(ValueError):
                png_url(bad)
        bad.write_bytes(PNG)
        (self.d/"READY").write_text("old run", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Incomplete capture"):
            loaded(self.d)

    def test_wrong_parent_master_direction_and_shifted_symbol_are_refused(self):
        fixture(self.d)
        path = self.d/"parent.json"
        item = json.loads(path.read_text(encoding="utf-8"))
        dut = item["instances"][0]
        dut["cell"] = "OTHER"
        put(path, item)
        with self.assertRaisesRegex(ValueError, "master"):
            loaded(self.d)
        dut.update(cell="C", xy=[1.25, 0])
        put(path, item)
        with self.assertRaisesRegex(ValueError, "anchors"):
            loaded(self.d)
        dut["xy"] = [1, 0]
        put(path, item)
        path = self.d/"symbol.json"
        item = json.loads(path.read_text(encoding="utf-8"))
        item["ports"][0]["direction"] = "input"
        put(path, item)
        with self.assertRaisesRegex(ValueError, "directions"):
            loaded(self.d)


if __name__ == "__main__":
    unittest.main()
