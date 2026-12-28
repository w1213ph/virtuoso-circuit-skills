"""Shared native tools must work without another example's imports or topology."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skills/paper-to-virtuoso")
sys.path.insert(0, str(ROOT/SKILL/"scripts"))
import native_si as si


class NativeEvidence(unittest.TestCase):
    def test_parameter_order_does_not_hide_conflicts(self):
        line = "M0 (D G S B) n18 "
        self.assertEqual(si.cards(line+"l=1u w=(2u)")["M0"][2], {"w":"(2u)", "l":"1u"})
        for tail in ("w=1u w=2u", "w=2u w=1u", "w=1u ???", "w=1u l=", "w=(1u", "w=1u)"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                si.cards(line+tail)

    def test_wrapper_defaults_require_an_explicit_override(self):
        block = "subckt strip P M\nparameters segL=2u segW=1u\nR (P M) r l=segL w=segW\nends strip\n"
        call = "X (A B) strip segL=10u segW=1u"
        self.assertEqual(si.hierarchy(block+call)[1]["X"][2]["segL"],"10u")
        for body in (block+call.split(" segW")[0], block+call.replace("10u","length"),
                     block.replace("segW=1u","segL=1u")+call,
                     block.replace("P M\n","P P\n")+call, "parameters a=1\n"+call):
            with self.subTest(body=body), self.assertRaises(ValueError):
                si.hierarchy(body)

    def test_dimensions_do_not_coerce_invalid_values(self):
        self.assertEqual(si.spice_number("(-2.1e-3)"),-.0021)
        self.assertEqual(si.spice_number("1M"),1e6)
        self.assertEqual(si.spice_number("1m"),1e-3)
        for token in ("(1u", "1u)", "1e999", "(1n))", "2millis", "width"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                si.spice_number(token)

    def test_repeated_native_evidence(self):
        pin = dict(name="Q", net="out", xy=[1,2])
        wire = dict(net="out", points=[[2,2],[1,2]])
        directions = {"Q":(1,0)}
        self.assertIn("Q",si.outward_leads([wire],dict(terms=[pin]),directions))
        with self.assertRaises(ValueError):
            si.outward_leads([wire],dict(terms=[dict(pin,net="wrong"),pin]),directions)
        with self.assertRaises(ValueError):
            si.saved_values(dict(name="M",props=[["l","string","1u"],["l","string","2u"]]))


class IndependentViews(unittest.TestCase):
    def test_native_generators_without_other_examples(self):
        def run(case, code):
            with tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                shutil.copytree(ROOT/SKILL, directory/SKILL)
                folder = directory/"examples"/case
                shutil.copytree(ROOT/"examples"/case, folder, ignore=shutil.ignore_patterns("__pycache__"))
                subprocess.run([sys.executable,"-B","-E","-S","-c",code+
                                "\nimport sys\nassert not {'audit_native','schematic','spectre_run'} & sys.modules.keys()"],
                               cwd=folder, check=True)
        run("smic18-ota-sizing", """
import ota_ade, ota, ota_native, pair_views, characterize, ota_trim_stats, ota_robust
from ota_measure import deck
import sys
assert not {"bias", "bias_sim", "bias_ade", "maestro", "run_native"} & sys.modules.keys()
assert "probe=XDUT.PCM" in deck({"model_file":"m.lib"},characterize.STATES[0],"circuit","cm")
assert len(list(ota_ade.test_groups(characterize.STATES, ()))) == 3
sizes = dict(length_um=1,plate_um=27.5,branch_uA=1.2,input=.85,load=3.5,driver=10.1,
             sink=2.65,reference=.9,tail=1.75,bias_ohm=1066667,null_ohm=18551)
script, cells = ota_native.sources('smic18mmrf',sizes)
assert len(cells)==7 and 'FDOTA_BUILD_OK' in script
assert 'FD_DEVICE_OK' in pair_views.build_script('smic18mmrf')
""")
        run("smic18-bias-mirror", """
import bias_views
req = dict(reference_uA=10,reference_load_fF=50,max_error_pct=5,max_settling_ns=100)
assert len(bias_views.sources('smic18mmrf',3.1,1.,req)[1])==2
""")
        run("smic18-mos-stages", """
