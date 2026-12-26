"""Independent checks on the Liu reference, native source generation and frame decoder."""
from pathlib import Path
import csv
import sys
import tempfile
import unittest
import math

CASE = Path(__file__).resolve().parents[1]/"examples/monotonic-sar-adc"
sys.path.insert(0, str(CASE))
from liu_circuit import BITS, LIB, TOP, TB, WEIGHTS, circuit
from liu_sim import CENTRES, HOLDOUT, decide, experiment, ideal, measure, phase_times, read_psf, spectrum
from liu import build, cards, sides, sources, array_budget, device_budget, estimate_preset, CASES, read_words, records, record_table
from liu_views import decision_columns, preset_label
from liu import PILOT, estimate_reference, source_resistance, fit_words, peak_evidence
from trim_calibration import paired_transfer
from straight_routes import mirrored_pair
from settling_diagnosis import plate_residue
from liu_sim import (tone_plan, tone_codes, supply_power, ramp_linearity, RAMP_COUNT, RAMP_STEPS,
                     GUARD_CODES, ramp_position, coherent_spectrum)
from first_order_budget import capacitive_tree, feedthrough_budget, matched_units
from straight_routes import series_order, series_rows, facing_bank, facing_origin
from settling_diagnosis import differential_step, rail_overlap, sampled_margin
from spectre_run import (mismatch_analysis, mismatch_traces, noise_readback, reference_draw,
                         save_json, sha256, transient_noise)


