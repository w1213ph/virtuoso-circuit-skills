"""Functional SMIC18 stage drawings and the saved-export verifier."""
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CASE = Path(__file__).resolve().parents[1] / "examples/smic18-mos-stages"
sys.path.insert(0, str(CASE))
from stage_views import CORE, prepare, sources
from stage_audit import check_polarity, check_routing, check_si, check_view
import mixer_tran
from ldo_views import analysis_decks
import reference_buffer as rb
from buffer_views import branches, follower
from settling_diagnosis import clock_load


def load(name):
    return json.loads((CASE/(name+".json")).read_text(encoding="utf-8"))


def draft(data, inputs=("A", "B")):
    return sources(data, inputs, "smic18mmrf")


class BiasLoop(unittest.TestCase):
    def test_diagnostics_retain_solder_dot_location(self):
        from draw_stage import check_messages
        from stage_audit import verify_source
        from emit_audit_skill import SKILL
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/"build.log").write_text("Warning: Solder dot on cross over at ( 1.25, 2.5 ).\n"
                                           "CMP_CHECK C (0 1)\n"+"*WARNING* hiDisplayForm: exit\n"*30)
            self.assertIn("1.25, 2.5",check_messages(path))
            self.assertNotIn("hiDisplayForm",check_messages(path))
            script=path/"build.il"
            script.write_text("prefix"+SKILL+"end",encoding="utf-8")
            verify_source(script,"prefix"+SKILL+"end")
            for wrong in ("prefix"+SKILL+"END","prefix"+SKILL.replace("dbClose","dbPurge")+"end"):
                with self.assertRaises(ValueError):
                    verify_source(script,wrong)

    def test_find_current_direction_and_load_by_connectivity(self):
        bank = load("bias-bank")
        _, view = draft(bank, None)
        self.assertEqual(view["plan"]["outputs"], ["AUX", "MAIN", "LOAD"])
        self.assertEqual(view["bench"]["RL3"]["terms"], {"PLUS": "AVP", "MINUS": "LOAD"})
        self.assertEqual(view["bench"]["RL1"]["terms"], {"PLUS": "AUX", "MINUS": "gnd!"})
        bank["devices"].reverse()
        bank["resistors"].reverse()
        self.assertEqual(prepare(bank, None), view["plan"])
        _, sink = draft(load("bias-sink"), None)
        self.assertEqual(sink["plan"]["groups"]["source"], [])
        self.assertEqual(sink["bench"]["RL"]["terms"], {"PLUS": "VDD", "MINUS": "IB"})

    def test_follow_the_strip_chain_and_never_drop_an_unrecognised_branch(self):
        data = load("self-bias")
        plan = prepare(data, None)
        self.assertEqual(plan["groups"]["degeneration"], ["RWELL", "RDIFF"])
        self.assertEqual(plan["groups"]["startup"], ["MSP", "MSN", "MK"])
        for change in ("extra", "tap", "broken", "short"):
            d = deepcopy(data)
            if change == "extra":
                d["resistors"].append(dict(d["resistors"][1], instance="R3"))
            elif change == "tap":
                d["devices"][4]["terminals"]["D"] = "TAP"
            elif change == "broken":
                d["devices"] = d["devices"][:-1]
            else:
                d["resistors"][1]["terminals"]["MINUS"] = "SX"
            with self.assertRaises(ValueError):
                draft(d, None)
        data["devices"] = data["devices"][:5]
        self.assertNotIn("startup", draft(data, None)[1]["plan"]["groups"])

    def test_keep_the_native_restart_and_replace_only_one_load_per_dc_sweep(self):
        from self_bias_views import analysis_decks as bias_decks
        d = load("bias-bank")
        tb = ("VS (AVP 0) vsource type=pulse val0=0 \\\n  val1=1.2\nRL1 (AUX 0) resistor r=90k\n"
              "RL2 (MAIN 0) resistor r=30k\nRL3 (AVP LOAD) resistor r=50k\n")
        plan = prepare(d, None)
        decks = bias_decks(plan, d["bench"], tb)
        self.assertIn(tb, decks["restart"])
        self.assertNotIn("VTEST", decks["drift"])
        self.assertIn("VTEST (LOAD 0)", decks["port3"])
        self.assertIn("RL2 (MAIN 0)", decks["port3"])
        self.assertNotIn("RL3", decks["port3"])
        with self.assertRaises(ValueError):
            bias_decks(plan, d["bench"], tb+tb)