import json, draw_stage, stage_views, sys
from pathlib import Path
stage_views.sources(json.loads(Path('pga.json').read_bytes()),['INP','INN'],'smic18mmrf')
assert 'ota_native' not in sys.modules and 'ota_views' not in sys.modules
""")

    def test_legacy_runtime_matches_shared_asset(self):
        legacy = ROOT/"examples/dynamic-comparator/native_helpers.il"
        self.assertEqual((ROOT/SKILL/"assets/native_helpers.il").read_bytes(),legacy.read_bytes())

    def test_archived_sar_imports(self):
        subprocess.run([sys.executable,"-B","-E","-S","-c", """
from liu import spectrum
from stage_views import SHARED
from native_drawing import runtime
from spectre_run import _draws
import spectre_backend
from schematic import place
assert _draws is spectre_backend._draws
assert (SHARED / "native_helpers.il").read_text(encoding="utf-8") == runtime()
"""], cwd=ROOT/"examples/monotonic-sar-adc",check=True)


class StartupAndBias(unittest.TestCase):
    def test_independent_target_and_restart(self):
        from settling_diagnosis import power_cycles
        supply = [0, .5, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1]
        response = [0, .1, .7, .8, .8, .8, .8, .15, .8, .8, .8, .7, .7]
        current = [0, 1e-6, 0, 0, 0, 0, -3e-9] + [0]*6
        options = dict(rail=1, rail_tolerance=.001, cycles=2, target=.8, tolerance=.01,
                       deadline_s=2, max_sample_interval=1, injection=current)
        first, second = power_cycles(range(13), supply, response, **options)
        self.assertEqual(first["permanent_entry_s"], 1)
        self.assertEqual(first["residual_injection_A"], 3e-9)
        self.assertEqual(first["peak_injection_A"], 1e-6)
        self.assertEqual(second["pre_rise"], .15)
        self.assertTrue(second["deadline"]["in_band"])
        self.assertGreater(second["deadline"]["max_abs_error"], .01)
        self.assertIsNone(second["permanent_entry_s"])
        for bad in (dict(cycles=1), dict(deadline_s=4), dict(max_sample_interval=.5),
                    dict(injection=current[:-1]), dict(target=float("nan"))):
            with self.assertRaises(ValueError):
                power_cycles(range(13), supply, response, **dict(options, **bad))
        for missing in ([1]+supply[1:], supply[:7]+[.6]+supply[8:], supply[:7]+[0]*6):
            with self.assertRaises(ValueError):
                power_cycles(range(13), missing, response, **options)

    def test_parallel_strip_checks_topology_independent_of_segment_names(self):
        from smic18_devices import DeviceSheet, resistor_strip
        sheet = DeviceSheet("smic18mmrf")
        sheet.resistor_between("BR", (4,0), (0,0), ["s", "t"], length_um=24,
                               segments=3, width_um=3, connection="Parallel")
        sheet.resistor_note("BR", 0, 1)
        self.assertIn("fix(count)", sheet.ops[-1])
        self.assertIn('cdfFindParamByName(cf "r")',sheet.ops[-1])
        item = sheet.instances["BR"]
        fields = list(item["parameters"])
        self.assertLess(fields.index("segL"), fields.index("segW"))
        props = {"segL":"24u", "r":"4200", "connection":"Parallel"}
        params = {"segL":"24u", "segW":"3u", "m":"1"}
        def exported(nodes, saved=props):
            parts = {"E"+str(k): (pair, "rhrpo", {"l":"segL", "w":"segW", "m":"1"})
                     for k,pair in enumerate(nodes)}
            return resistor_strip({"bank": (["MINUS","PLUS"],parts)}, "bank", params, item, saved)
        branch = ["PLUS","MINUS"]
        _, values = exported([branch[::-1], branch, branch])
        self.assertEqual(values["segments"], 3)
        for bad in [[branch]*2, [branch, ["PLUS","z"], ["z","MINUS"]],
                    [["PLUS","x"],["x","y"],["y","MINUS"]]]:
            with self.assertRaises(ValueError):
                exported(bad)
        with self.assertRaises(ValueError):
            exported([branch]*3, dict(props,connection="Series"))
        item["parameters"]["connection"]="Series"
        with self.assertRaises(ValueError):
            exported([branch]*3, dict(props,connection="Series"))
        with self.assertRaises(ValueError):
            sheet.resistor_between("B", (0,2), (4,2), ["u","v"], length_um=18,
                                   connection="ambiguous")


    def test_tapped_ratio_keeps_ordered_signs_and_rejects_branches(self):
        from first_order_budget import tap_fraction
        arms = [('a','b',2), ('g','b',15), ('a','v',3)]
        self.assertEqual(tap_fraction(arms, ('v','g'), ('a','b')), .1)
        self.assertEqual(tap_fraction(arms[::-1], ('g','v'), ('a','b')), -.1)
        self.assertEqual(tap_fraction(arms, ('v','g'), ('g','a')), -.85)
        for extra in [('a','g',6), ('g','y',4), ('a','b',2), ('x','y',5), ('a','y',0)]:
            with self.assertRaises(ValueError):
                tap_fraction(arms+[extra], ('v','g'), ('a','b'))
        with self.assertRaises(ValueError):
            tap_fraction(arms, ('v','g'), ('a','x'))

    def test_series_element_follows_both_branch_directions(self):
        from smic18_devices import DeviceSheet
        for endpoint, delta, orient, first in [
            ((0,-4), (0,-.375), "R0", "PLUS"), ((0,4), (0,.375), "R0", "MINUS"),
            ((4,0), (.375,0), "R90", "PLUS"), ((-4,0), (-.375,0), "R90", "MINUS")]:
            sheet = DeviceSheet("smic18mmrf")
            a, b = sheet.resistor_between("R7", (0,0), endpoint, ["raw", "tap"],
                                          length_um=47, segments=3)
            self.assertEqual(tuple(t-s for s,t in zip(a,b)), delta)
            obj = sheet.instances["R7"]
            self.assertEqual(obj["orient"], orient)
            self.assertEqual(obj["terms"][first], "raw")
            self.assertEqual(obj["xy"], a if first=="PLUS" else b)
        for endpoint in [(0,0), (1,1), (.375,0)]:
            with self.assertRaises(ValueError):
                sheet.resistor_between("R8", (0,0), endpoint, ["a", "b"], length_um=12)

    def test_qualified_clock_keeps_first_period_and_off_glitch(self):
        from settling_diagnosis import enabled_periods
        times = list(range(56))
        en = [int(4<=t<26 or t>=33) for t in times]
        clk = [int(t in (6,7,12,13,16,17,20,21,24,25,26,31,35,39,43,47,51))
               for t in times]
        args = dict(threshold=.5, enable_threshold=.5, max_interval=1, disable_guard=2)
        r = enabled_periods(times, clk, en, **args)
        self.assertEqual([x["first_error"] for x in r["bursts"]], [.5,0])
        self.assertEqual(r["bursts"][0]["duty"][-1], .5)
        self.assertTrue(r["bursts"][0]["open_high"])
        self.assertEqual([q["rises"] for q in r["quiet"]], [0,1])
        self.assertTrue(r["quiet"][1]["high_seen"])
        for bad in [dict(max_interval=.5),dict(tail_cycles=5),dict(disable_guard=8)]:
            with self.assertRaises(ValueError):
                enabled_periods(times, clk, en, **dict(args,**bad))
        with self.assertRaises(ValueError):
            enabled_periods(times, clk, [0]*56, **args)


    def test_subckt_current_uses_each_actual_pin_order(self):
        for pins, nets, idx in [("S O", "rail clk", 1), ("X O S", "ref clk rail", 3)]:
            defs, root = si.hierarchy("subckt A "+pins+"\nR (S O) resistor r=2k\nends A\n"
                                      "subckt MAIN rail clk ref\nF ("+nets+") A\nends MAIN\n"
                                      "ZZ (VIN out in) MAIN\n")
            path = si.terminal_current(defs, root, 'ZZ.F', 'S', expected_net='rail')
            self.assertEqual(path, 'ZZ.F:'+str(idx))
            for k, n in [('ZZ.F', 'VIN'), ('ZZ.R', 'rail'), ('ZZ.F.R', 'rail')]:
                with self.assertRaises(ValueError):
                    si.terminal_current(defs, root, k, 'S', expected_net=n)

    def test_commutator_tracks_ordered_terminals_not_arm_order(self):
        from native_drawing import commutator_phases
        ports = (["upper", "lower"], ["out0", "out1"])
        arms = [("out1", "upper", "phi", "phin"), ("lower", "out1", "en", "enb"),
                ("lower", "out0", "phi", "phin"), ("out0", "upper", "en", "enb")]
        self.assertEqual(commutator_phases(reversed(arms), *ports),
                         {"straight":"en", "crossed":"phi"})
        self.assertEqual(commutator_phases(arms, ports[0], ports[1][::-1]),
                         {"straight":"phi", "crossed":"en"})
        for last in [("out1", "upper", "en", "enb"), ("out0", "upper", "en", "phin"),
                     ("lower", "upper", "en", "enb")]:
            with self.assertRaises(ValueError):
                commutator_phases(arms[:-1] + [last], *ports)

    def test_phase_windows_keep_dead_time_in_total_only(self):
        from settling_diagnosis import phase_averages
        t = list(range(67))
        a = [int(3 <= i%20 < 11) for i in t]
        b = [int(13 <= i%20 < 17) for i in t]
        def measure(bb=b, cycles=2):
            return phase_averages(t, a, bb, {"sensor":[3*x-y for x,y in zip(a,b)]},
                                  threshold=.5, cycles=cycles, max_interval=1)
        result = measure()
        self.assertEqual(result["start_s"], 22.5)
        self.assertEqual(result["dead_s"], [2,6,2,6])
        phase = result["values"]["sensor"]
        self.assertEqual((phase["odd"],phase["even"],phase["mean"]), (2.,1.,1.))
        # Change the high time. The balanced estimator must stay unchanged.
        b[:] = [int(13 <= i%20 < 19) for i in t]
        phase = measure()["values"]["sensor"]
        self.assertEqual((phase["odd"],phase["even"],phase["mean"]), (2.,1.,.9))
        with self.assertRaises(ValueError):
            measure(cycles=4)
        with self.assertRaises(ValueError):
            measure([int(9 <= i%20 < 17) for i in t])

    def test_pnp_anchors_follow_base_side_and_unit_count(self):
        from smic18_devices import DeviceSheet
        sheet = DeviceSheet("smic18mmrf")
        for side, name, units in ((1,"QX",4),(-1,"QY",1)):
            x = 4*side
            anchors = sheet.diode_pnp(name, x, 0, "IN"+name, "SUB", units, base_side=side)
            self.assertEqual(anchors, ((x, .1875), (x, -.875)))
            item = sheet.instances[name]
            self.assertEqual(item["terms"], dict(E="IN"+name, B="SUB", C="SUB"))
            self.assertEqual(item["parameters"], dict(EmitterSize="2x2", m=str(units)))
            self.assertEqual(item["orient"], "MY" if side > 0 else "R0")
        for units in (0, True, 1.5):
            with self.assertRaises(ValueError):
                sheet.diode_pnp("QZ", 0, 0, "A", "VSS", units)

    def test_order_uses_parent_tracks_and_preserves_polarity(self):
        from straight_routes import ordered_pins
        terms = {"MINUS":"sense", "PLUS":"drive"}
        slots = [(0, 2), (0, 1)]
        for y, top in [(3, "MINUS"), (-1, "PLUS")]:
            approach = {"drive":(1, 1), "sense":(2, y)}
            self.assertEqual(ordered_pins(terms, slots[::-1], approach, "left")[top], (0, 2))
        self.assertEqual(ordered_pins({"x":"b", "z":"a"}, [(4,0), (2,0)],
                                      {"a":(8,3), "b":(3,1)}, "down")["z"], (4,0))
        for approach in ({"drive":(1,1), "sense":(2,1)}, {"drive":(0,1)}):
            with self.assertRaises(ValueError):
                ordered_pins(terms, slots, approach, "left")
