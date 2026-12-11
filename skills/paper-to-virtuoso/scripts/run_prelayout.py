"""Execute concrete prelayout cases and send their native evidence to the common checker."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess

import check_prelayout as checks


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def write_csv(path, header, rows):
    with path.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def run(out, draft, identity, build_deck, simulate, collect, *, jobs=1):
    if draft["results"]:
        raise ValueError("Start a new simulation run with a plan without prior results")
    plan = checks.expand_sweeps(draft) if any("test_template" in group for group in checks.required_sweeps(draft)) else dict(draft)
    if not plan["tests"] or any(group["missing"] for group in checks.sweep_coverage(plan)):
        raise ValueError("Complete the required operating conditions before running the plan")
    cases = {}
    for test in plan["tests"]:
        inputs = test.get("inputs", [])
        spec = test.get("recompute")
        if len(inputs) != 1 or Path(inputs[0]).name != "input.spice" or spec is None:
            raise ValueError(f"{test['id']}: declare one case input.spice and a raw measurement")
        path = (out / inputs[0]).resolve()
        trace = (out / spec["file"]).resolve()
        if out.resolve() not in path.parent.parents or trace.parent != path.parent or trace == path:
            raise ValueError(f"{test['id']}: keep the solver deck and trace together in one run case")
        deck = build_deck(test)
        first, tests = cases.setdefault(path.parent, (deck, []))
        if first != deck:
            raise ValueError(f"{test['id']}: conflicting solver decks for the same case")
        tests.append(test)

    write_json(out / "requirements.json", draft)
    write_json(out / "environment.json", identity)
    plan["inputs"] = list(dict.fromkeys([*plan["inputs"], "requirements.json", "environment.json"]))
    write_json(out / "prelayout.json", plan)
    for folder, (deck, _) in cases.items():
        folder.mkdir(parents=True)
        with (folder / "input.spice").open("x", encoding="utf-8") as stream:
            stream.write(deck)
    contexts = checks.snapshot(plan, out, {})
    for test_id, context in contexts.items():
        if "error" in context:
            raise ValueError(f"{test_id}: {context['error']}")

    def execute(case):
        folder, (deck, tests) = case
        log = folder / "ngspice.log"
        try:
            simulate(folder, deck)
            native = collect(folder, tests)
            for test in tests:
                checks.recompute_measurement(test["recompute"], test["unit"], out)
        except (OSError, ValueError, ArithmeticError, csv.Error, subprocess.SubprocessError) as error:
            note = folder / "failure.txt"
            note.write_text(str(error) + "\n", encoding="utf-8")
            sources = [note] + ([log] if log.is_file() else [])
            return tests, str(error), sources
        return tests, None, [log, *native]

    evidence = {}
    failed = {}
    hashes = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for tests, error, paths in pool.map(execute, cases.items()):
            recorded = {path.relative_to(out).as_posix(): checks.file_hash(path, hashes) for path in paths}
            for test in tests:
                name = test["id"]
                evidence[name] = recorded
                if error is not None:
                    failed[name] = {"status": "run_failed", "reason": error, "unit": test["unit"], "evidence": recorded,
                                    "context_sha256": contexts[name]["context_sha256"]}

    hashes = {}
    if checks.snapshot(plan, out, hashes) != contexts:
        raise ValueError("A design input or solver deck changed during execution")
    assessed = checks.replay_plan(dict(plan, results=failed), out, contexts, hashes)
    for name, result in assessed["results"].items():
        result["evidence"].update(evidence[name])
    report = checks.check(assessed, out, contexts, hashes)
    write_json(out / "recorded.json", assessed)
    write_json(out / "acceptance-report.json", report)
    (out / "ACCEPTANCE.md").write_bytes(checks.measurement_markdown(assessed, report).encode("utf-8"))
    return report
