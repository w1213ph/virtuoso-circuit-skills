"""Separate voltage sensitivity from mismatch and test longer SKY130 mirror devices."""

import argparse
from functools import partial
import json
import math
from pathlib import Path
from shutil import copyfile, copytree

import startup_shaping as shaping
from startup_shaping import assist, matching, mos_table, refine, transfer


BASELINE = "poly50-6ns"
BRANCH = next(branch for branch in shaping.BRANCHES if branch.name == BASELINE)
SIZES = {
    "w4-l2p5": (4.0, 2.5),
    "w5-l2p5": (5.0, 2.5),
    "w4p8-l3": (4.8, 3.0),
}


def screen(out, req, tools, sizes=SIZES):
    result = {}
    for name, (width, length) in sizes.items():
        sizing = dict(width_um=width, length_um=length, fingers=1, mirror_pair_gate_area_um2=2*width*length)
        result[name] = shaping.measure_branch(out / "sky130" / name, req, sizing, BRANCH, tools)
    return result


def setup_pilots(out, previous, mos_models=None, poly_model=None):
    out.mkdir()
    if (previous / "models/sky130/charging-poly.spice").is_file() and mos_models is None and poly_model is None:
        copytree(previous / "models", out / "models")
    else:
        shaping.fetch_models.prepare(out / "models/sky130", mos_models)
        shaping.prepare_poly(out, poly_model)
    return transfer.read_json(previous / "summary.json")["requirements"]


def short_screen(report):
    return {name: {corner: dict(worst_dc_pct=round(row["metrics"]["worst_error_pct"], 4),
                                settling_ns=row["metrics"]["settling_ns"],
                                peak_output_uA=round(row["peak_output_uA"], 4),
                                peak_injection_uA=round(row["peak_assist_uA"], 4))
                   for corner, row in result["corners"].items()} for name, result in report.items()}


def dc_attribution(root, name, req):
    """Split signed error at the worst voltage into midrange error and voltage variation."""
    rows = [row for row in refine.sample_rows(root / "matching-samples.csv") if row["candidate"] == name]
    pass_ids = refine.passes_by_case(rows)[name]
    groups = {}
    for row in rows:
        groups.setdefault(row["raw_directory"], []).append(row)
    controls = [label for label, _ in matching.draws()[:4]]
    reference = req["reference_uA"] * 1e-6
    limit = req["max_error_pct"]
    center_fails, recentered_fails = set(), set()
    highest, nominal_span = {}, {}
    for path, group in groups.items():
        vectors = ["i(vsense" + label + ")" for label in controls + [row["draw_id"] for row in group]]
        data = mos_table.table(root / path / "currents.dat", vectors)
        voltage, nominal_A, *_ = zip(*data)
        nominal_center = 100*(nominal_A[40]/reference - 1)
        corner = group[0]["corner"]
        nominal_span[corner] = 100*(max(nominal_A)-min(nominal_A))/reference
        for index, row in enumerate(group, start=1+len(controls)):
            draw = row["draw_id"]
            errors = [100*(point[index]/reference - 1) for point in data]
            peak = max(range(len(errors)), key=lambda i: abs(errors[i]))
            center, worst = errors[40], errors[peak]
            if not math.isclose(abs(worst), float(row["worst_error_pct"]), abs_tol=1e-8):
                raise ValueError("DC waveform differs from the paired sample result")
            if abs(center) > limit:
                center_fails.add(draw)
            if any(abs(value-center) > limit for value in errors):
                recentered_fails.add(draw)
            if draw not in highest or abs(worst) > abs(highest[draw]["worst_signed_pct"]):
                highest[draw] = dict(corner=corner, worst_output_V=voltage[peak], worst_signed_pct=worst,
                                     at_0p4V_pct=errors[0], at_0p8V_pct=center, at_1p2V_pct=errors[-1],
                                     nominal_at_0p8V_pct=nominal_center,
                                     local_shift_at_0p8V_pp=center-nominal_center, voltage_shift_to_worst_pp=worst-center)
    dc_fails = {row["draw_id"] for row in rows if row["dc_pass"] == "False"}
    return dict(joint_pass_ids=sorted(pass_ids), over_limit_at_center=sorted(center_fails),
                only_fail_with_voltage_sweep=sorted(dc_fails-center_fails),
                over_limit_after_recentering=sorted(recentered_fails), nominal_sweep_span_pp=nominal_span,
                failures={draw: highest[draw] for draw in sorted(dc_fails)})