class ReferenceDrive(unittest.TestCase):
    def test_phase_and_budget_exclude_dc_and_null_lines(self):
        t = [i/32 for i in range(65)]
        wave = [2+3*math.sin(math.tau*x)-4*math.cos(math.tau*x) for x in t]
        data = clock_load(t, wave, 1, [1, 4], .025)
        first, null = data["tones"]
        self.assertEqual(data["periods"], 2)
        self.assertAlmostEqual(data["mean_A"], 2)
        self.assertAlmostEqual(data["rms_A"]**2, 16.5)
        self.assertAlmostEqual(first["real_A"], -4)
        self.assertAlmostEqual(first["imag_A"], -3)
        self.assertAlmostEqual(first["single_tone_ohm"], .005)
        self.assertIsNone(null["single_tone_ohm"])
        for grid, order in ((t[:-1], 1), (t[:1]+t[2:], 1), (t, 16), (t, 0)):
            with self.assertRaises(ValueError):
                clock_load(grid, [0]*len(grid), 1, [order], .025)

    def test_bank_width_and_reordered_renamed_connections(self):
        for nf, m, copies in [(12, 4, 1), (24, 4, 1), (24, 2, 1), (12, 1, 4)]:
            design = rb.circuit(nf, m, copies)
            rows = design["devices"]
            rename = {k: f"N{i}" for i, k in enumerate(sorted({k for r in rows for k in r["terminals"].values()}))}
            design["pins"] = [rename[n] for n in design["pins"]]
            for j, row in enumerate(rows):
                row["instance"] = "Q"+str(10+j)
                row["terminals"] = {k: rename[v] for k, v in row["terminals"].items()}
            rows.reverse()
            groups, _ = branches(rows, *design["pins"])
            self.assertEqual(len(groups["drivers"]), copies)
            self.assertEqual(groups["input_pair"], ("Q13", "Q14"))
            self.assertEqual(sum(d["total_width_um"] for d in rows if d["instance"] in groups["drivers"]), 192)
            plan, _ = follower(design, "testPDK", "EXAMPLE", "FOL")
            self.assertEqual(len(plan["devices"]), len(rows)+1)
            self.assertEqual(plan["devices"]["CC"]["terms"]["PLUS"], rename["OUT"])

    def test_wrong_body_and_bad_counts_are_rejected(self):
        design = rb.circuit()
        design["devices"][3]["terminals"]["B"] = "VDD"
        with self.assertRaises(ValueError):
            branches(design["devices"], *design["pins"])
        for kwargs in (dict(m=0), dict(copies=1.5), dict(nf=True), dict(cap_side=float("nan"))):
            with self.assertRaises(ValueError):
                rb.circuit(**kwargs)

    def test_return_ratio_probe_keeps_the_load_in_place(self):
        text = ("subckt VREF18_BUFFER IN OUT VDD VSS\n    MFB (MIR OUT TAIL VSS) n18\n"
                "    CC (OUT DRV) mim2\nends VREF18_BUFFER\nCL (OUT 0) capacitor c=2p\n")
        deck = rb.loop_deck(text, rb.circuit())
        self.assertIn("MFB (MIR FB TAIL VSS)", deck)
        for keep in ["CC (OUT DRV)", "CL (OUT 0)", "probe=XBUF.PFB", "PFB (OUT FB) iprobe"]:
            self.assertIn(keep, deck)
        with self.assertRaises(ValueError):
            rb.loop_deck(deck, rb.circuit())