class LiuSystem(unittest.TestCase):
    def test_held_sampling_budget_and_tone_reference_do_not_move_together(self):
        si = "".join(f"{src} ({node} 0) vsource dc=0\n" for src, node in
                     zip(("VS", "VR", "VCLK", "VP", "VN"), ("VDD", "REF", "SAMP", "VIP", "VIN")))
        deck = experiment(si, codes=[512], cm_v=.54, track_ns=2.5)
        self.assertIn("period=20n", deck)
        self.assertIn("width=2.45n", deck)
        self.assertIn("1.5n 0.54048828125", deck)
        self.assertIn("1.5n 0.53951171875", deck)
        self.assertEqual(tone_plan([512, 241]), (512, 241))
        self.assertEqual(len(tone_codes([512, 241])), 513)
        for bad in (dict(codes=[512], track_ns=20), dict(sine=True, track_ns=2.5),
                    dict(sine=True, cm_v=.54), dict(ramp=True, track_ns=1)):
            with self.assertRaises(ValueError):
                experiment(si, **bad)
            with self.assertRaises(ValueError):
                measure({}, **bad)

    def test_saved_s7_spectra_from_first_complete_record_after_warmup(self):
        with (CASE/"s7-tones.csv").open(encoding="utf-8") as f:
            data = list(csv.DictReader(f))
        self.assertEqual([int(x["index"]) for x in data], list(range(513)))
        for k, sndr, spur in ((5, 60.309584, 55), (103, 60.003409, 109), (241, 60.133007, 91)):
            words = [dict(word=int(r[f"bin_{k}"]), complete=True) for r in data]
            result = spectrum(words, [512, k])
            self.assertAlmostEqual(result["sndr_dB"], sndr, places=5)
            self.assertEqual(result["spur_bin"], spur)
            words[240]["complete"] = False
            self.assertFalse(spectrum(words, [512, k])["usable"])

    def test_wait_option_preserves_the_calibrated_array_and_all_connections(self):
        opts = dict(preset=-1, unit_preset=True, front_end="recovery", cross_keep="timed")
        a, b = circuit(**opts), circuit(extended_wait=True, **opts)
        self.assertEqual(a.keys(), b.keys())
        changes = [(k, n) for k in a for n in a[k].parts if a[k].parts[n] != b[k].parts[n]]
        self.assertEqual(changes, [("SAR", "MEARLY")])
        old, new = (c["SAR"].parts["MEARLY"] for c in (a, b))
        self.assertEqual(old[:2], new[:2])
        self.assertEqual(tuple(old[2]), (12, .18, 6))
        self.assertEqual(tuple(new[2]), (12, .36, 6))
        late = circuit(extended_wait="S7", **opts)
        self.assertEqual(late["SAR"].parts["MEARLY"], (new[0], ("S7", "WAITB", "S7", "VSS"), new[2]))
        for k in b:
            self.assertEqual(b[k].parts.keys(), late[k].parts.keys())
            for key in b[k].parts:
                if (k, key) != ("SAR", "MEARLY"):
                    self.assertEqual(b[k].parts[key], late[k].parts[key])
        with self.assertRaises(ValueError):
            circuit(extended_wait="unknown", **opts)
        with self.assertRaises(ValueError):
            circuit(extended_wait=True)

    def test_first_comparison_delay_only_changes_the_preset_path(self):
        opts = dict(preset=-4, unit_preset=True, extended_wait=True, front_end="recovery", cross_keep="timed")
        a, b = circuit(**opts), circuit(preset_settle=True, **opts)
        self.assertEqual(b.keys()-a.keys(), {"START"})
        for k, c in a.items():
            for n, (kind, wires, params) in c.parts.items():
                first = k == "SAR" and n in ("XST0", "XST1")
                self.assertEqual(b[k].parts[n], ("START" if first else kind, wires, params))
        for n, (kind, wires, (w, _, nf)) in a["INV"].parts.items():
            self.assertEqual(b["START"].parts[n], (kind, wires, (w, .72, nf)))
        with self.assertRaises(ValueError):
            circuit(preset_settle=True)

    def test_programmable_swing_uses_actual_amplitude_for_source_and_words(self):
        deck = "".join(f"{src} ({net} 0) vsource dc=0\n" for src, net in
                       zip(("VS", "VR", "VCLK", "VP", "VN"), ("VDD", "REF", "SAMP", "VIP", "VIN")))
        sine = experiment(deck, sine="high", vpp=.95)
        self.assertIn("ampl=0.2375 ", sine)
        self.assertIn("ampl=-0.2375 ", sine)
        frames = [dict(complete=True, input=k, word=k) for k in tone_codes("high", .95)]
        self.assertAlmostEqual(fit_words(frames, "high", .95)["amplitude_lsb"], 243.2, delta=.2)
        with self.assertRaises(ValueError):
            fit_words(frames, "high")
        for v in (0, 2, math.inf):
            with self.assertRaises(ValueError):
                experiment(deck, sine="high", vpp=v)

    def test_loads_keep_source_and_pin_distinct(self):
        from liu_sim import reference_load
        si = "".join(f"{src} ({node} 0) vsource dc=0\n" for src, node in
                     zip(("VS", "VR", "VCLK", "VP", "VN", "VC"), ("VDD", "REF", "SAMP", "VIP", "VIN", "VCAL")))
        deck = experiment(si, codes=[512], ref=1.009)
        driven = reference_load(deck, ref_ohm=5, ref_pF=2, half_ohm=25, half_pF=.1)
        self.assertIn("RREFIN (VREFEXT REF) resistor r=5", driven)
        self.assertIn("VC (VHALFEXT 0) vsource dc=0.5045", driven)
        self.assertIn("CHALFPIN (VCAL 0) capacitor c=0.1p", driven)
        bonded = reference_load(deck, ref_ohm=2, ref_pF=2, ref_nH=.5)
        self.assertIn("RREFIN (VREFEXT PAD) resistor r=2\nLBOND (PAD REF) inductor l=0.5n\n"
                      "CREFPIN (REF 0) capacitor c=2p", bonded)
        with self.assertRaises(ValueError):
            reference_load(deck, half_ohm=1, ref_nH=.5)
        with self.assertRaises(ValueError):
            reference_load(deck+"\nR0 (PAD 0) resistor r=1", ref_ohm=1, ref_nH=.25)
        split = reference_load(deck, half_ohm=2450, divider=True)
        self.assertNotIn("VC:p", split)
        self.assertNotIn("\nVC (", split)
        self.assertEqual(split.count("resistor r=4900"), 2)
        for body, options in [(driven, dict(ref_ohm=1)), (deck, dict(half_ohm=-1)),
                              (deck, dict(ref_ohm=1, divider=True)), (deck, dict(ref_ohm=float("inf")))]:
            with self.assertRaises(ValueError):
                reference_load(body, **options)
        d = {k: [0.]*8 for k in ("VCLK:p", "VB0:p", "VB", "VP:p", "VN:p", "VIP", "VIN", "VS:p")}
        d.update({"time": list(range(8)), "SAMP": [0, 1.2]*4, "VCAL": [.32]*8, "REF": [.95]*8,
                  "VR:p": [-.001]*8})
        self.assertAlmostEqual(supply_power(d, half_from_ref=True)["all_sources_mW"], 1)
        with self.assertRaises(ValueError):
            supply_power(d)
        d.update({"VHALFEXT": [.5]*8, "VC:p": [-.001]*8})
        self.assertAlmostEqual(supply_power(d)["all_sources_mW"], 1.5)
        with self.assertRaises(ValueError):
            supply_power(d, half_from_ref=True)

    def test_fractional_physical_array(self):
        for k in (-7, -1, 0, 4, 7):
            cells = circuit(preset=k, unit_preset=True, front_end="recovery")
            dac = cells["DAC"].parts
            self.assertNotIn("VCAL", cells["ADC"].ports)
            self.assertIn(f"K = {k:+d}", preset_label(cells))
            self.assertEqual([dac[n][2][-1] for n in ("C2", "C1", "CTRIM", "CFIX")], [4, 2, 1, 1])
            self.assertEqual(dac["CB1"][2], dac["CB2"][2])
            self.assertEqual(dac["MIP3"][1][0], "BT")
            self.assertEqual(dac["MIN3"][1][0], "BT")
            self.assertEqual(dac["MP3"][1][2], "REF")
            self.assertEqual([dac["XTR"+str(i)][1][1] for i in (3, 1, 2)], ["K1B", "K2B", "K3B"])
        for invalid in ({}, dict(preset=1, half_preset=True)):
            with self.assertRaises(ValueError):
                circuit(unit_preset=True, **invalid)
        _, plan = sources("demo", preset=-4, unit_preset=True, statistical=True, front_end="recovery")
        self.assertIn("CTRIM", plan["LIU10_DAC"]["devices"])
        bench = "".join(f"{src} ({net} 0) vsource dc=0\n" for src, net in
                        zip(("VS", "VR", "VCLK", "VP", "VN"), ("VDD", "REF", "SAMP", "VIP", "VIN")))
        self.assertNotIn("XADC.XCDN.BT", experiment(bench, codes=[384]))
        for model in ("mim2", "mim2_ckt"):
            deck = experiment(f"    CTRIM (TL BT) {model} wr=8u lr=8u mr=1\n"+bench, codes=[384])
            for side in "PN":
                for net in ("BT", "T3"):
                    self.assertEqual(deck.count(f"XADC.XCD{side}.{net} "), 1)

    def test_unit_reference_frozen_before_supply_and_history_changes(self):
        with (CASE/"liu-unit.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 360)
        self.assertEqual({(x["complete"], x["match"], x["plate_flags"]) for x in rows}, {("1", "1", "0")})
        for seed, k, expected in [(26033, -4, [1, 22]), (26041, -1, [22, 24])]:
            chip = [x for x in rows if int(x["seed"]) == seed]
            fit = [dict(input=int(x["code"]), word=int(x["word"]), complete=True,
                        offset_lsb=float(x["offset_LSB"]), decision_match=True, plate_flags=[])
                   for x in chip if x["phase"] == "fit"]
            self.assertEqual([x["input"] for x in fit], list(PILOT)*2)
            self.assertEqual(estimate_preset(fit, half=True)["preset"], k)
            ref = estimate_reference(fit, 1.008)["reference_V"]
            self.assertEqual(ref, 1.009)
            groups = {}
            for x in chip:
                phase = x["phase"]
                self.assertEqual(float(x["reference_V"]), 1.008 if phase == "fit" else ref)
                self.assertEqual(int(x["k"]), 0 if phase in ("fit", "neutral") else k)
                if phase == "fit":
                    continue
                self.assertNotIn(int(x["code"]), PILOT)
                key = (phase, int(x["temp_C"]), float(x["supply_V"]), int(x["ref_ohm"]), int(x["each_output_fF"]))
                groups.setdefault(key, []).append(x)
            def correct(phase="frozen", temp=27, supply=1.2, r=5, load=5):
                group = groups.pop((phase, temp, supply, r, load))
                self.assertEqual([int(x["code"]) for x in group], list(CASES["calibrated"]["codes"]))
                return sum(x["code"] == x["word"] for x in group)
            self.assertEqual([correct("neutral"), correct()], expected)
            if seed == 26041:
                self.assertEqual([correct(temp=0), correct(temp=85), correct(supply=1.14), correct(supply=1.26)],
                                 [24, 23, 24, 23])
                self.assertEqual((correct(r=25), correct(load=20)), (15, 24))
            history = groups.pop(("history", 27, 1.2, 5, 5))
            self.assertFalse(groups)
            self.assertEqual([int(x["code"]) for x in history[:16]],
                             [i for c in (511, 512, 384, 639) for i in (0, c, 1023, c)])
            if seed == 26041:
                self.assertEqual([history[j]["word"] for j in (9, 11)], ["383", "384"])
            extra = history[16:]
            self.assertEqual(len(extra), 12)
            self.assertTrue(all(x["word"] == x["code"] for x in extra))
            self.assertFalse(set(int(x["code"]) for x in extra) & set(CASES["calibrated"]["codes"]))

    def test_separate_training_replays_both_signed_precharge_settings(self):
        with (CASE/"liu-fractional.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 184)
        for draw, k, expected in [(2, -1, (17, 24)), (6, 2, (2, 22))]:
            def stage(name):
                return [x for x in rows if int(x["draw"]) == draw and x["stage"] == name]
            frames = [dict(input=int(x["code"]), word=int(x["word"]), complete=int(x["complete"]),
                           offset_lsb=float(x["offset_LSB"]), decision_match=True, plate_flags=[])
                      for x in stage("fit")]
            self.assertEqual(estimate_preset(frames, half=True)["preset"], k)
            ref = estimate_reference(frames, 1.008)["reference_V"]
            for label, strap, count in zip(("neutral", "frozen"), (0, k), expected):
                group = stage(label)
                self.assertEqual(tuple(int(x["code"]) for x in group), tuple(CASES["calibrated"]["codes"]))
                self.assertEqual({(float(x["ref_V"]), float(x["vc_V"]), int(x["preset"])) for x in group},
                                 {(ref, ref/2, strap)})
                self.assertEqual(sum(x["word"] == x["code"] and int(x["complete"]) for x in group), count)

    def test_measured_source_drops_keep_the_original_code_errors(self):
        with (CASE/"liu-source.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        for ohms, total, lead in ((0, 14, 23.33), (25, 27, -30.90), (100, 134, -187.31)):
            frames = [dict(complete=True, input=int(x["code"]), word=int(x["word"]))
                      for x in rows if int(x["ohm"]) == ohms]
            self.assertEqual(len(frames), 32)
            self.assertEqual(sum(abs(x["word"]-x["input"]) for x in frames), total)
            fit = fit_words(frames, "high")
            self.assertAlmostEqual(fit["lead_ps"], lead, places=2)
            self.assertLess(fit["residual_rms_lsb"], .36)
            with self.assertRaises(ValueError):
                fit_words(frames[1:], "high")
            frames[0]["complete"] = False
            with self.assertRaises(ValueError):
                fit_words(frames, "high")

    def test_half_step_moves_only_the_preset_source_and_includes_its_supply(self):
        with self.assertRaises(ValueError):
            circuit(half_preset=True)
        kw = dict(preset=-1, front_end="recovery", cross_keep="timed")
        a, b = circuit(**kw), circuit(**kw, half_preset=True)
        for name, original in a["DAC"].parts.items():
            revised = b["DAC"].parts[name]
            if name in {"MIN1", "MIN2", "MIN3"}:
                self.assertEqual(revised[1], (*original[1][:2], "VCAL", "VSS"))
                self.assertEqual(revised[2], original[2])
            else:
                self.assertEqual(original, revised)
        code, pages = sources("practice", **kw, half_preset=True, statistical=True)
        self.assertIn("-0.5 LSB nominal", code)
        self.assertEqual(pages[TB]["devices"]["VC"]["parameters"]["vdc"], "0.5")
        self.assertEqual(pages[TOP]["devices"]["XCDN"]["terms"]["VCAL"], "VCAL")
        self.assertEqual(pages[TOP]["devices"]["XCDN"]["terms"]["K1B"], "VSS")
        si = "".join(f"{src} ({node} 0) vsource dc=0\n" for src, node in
                     zip(("VS", "VR", "VCLK", "VP", "VN", "VC"), ("VDD", "REF", "SAMP", "VIP", "VIN", "VCAL")))
        text = experiment(si, codes=[512], ref=1.009)
        self.assertIn("VC (VCAL 0) vsource dc=0.5045", text)
        self.assertIn("save VCAL VC:p", text)
        d = {key: [0.]*8 for key in ("VCLK:p", "VB0:p", "VB", "VP:p", "VN:p", "VIP", "VIN", "VS:p", "VR:p")}
        d.update({"time": list(range(8)), "SAMP": [0, 1.2]*4, "VCAL": [.5]*8, "VC:p": [-.001]*8})
        self.assertAlmostEqual(supply_power(d)["all_sources_mW"], .5)
        with self.assertRaises(ValueError):
            supply_power(d, ref=1.1)

    def test_recovery_records_freeze_one_reference_and_keep_the_fixed_control(self):
        with (CASE/"liu-recovery.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 336)
        expected = {"previous": CASES["calibrated"]["codes"], "new": CASES["transitions"]["codes"]}
        self.assertFalse(set(PILOT) & set(expected["new"]))
        self.assertFalse(set(expected["previous"]) & set(expected["new"]))
        for corner, common in (("ss0", 24), ("tt", 21), ("ff85", 13)):
            def stage(name):
                return [x for x in rows if x["corner"] == corner and x["stage"] == name]
            train = [dict(input=int(x["code"]), word=int(x["word"]), complete=int(x["complete"]),
                          offset_lsb=float(x["offset_LSB"]), decision_match=True, plate_flags=[])
                     for x in stage("fit")]
            ref = estimate_reference(train, 1.008)["reference_V"]
            self.assertEqual({float(x["ref_V"]) for x in stage("fit")}, {1.008})
            for name, sequence in expected.items():
                group = stage(name)
                self.assertEqual(tuple(int(x["code"]) for x in group), tuple(sequence))
                self.assertEqual({float(x["ref_V"]) for x in group}, {ref})
                self.assertTrue(all(x["word"] == x["code"] and int(x["complete"]) for x in group))
            fixed = stage("common_ref" if ref != 1.008 else "previous")
            self.assertEqual({float(x["ref_V"]) for x in fixed}, {1.008})
            self.assertEqual(sum(x["code"] == x["word"] for x in fixed), common)

    def test_injected_cross_coupling_has_the_expected_sign_and_scale(self):
        with (CASE/"liu-hold.csv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 45)
        for i in range(0, len(rows), 3):
            group = rows[i:i+3]
            self.assertEqual([float(x["delta_in_mV"]) for x in group], [0, 200, -200])
            self.assertEqual(len({(x["case"], x["corner"], x["center"]) for x in group}), 1)
            odd = (float(group[1]["delta_out_uV"])-float(group[2]["delta_out_uV"]))/2
            if group[0]["case"] == "hold-F0X2":
                self.assertTrue(-195 < odd < -192)
            else:
                self.assertLess(abs(odd), 1.)

    def test_source_impedance_is_at_the_true_input_and_retains_source_current_probes(self):
        deck = "subckt LIU10_ADC CLK VIN \\\n  OUT VIP\nends LIU10_ADC\n"
        deck += "XADC (CLK VIN D VIP) \\\n  LIU10_ADC\nopt options temp=27\nsave VIP VIN VP:p VN:p\n"
        revised = source_resistance(deck, 25)
        self.assertIn("XADC (CLK PADN D PADP)", revised)
        self.assertIn("RSP (VIP PADP) resistor r=25", revised)
        self.assertIn("save PADP PADN VIP VIN VP:p VN:p", revised)
        for bad in (revised, deck.replace("VIN D VIP", "VIP D VIN"), deck.replace("XADC", "XOTHER")):
            with self.assertRaises(ValueError):
                source_resistance(bad, 25)
        for ohms in (0, -2, math.inf, True):
            with self.assertRaises(ValueError):
                source_resistance(deck, ohms)

    def test_held_plates_can_dominate_the_one_being_switched(self):
        tree = capacitive_tree("top", {"a": ("top", 2), "b": ("top", 1), "f": ("top", 1)}, [])
        actual = {"f": 0., "b": .03, "a": .994}
        r = plate_residue(tree["weights"], actual, dict(a=1., b=0., f=0.))
        self.assertAlmostEqual(r["projected_V"], .0045)
        self.assertAlmostEqual(r["contributions_V"]["a"], -.003)
        for bad in ({"a": 1}, dict(a=1, b=.25, f=0), dict(a=1, b=-1, f=1), dict(a=1, b=math.nan, f=0)):
            with self.assertRaises(ValueError):
                plate_residue(bad, actual, actual)

    def test_matched_paths_use_pin_locations_and_polarity_instead_of_names(self):
        def channel(x, y, source, sink, control="sample"):
            return [((x, y), "left", source), ((x+7, y), "right", sink), ((x+3, y+2), "up", control)]
        branches = {"a": channel(-2, 1, "cold", "out2"), "z": channel(4, -4, "hot", "out1")}
        placed = mirrored_pair(branches, "hot", (8, 7), 2)
        self.assertEqual(placed, {"a": (7, 3, "R0"), "z": (1, 6, "MX")})
        for bad in (channel(-2, 1, "hot", "out2"), channel(-2, 1, "cold", "out1"),
                    channel(-2, 1, "cold", "out2", "other")):
            with self.assertRaises(ValueError):
                mirrored_pair(dict(branches, a=bad), "hot", (8, 7), 2)

    def test_switch_only_and_recovery_preserve_the_weights_and_all_discharge_paths(self):
        options = dict(compact=True, cross_keep="timed")
        a, b, c = [circuit(**options, front_end=mode) for mode in ("coupled", "switch", "recovery")]
        self.assertEqual(set(a["TRACK"].parts)-set(b["TRACK"].parts), {"CFP", "CFN", "CXP", "CXN"})
        for name in a:
            if name != "TRACK":
                self.assertEqual(a[name].parts, b[name].parts)
            if name != "DAC":
                self.assertEqual(b[name].parts, c[name].parts)
        self.assertEqual({n for n, d in b["DAC"].parts.items() if c["DAC"].parts[n] != d}, {"MP6", "MP7", "MP8"})
        for i in range(6, 9):
            kind, ports, new = c["DAC"].parts[f"MP{i}"]
            self.assertEqual((kind, ports), a["DAC"].parts[f"MP{i}"][:2])
            self.assertEqual(new, (12*2**(i-6), .18, 3*2**(i-6)))
        for opt in (options, dict(preset=-3, statistical=True, cross_keep="timed")):
            code, views = sources("practice", **opt, front_end="recovery")
            self.assertEqual(views["LIU10_TRACK"]["devices"]["XSWN"]["orient"], "MX")
            self.assertIn("P   12 x 4 um", code)
            self.assertFalse(any(d["lib"] == "analogLib" for k, v in views.items() if k != TB
                                 for d in v["devices"].values()))
            self.assertEqual(sum(d["cell"] == "cap" for d in views[TB]["devices"].values()), 11)
        with self.assertRaises(ValueError):
            circuit(front_end="switch")

    def test_paired_fit_distinguishes_gain_from_offset(self):
        samples = [(x, 1.005*x-.4) for x in (10, 12, -12, -10)]
        r = paired_transfer(samples)
        self.assertAlmostEqual(r["gain"], 1.005)
        self.assertAlmostEqual(r["offset"], -.4)
        for bad in (samples[:-1], samples*2, samples+[(0., 0.)], [(1., math.inf)]):
            with self.assertRaises(ValueError):
                paired_transfer(bad)
        self.assertFalse(set(PILOT).intersection(CASES["calibrated"]["codes"]))
        q = CASES["paired-quarter"]
        frames = [dict(input=k, word=k, offset_lsb=o, complete=True, decision_match=True, plate_flags=[])
                  for k, o in zip(q["codes"], q["offsets"])]
        self.assertEqual(estimate_reference(frames, 1.008)["reference_V"], 1.008)
        for broken in (dict(complete=False), dict(word=0), dict(plate_flags=[8]), dict(offset_lsb=-.25)):
            self.assertIsNone(estimate_reference([dict(frames[0], **broken)]+frames[1:], 1.008))

    def test_sub_code_offset_stays_inside_its_bin_and_keeps_common_mode(self):
        si = "".join(f"{src} ({node} 0) vsource dc=0\n" for src, node in
                     zip(("VS", "VR", "VCLK", "VP", "VN"), ("VDD", "REF", "SAMP", "VIP", "VIN")))
        text = experiment(si, codes=[512], offsets=[.25])
        self.assertIn("1.5n 0.600732421875", text)
        self.assertIn("1.5n 0.599267578125", text)
        for bad in ([], [0, .1], [.5], [math.nan], [True]):
            with self.assertRaises(ValueError):
                experiment(si, codes=[512], offsets=bad)

    def test_discrete_mirror_groups_keep_unit_alternatives_and_expansion(self):
        options = matched_units(5.27, [1, 4], [(1, 1), (2, 2), (2, 3), (3, 2), (4, 2)])
        self.assertEqual([(o["unit_um"], o["nf"]) for o in options], [(4, 2), (6, 3), (6, 2)])
        self.assertEqual(options[-1]["branch_um"], [6, 24])
        self.assertEqual(options[-1]["total_um"], 30)
        self.assertEqual(len(matched_units(.3, [1, 1], [(.1, 3), (.3, 1), (.2, 2)])), 2)
        with self.assertRaises(ValueError):
            matched_units(2, [1, 0], [(1, 2)])

    def test_differential_feedthrough_keeps_loading_and_signed_residual(self):
        pair = feedthrough_budget(1990, 5, 5, 1., .0005)
        self.assertEqual(pair, dict(total_fF=2000, differential_V=0., allowed_imbalance_fF=1.))
        self.assertAlmostEqual(feedthrough_budget(1990, 4, 6, 1., .0005)["differential_V"], -.001)
        with self.assertRaises(ValueError):
            feedthrough_budget(1990, 4, 6, 0., .0005)

    def test_fine_storage_keeps_coarse_path_and_uses_peer_gate(self):
        candidate = circuit(dual=True, cross_keep=True)
        ref = circuit(dual=True)
        for name in ("CMP", "BOOT", "TRACK", "DAC", "STORE", "TAP", "INV4"):
            self.assertEqual(candidate[name].parts, ref[name].parts)
        for b in BITS:
            master, nets, _ = candidate["SAR"].parts[f"XB{b}"]
            self.assertEqual(master, "TAP" if b > 3 else "FINE" if b else "LSB")
            self.assertEqual(nets, ref["SAR"].parts[f"XB{b}"][1])
        self.assertEqual(candidate["XHOLD"].parts["MKP"][1][1], "PEER")
        for k in ("FINE", "LSB"):
            self.assertEqual(candidate[k].parts["XP"][1][3:5], ("NB", "PB"))
            self.assertEqual(candidate[k].parts["XN"][1][3:5], ("PB", "NB"))
        self.assertNotIn("XGP", candidate["LSB"].parts)
        with self.assertRaises(ValueError):
            circuit(cross_keep=True)

    def test_timed_capture_only_strengthens_the_last_acknowledgement(self):
        a = circuit(compact=True, cross_keep="low")
        b = circuit(compact=True, cross_keep="timed")
        self.assertEqual({k for k in a if a[k].parts != b[k].parts}, {"CMP", "LSB"})
        for key in ("M3", "M4"):
            self.assertEqual(b["CMP"].parts[key][:2], a["CMP"].parts[key][:2])
            self.assertEqual(b["CMP"].parts[key][2], (4, .18, 2))
        self.assertEqual(b["LSB"].parts["XMON"][0], "LAST")
        self.assertEqual(b["LAST"].parts["MPA"][2], (4, .18, 1))
        self.assertEqual(b["LAST"].parts["MNB"], b["NAND"].parts["MNB"])

    def test_slow_corner_timeouts_keep_only_observed_phases(self):
        # SS 0 C, code 512, 20 ps strobes. Events relative to SAMP rising.
        def timing(clocks, valid, steps):
            marks = [[i] for i in steps] + [[] for _ in range(10-len(steps))]
            ns = [i/1000 for i in range(19721)]
            return phase_times(ns, 0, 19720, clocks, valid, marks)

        base = timing([4220, 9000, 10140, 11280, 12400, 13560, 14720, 15880, 17060, 18260],
                      [8280, 9420, 10560, 11700, 12860, 14020, 15200, 16380, 17580, 18800],
                      [8460, 9860, 10820, 11980, 13120, 14280, 15460, 16640, 17840, 19020])
        self.assertEqual(base["first_clock"]+sum(map(sum, [base["compare"], base["write"], base["restart"]])), 19020)
        clk = [4220, 9880, 11080, 12260, 13460, 14660, 15880, 17120, 18360, 19640]
        valid = [9160, 10340, 11540, 12740, 13960, 15180, 16420, 17660, 18940]
        steps = [9340, 10780, 11800, 13000, 14220, 15440, 16680, 17940, 19200]
        slow = timing(clk, valid, steps)
        self.assertEqual((slow["bit"], slow["waiting_for"], slow["elapsed"]), (0, "VALID", 80))
        self.assertEqual(sum(slow["compare"])-sum(base["compare"][:9]), 1280)
        self.assertEqual(sum(slow["write"]), sum(base["write"][:9]))
        self.assertEqual(timing(clk[:-1], valid, steps)["waiting_for"], "CLKC")
        self.assertEqual(timing(clk, valid, steps[:-1])["ambiguous_at"], 1)
        self.assertEqual(timing(clk, valid, [valid[0], *steps[1:]])["ambiguous_at"], 9)

    def test_overlap_windows_agree_with_saved_words_and_plate_flags(self):
        with (CASE/"liu-overlap.csv").open(encoding="ascii") as f:
            rows = list(csv.DictReader(f))
        with (CASE/"liu-tones.csv").open(encoding="ascii") as f:
            tones = list(csv.DictReader(f))
        with (CASE/"liu-ramps.csv").open(encoding="ascii") as f:
            ramps = list(csv.DictReader(f))
        seen = set()
        for r in rows:
            key, frame, bit = r["record"], int(r["frame"]), int(r["bit"])
            self.assertNotIn((key, frame), seen)
            seen.add((key, frame))
            words = tones if key in tones[0] else ramps
            self.assertEqual(words[frame][key], r["word"])
            self.assertEqual((int(r["word"]) >> bit) & 1, int(r["stored"]))
            self.assertGreaterEqual(float(r["valid_to_step_peak_min_V"]), .96)
            if bit == 0:
                self.assertEqual((r["switched_V"], r["held_V"], r["plate_flag"]), ("", "", "0"))
            else:
                self.assertLess(float(r["switched_V"]), .01)
                self.assertEqual(float(r["held_V"]) < .01, r["plate_flag"] == "1")
        self.assertEqual((len(rows), sum(int(r["plate_flag"]) for r in rows)), (19, 8))

    def test_differential_step_includes_the_rail_that_should_stay_high(self):
        self.assertEqual(differential_step(0, 1, 1)["missing_fraction"], 0)
        self.assertEqual(differential_step(0, 0, 1)["missing_fraction"], 1)
        self.assertEqual(differential_step(1, 0, 1)["missing_fraction"], 2)
        self.assertLess(differential_step(0, 1.01, 1)["missing_fraction"], 0)
        with self.assertRaises(ValueError):
            differential_step(0, 0, 0)

    def test_sine_uses_opposite_transient_amplitudes_and_retains_the_native_bench(self):
        for case in ("sine", "cal-high", "cal-long-low", "long-high"):
            settings = CASES[case]
            code, spec = sources("practice", compact=True, sine_bench=settings)
            tb = spec[TB]["devices"]
            self.assertEqual(tb["VN"]["cell"], "vsin")
            self.assertEqual(tb["VP"]["parameters"]["va"], "475m")
            self.assertEqual(tb["VN"]["parameters"]["va"], "-475m")
            self.assertEqual(tb["VP"]["parameters"]["freq"], tb["VN"]["parameters"]["freq"])
            self.assertEqual(float(tb["VR"]["parameters"]["vdc"]), settings.get("ref", 1.))
            self.assertIn("Check first frame", code)
            source = "VP (VIP 0) vsource dc=0.6 type=sine sinedc=0.6 ampl=475m\n"
            self.assertTrue(experiment(source, native_sine=True, **settings).startswith(source))
        with self.assertRaises(ValueError):
            experiment(source, native_sine=True)

    def test_preset_is_learned_without_the_validation_codes(self):
        train = CASES["cal-spread"]["codes"]
        self.assertTrue(set(train).isdisjoint(CASES["calibrated"]["codes"]))
        self.assertEqual(set(train), {1023-k for k in train})
        frames = [dict(complete=True, input=k, word=k-4) for k in train]
        self.assertEqual(estimate_preset(frames), dict(offset_lsb=-4, preset=4, clipped=False))
        self.assertTrue(estimate_preset(frames, 3)["clipped"])
        frames[0].update(word=0)
        self.assertIsNone(estimate_preset(frames))
        frames[0].update(complete=False, word=None)
        self.assertIsNone(estimate_preset(frames))

    def test_measure_overlap_even_when_the_final_data_is_clean(self):
        t = [0, 20e-12, 40e-12, 60e-12]
        a, b = [.01, 1.01, .21, .02], [.1, .98, 1., 1.19]
        self.assertEqual(rail_overlap(t, a, b, 0, 3, .96),
                         dict(peak_V=.98, at_s=t[1], both_active=True))
        self.assertFalse(rail_overlap(t, a, b, 2, 3, .96)["both_active"])
        with self.assertRaises(ValueError):
            rail_overlap(t, a[:-1], b, 0, 3, .96)

    def test_trace_to_a_sink_across_fanout(self):
        tree = {"Z": ("b", "run"), "L": ("start", "observe"), "Q": ("start", "b")}
        self.assertEqual(series_order(tree, "start", "run"), ["Q", "Z"])
        self.assertEqual(series_order(tree, "start", "observe"), ["L"])
        for extra in (("b", "run"), ("else", "run")):
            with self.assertRaises(ValueError):
                series_order(dict(tree, R=extra), "start", "run")
        with self.assertRaises(ValueError):
            series_order({"A": ("a", "b"), "B": ("b", "a")}, "x", "a")

    def test_preset_uses_physical_straps_without_moving_the_input_or_adding_caps(self):
        base = circuit(dual=True)
        for k in range(-7, 8):
            new = circuit(preset=k)
            self.assertEqual(preset_label(new), f"Plate preset  {k:+d} LSB")
            for child in ("CMP", "BOOT", "TRACK"):
                self.assertEqual(new[child].parts, base[child].parts)
            caps = lambda c: {n: p for n, p in c["DAC"].parts.items() if p[0] == "mim2"}
            self.assertEqual(caps(new), caps(base))
            self.assertEqual(new["SAR"].parts["XSTOP"][1][0], "START1")
            self.assertEqual(new["SAR"].parts["MEARLY"][1], ("S8", "WAITB", "S8", "VSS"))
            for inst, active in (("XCDP", k), ("XCDN", -k)):
                pins = dict(zip(new["DAC"].ports, new["ADC"].parts[inst][1]))
                for bit in (1, 2, 3):
                    self.assertEqual(pins[f"K{bit}B"], "VSS" if max(active, 0) & (1 << (bit-1)) else "VDD")
        for args in ({"preset": -8}, {"preset": True}, {"compact": True, "preset": 0}):
            with self.assertRaises(ValueError):
                circuit(**args)

    def test_statistical_masters_and_si_switches(self):
        code, views = sources("practice", dual=True, statistical=True)
        self.assertIn('"mim2_ckt"', code)
        for name in ("n18_ckt", "p18_ckt"):
            self.assertIn('"'+name+'"', code)
        cap = views["LIU10_DAC"]["devices"]["C2"]
        self.assertEqual(cap["cell"], "mim2_ckt")
        pins = [cap["terms"][k] for k in ("PLUS", "MINUS")]
        spec = {"tree": {"devices": {"C": cap}}}
        props = dict(wr="8u", lr="8u", mr="2", mismod_mim="1")
        cards("tree", {"C": (pins, "mim2_ckt", props)}, {}, spec)
        for key in ("mismod_mim", "mr", "wr"):
            with self.assertRaises(ValueError):
                cards("tree", {"C": (pins, "mim2_ckt", dict(props, **{key: "0"}))}, {}, spec)

    def test_mismatch_family_keeps_every_draw_and_analysis_setting(self):
        source = "save P N\ntran tran maxstep=20p stop=1u\n"
        self.assertTrue(mismatch_analysis(source, 2, 17).endswith("tran tran maxstep=20p stop=1u\n}\n"))
        with self.assertRaises(ValueError):
            mismatch_analysis(source+source, 2, 17)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root/"psf"
            p.mkdir()
            (p/"mc.mismatch.mcparam").write_text("index A B\n")
            (p/"mc.mismatch.mcdata").write_text("#1\n0 1\n#2\n1 0\n")
            for i in (1, 2):
                (p/f"mc-{i:03}_tran.tran.tran").write_text("trace")
            family, receipt = mismatch_traces(root, 2)
            self.assertEqual(set(family), {1, 2})
            self.assertEqual(receipt["distinct_draws"], 2)
            (p/"mc-1_tran.tran").write_text("duplicate")
            with self.assertRaises(ValueError):
                mismatch_traces(root, 2)

    def test_retest_requires_the_original_draw_and_the_same_model_parameters(self):
        source = "save A B\ntran tran maxstep=20p\n"
        self.assertIn("numruns=1 firstrun=2 seed=23", mismatch_analysis(source, 1, 23, first=2))
        with self.assertRaises(ValueError):
            mismatch_analysis(source, 2, 23, first=2)
        with tempfile.TemporaryDirectory() as tmp:
            root, other = Path(tmp)/"original", Path(tmp)/"retest"
            for f in (root, other):
                (f/"psf").mkdir(parents=True)
                (f/"psf/mc.mismatch.mcparam").write_text("NW PW\n")
                (f/"psf/mc-002_tran.tran").write_text("trace2")
                save_json(f/"sha.json", {"model": "same"})
            (root/"input.scs").write_text(mismatch_analysis(source, 2, 23))
            (root/"psf/mc-001_tran.tran").write_text("trace1")
            (root/"psf/mc.mismatch.mcdata").write_text("#1\n-1 2\n#2\n3 4\n")
            family, evidence = mismatch_traces(root, 2)
            save_json(root/"receipt.json", dict(evidence, runs=2, seed=23, deck=sha256(root/"input.scs"),
                      dependencies=sha256(root/"sha.json"), raw={str(i): sha256(v) for i,v in family.items()}))
            target = reference_draw(root, 2)
            data = other/"psf/mc.mismatch.mcdata"
            data.write_text("#2\n3.0 4\n")
            traces, result = mismatch_traces(other, 1, target)
            self.assertEqual(set(traces), {2})
            self.assertEqual(result["first_run"], 2)
            for bad in ("#1\n3 4\n", "#2\n3 4.1\n", "#2\n3 4 0\n"):
                data.write_text(bad)
                with self.assertRaises(ValueError):
                    mismatch_traces(other, 1, target)
            data.write_text("#2\n3 4\n")
            (other/"psf/mc.mismatch.mcparam").write_text("PW NW\n")
            with self.assertRaisesRegex(ValueError, "ordering changed"):
                mismatch_traces(other, 1, target)
            (root/"psf/mc.mismatch.mcdata").write_text("#1\n-1 2\n#2\n3 5\n")
            with self.assertRaises(ValueError):
                reference_draw(root, 2)

    def test_noise_readback_preserves_effective_lower_frequency(self):
        log = "    noisefmax = 10 GHz\n    noisefmin = 494.579 kHz\n    noiseseed = 3.761e+03\n"
        values = (3761, 100000, 10000000000)
        self.assertEqual(transient_noise(*values), "noisefmax=10G noisefmin=100k noiseseed=3761")
        result = noise_readback(log, *values)
        self.assertEqual(result["reported_Hz"], [494579, 1e10])
        self.assertEqual(result["requested_Hz"], [1e5, 1e10])
        for broken in (log+log, log.replace("3.761", "3.760"), log.replace("noisefmin", "absent")):
            with self.assertRaises(ValueError):
                noise_readback(broken, *values)
        with self.assertRaises(ValueError):
            transient_noise(3761, 10, 1)

    def test_local_capture_keeps_analog_and_uses_both_polarities(self):
        old, new = circuit(tuned=True), circuit(dual=True)
        for k in ("ADC", "CMP", "BOOT", "TRACK", "DAC", "TG"):
            self.assertEqual(old[k].parts, new[k].parts)
        self.assertEqual(new["SAR"].parts["XDP"][1][:2], ("ON", "BITIN"))
        self.assertEqual(new["SAR"].parts["XDN"][1][:2], ("OP", "DINN"))
        self.assertNotIn("DFF", new)
        self.assertNotIn("XGN", new["LSB"].parts)
        for name in ("TAP", "LSB"):
            self.assertEqual(new[name].parts["XT"][1][:4], ("NE", "ADV", "ARM", "READY"))
            self.assertEqual(new[name].parts["XMON"][1][:3], ("PB", "NB", "STEP"))
        script, spec = sources("test", dual=True)
        self.assertIn("LIU10_STORE", script)
        self.assertEqual(len(spec), 18)
        with self.assertRaises(ValueError):
            circuit(dual=True, tuned=True)

    def test_fold_a_shuffled_buffer_chain_by_actual_span(self):
        chain = {"u"+str(i): (str(i), str(i+1)) for i in range(7, -1, -1)}
        spans = {k: (4 if k == "u6" else 3) for k in chain}
        rows = series_rows(chain, "0", spans, 1, 14)
        self.assertEqual([len(row) for row in rows], [3, 3, 2])
        self.assertEqual(sum(rows, []), ["u"+str(i) for i in range(8)])
        with self.assertRaises(ValueError):
            series_rows(chain, "0", spans, 1, 3)

    def test_area_counts_repeated_masters_once_per_instance_and_m_once(self):
        defs = {"top": ([], {n: ([], "stage", {}) for n in ("A", "B")}),
                "stage": ([], {"M": ([], "n18", {}), "C": ([], "mim2", {})})}
        effective = {"stage": {"M": dict(w="6u", fw="2u", fingers="3", l="500n", m="2"),
                               "C": dict(w="5u", l="2u", m="3")}}
        self.assertEqual(device_budget(defs, effective, "top"),
                         dict(mos_instances=2, gate_area_um2=12, mos_width_um=24, mim_plate_area_um2=60))
        defs["stage"][1]["feed"] = (["IN", "HOLD"], "capacitor", {"c": "5f"})
        effective["stage"]["C"]["c"] = "18.607f"
        groups = device_budget(defs, effective, "top", details=True)["core_groups"]
        self.assertAlmostEqual(groups["stage/M"]["expanded_width_um"], 24.)
        self.assertEqual(groups["stage/M"]["units"], 4)
        self.assertAlmostEqual(groups["stage/C"]["expanded_fF"], 18.607*6)
        self.assertAlmostEqual(groups["stage/feed"]["ideal_fF"], 5.)
        self.assertEqual(groups["stage/feed"]["instances"], 2)
        effective["stage"]["M"]["w"] = "2u"
        with self.assertRaises(ValueError):
            device_budget(defs, effective, "top")

    def test_tuned_pair_changes_only_the_selected_gates(self):
        base, tuned = circuit(mim=True), circuit(tuned=True)
        changed = {(k, n) for k, cell in base.items() for n, v in cell.parts.items()
                   if v != tuned[k].parts[n]}
        self.assertEqual(changed, {("TG", "MP"), ("TG", "MN"), ("CMP", "M3"), ("CMP", "M4")})
        for k, n in changed:
            self.assertEqual(base[k].parts[n][:2], tuned[k].parts[n][:2])

    def test_full_record_fft_preserves_number_of_conversions(self):
        for tone in ("long-low", "long-high"):
            n, k = tone_plan(tone)
            self.assertEqual((n, math.gcd(n, k)), (32768, 1))
            data = [dict(complete=True, word=v) for v in tone_codes(tone)]
            self.assertEqual(len(data), 32769)
            self.assertAlmostEqual(spectrum(data, tone)["sndr_dB"], 61.54, places=2)
            data[-1]["complete"] = False
            self.assertFalse(spectrum(data, tone)["usable"])

    def test_compare_both_bottom_plates_at_the_actual_next_release(self):
        with (CASE/"liu-d3.csv").open(encoding="ascii") as f:
            data = list(csv.DictReader(f))
        for case, selected, held, missing in (("dual_high", "BN", "BP", .00237),
                                               ("noise_high", "BP", "BN", 4.00031)):
            window = [r for r in data if r["case"] == case]
            def values(name):
                return [float(r[name+"_V"]) for r in window]
            times = [int(r["relative_ps"])*1e-12 for r in window]
            clk, step = values("CLKC"), values("S3")
            start = times.index(0)
            mark, = [j for j in range(start+1, len(step)) if step[j-1] < .6 <= step[j]]
            next_eval, = [j for j in range(mark+1, len(clk)) if clk[j-1] >= .6 > clk[j]]
            overlap = rail_overlap(times, values("BITIN"), values("DINN"), start, mark, .96)
            self.assertEqual(overlap["both_active"], case == "noise_high")
            pair = differential_step(values(selected)[next_eval], values(held)[next_eval], 1.013)
            self.assertAlmostEqual(4*pair["missing_fraction"], missing, places=5)

    def test_fold_only_the_return_row_and_keep_every_terminal(self):
        for options in (dict(dual=True), dict(compact=True), dict(preset=0, statistical=True)):
            old, before = sources("smic18mmrf", legacy_drawing=True, **options)
            new, after = sources("smic18mmrf", **options)
            self.assertNotEqual(old, new)
            for name, sheet in after.items():
                self.assertEqual(sheet["pins"], before[name]["pins"])
                for k, row in sheet["devices"].items():
                    prior = before[name]["devices"][k]
                    for field in ("cell", "terms", "parameters"):
                        self.assertEqual(row.get(field), prior.get(field))
            chain = after["LIU10_SAR"]["devices"]
            self.assertEqual([chain["XB"+str(i)]["orient"] for i in BITS], ["R0"]*5+["MY"]*5)
            tap = after["LIU10_TAP"]["pins"]
            x = chain["XB5"]["xy"][0]+tap["STEP"]["xy"][0]
            self.assertEqual(x, chain["XB4"]["xy"][0]-tap["PREV"]["xy"][0])

    def test_folded_harmonics_distinct_from_nyquist_and_noise(self):
        # 5*13 folds to bin 1. A Nyquist cosine has twice the mean square of a sine.
        x = [15 + math.sin(2*math.pi*13*i/64) + .10*math.sin(2*math.pi*65*i/64)
             + .02*math.cos(2*math.pi*3*i/64) + .01*(-1)**i for i in range(64)]
        result = coherent_spectrum(x, 3200, 13)
        self.assertEqual(result["h2_to_h5_bins"], [26, 25, 12, 1])
        self.assertEqual(result["spur_bin"], 1)
        self.assertAlmostEqual(result["thd_dBc"], -20)
        self.assertAlmostEqual(result["sfdr_dB"], 20)
        self.assertAlmostEqual(result["snr_dB"], -10*math.log10(.02**2+2*.01**2))
        self.assertAlmostEqual(result["sndr_dB"], -10*math.log10(.10**2+.02**2+2*.01**2))
        self.assertIn("harmonic_error", coherent_spectrum(x, 3200, 16))
        with self.assertRaises(ValueError):
            coherent_spectrum([*x[:-1], float("nan")], 3200, 13)

    def test_saved_records_keep_all_frames_and_nominal_coverage(self):
        report = records()
        self.assertEqual(len(report), 11)
        high = report["noise_high"]
        self.assertEqual((high["first_max_frame"], high["max_abs_lsb"], high["samples"]), (15988, 4, 32768))
        self.assertAlmostEqual(high["sndr_dB"], 60.684606, places=5)
        self.assertAlmostEqual(high["snr_dB"], 60.7065, places=4)
        peak = peak_evidence(high)
        self.assertEqual((peak["target"], peak["word"], peak["write_ps"]), (871, 875, 140))
        self.assertGreater(min(peak["traces"]["noise_high"]["write_V"]), 0.96)
        self.assertLess(max(peak["traces"]["noise_high"]["plates_V"]), 0.01)
        self.assertGreater(peak["traces"]["dual_high"]["plates_V"][0], 1.0)
        with self.assertRaisesRegex(ValueError, "No matching D3"):
            peak_evidence(dict(high, first_max_frame=15989))
        with self.assertRaisesRegex(ValueError, "No matching D3"):
            peak_evidence(dict(high, first_max_word=874))
        before, after = report["preset_0"], report["preset_4"]
        self.assertEqual(before["unobserved_codes"], [])
        self.assertEqual(before["nominal_unobserved_codes"], [1020, 1021, 1022, 1023])
        self.assertEqual(after["nominal_unobserved_codes"], [])
        self.assertEqual(before["first_transition_lsb"]-after["first_transition_lsb"], 4)
        self.assertEqual(before["max_dnl"], after["max_dnl"])
        rows = [line.split() for line in record_table(report).splitlines() if line]
        self.assertIn(["noise_high", "32768", "60.68", "83.92", "4", "15988"], rows)
        self.assertEqual(sum(row[1] == "8256" for row in rows), 5)
        self.assertEqual(sum(row[1] == "32768" for row in rows), 6)
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp)/"words.csv"
            for rows in ("0,16\n", "0,16\n0,16\n", "0,16\n2,32\n", "0,16\n1,1024\n"):
                table.write_text("frame,a\n"+rows, encoding="ascii")
                with self.assertRaises(ValueError):
                    read_words(table, ["a"], 2)

    def test_density_fit_keeps_guards_width_and_nonmonotonicity(self):
        rows = [dict(word=min(1023, max(0, i//RAMP_STEPS-GUARD_CODES)), complete=True)
                for i in range(RAMP_COUNT)]
        r = ramp_linearity(rows)
        self.assertEqual((r["min_dnl"], r["max_inl"], r["gain_error_percent"]), (0, 0, 0))
        n = (GUARD_CODES+8)*RAMP_STEPS
        self.assertAlmostEqual(ramp_position(6.025+20*n), 8+.5/RAMP_STEPS)
        rows[n]["word"] -= 1
        r = ramp_linearity(rows)
        self.assertAlmostEqual(r["min_dnl"], -1/RAMP_STEPS)
        self.assertAlmostEqual(r["max_inl"], 1/RAMP_STEPS)
        rows[n]["word"] -= 1
        self.assertFalse(ramp_linearity(rows)["usable"])
        rows[n]["complete"] = False
        self.assertEqual(ramp_linearity(rows)["reason"], "incomplete ramp")

    def test_timing_variants_keep_endpoints(self):
        default, early, split = circuit(), circuit(latch=True), circuit(mim=True)
        for key in default:
            self.assertEqual(default[key].ports, early[key].ports)
        for cs in (early, split):
            self.assertEqual(default["ADC"].ports, cs["ADC"].ports)
            self.assertEqual(cs["SAR"].parts["XB0"], default["SAR"].parts["XB0"])
            self.assertNotIn("CWAIT", cs["BIT"].parts)
            self.assertEqual(cs["BIT"].parts["XIM"][1][:4], ("SB", "STEP", "DATA", "AM"))
            self.assertEqual(cs["BIT"].parts["XFM"][1][:4], ("STEP", "SB", "Q", "AM"))
        self.assertNotIn("CACK", split["SAR"].parts)
        self.assertEqual(split["SAR"].parts["MACK"][1], ("VSS", "WAITB", "VSS", "VSS"))
        with self.assertRaises(ValueError):
            circuit(latch=True, mim=True)

    def test_decision_order_follows_nets(self):
        cs = circuit(mim=True)
        sar = cs["SAR"]
        names = {n: "Q"+str(100-i) for i, n in enumerate(sar.parts)}
        sar.parts = {names[k]: v for k, v in reversed(list(sar.parts.items()))}
        self.assertEqual(decision_columns(sar, cs),
                         [(names["XS"+str(b)], names["XB"+str(b)]) for b in BITS])
        sar.parts["EXTRA"] = sar.parts[names["XB1"]]
        with self.assertRaises(ValueError):
            decision_columns(sar, cs)
        del sar.parts["EXTRA"], sar.parts[names["XB1"]]
        with self.assertRaises(ValueError):
            decision_columns(sar, cs)

    def test_non_sar_chain_and_differential_port_order(self):
        self.assertEqual(series_order({"amp": ("IF", "OUT"), "mixer": ("RF", "IF")}, "RF"),
                         ["mixer", "amp"])
        for tail in (("RF", "LO"), ("IF", "RF"), ("LO", "IF"), ("LO", "C")):
            with self.assertRaises(ValueError):
                series_order({"a": ("RF", "IF"), "b": tail}, "RF")
        anchor = facing_origin((3, 5), "right", {"xy": (1, 2), "side": "left"}, 2)
        self.assertEqual(anchor, (4, 3))
        tx = {"A": ((3, 1), "right", "plus"), "B": ((3, 3), "right", "minus")}
        rx = {"X": ((5, 3), "left", "minus"), "Y": ((5, 1), "left", "plus")}
        self.assertEqual(facing_bank(tx, rx, "right"), [("A", "Y", (4, 1)), ("B", "X", (4, 3))])
        rx["X"] = ((5, 2), "left", "minus")
        with self.assertRaises(ValueError):
            facing_bank(tx, rx, "right")

    def test_bridge_reduction_includes_fixed_and_parallel_units(self):
        instances = {"A": (("TP", "B"), "mim2", {}), "X": (("TP", "L"), "mim2", {}),
                     "F": (("L", "REF"), "mim2", {})}
        cdf = {name: dict(c="10f", w="2u", l="3u", m="2" if name == "A" else "1")
               for name in instances}
        result = array_budget(instances, cdf)
        self.assertAlmostEqual(result["plate_area_um2"], 24.)
        self.assertAlmostEqual(result["input_fF"], 25.)
        self.assertAlmostEqual(result["weights"]["F"], .2)
        self.assertAlmostEqual(sum(result["weights"].values()), 1)
        for links in ([], [("U", "V", 1), ("V", "U", 1)], [("U", "V", -1)]):
            with self.assertRaises(ValueError):
                capacitive_tree("U", {"a": ("U", 1), "b": ("V", 1)}, links)

    def test_mim_precharge_and_area_consistency(self):
        _, plan = sources("testpdk", mim=True)
        dac = plan["LIU10_DAC"]["devices"]
        for i, b, n in ((1, 5, "TM"), (2, 2, "TL")):
            self.assertEqual(dac["MR"+str(i)]["terms"]["D"], n)
            self.assertEqual(dac["C"+str(b)]["terms"]["PLUS"], n)
            self.assertEqual(dac["CB"+str(i)]["terms"]["MINUS"], n)
        self.assertEqual(sum(int(d["parameters"]["m"]) for d in dac.values() if d["cell"] == "mim2"), 28)
        self.assertEqual(plan[TOP]["devices"]["XCDN"]["terms"]["SAMP"], "SAMP")

    def test_margin_counts_the_last_entry_and_keeps_unsettled(self):
        def sample(trace):
            return sampled_margin(range(6), trace, 0, 1, 0, 3, 5, 1)
        self.assertEqual(sample([2, 0, 0, 0, 0, 0]), 2)
        self.assertEqual(sample([2, 0, 2, 2, 0, 0]), -1)
        self.assertIsNone(sample([2, 0, 0, 0, 0, 2]))
        with self.assertRaises(ValueError):
            sampled_margin(range(6), [0]*6, 0, 1, 0, 5, 5, 1)

    def test_high_tone_retains_all_phases_and_misses(self):
        n, k = tone_plan("high")
        self.assertEqual(math.gcd(n, k), 1)
        rows = [dict(complete=True, word=v) for v in tone_codes("high")]
        result = spectrum(rows, "high")
        self.assertEqual(result["samples"], n)
        self.assertAlmostEqual(result["frequency_Hz"], 50e6*k/n)
        self.assertTrue(60 < result["sndr_dB"] < 64)
        rows[9]["complete"] = False
        self.assertFalse(spectrum(rows, "high")["usable"])

    def test_source_balance_accounts_for_signed_input_work(self):
        d = {"time": list(range(6)), "SAMP": [0, 1, 0, 1, 0, 1]}
        for name in ("VIP", "VIN", "VB"):
            d[name] = [.5]*6
        for source in ("VR", "VS", "VCLK", "VP", "VB0", "VN"):
            d[source+":p"] = [.001 if source == "VN" else -.001]*6
        r = supply_power(d, 1.2, 1.013)
        self.assertAlmostEqual(r["all_sources_mW"], 1.2+1.013+.5+.5)
        self.assertLess(r["VN_mW"], 0)

    def test_charge_and_energy(self):
        report = ideal()
        self.assertEqual(report["centres"], 1024)
        self.assertEqual(report["mean_Cu_Vref2"], 255.5)
        self.assertAlmostEqual(report["final_cm_V"], .6-511/1024)
        trace = report["example_725"]
        self.assertEqual([x["weight"] for x in trace], [*WEIGHTS, 0])
        self.assertEqual([x["decision"] for x in trace], list(map(int, "1011010101")))
        self.assertIsNone(trace[-1]["discharge"])
        self.assertFalse(set(CENTRES) & set(HOLDOUT))

    def test_complementary_inputs(self):
        for k in range(512):
            v = (k+.5)/512-1
            pos, neg = decide(v), decide(-v)
            self.assertEqual(pos[0]+neg[0], 1023)
            self.assertEqual(pos[1:], neg[1:])

    def test_only_delays_change(self):
        a, b = circuit(True), circuit()
        changed = {(key, i) for key, v in a.items() for i, d in v.parts.items() if d != b[key].parts[i]}
        self.assertEqual(changed, {("BIT", "CWAIT"), ("SAR", "CACK")})
        self.assertEqual(sum(v[2][0] for k, v in b["DAC"].parts.items() if k.startswith("C")), 512*4.8)
        self.assertEqual(b["SAR"].parts["XB0"][0], "DFF")

    def test_mirrored_anchors(self):
        _, spec = sources("testpdk")
        adc = spec[TOP]["devices"]
        self.assertEqual(adc["XCDN"]["orient"], "MX")
        self.assertEqual(sides(spec["LIU10_DAC"]["pins"], "MX")["G1"], "up")
        self.assertEqual(sides(spec["LIU10_TG"]["pins"], "MY")["Y"], "left")
        self.assertEqual(adc["XCDN"]["terms"]["TP"], "TN")
        self.assertEqual(adc["XCDP"]["terms"]["TP"], "TP")

    def test_extra_load_stays_in_controller(self):
        normal, changed = circuit(), circuit(staged=True)
        self.assertEqual([k for k in normal if normal[k].parts != changed[k].parts], ["SAR"])
        _, spec = sources("testpdk", staged=True)
        ctrl = spec["LIU10_SAR"]["devices"]
        self.assertEqual(ctrl["XLOAD"]["terms"]["EB"], "S7")
        self.assertEqual(ctrl["XLOAD"]["terms"]["EN"], ctrl["XEARLY"]["terms"]["Y"])
        self.assertEqual(ctrl["XLOAD"]["terms"]["Y"], ctrl["CEARLY"]["terms"]["PLUS"])
        self.assertEqual(ctrl["XLOAD"]["terms"]["A"], ctrl["CACK"]["terms"]["PLUS"])
        with self.assertRaises(ValueError):
            circuit(baseline=True, staged=True)

    def test_draft_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/"oa"
            info = build(folder, "testpdk", False, None)
            self.assertEqual(len(info["cells"]), 14)
            self.assertIn(TB, info["cells"])
            self.assertIn(LIB, (folder/"open.il").read_text())
            self.assertFalse((folder/LIB).exists())
            with self.assertRaises(FileExistsError):
                build(folder, "testpdk", True, None)

    def test_si_order_and_miswire(self):
        defs = {"CHILD": (["N", "P"], {})}
        child = dict(lib=LIB, cell="CHILD", terms={"P": "INP", "N": "INN"}, parameters={})
        spec = {TOP: {"devices": {"X": child}}}
        cards(TOP, {"X": (["INN", "INP"], "CHILD", {})}, defs, spec)
        with self.assertRaises(ValueError):
            cards(TOP, {"X": (["INP", "INN"], "CHILD", {})}, defs, spec)

    def test_anchor_and_opposite_transient_drive(self):
        si = "subckt AUX A B\n    VP (A B) vsource dc=1\nends AUX\n"
        si += "".join(n+" (X 0) vsource dc=0\n" for n in ("VP", "VN", "VS", "VR", "VCLK"))
        self.assertTrue(experiment(si).startswith(si))
        wave = experiment(si, sine=True)
        self.assertIn("ampl=-0.475", wave)
        self.assertIn("ampl=0.475", wave)
        self.assertIn("    VP (A B) vsource dc=1", wave)
        with self.assertRaises(ValueError):
            experiment(si, ref=1.011)
        with self.assertRaises(ValueError):
            experiment(si+"VP (X 0) vsource dc=0\n", CENTRES)

    def test_psf_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp)/"sweep"
            f.write_text('VALUE\n"time" 0\n"x" 0\n"time" 1\nEND\n')
            with self.assertRaises(ValueError):
                read_psf(f)

    def test_done_cannot_replace_missing_decision(self):
        ticks = range(1097)
        d = {"time": [i*2e-11 for i in ticks], "VIP": [.80849609375]*len(ticks),
             "VIN": [.39150390625]*len(ticks), "SAMP": [1.2*(102 <= i < 302) for i in ticks],
             "XADC.VALID": [0]*len(ticks), "XADC.OP": [0]*len(ticks), "XADC.ON": [0]*len(ticks),
             "XADC.XIN.XSWP.GATE": [1]*len(ticks)}
        for j, b in enumerate(BITS):
            edge, bit = 350+65*j, (725 >> b) & 1
            d["XADC.VALID"][edge] = 1.2
            d["XADC.OP"][edge] = 1.2*bit
            d["XADC.ON"][edge] = 1.2*(1-bit)
            d["D"+str(b)] = [1.2*bit*(i > edge+10) for i in ticks]
            d["XADC.XSAR.S"+str(b) if b else "DONE"] = [1.2*(i > edge+5) for i in ticks]
            for side in "PN":
                d["XADC.XCD"+side+".B"+str(b)] = [
                    0 if i > edge+20 and (side == "P") == bit else 1 for i in ticks]
        self.assertTrue(measure(d)[0]["exact"])
        d["XADC.XCDN.B9"][380] = .3
        self.assertEqual(measure(d)[0]["plate_flags"], [9])
        d["XADC.VALID"][350] = 0
        self.assertIsNone(measure(d)[0]["word"])
        self.assertFalse(spectrum(measure(d)*101)["usable"])
