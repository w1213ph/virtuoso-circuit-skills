"""Exercise the pre-layout command against synthetic inputs and saved circuit measurements."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts/check_prelayout.py"
EXAMPLES = SCRIPT.parents[3] / "examples"


class PrelayoutCommands(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.comparator = {
            "id": "decision_delay",
            "metric": "Comparator decision delay",
            "unit": "ns",
            "testbench": "TB_COMP_DELAY",
            "analysis": "tran",
            "conditions": {"corner": "TT", "temperature_C": 25, "output_load_fF": 30},
            "measurement": "From the evaluation edge to the first stable correct decision",
            "target": {"source": "Fixture target", "confirmed": True, "limits": {"<=": 8}},
        }
        self.vco = {
            "id": "minimum_tuning_frequency",
            "metric": "Minimum frequency over the declared tuning sweep",
            "unit": "MHz",
            "testbench": "TB_VCO_SWEEP",
            "analysis": "tran",
            "conditions": {"control_V": [0.3, 0.4, 0.5], "corner": "SS"},
            "measurement": "Minimum steady-state frequency across all declared control values",
            "target": {"source": "Fixture target", "confirmed": True, "limits": {">": 100}},
        }

    def plan(self, name, test):
        directory = self.root / name
        directory.mkdir()
        (directory / "dut.txt").write_text(f"Synthetic DUT revision {name}\n", encoding="utf-8")
        (directory / "bench.txt").write_text("Fixed bench and model fixtures\n", encoding="utf-8")
        record = {
            "schema_version": 1,
            "inputs": ["dut.txt"],
            "reference_inputs": ["bench.txt"],
            "tests": [test],
            "results": {},
        }
        path = directory / "prelayout.json"
        self.save(path, record)
        return path, record

    def save(self, path, plan):
        path.write_text(json.dumps(plan), encoding="utf-8")

    def invoke(self, operation, path, expected=0, baseline=None, out=None):
        command = [sys.executable, str(SCRIPT), operation, "--plan", str(path)]
        if baseline is not None:
            command.extend(["--baseline", str(baseline)])
        if out is not None:
            command.extend(["--out", str(out)])
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def measure(self, path, plan, value, filename="measurement.txt", *, preserve=False):
        test = plan["tests"][0]
        context = self.invoke("snapshot", path)["tests"][test["id"]]
        evidence = path.parent / filename
        if not preserve:
            evidence.write_text(f"Synthetic test measure: {value} {test['unit']}\n", encoding="utf-8")
        record = {
            "status": "measured",
            "context_sha256": context["context_sha256"],
            "value": value,
            "unit": test["unit"],
            "evidence": {evidence.name: hashlib.sha256(evidence.read_bytes()).hexdigest()},
        }
        plan["results"][test["id"]] = record
        self.save(path, plan)
        return record

    def test_replay_uses_the_waveform_trigger_and_last_entry_and_binds_the_original_trace(self):
        test = dict(self.comparator, recompute={"method": "settling_time", "file": "startup.dat",
                                              "signal": "i(vforce)", "target": -8e-6, "tolerance": 8e-8,
                                              "trigger": {"column": "i(vbias)", "threshold": -7e-6, "direction": "falling"},
                                              "stop_s": 6e-9, "max_step_s": 1.01e-9})
        path, plan = self.plan("bias", test)
        trace = path.parent / "startup.dat"
        samples = ((0, 0, 0), (1, 0, -8e-6), (2, -8e-6, -8e-6), (3, -7e-6, -8e-6),
                   (4, -8e-6, -8e-6), (5, -8e-6, -8e-6), (6, -8e-6, -8e-6))
        trace.write_text("time i(vforce) i(vbias)\n" + "".join(f"{t*1e-9} {i} {ref}\n" for t, i, ref in samples))
        out = path.parent / "recorded.json"
        row = self.invoke("replay", path, out=out)["tests"][0]
        self.assertEqual(row["status"], "PASS")
        self.assertAlmostEqual(row["value"], 3.125)
        self.assertEqual(row["replay"]["exits_after_entry"], 1)
        self.assertEqual(json.loads(path.read_bytes()), plan)
        self.assertEqual(self.invoke("check", out)["tests"][0], row)
        markdown = subprocess.check_output([sys.executable, str(SCRIPT), "check", "--plan", str(out), "--markdown"])
        self.assertIn("| 3.125 ns | <= 8 ns | 通过 |", markdown.decode("utf-8"))
        trace.write_bytes(trace.read_bytes() + b"\n")
        self.assertEqual(self.invoke("check", out, expected=1)["tests"][0]["status"], "CHANGED_EVIDENCE")
        self.assertEqual(self.invoke("replay", out, expected=1)["tests"][0]["status"], "CHANGED_EVIDENCE")

    def test_replay_preserves_the_lower_bound_when_the_output_never_stays_in_band(self):
        test = dict(self.comparator, unit="us", recompute={"method": "settling_time", "file": "load.dat",
                                                          "signal": "v(vout)", "target": 1.2, "tolerance": .024,
                                                          "start_s": 2e-6, "stop_s": 12e-6, "max_step_s": 2.001e-6})
        path, plan = self.plan("ldo", test)
        trace = path.parent / "load.dat"
        trace.write_text("time v(vout)\n" + "".join(f"{t*1e-6} 1.10\n" for t in range(0, 13, 2)))
        row = self.invoke("replay", path, expected=1)["tests"][0]
        self.assertEqual(row["status"], "FAIL")
        self.assertAlmostEqual(row["lower_bound"], 10)
        self.assertNotIn("value", row)
        test["target"]["limits"] = {"<=": 16}
        self.save(path, plan)
        self.assertEqual(self.invoke("replay", path, expected=1)["tests"][0]["status"], "INCOMPLETE_OBSERVATION")
        test["target"]["confirmed"] = False
        self.save(path, plan)
        self.assertEqual(self.invoke("replay", path, expected=1)["tests"][0]["status"], "TARGET_UNCONFIRMED")

    def test_public_bias_and_ldo_plans_replay_real_measurements(self):
        examples = {"cross-pdk-current-mirror": {"sky130_turn_on": 30.91, "gf180_turn_on": 34.31},
                    "sky130-ldo": {"ldo_load_up": 52.025, "ldo_load_down": 62.875}}
        for example, values in examples.items():
            with self.subTest(example=example):
                plan = EXAMPLES / example / "settling-replay/prelayout.json"
                report = self.invoke("replay", plan)
                self.assertEqual(report["status"], "RECORDED_LIMITS_MET")
                self.assertEqual({row["id"] for row in report["tests"]}, values.keys())
                for row in report["tests"]:
                    self.assertEqual(row["status"], "PASS")
                    self.assertAlmostEqual(row["value"], values[row["id"]], places=6)

    def test_static_transfer_replays_three_components_and_requires_the_full_grid(self):
        spec = dict(method="static_voltage_transfer", file="dc.csv", input="input_V", output="sample_V",
                    range_V=[.45, 1.45], samples=3)
        template = dict(self.comparator, analysis="dc", unit="mV")
        del template["target"]
        tests = []
        for name, unit, limits in (("midpoint_offset", "mV", {">=": -5, "<=": 5}),
                                   ("gain_error", "%", {">=": -1, "<=": 1}),
                                   ("endpoint_residual", "mV", {"<=": 1.953125})):
            tests.append(dict(template, id=name, metric=name, unit=unit, recompute=dict(spec, quantity=name),
                              target=dict(source="Static test", confirmed=True, limits=limits)))
        path, plan = self.plan("static", tests[0])
        plan["tests"] = tests
        self.save(path, plan)
        trace = path.parent / "dc.csv"
        trace.write_text("input_V,sample_V\n.45,.462\n.95,.955\n1.45,1.442\n", encoding="ascii")
        recorded = path.with_name("recorded.json")
        report = self.invoke("replay", path, expected=1, out=recorded)
        self.assertEqual([row["status"] for row in report["tests"]], ["PASS", "FAIL", "FAIL"])
        for row, value in zip(report["tests"], (2, -2, 3)):
            self.assertAlmostEqual(row["value"], value)
        self.assertAlmostEqual(report["tests"][2]["replay"]["residual_at_input_V"], .95)
        self.assertAlmostEqual(report["tests"][2]["replay"]["max_uncalibrated_error_mV"], 12)
        self.assertEqual(self.invoke("check", recorded, expected=1), report)

        plan["tests"] = tests[-1:]
        trace.write_text("input_V,sample_V\n.45,.462\n1.45,1.442\n", encoding="ascii")
        self.measure(path, plan, 3, filename=trace.name, preserve=True)
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "INVALID_TRANSFER_DATA")

    def test_loop_replay_requires_a_complete_signed_sweep_and_unique_crossing(self):
        test = dict(self.comparator, analysis="stb", unit="deg",
                    target={"source": "Test specification", "confirmed": True, "limits": {">=": 55}},
                    recompute={"method": "loop_phase_margin", "file": "loop.csv", "real": "real", "imag": "imag",
                               "range_Hz": [1, 10000], "return_sign": -1, "max_step_decades": 1.01})
        path, plan = self.plan("stb", test)
        trace = path.parent / "loop.csv"
        trace.write_text("frequency_Hz,real,imag\n1,-10,0\n10,-2,0\n100,0,1\n1000,0.5,0\n10000,0.1,0\n")
        output = path.parent / "recorded.json"
        row = self.invoke("replay", path, out=output)["tests"][0]
        self.assertEqual(row["status"], "PASS")
        self.assertAlmostEqual(row["value"], 90)
        self.assertEqual(row["replay"]["crossings"][0]["frequency_Hz"], 100)
        record = json.loads(output.read_bytes())
        record["results"][test["id"]]["value"] = 100
        self.save(output, record)
        self.assertEqual(self.invoke("check", output, expected=1)["tests"][0]["status"], "MEASUREMENT_MISMATCH")

        test["recompute"]["return_sign"] = 1
        self.save(path, plan)
        wrong_sign = self.invoke("replay", path, expected=1)["tests"][0]
        self.assertEqual(wrong_sign["status"], "LOOP_REVIEW_REQUIRED")
        self.assertIn("probe sign", wrong_sign["detail"])
        test["recompute"]["return_sign"] = -1
        self.save(path, plan)

        trace.write_text("frequency_Hz,real,imag\n1,-10,0\n10,-0.5,0\n100,-2,0\n1000,-0.5,0\n10000,-0.1,0\n")
        crossings = self.invoke("replay", path, expected=1)["tests"][0]
        self.assertEqual(crossings["status"], "LOOP_REVIEW_REQUIRED")
        self.assertEqual([row["direction"] for row in crossings["replay"]["crossings"]], ["down", "up", "down"])

        trace.write_text("frequency_Hz,real,imag\n1,-10,0\n10,-2,0\n100,-1,0\n1000,-2,0\n10000,-0.1,0\n")
        tangency = self.invoke("replay", path, expected=1)["tests"][0]
        self.assertEqual(tangency["status"], "LOOP_REVIEW_REQUIRED")
        self.assertEqual(tangency["replay"]["unity_contacts_Hz"], [100])

        trace.write_text("frequency_Hz,real,imag\n1,-10,0\n10,1.969615506024416,0.347296355333861\n"
                         "100,0.433012701892219,-0.25\n1000,0.1,-0.1\n10000,0,-0.1\n")
        negative_margin = self.invoke("replay", path, expected=1)["tests"][0]
        self.assertEqual(negative_margin["status"], "FAIL")
        self.assertAlmostEqual(negative_margin["value"], -10)

        trace.write_text("frequency_Hz,real,imag\n1,-10,0\n10,-2,0\n1000,-0.5,0\n10000,-0.1,0\n")
        self.measure(path, plan, 90, filename=trace.name, preserve=True)
        missing = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual(missing["status"], "INVALID_LOOP_SWEEP")
        self.assertIn("spacing", missing["detail"])

    def test_public_stability_plans_replay_real_loop_distinctions(self):
        samples = {
            "sky130-ldo": {"direct": (74.59107648336014, "PASS"), "buffered": (1.1516243225668177, "FAIL")},
            "sky130-adc-driver": {"track": (98.34417149746697, "PASS"), "hold": (74.49638026125048, "PASS")},
        }
        for circuit, expected in samples.items():
            with self.subTest(circuit=circuit):
                plan = EXAMPLES / circuit / "stability-replay/prelayout.json"
                return_code = int(any(status == "FAIL" for _, status in expected.values()))
                report = self.invoke("replay", plan, expected=return_code)
                self.assertEqual({row["id"] for row in report["tests"]}, expected.keys())
                for row in report["tests"]:
                    value, status = expected[row["id"]]
                    self.assertEqual(row["status"], status)
                    self.assertAlmostEqual(row["value"], value, places=6)

    def test_ldo_fixed_bias_is_part_of_the_sweep_contract(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            from check_prelayout import expand_sweeps, sweep_coverage
        finally:
            sys.path.pop(0)
        source = json.loads((EXAMPLES/"sky130-ldo/stability-plan.example.json").read_bytes())
        expanded = expand_sweeps(source)
        coverage = lambda: sweep_coverage(expanded)[0]
        contract = coverage()["contract_sha256"]
        self.assertEqual(coverage()["planned"], 324)
        point = expanded["tests"][0]["conditions"]
        for value in (.7, "0.6", False):
            point["reference_V"] = value
            self.assertEqual(coverage()["planned"], 323)
        del point["reference_V"]
        self.assertEqual(coverage()["missing"], 1)
        point["reference_V"] = .6
        self.assertEqual(coverage()["missing"], 0)
        expanded["required_sweeps"][0]["fixed_conditions"]["reference_V"] = .7
        self.assertNotEqual(coverage()["contract_sha256"], contract)
        self.assertEqual(coverage()["planned"], 0)

    def test_expand_derives_the_planned_points_and_the_missing_case_from_one_sweep(self):
        path, draft = self.plan("expanded", self.comparator)
        draft["tests"] = []
        prototype = dict(self.comparator, id="sweep_delay", conditions={"temperature_C": 25},
                         inputs=["ac/${corner}_${supply_V}V.spice"])
        draft["required_sweeps"] = [{"metric": self.comparator["metric"],
                                    "axes": {"corner": ["SS", "FF"], "supply_V": [1.8, 1.62]},
                                    "test_template": prototype}]
        self.save(path, draft)
        output = path.parent / "explicit.json"
        report = self.invoke("expand", path, out=output)
        self.assertEqual(report["status"], "PLAN_EXPANDED")
        self.assertEqual((report["tests"], report["coverage"][0]["missing"]), (4, 0))
        self.assertEqual(json.loads(path.read_bytes()), draft)
        explicit = json.loads(output.read_bytes())
        self.assertNotIn("test_template", explicit["required_sweeps"][0])
        self.assertEqual(explicit["tests"][0]["inputs"], ["ac/FF_1.62V.spice"])
        self.assertEqual(explicit["tests"][0]["conditions"], {"corner": "FF", "supply_V": 1.62, "temperature_C": 25})
        for test in explicit["tests"]:
            fixture = path.parent / test["inputs"][0]
            fixture.parent.mkdir(exist_ok=True)
            fixture.write_text("Testbench for the declared operating point\n")
        self.assertEqual(self.invoke("snapshot", output)["coverage"][0]["planned"], 4)
        removed = explicit["tests"].pop()
        self.save(output, explicit)
        missing = self.invoke("check", output, expected=1)["coverage"][0]
        self.assertEqual(missing["missing"], 1)
        self.assertEqual(missing["missing_examples"], [{"corner": removed["conditions"]["corner"],
                                                         "supply_V": removed["conditions"]["supply_V"]}])
        self.assertEqual(self.invoke("expand", path, out=path.parent / "second.json"), report)
        prototype["unit"] = "deg"
        prototype["recompute"] = {"method": "loop_phase_margin", "file": "one-sweep.csv", "real": "real", "imag": "imag",
                                  "return_sign": 1, "range_Hz": [1, 10000], "max_step_decades": 1.01}
        self.save(path, draft)
        duplicate = path.parent / "duplicate.json"
        rejected = subprocess.run([sys.executable, str(SCRIPT), "expand", "--plan", str(path), "--out", str(duplicate)],
                                  capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("distinct raw measurement path", rejected.stderr)
        self.assertFalse(duplicate.exists())

    def test_empty_plan_and_missing_measurement_require_review(self):
        path, plan = self.plan("candidate", self.comparator)
        report = self.invoke("check", path, expected=1)
        self.assertEqual(report["tests"][0]["status"], "NOT_RUN")
        plan["tests"] = []
        self.save(path, plan)
        report = self.invoke("check", path, expected=1)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")

    def test_comparator_improvement_from_failing_baseline(self):
        baseline, baseline_plan = self.plan("baseline", self.comparator)
        candidate, candidate_plan = self.plan("candidate", self.comparator)
        self.measure(baseline, baseline_plan, 8.5)
        self.measure(candidate, candidate_plan, 7)
        comparison = self.invoke("compare", candidate, baseline=baseline)
        self.assertTrue(comparison["candidate_limits_met"])
        self.assertEqual(comparison["passing_variants"], ["candidate"])
        self.assertEqual(comparison["tests"][0]["baseline_status"], "FAIL")
        self.assertEqual(comparison["tests"][0]["delta"], -1.5)

    def test_vco_checks_strict_limit_and_reports_failing_candidate(self):
        baseline, baseline_plan = self.plan("baseline", self.vco)
        candidate, candidate_plan = self.plan("candidate", self.vco)
        self.measure(baseline, baseline_plan, 110)
        self.measure(candidate, candidate_plan, 100)
        report = self.invoke("check", candidate, expected=1)
        self.assertEqual(report["tests"][0]["status"], "FAIL")
        comparison = self.invoke("compare", candidate, baseline=baseline)
        self.assertEqual(comparison["status"], "COMPARABLE")
        self.assertFalse(comparison["candidate_limits_met"])

    def test_changed_condition_or_dut_invalidates_result(self):
        path, plan = self.plan("candidate", self.vco)
        self.measure(path, plan, 115)
        self.assertEqual(self.invoke("check", path)["status"], "RECORDED_LIMITS_MET")
        (path.parent / "dut.txt").write_text("Changed DUT\n", encoding="utf-8")
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "STALE_RESULT")
        self.measure(path, plan, 117)
        plan["tests"][0]["conditions"]["corner"] = "FF"
        self.save(path, plan)
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "STALE_RESULT")

    def test_individually_passing_candidates_with_different_models_are_incomparable(self):
        baseline, baseline_plan = self.plan("baseline", self.comparator)
        candidate, candidate_plan = self.plan("candidate", self.comparator)
        (candidate.parent / "bench.txt").write_text("Different model fixture\n", encoding="utf-8")
        self.measure(baseline, baseline_plan, 7)
        self.measure(candidate, candidate_plan, 6)
        self.assertEqual(self.invoke("check", candidate)["status"], "RECORDED_LIMITS_MET")
        comparison = self.invoke("compare", candidate, expected=1, baseline=baseline)
        self.assertEqual(comparison["tests"][0]["status"], "REFERENCE_MISMATCH")
        self.assertFalse(comparison["candidate_limits_met"])
        self.assertEqual(comparison["passing_variants"], [])

    def test_missing_and_changed_result_evidence_are_rejected(self):
        path, plan = self.plan("candidate", self.comparator)
        self.measure(path, plan, 7)
        evidence = path.parent / "measurement.txt"
        evidence.write_text("A different result\n", encoding="utf-8")
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "CHANGED_EVIDENCE")
        evidence.unlink()
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "MISSING_EVIDENCE")

    def test_unplanned_mode_and_diagnostic_replacement_cannot_pass(self):
        path, plan = self.plan("modes", self.comparator)
        self.measure(path, plan, 2)
        plan["required_sweeps"] = [{"metric":self.comparator["metric"],"axes":{"corner":["TT","SS"],"temperature_C":[25]}}]
        plan["tests"].append(dict(self.comparator, id="internal", role="diagnostic",
                                  conditions={"corner":"SS","temperature_C":25}))
        self.save(path,plan)
        snap = self.invoke("snapshot",path,expected=1)
        self.assertEqual(snap["coverage"][0]["missing_examples"], [{"corner":"SS","temperature_C":25}])
        checked = self.invoke("check",path,expected=1)
        self.assertEqual(checked["tests"][0]["status"], "PASS")
        self.assertEqual(checked["coverage"][0]["planned"], 1)
        self.assertEqual(self.invoke("compare",path,baseline=path,expected=1)["status"], "INCOMPARABLE")

    def test_coverage_compares_conditions_and_requires_distinct_values(self):
        a, left = self.plan("left",self.comparator)
        b, right = self.plan("right",self.comparator)
        for path,record in ((a,left),(b,right)):
            self.measure(path,record,2)
            record["required_sweeps"]=[{"metric":self.comparator["metric"],"axes":{"temperature_C":[25]}}]
            self.save(path,record)
        right["required_sweeps"][0]["axes"]={"temperature_C":[25.0]}
        self.save(b,right)
        self.assertEqual(self.invoke("compare",b,baseline=a)["passing_variants"],["baseline","candidate"])
        right["required_sweeps"][0]["axes"]["corner"]=["TT"]
        self.save(b,right)
        self.assertEqual(self.invoke("check",b)["coverage"][0]["missing"],0)
        self.assertEqual(self.invoke("compare",b,baseline=a,expected=1)["status"],"INCOMPARABLE")
        right["required_sweeps"][0]["axes"]["temperature_C"]=[25,25.0]
        self.save(b,right)
        failed=subprocess.run([sys.executable,str(SCRIPT),"check","--plan",str(b)],capture_output=True)
        self.assertEqual(failed.returncode,2)
        self.assertIn(b"distinct",failed.stderr)

    def test_bad_unit_and_unconfirmed_target_require_review(self):
        self.comparator["target"]["confirmed"] = False
        path, plan = self.plan("candidate", self.comparator)
        result = self.measure(path, plan, 7)
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "TARGET_UNCONFIRMED")
        result["unit"] = "ps"
        self.save(path, plan)
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "INVALID_MEASUREMENT")

    def test_unavailable_inputs_and_failed_run_are_reported(self):
        path, plan = self.plan("candidate", self.comparator)
        result = self.measure(path, plan, 7)
        result.update(status="run_failed", reason="Fixture convergence failure")
        del result["value"]
        self.save(path, plan)
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "RUN_FAILED")
        (path.parent / "dut.txt").unlink()
        self.assertEqual(self.invoke("check", path, expected=1)["tests"][0]["status"], "INPUT_UNAVAILABLE")

    def test_diagnostic_limits_do_not_qualify_a_design_or_replace_a_required_test(self):
        diagnostic = dict(self.comparator, role="diagnostic")
        path, plan = self.plan("diagnosis", diagnostic)
        self.measure(path, plan, 4)
        row = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual((row["role"], row["status"], row["within_limits"]), ("diagnostic","DIAGNOSTIC_MEASURED",True))
        self.assertEqual(self.invoke("compare",path,baseline=path,expected=1)["passing_variants"], [])
        actual, actual_plan = self.plan("actual", self.comparator)
        self.measure(actual, actual_plan, 9)
        self.assertEqual(self.invoke("compare",path,baseline=actual,expected=1)["status"], "INCOMPARABLE")
        # Relabeling a saved diagnostic changes its context.
        del plan["tests"][0]["role"]
        self.save(path,plan)
        self.assertEqual(self.invoke("check",path,expected=1)["tests"][0]["status"], "STALE_RESULT")

    def test_optional_diagnostic_keeps_its_evidence_status_without_changing_selection(self):
        base, p = self.plan("base", self.comparator)
        self.measure(base,p,7)
        trial, q = self.plan("trial", dict(self.comparator, role="acceptance"))
        self.measure(trial,q,6)
        probe = dict(self.comparator, id="internal_node", role="diagnostic", target=None)
        q["tests"].insert(0,probe)
        self.save(trial,q)
        report = self.invoke("check",trial)
        self.assertEqual(report["tests"][0]["status"], "NOT_RUN")
        self.measure(trial,q,19,filename="diagnostic.txt")
        self.assertEqual(self.invoke("check",trial)["tests"][0]["status"], "DIAGNOSTIC_MEASURED")
        cmp = self.invoke("compare",trial,baseline=base)
        self.assertEqual(cmp["passing_variants"], ["baseline","candidate"])
        self.assertEqual([r["id"] for r in cmp["tests"]], [self.comparator["id"]])
        (trial.parent/"diagnostic.txt").write_bytes(b"changed")
        diag = self.invoke("check",trial)["tests"][0]
        self.assertEqual((diag["role"],diag["status"]), ("diagnostic","CHANGED_EVIDENCE"))

    def test_recompute_real_ota_saturation_margin_and_reject_missing_point(self):
        root = Path(__file__).resolve().parents[1]
        measured = (root / "examples/smic18-ota-sizing/headroom-points.csv").read_bytes()
        axes = {"sample": [str(i) for i in range(1, 33)], "corner": ["tt", "ss", "ff"],
                "input_cm_V": ["0.95", "1.10"], "command_V": ["-0.3", "0", "0.3"], "tail": ["MCTP", "MCTN"]}
        for variant, expected, margin, negative in (("baseline", "FAIL", -8.485989317, 40),
                                                       ("bias", "PASS", 9.774404364, 0)):
            test = dict(self.comparator, analysis="dc", unit="mV",
                        target={"source": "Nonnegative tail MOS saturation margin", "confirmed": True, "limits": {">=": 0}},
                        recompute={"method": "mos_saturation_margin", "file": "points.csv",
                                   "vds": variant+"_vds_mV", "vdsat": variant+"_vdsat_mV", "axes": axes})
            path, plan = self.plan(variant, test)
            points = path.parent / "points.csv"
            points.write_bytes(measured)
            self.measure(path, plan, margin, filename="points.csv", preserve=True)
            row = self.invoke("check", path, expected=int(expected == "FAIL"))["tests"][0]
            self.assertEqual(row["status"], expected)
            proof = row["replay"]
            self.assertEqual((proof["points"], proof["negative_margin_points"]), (1152, negative))
            self.assertEqual(proof["worst_condition"], {"sample":"2","corner":"ss","input_cm_V":"0.95",
                                                       "command_V":"-0.3","tail":"MCTP"})
            lines = measured.splitlines(keepends=True)
            for invalid in (lines[:-1], lines[:-1]+[lines[1]]):
                points.write_bytes(b"".join(invalid))
                self.measure(path, plan, margin, filename="points.csv", preserve=True)
                row = self.invoke("check", path, expected=1)["tests"][0]
                self.assertEqual((row["status"],row["disposition"]),("INVALID_VOLTAGE_DATA","BLOCKED"))

    def test_signed_transient_margin_uses_window_and_rejects_missing_evidence(self):
        test = dict(self.comparator, unit="mV",
                    target={"source": "Asymmetric example limits", "confirmed": True, "limits": {">=": 0}},
                    recompute={"method": "terminal_voltage_margin", "file": "trace.csv", "positive": "s_V",
                               "negative": "b_V", "bounds_V": [-1.95, 0.2],
                               "window_s": [0.5e-9, 2.5e-9], "max_step_s": 1.01e-9})
        path, plan = self.plan("voltage", test)
        trace = path.parent/"trace.csv"
        header = "time_s,s_V,b_V\n"
        data = ["0,0,1.2\n", "1e-9,1.1,1\n", "2e-9,1.25,1\n", "3e-9,1.05,1\n"]
        trace.write_text(header+"".join(data), encoding="utf-8")
        self.measure(path, plan, -49, filename=trace.name, preserve=True)
        row = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual(row["status"],"MEASUREMENT_MISMATCH")
        self.measure(path, plan, -50, filename=trace.name, preserve=True)
        row = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual(row["status"], "FAIL")
        self.assertEqual(row["replay"]["observed_V"], .25)
        self.assertEqual(row["replay"]["time_s"], 2e-9)
        self.assertEqual(row["replay"]["below_s"], 0)
        for key in ("above_s", "longest_excursion_s"):
            self.assertAlmostEqual(row["replay"][key]*1e9, 1/3+1/4)
        self.assertEqual(row["replay"]["points_evaluated"], 4)
        for invalid in (data[1:], data[:-1], data[:1]+data[2:], data[:2]+["2e-9,nan,1\n"]+data[3:]):
            trace.write_text(header+"".join(invalid), encoding="utf-8")
            self.measure(path, plan, -50, filename=trace.name, preserve=True)
            row = self.invoke("check", path, expected=1)["tests"][0]
            self.assertEqual(row["status"], "INVALID_VOLTAGE_DATA")
        plan["tests"][0]["recompute"]["window_s"] = [2e-9,3e-9]
        self.save(path, plan)
        trace.write_text(header+"".join(data), encoding="utf-8")
        self.measure(path, plan, -50, filename=trace.name, preserve=True)
        row = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual(row["status"], "FAIL")
        self.assertEqual(row["replay"]["time_s"], 2e-9)
        self.assertEqual(row["replay"]["points_evaluated"], 2)

    def test_pvt_recomputes_extreme_and_checks_actual_data_coverage(self):
        spec = {"method": "pvt_worst_case", "file": "pvt.csv",
                "axes": {"corner": ["tt", "ss"], "supply_V": ["1.62","1.80"]}, "value": "delay_ns", "sense": "max"}
        path, plan = self.plan("pvt", dict(self.comparator, recompute=spec))
        data = path.parent / spec["file"]
        points = ["tt,1.62,measured,7", "tt,1.80,measured,6", "ss,1.62,measured,9", "ss,1.80,measured,8"]

        def report(rows, value):
            data.write_text("corner,supply_V,run_status,delay_ns\n"+"\n".join(rows)+"\n", encoding="utf-8")
            self.measure(path, plan, value, filename=data.name, preserve=True)
            return self.invoke("check", path, expected=1)["tests"][0]

        result = report(points, 9)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["replay"]["worst_measured_condition"], {"corner":"ss","supply_V":"1.62"})
        self.assertEqual(report(points, 8)["status"], "MEASUREMENT_MISMATCH")
        for bad in (points[:-1], points[:-1]+[points[0]], points[:-1]+["ff,1.8,measured,8"],
                    points[:-1]+["ss,1.80,measured,inf"]):
            self.assertEqual(report(bad, 9)["status"], "INVALID_SWEEP_DATA")
        failed = report(points[:-1]+["ss,1.80,run_failed,"], 9)
        self.assertEqual((failed["status"],failed["disposition"]), ("RUN_FAILED","BLOCKED"))
        self.assertEqual(failed["replay"]["failed_points"], [{"corner":"ss","supply_V":"1.80"}])
        summary = plan["results"][self.comparator["id"]]
        summary.pop("value")
        summary.update(status="run_failed", reason="SS, 1.80 V failed to converge")
        self.save(path, plan)
        blocked = self.invoke("check", path, expected=1)["tests"][0]
        self.assertEqual(blocked["replay"]["measured_points"], 3)
        self.assertEqual(blocked["detail"], summary["reason"])
        plan["tests"][0]["recompute"]["sense"] = "min"
        self.save(path, plan)
        rejected = subprocess.run([sys.executable,str(SCRIPT),"snapshot","--plan",str(path)],capture_output=True)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn(b"bound must match", rejected.stderr)

    def test_mc_counts_paired_conditions_per_draw_and_preserves_solver_failures(self):
        spec = {"method":"mc_statistics","file":"mc.csv","axes":{"corner":["tt","ss"],"draw_id":["a","b","c"]},
                "metrics":{"error_mV":{"unit":"mV","limits":{"<=":3}},
                           "power_uW":{"unit":"uW","limits":{"<=":4}}}}
        target = {"source":"Synthetic yield budget","confirmed":True,"limits":{">=":33}}
        path, plan = self.plan("mc", dict(self.comparator, unit="%", recompute=spec, target=target))
        data = path.parent / spec["file"]
        points = ["tt,a,measured,2,1","ss,a,measured,3,1",
                  "tt,b,measured,4,1","ss,b,measured,2,2",
                  "tt,c,measured,2,2","ss,c,measured,2,5"]

        def report(rows, code):
            data.write_text("corner,draw_id,run_status,error_mV,power_uW\n"+"\n".join(rows)+"\n", encoding="utf-8")
            self.measure(path,plan,100/3,filename=data.name,preserve=True)
            return self.invoke("check",path,expected=code)["tests"][0]

        passing = report(list(reversed(points)), 0)
        self.assertEqual((passing["status"],passing["value"]), ("PASS",100/3))
        replay = passing["replay"]
        self.assertEqual((replay["draws"],replay["joint_passed"],replay["fully_measured_draws"]), (3,1,3))
        self.assertEqual(replay["failed_draws"]["b"], [{"conditions":{"corner":"tt"},"failed_metrics":{"error_mV":4}}])
        self.assertAlmostEqual(replay["wilson_95_percent_if_independent"][0], 6.149, places=3)
        by_corner = {entry["conditions"]["corner"]:entry["metrics"] for entry in replay["statistics_by_condition"]}
        self.assertAlmostEqual(by_corner["tt"]["error_mV"]["sample_sigma"], (4/3)**.5)
        self.assertAlmostEqual(by_corner["tt"]["error_mV"]["cpk"], 1/(9*(4/3)**.5))
        self.assertEqual(report(points[:-1], 1)["status"], "INVALID_SWEEP_DATA")
        self.assertEqual(report(points[:-1]+[points[0]], 1)["status"], "INVALID_SWEEP_DATA")
        blocked = report(points[:-1]+["ss,c,run_failed,,"], 1)["replay"]
        self.assertEqual(blocked["joint_pass_rate_percent"], 100/3)
        self.assertEqual(blocked["failed_runs"], [{"draw_id":"c","corner":"ss"}])
        self.assertEqual(blocked["fully_measured_draws"], 2)
        self.assertEqual(report(points[:-1]+["ss,c,run_failed,0,0"], 1)["status"], "INVALID_SWEEP_DATA")
        many_failed = report([*points[:2], "tt,b,run_failed,,", points[3], points[4], "ss,c,run_failed,,"], 1)
        self.assertEqual(many_failed["status"], "RUN_FAILED")
        self.assertEqual(many_failed["replay"]["statistics_by_condition"][0]["metrics"]["error_mV"]["sample_sigma"], None)


if __name__ == "__main__":
    unittest.main()