class DoubleBalancedMixer(unittest.TestCase):
    inputs = ["RFP", "RFN", "LOP", "LON"]

    def test_switch_connections_determine_the_balanced_pairs(self):
        data = load("gilbert-n")
        for i, row in enumerate(data["devices"]):
            row["instance"] = "Q"+str(29-i)
        rename = dict(zip(self.inputs+["IFP", "IFN", "GMA", "GMB"], list("AHBLRWKJ")))
        data["ports"] = {rename.get(k, k): v for k, v in data["ports"].items()}
        for row in data["devices"]:
            row["terminals"] = {k: rename.get(v, v) for k, v in row["terminals"].items()}
        code, view = draft(data, list("AHBL"))
        data["devices"].reverse()
        self.assertEqual(draft(data, list("AHBL")), (code, view))
        self.assertIn("B high    A to W    H to R", code)
        self.assertEqual(view["plan"]["outputs"], ["R", "W"])
        self.assertEqual(view["plan"]["nets"]["internal"], ["K", "J"])
        self.assertEqual([view["pins"][p]["side"] for p in "AHBLRW"], ["left"]*2+["down"]*2+["right"]*2)
        for prefix, nets, frequency, peak in [("RF", "AH", 11e6, .0125), ("LO", "BL", 10e6, .28)]:
            for i, net in enumerate(nets):
                device = view["bench"]["V"+prefix+str(i+1)]
                self.assertEqual(device["terms"], {"PLUS": net, "MINUS": "gnd!"})
                self.assertEqual(float(device["parameters"]["va"]), (1-2*i)*peak)
                self.assertEqual(float(device["parameters"]["freq"]), frequency)
        _, reversed_lo = draft(data, list("AHLB"))
        self.assertEqual(reversed_lo["plan"]["outputs"], ["W", "R"])
        self.assertEqual(view["plan"]["groups"]["inner"], reversed_lo["plan"]["groups"]["outer"])

    def test_lo_high_selects_the_other_two_pmos_switches(self):
        data = load("gilbert-n")
        for row in data["devices"]:
            row["type"] = "NMOS" if row["type"] == "PMOS" else "PMOS"
            row["terminals"] = {k: {"VSS": "VDD", "VDD": "VSS"}.get(v, v)
                                for k, v in row["terminals"].items()}
        code, view = draft(data, self.inputs)
        self.assertEqual(view["plan"]["outputs"], ["IFN", "IFP"])
        self.assertIn("LOP high    RFP to IFP    RFN to IFN", code)
        self.assertGreater(view["devices"]["MTAIL"]["xy"][1], view["devices"]["MLP"]["xy"][1])

    def test_do_not_infer_a_mixer_from_aliases_or_a_broken_quad(self):
        for name, terminal, net in (("MSAN", "D", "IFN"), ("MSAP", "S", "GMB"),
                                    ("MSBN", "B", "VDD"), ("MLP", "G", "IFN"), ("MTAIL", "G", "LOP")):
            data = load("gilbert-n")
            next(d for d in data["devices"] if d["instance"] == name)["terminals"][terminal] = net
            with self.subTest(name=name), self.assertRaises(ValueError):
                draft(data, self.inputs)
        for key, value in (("rf_MHz", 10), ("lo_peak_mV", 0), ("rf_peak_mV", 1800), ("lo_MHz", True)):
            data = load("gilbert-n")
            data["bench"][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                draft(data, self.inputs)

    def test_retain_only_the_single_planned_dot_free_crossover(self):
        _, view = draft(load("gilbert-n"), self.inputs)
        planned = view["crossings"]
        self.assertEqual(len(planned), 1)
        point = dict(planned[0], dot_boxes_here=[])
        report = dict(issues=[dict(kind="different_net_crossing")], readability=dict(crossings=[point]))
        check_routing(CORE, report, planned)
        for edit in (dict(dot_boxes_here=[1]), dict(at=[0, 0]), dict(nets=["IFN", "LOP"])):
            changed = dict(report, readability=dict(crossings=[dict(point, **edit)]))
            with self.assertRaises(ValueError):
                check_routing(CORE, changed, planned)
        with self.assertRaises(ValueError):
            check_routing("TB_MOS_STAGE", report)
        for bad in ([], [dict(kind="overlap")], report["issues"]*2):
            with self.assertRaises(ValueError):
                check_routing(CORE, dict(report, issues=bad), planned)

    def test_si_rejects_lo_phase_shift_before_running_spectre(self):
        data = load("gilbert-n")
        _, view = draft(data, self.inputs)
        core = "".join(
            f"{d['instance']} ({' '.join(d['terminals'][k] for k in 'DGSB')}) "
            f"{d['type'][0].lower()}18 w={d['total_width_um']}u l={d['length_um']}u nf={d['fingers']} m=1\n"
            for d in data["devices"])
        parent = ("subckt MOS_STAGE IFN IFP LON LOP RFN RFP VBIAS VDD VSS\n"+core+"""ends MOS_STAGE
XDUT (IFN IFP LON LOP RFN RFP VBIAS VDD 0) MOS_STAGE
VBIAS1 (VBIAS 0) vsource dc=0.62 type=dc
VSUP (VDD 0) vsource dc=1.8 type=dc
VLO1 (LOP 0) vsource dc=1.17 type=sine sinedc=1.17 ampl=0.28 freq=10000000 sinephase=0
VLO2 (LON 0) vsource dc=1.17 type=sine sinedc=1.17 ampl=-0.28 freq=10000000
VRF1 (RFP 0) vsource dc=0.86 type=sine sinedc=0.86 ampl=0.0125 freq=11000000
VRF2 (RFN 0) vsource dc=0.86 type=sine sinedc=0.86 ampl=-0.0125 freq=11000000
CL2 (IFN 0) capacitor c=1p
CL1 (IFP 0) capacitor c=1p
""")
        self.assertEqual(check_si(data, view, core, parent)["mos_count"], 9)
        for changed in ("sinephase=180", "delay=50n", "damp=1"):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_si(data, view, core, parent.replace("sinephase=0", changed))

    def test_measure_signed_difference_and_sum_and_reject_corrupt_strobes(self):
        data = load("gilbert-n")
        bench = data["bench"]
        plan = prepare(data, self.inputs)
        deck = mixer_tran.analysis_decks(plan, bench, "// saved bench")["conversion"]
        self.assertIn("// saved bench\nsaveOptions", deck)
        nets, a, b, period, steps = mixer_tran.grid(plan, bench)
        rows = ["VALUE"]
        for i in range(6*steps+1):
            x = math.tau*i/steps
            rf, lo = math.sin(a*x), math.sin(b*x)
            v = [.86+.0125*rf, .86-.0125*rf, 1.17+.28*lo, 1.17-.28*lo, .05*rf*lo, 0]
            rows.append(f'"time" {i*period/steps}\n'+"\n".join(f'"{n}" {y}' for n, y in zip(nets, v)))
        rows.append("END")
        text = "\n".join(rows)
        result = mixer_tran.measure(plan, bench, text)
        self.assertAlmostEqual(result["if_cos_mV"], 25)
        self.assertAlmostEqual(result["sum_cos_mV"], -25)
        self.assertAlmostEqual(result["conversion_dB"], 0)
        reversed_lo = text.replace('"LOP"', '"tmp"').replace('"LON"', '"LOP"').replace('"tmp"', '"LON"')
        for bad in (text[:-3], "\n".join(rows[:21]+rows[22:]), reversed_lo):
            with self.assertRaises(ValueError):
                mixer_tran.measure(plan, bench, bad)
        for rf in (20, 10.00001):
            with self.assertRaises(ValueError):
                mixer_tran.grid(plan, dict(bench, rf_MHz=rf))


class NativeStage(unittest.TestCase):
    def test_regulator_follows_the_inverting_power_device(self):
        data = load("ldo")
        names = {"VREF": "TARGET", "FB": "SENSE_INPUT", "VOUT": "SUPPLY_OUT", "GATE": "PASS_CTRL"}
        for level in (data, data["regulator"]):
            level["ports"] = {names.get(k, k): v for k, v in level["ports"].items()}
            for i, row in enumerate(level["devices"]):
                row["instance"] = "Q"+str(13+i)
                nets = row["terminals"]
                if "PLUS" in nets:
                    nets["PLUS"], nets["MINUS"] = nets["MINUS"], nets["PLUS"]
                row["terminals"] = {k: names.get(v, v) for k, v in nets.items()}
        for order in (["TARGET", "SENSE_INPUT"], ["SENSE_INPUT", "TARGET"]):
            code, views = draft(data, order)
            data["devices"].reverse()
            data["regulator"]["devices"].reverse()
            self.assertEqual(draft(data, order), (code, views))
            r = views["plan"]["regulator"]
            self.assertEqual((r["feedback"], r["reference"], r["drive"]), ("SENSE_INPUT", "TARGET", "PASS_CTRL"))
            self.assertLess(views["pins"]["SENSE_INPUT"]["xy"][1], views["pins"]["TARGET"]["xy"][1])
            reg = views["regulator"]
            self.assertEqual(reg["devices"][r["upper"]]["terms"], {"PLUS": "SENSE_INPUT", "MINUS": "SUPPLY_OUT"})
            self.assertEqual(reg["devices"][r["capacitor"]]["orient"], "MX")
            self.assertEqual(reg["devices"]["XEA"]["terms"], {k: k for k in data["ports"]})
            self.assertEqual(views["bench"]["XDUT"]["terms"]["SUPPLY_OUT"], "SUPPLY_OUT")
            self.assertEqual(reg["pins"]["SUPPLY_OUT"]["side"], "right")

    def test_preserve_only_compensation_that_was_supplied(self):
        data = load("ldo")
        devices = data["regulator"]["devices"]
        del devices[-2]
        devices[-1]["terminals"]["PLUS"] = "GATE"
        for capacitor in (True, False):
            code, drawing = draft(data, ["VREF", "FB"])
            r = drawing["plan"]["regulator"]
            self.assertEqual("capacitor" in r, capacitor)
            self.assertEqual('"Compensation"' in code, capacitor)
            self.assertNotIn("series", r)
            self.assertEqual(set(drawing["regulator"]["devices"]), {"XEA"} | {d["instance"] for d in devices})
            devices.pop()

    def test_do_not_repair_miswired_regulator_inputs_or_ambiguous_names(self):
        for inst, pin, net in [("MPASS", "B", "VSS"), ("MPASS", "G", "FB"), ("RB", "PLUS", "VREF"),
                               ("RT", "MINUS", "VREF"), ("RL", "PLUS", "VREF"), ("CC", "MINUS", "VIN")]:
            data = load("ldo")
            by_name = {d["instance"]: d for d in data["regulator"]["devices"]}
            by_name[inst]["terminals"][pin] = net
            with self.subTest(inst=inst, pin=pin), self.assertRaises(ValueError):
                draft(data, ["VREF", "FB"])
        for new in ("XEA", "rt", "vin", "ZERO"):
            data = load("ldo")
            data["regulator"]["devices"][0]["instance"] = new
            with self.subTest(name=new), self.assertRaises(ValueError):
                draft(data, ["VREF", "FB"])

    def test_resistive_startup_and_current_step_are_distinct_benches(self):
        for case, load_name, device, source in [("ldo", "ILOAD", "ipulse", "vdc"),
                                                ("ldo-full", "ILOAD", "idc", "vdc"),
                                                ("ldo-start", "RLOAD", "res", "vpulse")]:
            _, view = draft(load(case), ["VREF", "FB"])
            b = view["bench"]
            self.assertEqual(b[load_name]["cell"], device)
            self.assertEqual(b["VREFSRC"]["cell"], source)
            self.assertEqual(b[load_name]["terms"], dict(PLUS="VOUT", MINUS="gnd!"))
            self.assertEqual(b["RESR"]["terms"]["MINUS"], b["CEXT"]["terms"]["PLUS"])
        self.assertEqual(b["VREFSRC"]["parameters"]["td"], "15u")
        for case, values in [("ldo", dict(period_us=122)), ("ldo", dict(select=0)),
                             ("ldo-start", dict(load_uA=10)), ("ldo-start", dict(reference_delay_us=1000))]:
            data = load(case)
            data["bench"].update(values)
            with self.subTest(case=case, values=values), self.assertRaises(ValueError):
                draft(data, ["VREF", "FB"])

    def test_probe_only_the_actual_return_terminal_in_the_stb_copy(self):
        native = ("subckt LDO18_REG VIN VOUT VREF VSS\n    XEA (VREF BP GATE \\\n"
                  "      VIN FB VSS) MOS_STAGE\n    PSENSE (FB RET_PROBE) resistor r=5k\nends LDO18_REG\n")
        for case, modes in [("ldo", {"tran", "dc", "stb"}), ("ldo-full", {"dc", "stb"}), ("ldo-start", {"tran"})]:
            data = load(case)
            layout = prepare(data, ["FB", "VREF"])
            decks = analysis_decks(layout, data["bench"], native)
            self.assertEqual(set(decks), modes)
            for k in modes-{"stb"}:
                self.assertIn(native, decks[k])
            if "stb" in modes:
                self.assertIn("VIN RET_PROBE_X VSS) MOS_STAGE\n    PSENSE_X (FB RET_PROBE_X) iprobe", decks["stb"])
                self.assertIn("probe=XDUT.PSENSE_X", decks["stb"])
                self.assertIn("PSENSE (FB RET_PROBE) resistor", decks["stb"])
                with self.assertRaises(ValueError):
                    analysis_decks(layout, data["bench"], native.replace("VIN FB", "VIN FB2"))

    def test_folded_paths_follow_the_source_and_sense_branch(self):
        for file, plus, high, cascode in (("folded-n", "INP", "VFEED", True),
                                          ("folded-p", "INN", "VTAIL", True),
                                          ("folded-nine", "INP", "VTAIL", False)):
            data = load(file)
            for i, row in enumerate(data["devices"]):
                row["instance"] = "Device_"+str(80-i)
                for pin, net in row["terminals"].items():
                    row["terminals"][pin] = {"F1": "right", "F2": "left", "SENSE": "N2"}.get(net, net)
            for order in (["INP", "INN"], ["INN", "INP"]):
                with self.subTest(file=file, order=order):
                    code, drawing = draft(data, order)
                    data["devices"].reverse()
                    self.assertEqual(draft(data, order), (code, drawing))
                    layout, devices = drawing["plan"], drawing["devices"]
                    self.assertEqual(layout["topology"], "folded_cascode")
                    self.assertEqual(layout["nets"]["noninverting"], plus)
                    self.assertEqual("return_cascode" in layout["groups"], cascode)
                    self.assertEqual(drawing["pins"][high]["side"], "up")
                    self.assertEqual(drawing["pins"]["VCAS" if cascode else "VFOLD"]["side"],
                                     "up" if cascode and high == "VTAIL" else "down")
                    left, (a,), _, (b,), right = layout["columns"]
                    self.assertEqual(devices[a]["terms"]["G"], plus)
                    for column, key in ((left, a), (right, b)):
                        self.assertEqual(devices[column[1]]["terms"]["S"], devices[key]["terms"]["D"])
                        # The SMIC18 origin is at G, a quarter unit off the D/S axis.
                        self.assertEqual(len({devices[k]["xy"][0]+(.25 if devices[k]["orient"] == "R0" else -.25)
                                              for k in column}), 1)
                    bias = {i["terms"]["PLUS"]: float(i["parameters"]["vdc"])
                            for k, i in drawing["bench"].items() if k.startswith("VBIAS")}
                    self.assertEqual(bias, data["bench"]["bias_V"])

    def test_a_broken_fold_is_never_completed_by_the_drawing(self):
        for name, pin, net in (("MF2", "S", "F1"), ("MP1", "B", "VSS"), ("MC2", "G", "VTAIL"),
                               ("MM2", "G", "X1"), ("MF1", "D", "F1"), ("MC2", "S", "X1")):
            data = load("folded-n")
            device, = [i for i in data["devices"] if i["instance"] == name]
            device["terminals"][pin] = net
            with self.subTest(device=name, pin=pin), self.assertRaises(ValueError):
                draft(data, ["INP", "INN"])
        for bad in (0.7, dict(VFEED=1.1), dict(load("folded-n")["bench"]["bias_V"], VFOLD=2)):
            data = load("folded-n")
            data["bench"]["bias_V"] = bad
            with self.assertRaises(ValueError):
                draft(data, ["INP", "INN"])

    def test_selected_tap_drives_the_actual_negative_gate(self):
        data = load("pga")
        data["bench"]["select"] = 0
        _, first = draft(data, ["INP", "INN"])
        data["bench"]["select"] = 1
        _, other = draft(data, ["INP", "INN"])
        for key in ("devices", "feedback", "pins"):
            self.assertEqual(first[key], other[key])
        for drawing, level in ((first, "0"), (other, "1.8")):
            b = drawing["bench"]
            self.assertNotIn("VIN2", b)
            self.assertEqual(b["VSEL"]["parameters"]["vdc"], level)
            self.assertEqual(b["XTAP"]["terms"], dict(FB="INN", VS="OUT", VDD="VDD", VSS="gnd!", SEL="SEL", REF="REF"))
            cells = drawing["feedback"]["devices"]
            self.assertEqual([cells[k]["terms"]["G"] for k in ("MN2", "MP2", "MN4", "MP4")],
                             ["SELB", "SEL", "SEL", "SELB"])
            self.assertEqual([cells["R"+str(n)]["terms"]["MINUS"] for n in range(1, 5)], ["T3","T2","T1","REF"])
        with self.assertRaises(ValueError):
            draft(data, ["INN", "INP"])
        for key, value in (("select", True), ("select", 2), ("tap_kohm", 0), ("reference_V", -1)):
            bad = deepcopy(data)
            bad["bench"][key] = value
            with self.assertRaises(ValueError):
                draft(bad, ["INP", "INN"])

    def test_open_transmission_gate_midpoint_fails_terminal_readback(self):
        # A four-way crossing can pass Check & Save with the two NMOS
        # terminals on a new net and both PMOS terminals still on FB.
        _, expected = draft(load("pga"), ["INP", "INN"])
        switch = expected["feedback"]["devices"]["MN4"]
        instance = dict(switch, name="MN4", terms=[
            dict(name=key, net="net14" if key == "D" else value, xy=[1, 2], anchors=[[1, 2]])
            for key, value in switch["terms"].items()])
        with self.assertRaisesRegex(ValueError, "MN4 terminal nets"):
            check_view(dict(cell="PGA18_TAP", ports=[], instances=[instance]), {}, {"MN4": switch})

    def test_input_order_and_sensing_side_are_independent(self):
        for file, plus, ref in [("five-n", "A", False), ("six-p", "B", True)]:
            data = load(file)
            for pair in (["A", "B"], ["B", "A"]):
                with self.subTest(file=file, pair=pair):
                    code, result = draft(data, pair)
                    data["devices"].reverse()
                    self.assertEqual(draft(data, pair), (code, result))
                    layout = result["plan"]
                    self.assertEqual(layout["nets"]["noninverting"], plus)
                    self.assertEqual(layout["groups"].get("reference", []), ["M6"] if ref else [])
                    order = list(pair) if pair[0] == plus else list(reversed(pair))
                    self.assertIn("{} - {} = {} mV".format(*order, 1 if order == pair else -1), code)
                    self.assertGreater(result["pins"][pair[0]]["xy"][1], result["pins"][pair[1]]["xy"][1])
                    self.assertEqual(result["bench"]["VIN1"]["terms"]["PLUS"], pair[0])
                    self.assertEqual(result["bench"]["VIN1"]["parameters"]["vdc"], "0.9005")
                    self.assertIn('vcsAuditSnapshot("analogLib" "gnd" "symbol"', code)
                    if ref:
                        self.assertEqual(result["bench"]["IREF"]["terms"], {"PLUS": "IBIAS", "MINUS": "gnd!"})

    def test_two_outputs_follow_their_actual_drain(self):
        data = load("dual-n")
        _, expected = draft(data, ["B", "A"])
        self.assertEqual(expected["plan"]["outputs"], ["N1", "P1"])
        self.assertNotIn("noninverting", expected["plan"]["nets"])
        self.assertEqual(expected["bench"]["CL1"]["terms"]["PLUS"], "N1")
        del data["devices"][2:4]
        del data["ports"]["VLOAD"], data["ports"]["VDD"]
        del data["bench"]["load_bias_V"], data["bench"]["load_pF"]
        data["bench"]["force_V"] = .9
        _, expected = draft(data)
        self.assertNotIn("voltage_reference", expected["plan"])
        self.assertNotIn("VSUP", expected["bench"])
        self.assertEqual(expected["bench"]["VOUT2"]["terms"]["PLUS"], "N1")

    def test_voltage_reference_follows_drains_and_accepts_explicit_measurement_order(self):
        data = load("dual-n")
        for inputs, out in [(["A", "B"], ["N1", "P1"]), (["B", "A"], ["P1", "N1"])]:
            code, default = draft(data, inputs)
            ref = default["plan"]["voltage_reference"]
            self.assertEqual([ref["input_plus"], ref["input_minus"]], inputs)
            self.assertEqual([ref["output_plus"], ref["output_minus"]], out)
            self.assertIn("Non-inverting reference", code)
            self.assertIn("V({}) - V({})".format(*out), code)
            data["bench"]["output_order"] = out[::-1]
            code, explicit = draft(data, inputs)
            self.assertIn("Inverting reference", code)
            self.assertIn("V({}) - V({})".format(*out[::-1]), code)
            for key in ("pins", "ports", "devices", "bench"):
                self.assertEqual(default[key], explicit[key])
            del data["bench"]["output_order"]
        legacy, old = sources(data, ["A", "B"], "smic18mmrf", signed_outputs=False)
        self.assertNotIn("voltage_reference", old["plan"])
        self.assertNotIn("V(N1) - V(P1)", legacy)
        for wrong in ([], None, "P1 N1", ["P1", "P1"], ["P1", "VSS"]):
            data["bench"]["output_order"] = wrong
            with self.assertRaises(ValueError):
                draft(data)
        single = load("five-n")
        single["bench"]["output_order"] = ["Y", "SENSE"]
        with self.assertRaises(ValueError):
            draft(single)

    def test_check_detects_missing_sign_or_reversed_formula_in_saved_geometry(self):
        sym = dict(ports=[], shapes=[], dbu=160)
        def line(p, q):
            sym["shapes"].append(dict(type="line", lpp=["device", "drawing"], points=[p, q]))
        for name, x, y, delta, positive in (("A", 0, 2, 1, True), ("B", 0, 1, 1, False),
                                            ("P1", 6, 2, -1, False), ("N1", 6, 1, -1, True)):
            sym["ports"].append(dict(name=name, xy=[x, y]))
            line([x, y], [x+delta, y])
            cx = x+delta*1.375
            line([cx-.0875, y], [cx+.0875, y])
            if positive:
                line([cx, y-.0875], [cx, y+.0875])
        ref = dict(input_plus="A", input_minus="B", output_plus="N1", output_minus="P1")
        tb = dict(shapes=[dict(lpp=["text", "drawing"], text=t)
                          for t in ("Non-inverting reference", "V(N1) - V(P1)")])
        check_polarity(sym, tb, ref)
        bad = deepcopy(tb)
        bad["shapes"][1]["text"] = "V(P1) - V(N1)"
        with self.assertRaisesRegex(ValueError, "output reference"):
            check_polarity(sym, bad, ref)
        sym["shapes"].pop()
        with self.assertRaisesRegex(ValueError, "sign strokes"):
            check_polarity(sym, tb, ref)

    def test_long_bottom_labels_get_separate_space_in_symbol_and_parent(self):
        data = json.loads(json.dumps(load("dual-n")).replace('"VBIAS"', '"IBIAS_REFERENCE"')
                          .replace('"VLOAD"', '"VBIAS_LOAD"'))
        _, expected = draft(data)
        for key, after in (("IBIAS_REFERENCE", "VBIAS_LOAD"), ("VBIAS_LOAD", "VSS")):
            dx = expected["pins"][after]["xy"][0] - expected["pins"][key]["xy"][0]
            self.assertGreaterEqual(dx, .125*len(key)+.25)
            self.assertEqual(expected["bench"]["XDUT"]["terms"][key], key)

    def test_reference_comes_from_the_correct_rail_even_with_long_drive_names(self):
        data = load("six-p")
        # Swap device types and rails for the equivalent NMOS input case.
        for item in data["devices"]:
            item["type"] = {"PMOS": "NMOS", "NMOS": "PMOS"}[item["type"]]
            terms = item["terminals"]
            for key, net in terms.items():
                terms[key] = {"VDD": "VSS", "VSS": "VDD"}.get(net, net)
        _, normal = draft(data)
        _, old = sources(data, ["A", "B"], "smic18mmrf", legacy=True)
        names = {"A": "VIN_DIFF_POS", "B": "VIN_DIFF_NEG"}
        data["ports"] = {names.get(k, k): v for k, v in data["ports"].items()}
        for item in data["devices"]:
            gate = item["terminals"]["G"]
            item["terminals"]["G"] = names.get(gate, gate)
        script, wide = draft(data, list(names.values()))
        self.assertIn("VIN_DIFF_NEG - VIN_DIFF_POS = -1 mV", script)
        for design in (normal, wide):
            pin = design["pins"]["IBIAS"]
            self.assertEqual(pin["side"], "up")
            x, y = design["bench"]["XDUT"]["xy"]
            u, v = design["bench"]["IREF"]["xy"]
            self.assertEqual(x+pin["xy"][0], u)
            self.assertGreater(v-.375, y+pin["xy"][1])
            self.assertEqual(design["bench"]["IREF"]["terms"], {"PLUS": "VDD", "MINUS": "IBIAS"})
        _, wide_old = sources(data, list(names.values()), "smic18mmrf", legacy=True)
        self.assertLess(wide_old["bench"]["IREF"]["xy"][1], old["bench"]["IREF"]["xy"][1])

    def test_output_column_follows_the_signal_while_symbol_follows_the_fixture(self):
        for case, signals, output in (("six-p", ["A", "B"], "Y"), ("five-n", ["B", "A"], "Y"),
                                      ("miller-n", ["INP", "INN"], "VX")):
            data = load(case)
            for order in (signals, signals[::-1]):
                _, draw = draft(data, order)
                self.assertEqual(draw["bench"]["VIN1"]["terms"]["PLUS"], order[0])
                self.assertGreater(draw["pins"][order[0]]["xy"][1], draw["pins"][order[1]]["xy"][1])
                roles = draw["plan"]["groups"]
                pair = sorted((draw["devices"][n] for n in roles["input_pair"]), key=lambda d:d["xy"][0])
                self.assertEqual(pair[1]["terms"]["D"], output)
                self.assertEqual(pair[0]["terms"]["D"], draw["plan"]["nets"]["load_gate"])
                self.assertEqual(pair[0]["xy"][1], pair[1]["xy"][1])
                if case == "miller-n":
                    cap = draw["devices"]["CC"]
                    drive = draw["devices"][roles["gain_branch"][0]]
                    self.assertLess(pair[1]["xy"][0], cap["xy"][0])
                    self.assertLess(cap["xy"][0], drive["xy"][0])
                    self.assertEqual(drive["terms"]["G"], cap["terms"]["PLUS"])

    def test_two_stage_names_order_and_polarity_are_not_a_template(self):
        data = load("miller-n")
        keys = ["z9", "z7", "d4", "x1", "x88", "q3", "q6", "p9"]
        for name, dev in zip(keys, data["devices"]):
            dev["instance"] = name
            for term, net in dev["terminals"].items():
                dev["terminals"][term] = {"VX":"FIRST_OUT", "SENSE":"X19"}.get(net, net)
        data["devices"][-1]["terminals"] = {"PLUS":"OUT", "MINUS":"FIRST_OUT"}
        for invert in (False, True):
            if invert:
                for row in data["devices"]:
                    row["type"] = {"PMOS":"NMOS", "NMOS":"PMOS"}.get(row["type"], row["type"])
                    for pin, net in row["terminals"].items():
                        row["terminals"][pin] = {"VSS":"VDD", "VDD":"VSS"}.get(net, net)
            code, draw = draft(data, ["INN", "INP"])
            self.assertEqual(draw["devices"]["p9"]["orient"], "R0" if invert else "MX")
            self.assertEqual(draw["plan"]["nets"]["noninverting"], "INP")
            self.assertIn("INP - INN = -0.1 mV", code)
            self.assertEqual(draw["plan"]["groups"]["gain_branch"], ["q3", "q6"])
            data["devices"].reverse()
            self.assertEqual(draft(data, ["INN", "INP"]), (code, draw))

    def test_missing_or_different_compensation_is_never_filled_in(self):
        data = load("miller-n")
        with self.assertRaisesRegex(ValueError, "--inputs"):
            draft(data, None)
        cap = data["devices"].pop()
        _, bare = draft(data, ["INP", "INN"])
        self.assertNotIn("CC", bare["devices"])
        for field, replacement in (("width_um", 0), ("length_um", -1), ("multiplier", 3),
                                   ("type", "cap"), ("terminals", {"PLUS":"VX", "MINUS":"VSS"}),
                                   ("terminals", {"PLUS":"OUT", "MINUS":"OUT"})):
            bad = deepcopy(data)
            bad["devices"].append(dict(cap, **{field:replacement}))
            with self.subTest(field=field), self.assertRaises(ValueError):
                draft(bad, ["INP", "INN"])
        data["devices"][5]["terminals"]["G"] = "SENSE"
        with self.assertRaises(ValueError):
            draft(data, ["INP", "INN"])

    def test_separate_voltage_drives_are_aligned_with_control_pins(self):
        for case in ("dual-n", "miller-n"):
            data = load(case)
            if case == "miller-n":
                data["devices"][6]["terminals"]["G"] = "VAMP"
                data["ports"]["VAMP"] = "input"
                data["bench"]["load_bias_V"] = .62
            _, draw = draft(data, list(data["ports"])[:2])
            bench, pins = draw["bench"], draw["pins"]
            self.assertEqual(bench["VBIAS1"]["xy"][1], bench["VBIAS2"]["xy"][1])
            for name in ("VBIAS1", "VBIAS2"):
                item = bench[name]
                xy = pins[item["terms"]["PLUS"]]["xy"]
                self.assertEqual(item["xy"][0], bench["XDUT"]["xy"][0]+xy[0])
            self.assertEqual(pins["VDD"]["xy"][0], pins["VSS"]["xy"][0])

    def test_tail_rail_tap_between_reference_and_tail_with_separate_output_bias(self):
        data = load("miller-ref")
        next(d for d in data["devices"] if d["instance"] == "M7")["terminals"]["G"] = "VG2"
        data["ports"]["VG2"] = "input"
        data["bench"]["load_bias_V"] = .58
        code, drawing = draft(data, ["INN", "INP"])
        # Both the reference and the output stack now extend the source
        # rail. A directly aligned supply pin would give a four-way dot.
        x = float(code.split('"VSS" "inputOutput" nil list(', 1)[1].split()[0])
        self.assertLess(drawing["devices"]["M8"]["xy"][0], x)
        self.assertLess(x, drawing["devices"]["M5"]["xy"][0])

    def test_mirror_bank_pairs_distinct_drains_with_real_multipliers(self):
        data = load("mirror-bank")
        _, drawing = draft(data, None)
        self.assertEqual(drawing["plan"]["unit_counts"], [1, 1, 2, 4])
        for i, key in enumerate(("TRIM", "BIAS_Z", "BIAS_A"), 1):
            self.assertEqual(drawing["pins"][key]["side"], "right")
            self.assertEqual(drawing["bench"][f"VOUT{i}"]["terms"]["PLUS"], key)
        data["devices"].reverse()
        data["devices"][0]["instance"] = "REF_DEV"
        self.assertEqual(draft(data, None)[1]["pins"], drawing["pins"])
        data["devices"][1]["fingers"] = 1
        self.assertNotIn("unit_counts", prepare(data, None))
        data["devices"][1]["terminals"]["D"] = data["devices"][2]["terminals"]["D"]
        with self.assertRaises(ValueError):
            prepare(data, None)

    def test_reference_direction_and_bench_instance_collision(self):
        data = load("mirror-p")
        _, p = draft(data, None)
        self.assertEqual(p["bench"]["IREF_TB"]["terms"], {"PLUS": "IREF", "MINUS": "gnd!"})
        self.assertEqual(p["pins"]["VDD"]["side"], "up")
        ndata = json.loads(json.dumps(data).replace("PMOS", "NMOS").replace("VDD", "VSS"))
        _, n = draft(ndata, None)
        self.assertEqual(n["bench"]["IREF_TB"]["terms"], {"PLUS": "VTEST", "MINUS": "IREF"})
        self.assertEqual(n["pins"]["VSS"]["side"], "down")
        self.assertNotIn("IREF", n["bench"])

    def test_no_silent_topology_or_bias_repair(self):
        data = load("six-p")
        cases = []
        for field, value in (("length_um", -1), ("fingers", 0), ("multiplier", 1.2), ("model", "other"),
                             ("total_width_um", float("nan")), ("instance", 'M0"')):
            bad = deepcopy(data)
            bad["devices"][0][field] = value
            cases.append(bad)
        for key in ("B", "D", "S"):
            bad = deepcopy(data)
            bad["devices"][0]["terminals"][key] = "OTHER"
            cases.append(bad)
        for name, value in (("differential_mV", 2000), ("reference_uA", 0), ("bias_V", 1.2)):
            bad = deepcopy(data)
            bad["bench"][name] = value
            cases.append(bad)
        bad = deepcopy(data)
        bad["ports"]["Y"] = "input"
        cases.append(bad)
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                prepare(case, ["A", "B"])

    def test_si_audits_width_once_and_tracks_subckt_order(self):
        data = load("mirror-p")
        data["devices"][1].update(multiplier=2, fingers=2, total_width_um=8)
        _, expected = draft(data, None)
        self.assertEqual(expected["devices"]["M1"]["parameters"]["fw"], "2u")
        core = ("M0 (IREF IREF VDD VDD) p18 w=(2u) l=1u nf=1 m=(1)\n"
                "M1 (OUT1 IREF VDD VDD) p18 w=(4u) l=1u nf=2 m=(2)\n")
        parent = ("subckt MOS_STAGE VDD IREF OUT1\n" + core + "ends MOS_STAGE\n"
                  "XDUT (VDD IREF OUT1) MOS_STAGE\nIREF_TB (IREF 0) isource dc=5u type=dc\n"
                  "VSUP (VDD 0) vsource dc=1.8 type=dc\nVOUT1 (OUT1 0) vsource dc=900m type=dc\n")
        self.assertEqual(check_si(data, expected, core, parent)["gate_area_um2"], 10)
        for src, wrong in [("w=(4u)", "w=(8u)"), ("nf=2", "nf=1"), ("m=(2)", "m=(1)"),
                           ("IREF VDD VDD", "IREF VDD 0"), ("(IREF 0)", "(0 IREF)"),
                           ("dc=900m", "dc=0.09"), ("(VDD IREF OUT1)", "(IREF VDD OUT1)")]:
            with self.subTest(src=src), self.assertRaises(ValueError):
                check_si(data, expected, core.replace(src, wrong), parent.replace(src, wrong))
        with self.assertRaises(ValueError):
            check_si(data, expected, core, parent.replace("nf=2", "nf=4"))

    def test_miller_plates_and_area_survive_both_exports(self):
        data = load("miller-n")
        _, expected = draft(data, ["INP", "INN"])
        core = """M1 (SENSE INN TAIL VSS) n18 w=2u l=1u nf=2 m=1
M2 (VX INP TAIL VSS) n18 w=2u l=1u nf=2 m=1
M3 (SENSE SENSE VDD VDD) p18 w=4u l=1u nf=2 m=1
M4 (VX SENSE VDD VDD) p18 w=4u l=1u nf=2 m=1
M5 (TAIL VBN VSS VSS) n18 w=4u l=1u nf=4 m=1
M6 (OUT VX VDD VDD) p18 w=16u l=1u nf=4 m=1
M7 (OUT VBN VSS VSS) n18 w=8u l=1u nf=4 m=1
CC (VX OUT) mim2 w=16u l=16u m=1
"""
        parent = "subckt MOS_STAGE INN INP OUT VBN VDD VSS\n" + core + """ends MOS_STAGE
XDUT (INN INP OUT VBN VDD 0) MOS_STAGE
VBIAS1 (VBN 0) vsource dc=0.6 type=dc
VIN2 (INN 0) vsource dc=0.89995 type=dc
VIN1 (INP 0) vsource dc=0.90005 type=dc
VSUP (VDD 0) vsource dc=1.8 type=dc
CL1 (OUT 0) capacitor c=1p
"""
        result = check_si(data, expected, core, parent)
        self.assertEqual((result["gate_area_um2"], result["mim_plate_um2"]), (40, 256))
        for src, wrong in (("(VX OUT)", "(OUT VX)"), ("mim2 w=16u", "mim2 w=6u"), ("l=16u m=1", "l=16u m=2")):
            with self.subTest(src=src), self.assertRaises(ValueError):
                check_si(data, expected, core.replace(src, wrong), parent.replace(src, wrong))

    def test_cli_drafts_once_and_never_certifies_an_unbuilt_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"draft"
            cmd = [sys.executable, str(CASE/"draw_stage.py")]
            args = [str(CASE/"five-n.json"), "--inputs", "A", "B", "--out", str(path)]
            def call(options):
                return subprocess.run(cmd+options, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(call(args).returncode, 0)
            self.assertFalse((path/"review.json").exists())
            self.assertIn(CORE, (path/"open.il").read_text(encoding="utf-8"))
            self.assertEqual((path/"refresh_sizes.il").read_bytes(), (CASE/"refresh_sizes.il").read_bytes())
            self.assertIn("vcsSizeOwner", (path/"build.il").read_text(encoding="utf-8"))
            original = (path/"build.il").read_bytes()
            self.assertNotEqual(call(["--verify", str(path)]).returncode, 0)
            self.assertNotEqual(call(args).returncode, 0)
            self.assertEqual((path/"build.il").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