def copy_baseline(out, previous):
    previous_case = transfer.read_json(previous / "summary.json")["paired"][BASELINE]
    sizing = previous_case["processes"]["sky130"]["designs"][BASELINE]["sizing"]
    if (sizing["width_um"], sizing["length_um"]) != (4.0, 2.0):
        raise ValueError("Use the measured 4.00/2.00 µm startup-limited baseline")
    original = previous / ("paired-" + BASELINE)
    copytree(original / "sky130", out / "baseline/sky130")
    copyfile(original / "matching-samples.csv", out / "baseline/matching-samples.csv")
    mos_table.save_json(out / "baseline-report.json", previous_case)


def measure_campaign(out, req, pilots, names, tool=None):
    source = dict(requirements=req, processes={"sky130": dict(states=refine.STATES, designs=pilots)})
    configure = partial(shaping.shaped_deck, config=BRANCH, pulse=BRANCH.pulse_ns)
    return matching.evaluate(out, source, tool, joint=True, candidates=names, configure_deck=configure)


def observed(out, name, req, experiment, *, pulse_ns=BRANCH.pulse_ns):
    absolute, relative = shaping.output_peak_records(out, name)
    return dict(counts=experiment["joint_all_corners"][name], corners=experiment["sky130"][name],
                worst_output=absolute, worst_relative_output=relative,
                injection=assist.assess_switching(out, name, pulse_ns),
                attribution=dc_attribution(out, name, req))


def evaluate(out, names, tools=None):
    declared = transfer.read_json(out / "baseline-report.json")
    req = declared["requirements"]
    designs = declared["processes"]["sky130"]["designs"]
    original = measure_campaign(out / "baseline", req, designs, (BASELINE,))
    before = observed(out / "baseline", BASELINE, req, original)
    if original != declared["matching"] or before["worst_output"] != declared["output_peaks"]:
        raise ValueError("Measured baseline does not match the recorded paired study")
    if before["injection"] != declared["assist_current"]:
        raise ValueError("Measured baseline switch currents differ from the recorded waveforms")
    pilots = screen(out, req, tools)
    paired = measure_campaign(out, req, pilots, names, tools["ngspice"] if tools else None)
    after = {}
    old_ids = set(before["attribution"]["joint_pass_ids"])
    for name in names:
        case = observed(out, name, req, paired)
        new_ids = set(case["attribution"]["joint_pass_ids"])
        case["paired"] = dict(gained=sorted(new_ids-old_ids), lost=sorted(old_ids-new_ids))
        case["holds_ff_peak"] = case["worst_output"]["ff"]["current_uA"] <= before["worst_output"]["ff"]["current_uA"]
        case["holds_ff_relative_peak"] = (case["worst_relative_output"]["ff"]["ratio_to_dc"]
                                          <= before["worst_relative_output"]["ff"]["ratio_to_dc"])
        after[name] = case
    return dict(requirements=req, baseline=before, pilots=pilots, candidates=after)


def capture(out, previous, tools, names, mos_models=None, poly_model=None):
    if not names or set(names) - SIZES.keys():
        raise ValueError("Select one or more defined mirror geometries")
    setup_pilots(out, previous, mos_models, poly_model)
    copy_baseline(out, previous)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    result = evaluate(out, names, tools)
    mos_table.save_json(out / "summary.json", result)
    mos_table.save_json(out / "evidence.json", shaping.evidence_files(out))
    return verify(out)


def verify(out):
    if transfer.read_json(out / "evidence.json") != shaping.evidence_files(out):
        raise ValueError("Archived data differ from the static-accuracy manifest")
    archived = transfer.read_json(out / "summary.json")
    result = evaluate(out, archived["candidates"])
    if archived != json.loads(json.dumps(result)):
        raise ValueError("Waveform replay differs from the recorded static-accuracy report")
    return result


def compact(report):
    cases = {BASELINE: report["baseline"], **report["candidates"]}
    return {name: dict(counts=case["counts"], per_corner={corner: (row["joint_passing"], row["worst_measured_settling_ns"])
                                                         for corner, row in case["corners"].items()},
                       fast_output_peak=case["worst_output"]["ff"], fast_relative_peak=case["worst_relative_output"]["ff"],
                       fast_injection_uA=case["injection"]["ff"]["peak_charging_uA"],
                       failed=list(case["attribution"]["failures"]), paired=case.get("paired"))
            for name, case in cases.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    run = actions.add_parser("run")
    run.add_argument("--previous", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--paired", nargs="+", choices=tuple(SIZES), required=True)
    run.add_argument("--sky130-models", type=Path)
    run.add_argument("--poly-model", type=Path)
    actions.add_parser("verify").add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        tools = {name: transfer.mirror.resolve_tool(name) for name in ("ngspice", "xschem")}
        report = capture(args.out.resolve(), args.previous.resolve(), tools, args.paired, args.sky130_models, args.poly_model)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print(json.dumps(compact(report), indent=2))


if __name__ == "__main__":
    main()
