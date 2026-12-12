"""Compare selected SKY130 geometries against the 275 fF paired-mismatch baseline."""

import argparse
import csv
import json
from pathlib import Path
from shutil import copyfile
import sys

import transfer
import fetch_models
import matching
import mos_table
import transfer_bench as bench
from mos_model import SKY130


STATES = mos_table.STATES
SIZES = {
    "baseline": (5.70, 1.00),
    "length-1p25": (5.70, 1.25),
    "length-1p50": (5.70, 1.50),
    "area-1p50": (8.55, 1.50),
    "length-2p00": (4.00, 2.00),
}
LIMITS = {"reference_uA": 8, "reference_load_fF": 275, "max_error_pct": 8, "max_settling_ns": 40}


def sample_rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def passes_by_case(rows):
    result = {}
    expected_ids = {label for label, _ in matching.draws()[4:]}
    expected_trials = {(corner, label) for corner, *_ in STATES for label in expected_ids}
    for row in rows:
        key = row["corner"], row["draw_id"]
        case = result.setdefault(row["candidate"], {})
        if key in case or row["joint_pass"] not in ("True", "False"):
            raise ValueError("Duplicate trial or invalid sample outcome: " + str(key))
        case[key] = row["joint_pass"] == "True"
    passing = {}
    for name, outcomes in result.items():
        if outcomes.keys() != expected_trials:
            raise ValueError("Every case must contain all frozen draws at TT, FF and SS")
        passing[name] = {label for label in expected_ids if all(outcomes[corner, label] for corner, *_ in STATES)}
    return passing


def frozen_baseline(folder):
    data = transfer.read_json(folder / "frozen-summary.json")
    req = data["requirements"]
    if any(req[key] != value for key, value in LIMITS.items()):
        raise ValueError("This study applies to the frozen 8 µA, 275 fF, 8% and 40 ns requirements")
    if transfer.read_json(folder / "frozen-recipe.json") != matching.JOINT_RECIPE:
        raise ValueError("Use the 275 fF paired-mismatch archive with linear crossing measurement")
    design = data["processes"]["sky130"]["designs"]["long"]["sizing"]
    if (design["width_um"], design["length_um"]) != SIZES["baseline"]:
        raise ValueError("The prior long geometry is not the frozen 5.70/1.00 µm baseline")
    before = passes_by_case(row for row in sample_rows(folder / "frozen-samples.csv") if row["candidate"] == "long")["long"]
    if len(before) != data["matching"]["joint_all_corners"]["long"]["joint_passing"] or len(before) != 109:
        raise ValueError("The prior per-draw baseline does not reproduce 109/200")
    return req, before


def sized_designs(out, req, tools):
    result = {}
    for name, (width, length) in SIZES.items():
        case = out / "sky130" / name
        if tools:
            case.mkdir(parents=True)
        sizing = dict(width_um=width, length_um=length, fingers=1, mirror_pair_gate_area_um2=2*width*length)
        result[name] = bench.measure_design(case, "sky130", SKY130, STATES, sizing, req, tools, allow_unsettled=True)
    return result


def study(out, tools=None):
    req, before = frozen_baseline(out)
    designs = sized_designs(out, req, tools)
    report = dict(requirements=req, processes={"sky130": dict(states=STATES, designs=designs)})
    report["matching"] = matching.evaluate(out, report, tools["ngspice"] if tools else None,
                                         joint=True, candidates=tuple(designs))
    paired = passes_by_case(sample_rows(out / "matching-samples.csv"))
    if paired["baseline"] != before:
        raise ValueError("The reconstructed 5.70/1.00 µm baseline changed its passing draw IDs")
    report["paired_vs_baseline"] = {name: dict(gained=sorted(ids-before), lost=sorted(before-ids))
                                   for name, ids in paired.items()}
    return report


def print_report(report):
    print("case | W/L (um) | pair area (um2) | DC pass/200 | turn-on pass/200 | joint pass/200 | gained/lost")
    for name, (width, length) in SIZES.items():
        row = report["matching"]["joint_all_corners"][name]
        paired = report["paired_vs_baseline"][name]
        print("{} | {:.2f}/{:.2f} | {:.2f} | {} | {} | {} | {}/{}".format(
            name, width, length, 2*width*length, row["dc_passing"], row["turn_on_passing"], row["joint_passing"],
            len(paired["gained"]), len(paired["lost"])))


def verify(out):
    if transfer.read_json(out / "evidence.json") != transfer.evidence_files(out):
        raise ValueError("Recorded files differ from the evidence manifest")
    measured = study(out)
    if transfer.read_json(out / "summary.json") != json.loads(json.dumps(measured)):
        raise ValueError("Raw paired replay differs from the summary")
    return measured


def run(out, baseline, sky130_models):
    tools = {key: transfer.mirror.resolve_tool(key) for key in ("ngspice", "xschem")}
    out.mkdir(parents=True)
    for src, target in (("summary.json", "frozen-summary.json"), ("matching-recipe.json", "frozen-recipe.json"),
                        ("matching-samples.csv", "frozen-samples.csv")):
        copyfile(baseline / src, out / target)
    fetch_models.prepare(out / "models/sky130", sky130_models)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    mos_table.command([tools["xschem"], "--version"], out, "xschem-version.txt")
    result = study(out, tools)
    mos_table.save_json(out / "summary.json", result)
    mos_table.save_json(out / "evidence.json", transfer.evidence_files(out))
    return verify(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    run_args = commands.add_parser("run", help="Measure the frozen geometry comparison")
    run_args.add_argument("--baseline", type=Path, required=True)
    run_args.add_argument("--sky130-models", type=Path)
    run_args.add_argument("--out", type=Path, required=True)
    replay_args = commands.add_parser("verify", help="Replay the saved SPICE data without a simulator")
    replay_args.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        report = run(args.out.resolve(), args.baseline.resolve(), args.sky130_models)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print_report(report)


if __name__ == "__main__":
    main()
