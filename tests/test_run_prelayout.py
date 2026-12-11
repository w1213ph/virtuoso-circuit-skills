"""Regress solver-case reuse and retention of incomplete solver outcomes."""

from pathlib import Path
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/paper-to-virtuoso/scripts"))
import check_prelayout as checks
import run_prelayout


class RunPrelayoutTests(unittest.TestCase):
    def test_shared_deck_runs_once_and_failed_case_remains_in_acceptance(self):
        def test(name, case, minimum):
            return dict(id=name, metric="Phase margin", unit="deg", testbench="Fixture", analysis="ac",
                        conditions={"case": case}, inputs=[f"{case}/input.spice"], measurement="Unity crossing",
                        target=dict(confirmed=True, source="Fixture", limits={">=": minimum}),
                        recompute=dict(method="loop_phase_margin", file=f"{case}/loop.csv", real="real", imag="imag",
                                       return_sign=1, range_Hz=[1, 100], max_step_decades=1.01))

        draft = dict(schema_version=1, inputs=[], results={}, tests=[
            test("pass", "good", 80), test("high_limit", "good", 95), test("solver_error", "bad", 80),
        ])
        calls = []

        def simulate(folder, deck):
            self.assertEqual((folder / "input.spice").read_text(), deck)
            calls.append(folder.name)
            (folder / "ngspice.log").write_text("fixture log")
            if folder.name == "bad":
                raise ValueError("Solver interrupted")

        def collect(folder, tests):
            self.assertEqual(len(tests), 2)
            run_prelayout.write_csv(folder / "loop.csv", ("frequency_Hz", "real", "imag"),
                                    [(1, 2, 0), (10, 0, -1), (100, 0, -.5)])
            return []

        with tempfile.TemporaryDirectory() as target:
            folder = Path(target).resolve()
            report = run_prelayout.run(folder, draft, {}, lambda case: "fixture deck\n", simulate, collect)
            self.assertEqual(calls, ["good", "bad"])
            self.assertEqual([test["status"] for test in report["tests"]], ["PASS", "FAIL", "RUN_FAILED"])
            self.assertEqual(report["tests"][2]["detail"], "Solver interrupted")
            self.assertEqual(draft["results"], {})
            (folder / "good/ngspice.log").write_text("changed log")
            hashes = {}
            plan, contexts = checks.load_records(folder / "recorded.json", hashes)
            rechecked = checks.check(plan, folder, contexts, hashes)
            self.assertEqual(rechecked["tests"][0]["status"], "CHANGED_EVIDENCE")

    def test_archived_adc_cases_replay_pass_and_fail(self):
        cases = Path(__file__).resolve().parents[1] / "examples/sky130-adc-driver/pipeline-replay"
        failed = {"point-001-track-up", "point-001-track-down", "point-001-hold-down"}
        for name, status, passes, failures in (
            ("8bit", "RECORDED_LIMITS_MET", 18, set()),
            ("10bit", "REVIEW_REQUIRED", 3, failed),
        ):
            with self.subTest(case=name):
                directory = cases / name
                hashes = {}
                plan, contexts = checks.load_records(directory / "recorded.json", hashes)
                report = checks.check(plan, directory, contexts, hashes)
                self.assertEqual(report["status"], status)
                self.assertEqual(sum(row["status"] == "PASS" for row in report["tests"]), passes)
                self.assertEqual({row["id"] for row in report["tests"] if row["status"] == "FAIL"}, failures)
                self.assertEqual(len(report["tests"]), passes + len(failures))


if __name__ == "__main__":
    unittest.main()
