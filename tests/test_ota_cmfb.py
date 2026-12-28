"""The diagnostic fixture must isolate the sensor and a repair must affect exactly four MOS geometries."""
import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

CASE = Path(__file__).resolve().parents[1]/"examples/smic18-ota-sizing"
sys.path.insert(0,str(CASE))
import ota_cmfb
from ota_native import build_without_symbol_artwork, hierarchy
from ota_views import CMFB, CORE, OUTPUT, PROBED, TB, interfaces, sources


class CommonModeDetector(unittest.TestCase):
    def test_sense_and_reference_marks_fit_both_return_directions(self):
        from symbol_graphics import symbol_graphics
        import re
        for sizes in ({}, {"legacy_sheet_layout": True}):
            pins = interfaces(sizes)[CMFB]
            strokes = []
            for item in symbol_graphics(CMFB, pins):
                if item.startswith("dbCreateLine"):
                    strokes.append([(float(a),float(b)) for a,b in
                                    re.findall(r"list\(([\d.]+) ([\d.]+)\)",item)])
            (face, low), (_, high), (tip, mid), _ = strokes[0]
            marks = [(a,b) for a,b in strokes[1:] if max(abs(x-y) for x,y in zip(a,b)) < .15]
            self.assertEqual(len(marks),4)
            for a,b in marks:
                for x,y in (a,b):
                    ratio = (x-tip)/(face-tip)
                    self.assertTrue(0 < ratio < 1)
                    self.assertLess(abs(y-mid),ratio*(high-low)/2)
            plus = next(a[0] for a,b in marks if a[0]==b[0])
            self.assertLess(abs(plus-pins["VCM"][1][0]),.15)
            for name in ("OUTP","OUTN"):
                x,y = pins[name][1]
                self.assertGreaterEqual(abs(face-x),.75)
                self.assertTrue(any(a[1]==b[1]==y for a,b in marks))

    native = ("subckt FDOTA18_CMFB BN OUTN OUTP PG VCM VDD VSS\n"
              "MDETP (PG OUTP TCP VSS) n18 w=1u\nends FDOTA18_CMFB\n"
              "subckt FDOTA18_OTA_STB INP INN OUTP OUTN VDD VSS\n"
              "XC (BN OUTN OUTP CMG VCM VDD VSS) FDOTA18_CMFB\n"
              "XO (OUTP OUTN VDD VSS) OUTPUT\nPCM (CMG PG) iprobe\nends FDOTA18_OTA_STB\n"
              "XDUT (INP INN OUTP OUTN VDD 0) FDOTA18_OTA_STB\n")

    def test_ideal_mean_changes_only_the_two_sensing_ports(self):
        before,bench = hierarchy(self.native)
        after,new_bench = hierarchy(ota_cmfb.averaged_detector(self.native))
        self.assertEqual(bench,new_bench)
        self.assertEqual(before[CMFB],after[CMFB])
        rest = after[PROBED][1].copy()
        self.assertEqual(rest.pop("EAVG1"),(["CMAVG_HALF","VSS","OUTP","VSS"],"vcvs",{"gain":"0.5"}))
        self.assertEqual(rest.pop("EAVG2"),(["CMAVG","CMAVG_HALF","OUTN","VSS"],"vcvs",{"gain":"0.5"}))
        self.assertEqual(rest.pop("XC")[0],["BN","CMAVG","CMAVG","CMG","VCM","VDD","VSS"])
        self.assertEqual(rest,{n:v for n,v in before[PROBED][1].items() if n!="XC"})
        for wrong in (self.native.replace("XC (BN OUTN OUTP","XC (BN OUTP OUTN"),
                      ota_cmfb.averaged_detector(self.native)):
            with self.assertRaises(ValueError):
                ota_cmfb.averaged_detector(wrong)

    def test_only_the_sensor_and_reference_devices_change_geometry(self):
        sizes = dict(length_um=1.5,input=1.3,tail=2.75,load=5.05,driver=14.75,sink=4.1,reference=1.35,
                     bias_ohm=1075000,null_ohm=18905,plate_um=27.5)
        script,old = sources("example",sizes)
        self.assertEqual(script,sources("example",dict(sizes,cm_input=1.3,cm_length_um=1.5))[0])
        _,new = sources("example",dict(sizes,cm_input=.45,cm_length_um=3.0))
        expected = copy.deepcopy(old)
        for name in ("MDETP","MDETN","MCREFP","MCREFN"):
            expected[CMFB][name]["parameters"].update(fw="0.45u",l="3u")
        self.assertEqual(expected,new)

    def test_archived_symbol_artwork_does_not_mask_electrical_changes(self):
        sizes = dict(length_um=1.5,input=1.3,tail=2.75,load=5.05,driver=14.75,sink=4.1,reference=1.35,
                     bias_ohm=1075000,null_ohm=18905,plate_um=27.5)
        previous, _ = sources("example", sizes, archived_symbols=True)
        current, _ = sources("example", sizes)
        self.assertNotEqual(previous, current)
        expected = build_without_symbol_artwork(current)
        legacy_sizes = dict(sizes, legacy_output_vss=True, legacy_parent_layout=True)
        legacy, _ = sources("example", legacy_sizes)
        self.assertEqual(build_without_symbol_artwork(previous), build_without_symbol_artwork(legacy))
        self.assertNotEqual(build_without_symbol_artwork(legacy), expected)
        self.assertEqual(interfaces(sizes)[OUTPUT]["VSS"][1], (2, 0))
        self.assertEqual(interfaces(legacy_sizes)[OUTPUT]["VSS"][1], (3, 0))
        for old, new in (('cmpSymbolPin("BN" "output"', 'cmpSymbolPin("BN" "input"'),
                         ('"VD" list(', '"VREF" list('),
                         ('dbCreateLine(cv list("device" "drawing")', 'dbCreateLine(cv list("pin" "drawing")')):
            self.assertIn(old, current)
            self.assertNotEqual(build_without_symbol_artwork(current.replace(old, new, 1)), expected)

    def test_standard_generation_uses_the_compact_parents_and_keeps_the_bench_circuit(self):
        sizes = dict(length_um=1.5,input=1.3,tail=2.75,load=5.05,driver=14.75,sink=4.1,reference=1.35,
                     bias_ohm=1075000,null_ohm=18905,plate_um=27.5)
        script, current = sources("example", sizes)
        earlier, archived = sources("example", dict(sizes, legacy_sheet_layout=True))
        self.assertIn('cmpWire(list(list(4.5 2.375) list(5.375 2.375) list(5.375 4.5)) "PG"', earlier)
        for cell in current:
            # The probe and one detector branch are mirrored. The electrical map stays exact.
            def electrical(design):
                return {name: {k: v for k, v in inst.items() if k not in ("xy", "orient")}
                        for name, inst in design[cell].items()}
            self.assertEqual(electrical(archived), electrical(current))
        for cell in (CORE, PROBED):
            self.assertLess(current[cell]["XC"]["xy"][1], current[cell]["XI"]["xy"][1])
            self.assertLess(current[cell]["XI"]["xy"][0], current[cell]["XO"]["xy"][0])
        self.assertEqual("MY", current[PROBED]["PCM"]["orient"])
        self.assertEqual(list(interfaces(sizes)[CMFB]), list(interfaces(dict(sizes, legacy_sheet_layout=True))[CMFB]))
        self.assertEqual((-1, 0), interfaces(sizes)[CMFB]["PG"][2])
        self.assertIn('cmpWire(list(list(7.25 2.375) list(5.375 2.375) list(5.375 5)) "PG"', script)
        for wire in ('list(15.625 7) list(15.625 1.875) list(11.25 1.875)) "OUTP"',
                     'list(14.25 6) list(14.25 2.875) list(11.25 2.875)) "OUTN"'):
            self.assertEqual(2, script.count(wire))
        self.assertIn('cmpWire(list(list(4.125 5.5) list(3.75 5.5)) "ERR"', script)
        self.assertIn('dbCreateRect(cv list("instance" "drawing") list(1.75:0 4:3))', script)

    def test_detector_bridge_retains_the_reference_gate_and_paired_tails(self):
        sizes = dict(length_um=1, input=.85, tail=1.75, load=3.5, driver=10.1, sink=2.65, reference=.9,
                     bias_ohm=1066667, null_ohm=18551, plate_um=27.5, cm_bridge_ohm=60000)
        script, design = sources("example", sizes)
        stage = design[CMFB]
        self.assertEqual({"PLUS": "RCG", "MINUS": "PG"}, stage["RREC"]["terms"])
        self.assertEqual("RCG", stage["MCM"]["terms"]["G"])
        for side in ("P", "N"):
            sense, ref = stage["MDET"+side], stage["MCREF"+side]
            self.assertEqual("TC"+side, sense["terms"]["S"])
            self.assertEqual("TC"+side, ref["terms"]["S"])
            self.assertEqual("VCM", ref["terms"]["G"])
            self.assertEqual("OUT"+side, sense["terms"]["G"])
            self.assertEqual(sense["xy"][1], ref["xy"][1])
        self.assertIn("RREC  60 kOhm", script)
        self.assertEqual(1, script.count("RZP = RZN"))

    def test_a_mismatched_quiescent_control_cannot_be_used_for_attribution(self):
        row = dict(command_V=0,output_p_V=.91,output_n_V=.91,control_V=1.25,current_uA={"MCTP":1.1})
        ota_cmfb.check_zero_command(row,dict(row))
        for other in (dict(row,command_V=.3),dict(row,control_V=1.251),
                      dict(row,current_uA={"MCTP":1.111}),dict(row,current_uA={})):
            with self.assertRaises(ValueError):
                ota_cmfb.check_zero_command(row,other)

    def test_boundary_refinement_requires_connected_coarse_points_and_both_fine_directions(self):
        points = [dict(command_V=(i-40)*.0075,output_p_V=.9+(i-40)*.00375,output_n_V=.9-(i-40)*.00375,
                       cm_error_mV=0,tracking_mV=0,headroom_V=.1,passed=True) for i in range(81)]
        interval = [-.2925,.2925]
        self.assertTrue(ota_cmfb.requested_range(interval,1.8,points,points)["passed"])
        self.assertFalse(ota_cmfb.requested_range([-.27,.2925],1.8,points,points)["passed"])
        failed = copy.deepcopy(points)
        failed[17]["passed"]=False
        self.assertFalse(ota_cmfb.requested_range(interval,1.8,points,failed)["passed"])
        shifted = copy.deepcopy(points)
        shifted[-1]["output_p_V"]+=.0006
        self.assertFalse(ota_cmfb.requested_range(interval,1.8,points,shifted)["passed"])
        for missing in (points[:-1],list(reversed(points))):
            with self.assertRaises(ValueError):
                ota_cmfb.requested_range(interval,1.8,points,missing)

    def test_delivery_launcher_opens_the_accepted_stage_only(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            ota_cmfb.accepted_launcher(root,None,True)
            self.assertFalse((root/"open.sh").exists())
            ota_cmfb.accepted_launcher(root,"midpoint/open.sh",True)
            self.assertIn("midpoint", (root/"open.sh").read_text())
            with self.assertRaises(ValueError):
                ota_cmfb.accepted_launcher(root,None,False)
            with self.assertRaises(ValueError):
                ota_cmfb.accepted_launcher(root,"open-first.sh",False)
