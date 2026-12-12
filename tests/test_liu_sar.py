"""Independent checks on the Liu reference, native source generation and frame decoder."""
from pathlib import Path
import sys
import tempfile
import unittest
import math

CASE = Path(__file__).resolve().parents[1]/"examples/monotonic-sar-adc"
sys.path.insert(0, str(CASE))
from liu_circuit import BITS, LIB, TOP, TB, WEIGHTS, circuit
from liu_sim import CENTRES, HOLDOUT, decide, experiment, ideal, measure, read_psf, spectrum
from liu import build, cards, sides, sources, array_budget, device_budget, estimate_preset, CASES
from liu_views import decision_columns, preset_label
from liu_sim import (tone_plan, tone_codes, supply_power, ramp_linearity, RAMP_COUNT, RAMP_STEPS,
                     GUARD_CODES, ramp_position)
from first_order_budget import capacitive_tree
from straight_routes import series_order, series_rows, facing_bank, facing_origin
from settling_diagnosis import rail_overlap, sampled_margin
from spectre_run import (mismatch_analysis, mismatch_traces, noise_readback, reference_draw,
                         save_json, sha256, transient_noise)


class LiuSystem(unittest.TestCase):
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
            with self.assertRaises(ValueError):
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
