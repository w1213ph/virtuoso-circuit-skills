"""Exercise the pre-layout command against synthetic inputs and saved circuit measurements."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts/check_prelayout.py"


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

    def invoke(self, operation, path, expected=0, baseline=None):
        command = [sys.executable, str(SCRIPT), operation, "--plan", str(path)]
        if baseline is not None:
            command.extend(["--baseline", str(baseline)])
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
