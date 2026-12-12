import sys
import json
import struct
import tempfile
import unittest
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
sys.path[:0] = [str(EXAMPLES / "cross-pdk-current-mirror"), str(EXAMPLES / "sky130-current-mirror")]

import mos_table
import matching
import native
import preflight_budget
import preview
import project
import pvt_screen
import sizing_search
import startup_feedback
import startup_supply
import transfer
import transfer_models
from mos_model import GF180, SKY130


class CrossPdkSizingTests(unittest.TestCase):
    def test_limited_feedback_measures_each_samples_source_and_well_together(self):
        text = "Startup\n.control\ntran 0.2n 300n 0 0.2n\necho analysis_complete\n.endc\n"
        samples = [draw for draw in matching.draws() if draw[0] in {"s063", "s134"}]
        branch = pvt_screen.shaping.Branch("baseline", 6, (2.52, 0.50), 50)
        builder = pvt_screen.startup_deck({"startup_control": startup_supply.CONTROL})
        deck = builder(text, ("ff", -40, 1.89), samples, config=branch, pulse=6)
        for label, _ in samples:
            self.assertIn(f"VAPI{label} aux_vdd aux_feed{label} 0\n", deck)
            self.assertIn(f"XRS{label} aux_feed{label} aux_src{label} 0 source_local_{label}\n", deck)
            self.assertIn(f"XAS{label} aux_d{label} assist_n aux_src{label} aux_feed{label} aux_local_{label}\n", deck)
        self.assertIn("wrdata supply.dat i(vapis063) i(vapis134)", deck)
        self.assertIn("tran 0.1n 300n 0 0.1n", deck)

    def test_paired_supply_peak_is_the_current_delivered_into_the_branch(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            folder = stage / "batch"
            folder.mkdir()
            (folder / "supply.dat").write_text(
                "time i(vapinominal) i(vapizero) i(vapiplus) i(vapiminus) i(vapis063)\n"
                "1e-8 0 0 0 0 0\n1.02e-8 0 0 0 0 50e-6\n1.04e-8 0 0 0 0 -5e-6\n", encoding="ascii")
            (folder / "startup.dat").write_text("time i(vsenses063)\n1e-8 0\n1.02e-8 0\n1.04e-8 0\n", encoding="ascii")
            rows = [{"raw_directory": "batch", "draw_id": "s063"}]
            peak = startup_supply.paired_peaks(stage, rows, write=True)
            self.assertAlmostEqual(peak["current_uA"], 50)
            self.assertAlmostEqual(peak["time_ns"], 10.2)
            self.assertEqual(startup_supply.paired_peaks(stage, rows), peak)

    def test_feedback_startup_uses_each_samples_own_reference_and_gate(self):
        fixture = "Startup\n.control\necho analysis_complete\n.endc\n"
        samples = [draw for draw in matching.draws() if draw[0] in {"s063", "s134"}]
        branch = pvt_screen.shaping.Branch("baseline", 6, (2.52, 0.50), 50)
        feedback = pvt_screen.startup_deck({"startup_control": startup_feedback.CONTROL})
        result = feedback(fixture, ("ff", -40, 1.89), samples, config=branch, pulse=6)
        timed = pvt_screen.startup_deck({})(fixture, ("ff", -40, 1.89), samples, config=branch, pulse=6)
        self.assertIn("0.2n 0.2n 6n 2u)", timed)
        self.assertIn("0.2n 0.2n 6.5n 2u)", result)
        for label, _ in samples:
            self.assertIn(f"Xpull{label} aux_d{label} lim_g{label} 0 pull_local_{label}\n", result)
            self.assertIn(f"XLIM{label} aux_r{label} lim_g{label} g{label}_charged 0 limit_local_LIM{label}\n", result)
            self.assertIn(f"XSNS{label} lim_g{label} g{label} 0 0 limit_local_SNS{label}\n", result)
            self.assertIn(f"VAM{label} g{label}_charged g{label} 0\n", result)
        self.assertNotEqual(startup_feedback.LOCAL_DRAWS["s063"], startup_feedback.LOCAL_DRAWS["s134"])

    def test_preflight_uses_diode_bias_and_output_gate_capacitance(self):
        rows = [dict(polarity="N", length_um=0.5, width_um=2.0, abs_vgs_V=gate, vbs_V=0,
                     vds_V=drain, abs_id_uA=ids, gm_uS=gm, cgg_fF=3+drain)
                for gate, ids, gm in ((0.5, 6, 80), (0.7, 10, 120)) for drain in (0.5, 0.8)]
        sizes = {"candidate": dict(width_um=2.0, length_um=0.5)}
        req = dict(reference_uA=8, reference_load_fF=275, max_settling_ns=40)
        result = preflight_budget.estimate(rows, sizes, req)["candidate"]
        self.assertAlmostEqual(result["lookup_vgs_V"], 0.6)
        self.assertAlmostEqual(result["lookup_gm_uS"], 100)
        self.assertAlmostEqual(result["gate_cap_fF"], 7.4)
        self.assertAlmostEqual(result["charge_ns"], 282.4*0.6/8)
        outside = preflight_budget.estimate(rows, sizes, dict(req, reference_uA=12))["candidate"]
        self.assertEqual(outside["status"], "outside_table")

    def test_paired_mismatch_reads_continued_output_device_geometry(self):
        source = (
            "XREF IREF IREF VSS VSS sky130_fd_pr__nfet_01v8 w=4 l=2.5 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6\n"
            "XMIR IOUT IREF VSS VSS sky130_fd_pr__nfet_01v8 w=4.225 l=2.75 nf=1 ad=1.2675 as=1.2675 pd=9.05\n"
            "+ ps=9.05\n"
        )
        self.assertEqual(matching.native_pair(source), {
            "xref": "w=4 l=2.5 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6",
            "xmir": "w=4.225 l=2.75 nf=1 ad=1.2675 as=1.2675 pd=9.05 ps=9.05",
        })

    def test_open_locates_diagnostic_view_in_a_previous_run_without_a_process_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            file = root / "gf180/short-g18/views/TB_BIAS_MIRROR.sch"
            file.parent.mkdir(parents=True)
            file.touch()
            data = {"selected": None, "diagnostic": "short-g18", "designs": {"short-g18": {}}}
            summary = root / "summary.json"
            summary.write_text(json.dumps({"processes": {"gf180": data}}))
            self.assertEqual(transfer.locate_view(root, "gf180", "bench"), (file, False))
            data["diagnostic"] = "../outside"
            summary.write_text(json.dumps({"processes": {"gf180": data}}))
            with self.assertRaisesRegex(ValueError, "Invalid candidate"):
                transfer.locate_view(root, "gf180", "bench")

    def test_preview_inventory_binds_each_png_to_the_measured_run_and_editable_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root / "images"
            images.mkdir()
            index = root / "evidence.json"
            index.write_bytes(b"first run")
            report = {"processes": {"sky130": {"selected": "short", "diagnostic": None}}}
            for _, view, name in preview.views("sky130", report["processes"]["sky130"]):
                (root / view).parent.mkdir(parents=True, exist_ok=True)
                (root / view).write_bytes(b"native view")
                (images / name).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 1200, 800))
            original = preview.inventory(root, images, report)
            index.write_bytes(b"second run")
            self.assertNotEqual(original["evidence_sha256"], preview.inventory(root, images, report)["evidence_sha256"])
            (root / view).write_bytes(b"different native view")
            self.assertNotEqual(original["images"][name]["view_sha256"],
                                preview.inventory(root, images, report)["images"][name]["view_sha256"])
            with (images / name).open("ab") as f:
                f.write(b"changed pixels")
            self.assertNotEqual(original["images"][name]["png_sha256"],
                                preview.inventory(root, images, report)["images"][name]["png_sha256"])

    def test_excluded_widths_report_no_measured_design_and_no_image_links(self):
        data = dict(selected=None, diagnostic=None)
        self.assertEqual(list(preview.views("gf180", data)), [])
        section = project.process_section("gf180", data, {})
        self.assertIn("没有可仿真的候选", section)
        self.assertIn("未验证局部失配", section)
        self.assertNotIn("<img", section)

    def test_mismatch_judges_the_whole_range_and_rejects_an_uncalibrated_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "currents.dat"
            vectors = ["i(vnominal)", "i(vzero)", "i(vplus)", "i(vminus)", "i(vsample)"]
            header = "voltage " + " ".join(vectors) + "\n"
            rows = ["{:.2f} 8.4e-6 8.4e-6 8.6e-6 8.2e-6 {}".format(
                (40+i)/100, "8.8e-6" if i == 80 else "8e-6") for i in range(81)]
            path.write_text(header + "\n".join(rows), encoding="utf-8")
            worst, midpoint, zero, plus, minus = matching.sample_errors(path, vectors, {"reference_uA": 8}, 5, True)
            self.assertAlmostEqual(worst[0], 10)
            self.assertAlmostEqual(midpoint[0], 0)
            self.assertAlmostEqual(zero, 5)
            self.assertGreater(plus, 0)
            self.assertLess(minus, 0)
            with self.assertRaisesRegex(ValueError, "Zero mismatch"):
                matching.sample_errors(path, vectors, {"reference_uA": 8}, 6, True)
            path.write_text(header + "\n".join(rows).replace("8.6e-6", "8.4e-6"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Local threshold perturbation"):
                matching.sample_errors(path, vectors, {"reference_uA": 8}, 5, True)

    def test_missing_gf180_statistics_and_sky130_dc_failure_remain_explicit(self):
        counts = dict(samples=200, dc_passing=200)
        report = {"matching": {"sky130": {"short": {"tt": counts, "ff": dict(counts, dc_passing=52), "ss": counts}},
                               "gf180": "not_evaluated"}}
        self.assertIn("有样本超差", matching.status(report, "sky130", "short"))
        self.assertIn("FF 52/200", matching.status(report, "sky130", "short"))
        self.assertEqual(matching.status(report, "sky130", "long"), "未验证局部失配")
        self.assertEqual(matching.status(report, "gf180", "short"), "未验证局部失配")

    def test_joint_requirement_is_explicitly_supported_only_by_this_sizing_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "requirements.json"
            base = transfer.read_json(EXAMPLES / "cross-pdk-current-mirror/first-use.json")
            for value in (None, True, "50", 0, 101, float("nan"), float("inf")):
                with self.subTest(value=value):
                    path.write_text(json.dumps(dict(base, min_joint_pass_pct=value)), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "min_joint_pass_pct must"):
                        transfer.load_requirements(path)
            path.write_text(json.dumps(dict(base, min_joint_pass_pct=54.5)), encoding="utf-8")
            self.assertEqual(transfer.load_requirements(path)["min_joint_pass_pct"], 54.5)
            with self.assertRaises(ValueError):
                transfer.mirror.load_requirements(path)
        self.assertEqual(sizing_search.minimum_joint_passes(200, 54.5), 109)
        self.assertEqual(sizing_search.minimum_joint_passes(200, 54.5000000001), 110)

    def test_joint_gate_filters_before_area_ranking_and_reports_missing_coverage(self):
        def case(area):
            return dict(passed=True, worst_error_pct=6, worst_settling_ns=39,
                        sizing=dict(mirror_pair_gate_area_um2=area))

        def apply(percent):
            report = dict(requirements=dict(min_joint_pass_pct=percent),
                          processes=dict(sky130=dict(selected="small", diagnostic=None,
                                                     designs=dict(small=case(4), balanced=case(8), large=case(16))),
                                         gf180=dict(selected="a", diagnostic=None, designs=dict(a=case(6)))),
                          matching=dict(joint_all_corners={n:dict(samples=200, joint_passing=k) for n, k in
                                                           (("small", 24), ("balanced", 109), ("large", 125))}))
            sizing_search.apply_joint_gate(report)
            return report

        report = apply(54.5)
        sky, gf = (report["processes"][p] for p in ("sky130", "gf180"))
        self.assertEqual(sky["selected"], "balanced")
        self.assertEqual(sky["matching_gate"], dict(deterministic_selected="small", status="passed",
                                                   samples=200, minimum_passing=109))
        self.assertIsNone(gf["selected"])
        self.assertEqual(gf["diagnostic"], "a")
        self.assertEqual(gf["matching_gate"]["status"], "mismatch_not_evaluated")
        self.assertFalse(report["qualified_in_both"])

        rejected = apply(100)["processes"]["sky130"]
        self.assertIsNone(rejected["selected"])
        self.assertEqual(rejected["diagnostic"], "large")
        self.assertEqual(rejected["matching_gate"]["status"], "mismatch_over_limit")

    def test_startup_uses_each_draws_dc_target_and_counts_late_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "startup.dat"
            vectors = ["i(vsense" + label + ")" for label in ("nominal", "zero", "plus", "minus", "s000", "s001")]
            steady = [8e-6] * 4 + [6e-6, 9e-6]
            rows = []
            for idx in range(1501):
                ns = idx / 5
                ref = 8e-6 * min(1, max(0, ns-10)) * len(vectors)
                wave = [current * (1 if ns >= 31 else 0.6) for current in steady]
                if 55 <= ns < 65:
                    wave[-1] *= 0.98
                rows.append(" ".join(str(value) for value in (ns*1e-9, 0.8, 1.62, -ref, *wave)))
            header = "time v(out) v(vdd) i(vdd) " + " ".join(vectors)
            path.write_text("\n".join([header, *rows, ""]), encoding="utf-8")
            times = matching.startup_times(path, vectors, {"reference_uA":8, "max_settling_ns":40}, 1.62, steady, 20.01)
            self.assertAlmostEqual(times[0], 20.005)
            self.assertAlmostEqual(times[1], 53.91)

    def test_all_corners_use_the_same_draw_ids_instead_of_the_smallest_count(self):
        passing = dict(dc_pass=True, turn_on_pass=True, joint_pass=True)
        dc_fail = dict(dc_pass=False, turn_on_pass=True, joint_pass=False)
        startup_fail = dict(dc_pass=True, turn_on_pass=False, joint_pass=False)
        tt = {"s000":passing, "s001":startup_fail}
        ss = {"s001":passing, "s000":dc_fail}
        self.assertEqual(matching.joint_counts(tt.values())["joint_passing"], 1)
        self.assertEqual(matching.joint_counts(ss.values())["joint_passing"], 1)
        self.assertEqual(matching.all_corners_counts(dict(tt=tt, ss=ss)),
                         dict(samples=2, dc_passing=1, turn_on_passing=1, joint_passing=0))
        with self.assertRaisesRegex(ValueError, "identifiers"):
            matching.all_corners_counts(dict(tt=tt, ss={"s002":passing, "s001":dc_fail}))

    def test_duplicate_grid_points_share_one_design_and_keep_the_lookup_row(self):
        rows = [dict(polarity="N", length_um=l, vds_V=0.65, vbs_V=0, gm_id_per_V=14.8,
                     abs_id_uA=8, id_per_width_uA_um=4) for _,l in sizing_search.LENGTHS]
        designs, trials = sizing_search.candidates(rows, "sky130", 10)
        self.assertEqual(set(designs), {"short", "long"})
        self.assertEqual(len(trials), 12)
        self.assertEqual(trials["short-g10"]["design"], "short")
        self.assertEqual(trials["long-g22"]["status"], "same_geometry")
        self.assertEqual(designs["short"]["selected_row"], rows[0])
        self.assertEqual(designs["long"]["mirror_pair_gate_area_um2"], 5)
        for current in (0.001, 1000):
            excluded, traces = sizing_search.candidates(rows, "gf180", current)
            self.assertFalse(excluded)
            self.assertEqual({r["status"] for r in traces.values()}, {"outside_width_range"})

    def test_incomplete_settling_points_to_the_measured_lower_bound_and_dc_failure(self):
        case = dict(sizing=dict(width_um=2, length_um=0.5, mirror_pair_gate_area_um2=2),
                    corners={"tt":dict(metrics=dict(worst_error_pct=10, worst_vout_V=1.2, settling_ns=25)),
                             "ss":dict(metrics=dict(worst_error_pct=3, worst_vout_V=0.4, settling_ns=None,
                                                    settling_lower_bound_ns=289.01))})
        line = sizing_search.case_line("sky130", "short", case, dict(max_error_pct=8, max_settling_ns=40))
        for part in ("tt/dc.dat", "ss/transient.dat", "&gt;289.01 ns", "直流误差超限", "观察结束仍未建立"):
            self.assertIn(part, line)

    def test_diagnostic_prefers_the_fastest_dc_qualified_or_least_dc_excess(self):
        def sample(error, time, area):
            return dict(worst_error_pct=error, worst_settling_ns=time, sizing=dict(mirror_pair_gate_area_um2=area))
        limits = dict(max_error_pct=8)
        cases = {"a":sample(9, 20, 2), "b":sample(7, None, 4), "c":sample(8, 45, 8), "d":sample(6, 50, 3)}
        self.assertEqual(sizing_search.diagnostic_candidate(cases, limits), "c")
        self.assertEqual(sizing_search.diagnostic_candidate({"a":cases["a"], "e":sample(9.5, 10, 1)}, limits), "a")
        self.assertIsNone(sizing_search.diagnostic_candidate({}, limits))

    def test_four_terminal_instances_use_the_units_of_each_upstream_model(self):
        for model, card, vector in ((GF180, "nmos_3p3 w=2u l=0.5u nf=1", "@m.xn000.m0[gm]"),
                                    (SKY130, "sky130_fd_pr__nfet_01v8 w=2 l=0.5 nf=1",
                                     "@m.xn000.msky130_fd_pr__nfet_01v8[gm]")):
            deck, curves = mos_table.scans("mos.lib", "tt", 27, 1.8, model=model)
            self.assertEqual(len(curves), 24)
            self.assertIn(card, deck)
            self.assertIn(vector, deck)
        self.assertEqual(GF180.geometry("as", 0.84), "0.84p")
        self.assertEqual(GF180.geometry("pd", 6.2), "6.2u")

    def test_native_unit_loss_even_with_correct_numerals_is_rejected(self):
        width, length = 6.1, 0.5
        params = "w=6.1u l=0.5u nf=1 ad=1.83p as=1.83p pd=12.8u ps=12.8u"
        deck = "\n".join(["vbias vdd 0 dc 'vddtest'", "irefdrv vdd iref dc 'iset' pulse(0 'iset' 10n 1n 1n 1u 2u)",
                         "cref iref 0 250f m=1", "xbias iref iout 0 bias_mirror", "vforce iout 0 dc 'vouttest'",
                         ".subckt bias_mirror iref iout vss", "xref iref iref vss vss nmos_3p3 " + params,
                         "xmir iout iref vss vss nmos_3p3 " + params, ".ends", ".end"])
        data, _ = native.audit(deck, width, length, 250, 40, GF180)
        self.assertEqual(data["device_connections"]["xmir"]["D"], "iout")
        for broken in (deck.replace("6.1u", "6.1"), deck.replace("1.83p", "1.83u"),
                       deck.replace("nmos_3p3", SKY130.nmos), deck.replace("xmir iout iref", "xmir iref iout")):
            with self.assertRaises(ValueError):
                native.audit(broken, width, length, 250, 40, GF180)

    def test_all_deterministic_corners_override_the_upstream_statistics_switches(self):
        sections = transfer_models.wrapper().decode().splitlines()
        for name, upstream in (("tt", "typical"), ("ss", "ss"), ("ff", "ff")):
            start, end = sections.index(".lib " + name), sections.index(".endl " + name)
            self.assertEqual(sections[start+1:end], ['.include "models/ngspice/design.ngspice"',
                             ".param sw_stat_global=0 sw_stat_mismatch=0",
                             '.lib "models/ngspice/sm141064.ngspice" ' + upstream])
