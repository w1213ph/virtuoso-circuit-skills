"""Post-trial regressions. No simulator or external models required."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

CASE = Path(__file__).resolve().parents[1]/"examples"/"cross-pdk-schmitt"
original_path = sys.path[:]
try:
    sys.path.insert(0,str(CASE))
    import trigger
    import trigger_views as views
    from plan_mos import plan
    from transfer_measure import switching_window
finally:
    sys.path[:] = original_path


def circuit(name):
    return json.loads((CASE/"data"/(name+".json")).read_text(encoding="utf-8"))


class TriggerTest(unittest.TestCase):
    def test_multiple_structures_renamed_and_reordered(self):
        for name in ("plain","text","tools","full"):
            for process in ("sky130","gf180"):
                with self.subTest(group=name,process=process):
                    data = circuit(name+"-"+process)
                    setup = trigger.fixture(process,"ss",182,9,517)
                    expected = plan(data,["in"])
                    data["devices"].reverse()
                    for i,row in enumerate(data["devices"]):
                        row["instance"] = "R"+str(137-i)
                        row["terminals"] = {k:"wire_"+v for k,v in row["terminals"].items()}
                    with tempfile.TemporaryDirectory() as d:
                        out = Path(d)/"views"
                        result = trigger.design(out,data,"wire_in",setup)
                        self.assertEqual(result["nets"]["output"],"wire_out")
                        self.assertTrue(result["inverting"])
                        fields = ("arrangement","stack","diode","bypass")
                        def shape(layout):
                            return [[len(leg[k]) if k=="stack" else leg[k] if k=="arrangement" else bool(leg[k])
                                     for k in fields] for leg in layout["groups"]["legs"]]
                        self.assertEqual(shape(result),shape(expected))
                        parent = (out/(views.TB+".sch")).read_text()
                        self.assertIn("182f",parent)
                        self.assertIn("517 ns",parent)
                        self.assertIn("PWL("+setup["wave"]+")",parent)

    def test_library_qualified_pin_map(self):
        maps = {"FET":"NMOS"}
        snap = {"view":"schematic","instances":[]}
        for m in circuit("tools-gf180")["devices"]:
            lib = m["type"].lower()
            maps[lib+"/FET"] = dict(type=m["type"],terminals={k:"pin"+k for k in "DGSB"})
            pins = [dict(name="pin"+k,net=m["terminals"][k]) for k in "SBGD"]
            snap["instances"].append(dict(lib=lib,cell="FET",terms=pins,name=m["instance"]))
        legs = plan(snap,["in"],masters=maps)["groups"]["legs"]
        self.assertEqual((legs[1]["bypass"],legs[1]["diode"]),("NS","ND"))
        maps["pmos/FET"]["terminals"]["S"] = "pinD"
        with self.assertRaises(ValueError):
            plan(snap,["in"],masters=maps)
        del maps["pmos/FET"]
        with self.assertRaises(ValueError):
            plan(snap,["in"],masters=maps)

    def test_unassigned_or_duplicate(self):
        data = circuit("plain-gf180")
        data["devices"].append(dict(data["devices"][0],instance="spare"))
        with self.assertRaises(ValueError):
            plan(data,["in"])
        data = circuit("full-sky130")
        data["devices"][0]["instance"] = data["devices"][-1]["instance"].lower()
        with self.assertRaises(ValueError):
            views.core(data,"in",views.SKY130)

    def test_native_export_and_mismatches(self):
        text = (CASE/"data/export.txt").read_text()
        setup = trigger.fixture("gf180","tt")
        def audit(raw):
            return trigger.native_deck(raw,circuit("tools-gf180"),"in",setup,"models.lib")
        self.assertIn("XNS N1 Q1 VSS VSS",audit(text))
        for src,dst in [("150f","205f"),("XDUT IN OUT","XDUT OUT IN"),("1280n","1200n"),
                        ("XNB N_TAP IN N1","XNB N_TAP IN net1"),("0.28u","0.28"),
                        ("XNF P_TAP","XNF VDD"),("XND N1 N1","XND N1 IN")]:
            self.assertIn(src,text)
            with self.assertRaises(ValueError):
                audit(text.replace(src,dst,1))

    def test_op_scale_and_fixture_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"geometry.dat"
            path.write_text("scale w l\n0 5e-7 2.8e-7\n")
            trigger.read_geometry(path,{"w":.5,"l":.28})
            with self.assertRaises(ValueError):
                trigger.read_geometry(path,{"w":5e-7,"l":.28})
        for args in ((0,8,50),(100,10,10),(150,float("nan"),15)):
            with self.assertRaises(ValueError):
                trigger.fixture("sky130","tt",*args)


class WindowTest(unittest.TestCase):
    def setUp(self):
        xs = [0,.4,.8,1,.6,.2,0,.5,.5,.5,1,.5,.5,.5]
        ys = [1,1,0,0,0,1,1,1,1,1,0,0,0,0]
        self.rows = list(zip(range(len(xs)),xs,ys))
        self.windows = dict(rising=(0,3),falling=(3,6),from_low=(7,9),from_high=(11,13),
                            vdd=1,max_step=1)

    def test_apparent_window_without_retention(self):
        m = switching_window(self.rows,**self.windows)
        self.assertAlmostEqual(m["apparent_window_V"],.2)
        self.assertTrue(m["retained"])
        self.rows[11:] = [(i,.5,1) for i in range(11,14)]
        false = switching_window(self.rows,**self.windows)
        self.assertFalse(false["retained"])
        self.assertAlmostEqual(m["apparent_window_V"],false["apparent_window_V"])

    def test_wrong_approach_glitches_and_input_reversal(self):
        for i,row in [(10,(10,.49,0)),(7,(7,.52,1)),(1,(1,.85,1)),(1,(1,.4,0)),
                      (2,(2,.8,float("nan"))),(4,(4.1,.6,0))]:
            sample = self.rows[:]
            sample[i] = row
            if row==(1,.4,0):
                sample[2] = (2,.8,1)
            with self.assertRaises(ValueError):
                switching_window(sample,**self.windows)
        with self.assertRaises(ValueError):
            switching_window(self.rows,**dict(self.windows,from_high=(8,11)))
