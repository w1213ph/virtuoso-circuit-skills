"""Reduce output-voltage sensitivity on the limited-startup 275 fF SKY130 mirror."""

import argparse
from functools import partial
import json
from pathlib import Path
from shutil import copytree
from typing import NamedTuple

import startup_shaping as shaping
from startup_shaping import matching, mos_table, refine, transfer
from static_accuracy import observed, setup_pilots


BASELINE = "w4-l2p5"
PROBE_DRAWS = ("s008", "s057", "s063", "s111", "s123", "s134", "s184")


class Trial(NamedTuple):
    length_um: float
    poly_um: float
    pulse_ns: float
    output_wl_um: tuple = ()


TRIALS = {
    "l2p75-r50-7p5ns": Trial(2.75, 50, 7.5),
    "l2p80-r50-8ns": Trial(2.80, 50, 8),
    "l2p85-r50-8p5ns": Trial(2.85, 50, 8.5),
    "l2p80-r58-9p25ns": Trial(2.80, 58, 9.25),
    "out2p65-w4p12-6ns": Trial(2.50, 50, 6, (4.12, 2.65)),
    "out2p75-w4p225-6ns": Trial(2.50, 50, 6, (4.225, 2.75)),
    "out2p85-w4p335-6ns": Trial(2.50, 50, 6, (4.335, 2.85)),
}


def branch(name, trial):
    return shaping.Branch(name, trial.pulse_ns, (2.52, 0.50), trial.poly_um)


def nominal(out, name, trial, req, tools):
    length = trial.length_um
    sizing = dict(width_um=4.0, length_um=length, fingers=1, mirror_pair_gate_area_um2=8*length)
    if trial.output_wl_um:
        width_out, length_out = trial.output_wl_um
        sizing["output_wl_um"] = list(trial.output_wl_um)
        sizing["mirror_pair_gate_area_um2"] = 4*length + width_out*length_out
    config = branch(name, trial)
    return shaping.measure_branch(out / "sky130" / name, req, sizing, config, tools)


def probe(out, name, trial, measured, req, tool=None):
    draws = matching.draws()
    samples = draws[:4] + [sample for sample in draws[4:] if sample[0] in PROBE_DRAWS]
    ids = [draw for draw, _ in samples[4:]]
    design = out / "sky130" / name
    netlist = (design / "views/TB_BIAS_MIRROR.spice").read_text(encoding="utf-8")
    configure = partial(shaping.shaped_deck, config=branch(name, trial), pulse=trial.pulse_ns)
    result = {}
    for state in refine.STATES:
        corner = state[0]
        folder = design / corner / "matching/probe"
        deck, vectors = matching.deck(netlist, state, req, samples, joint=True)
        metrics = measured["corners"][corner]["metrics"]
        if tool:
            folder.parent.mkdir(exist_ok=True)
        job = folder, configure(deck, state, samples), vectors, req, metrics, state, ids, True, tool
        _, records = matching.batch_eval(job)
        dc = mos_table.table(folder / "currents.dat", vectors)
        waveform = mos_table.table(folder / "startup.dat", ["v(out)", "v(vdd)", "i(vdd)", *vectors])
        peaks = [max(point[i+3] for point in waveform) for i in range(5, 5+len(ids))]
        values = dc[40][5:]
        result[corner] = dict(s063_error_pct=records["s063"]["worst_error_pct"],
                              slowest_ns=max(row["settling_ns"] for row in records.values()),
                              peak_output_uA=max(peaks)*1e6,
                              peak_output_ratio=max(peak/value for peak, value in zip(peaks, values)),
                              dc_failing=[draw for draw, row in records.items() if not row["dc_pass"]])
    return result


def screen(out, req, tools, names=None):
    screens = {}
    for name in (names or TRIALS):
        trial = TRIALS[name]
        measured = nominal(out, name, trial, req, tools)
        metrics = probe(out, name, trial, measured, req, tools["ngspice"] if tools else None)
        screens[name] = dict(nominal=measured, probe=metrics)
    return screens


def width_survey(out, req, tool):
    """At the baseline reference bias, measure the longer output devices on the PDK model."""
    points = [(round(4.0+i*0.1, 2), length) for length in (2.65, 2.75, 2.85) for i in range(11)]
    cases = {}
    for corner, temp, supply in refine.STATES:
        folder = out / "sky130/width-survey" / corner
        folder.mkdir(parents=True)
        devices = ["Output-device sizing with unchanged reference branch", '.lib "../../../models/sky130/mirror.lib.spice" ' + corner,
                   ".temp {:g}".format(temp), "VDD vdd 0 {:g}".format(supply), "VOUT out 0 0.8",
                   "IREF vdd gate {:g}u".format(req["reference_uA"]),
                   "XREF gate gate 0 0 sky130_fd_pr__nfet_01v8 w=4 l=2.5 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6"]
        vectors = []
        for i, (width, length) in enumerate(points):
            vectors.append("i(vsense{})".format(i))
            devices.extend(["VSENSE{} out d{} 0".format(i, i),
                            "XOUT{} d{} gate 0 0 sky130_fd_pr__nfet_01v8 w={:g} l={:g} nf=1 ad={:g} as={:g} pd={:g} ps={:g}".format(
                                i, i, width, length, width*0.30, width*0.30, 2*(width+0.30), 2*(width+0.30))])
        controls = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=12", "dc VOUT 0.40 1.20 0.01",
                    "wrdata dc.dat " + " ".join(vectors), "echo analysis_complete", "quit", ".endc", ".end", ""]
        mos_table.simulate(tool, folder, "\n".join(devices+controls))
        curves = mos_table.table(folder / "dc.dat", vectors)
        cases[corner] = [dict(width_um=w, length_um=l, signed_pct=[100*(curves[p][i+1]/(req["reference_uA"]*1e-6)-1)
                                                                           for p in (0, 40, 80)])
                         for i, (w, l) in enumerate(points)]
    return cases


def copy_baseline(out, previous):
    summary = transfer.read_json(previous / "summary.json")
    expected = summary["candidates"][BASELINE]
    baseline = out / "baseline"
    copytree(previous / "sky130" / BASELINE, baseline / "sky130" / BASELINE)
    lines = (previous / "matching-samples.csv").read_text(encoding="utf-8").splitlines()
    selected = [line for line in lines[1:] if line.split(",", 1)[0] == BASELINE]
    (baseline / "matching-samples.csv").write_bytes(("\n".join([lines[0], *selected]) + "\n").encode("utf-8"))
    mos_table.save_json(out / "baseline-report.json", dict(requirements=summary["requirements"], measured=expected))


def sample_curve(out, name, corner, draw, req):
    rows = refine.sample_rows(out / "matching-samples.csv")
    record = next(row for row in rows if (row["candidate"], row["corner"], row["draw_id"]) == (name, corner, draw))
    path = out / record["raw_directory"] / "currents.dat"
    signal = "i(vsense{})".format(draw)
    with path.open(encoding="ascii") as stream:
        index = stream.readline().split().index(signal)
        reference = req["reference_uA"]*1e-6
        return [(float(fields[0]), 100*(float(fields[index])/reference-1))
                for fields in (line.split() for line in stream)]


def full_case(out, name, trial, req, tools=None):
    bench = nominal(out, name, trial, req, tools)
    source = dict(requirements=req, processes={"sky130": dict(states=refine.STATES, designs={name: bench})})
    configure = partial(shaping.shaped_deck, config=branch(name, trial), pulse=trial.pulse_ns)
    campaign = matching.evaluate(out, source, tools["ngspice"] if tools else None, joint=True,
                                 candidates=(name,), configure_deck=configure)
    result = observed(out, name, req, campaign, pulse_ns=trial.pulse_ns)
    result["s063_ff"] = {str(voltage): value for voltage, value in sample_curve(out, name, "ff", "s063", req)}
    result["geometry"] = bench["sizing"]
    result["startup"] = trial._asdict()
    return result


def evaluate(out, name, tools=None):
    reference = transfer.read_json(out / "baseline-report.json")
    req = reference["requirements"]
    before = full_case(out / "baseline", BASELINE, Trial(2.50, 50, 6), req)
    for key in ("counts", "corners", "worst_output", "worst_relative_output", "injection", "attribution"):
        if before[key] != reference["measured"][key]:
            raise ValueError("Replayed 199/200 baseline differs in " + key)
    candidate = full_case(out, name, TRIALS[name], req, tools)
    old_ids = set(before["attribution"]["joint_pass_ids"])
    new_ids = set(candidate["attribution"]["joint_pass_ids"])
    candidate["paired"] = dict(gained=sorted(new_ids-old_ids), lost=sorted(old_ids-new_ids))
    candidate["holds_ff_peak"] = candidate["worst_output"]["ff"]["current_uA"] <= before["worst_output"]["ff"]["current_uA"]
    candidate["holds_ff_relative_peak"] = (candidate["worst_relative_output"]["ff"]["ratio_to_dc"]
                                           <= before["worst_relative_output"]["ff"]["ratio_to_dc"])
    return dict(requirements=req, candidate=name, baseline=before, candidates={name: candidate})


def capture(out, previous, tools, choice, mos_models=None, poly_model=None):
    if choice not in TRIALS:
        raise ValueError("Choose a measured trial")
    setup_pilots(out, previous, mos_models, poly_model)
    copy_baseline(out, previous)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    result = evaluate(out, choice, tools)
    mos_table.save_json(out / "summary.json", result)
    mos_table.save_json(out / "evidence.json", shaping.evidence_files(out))
    return verify(out)


def verify(out):
    if transfer.read_json(out / "evidence.json") != shaping.evidence_files(out):
        raise ValueError("Archived data differ from the output-sensitivity manifest")
    archived = transfer.read_json(out / "summary.json")
    verified = evaluate(out, archived["candidate"])
    if archived != json.loads(json.dumps(verified)):
        raise ValueError("Replayed data differ from the output-sensitivity report")
    return verified


def compact(report):
    name = report["candidate"]
    cases = {BASELINE: report["baseline"], name: report["candidates"][name]}
    return {label: dict(counts=case["counts"],
                        corner_settling_ns={corner: row["worst_measured_settling_ns"] for corner, row in case["corners"].items()},
                        s063_ff_1p2V_pct=case["s063_ff"]["1.2"], ff_peak=case["worst_output"]["ff"],
                        ff_relative_peak=case["worst_relative_output"]["ff"],
                        ff_injection_uA=case["injection"]["ff"]["peak_charging_uA"], paired=case.get("paired"),
                        failures=list(case["attribution"]["failures"])) for label, case in cases.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    run = commands.add_parser("run")
    run.add_argument("--previous", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--trial", choices=tuple(TRIALS), required=True)
    run.add_argument("--sky130-models", type=Path)
    run.add_argument("--poly-model", type=Path)
    commands.add_parser("verify").add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        tools = {key: transfer.mirror.resolve_tool(key) for key in ("ngspice", "xschem")}
        report = capture(args.out.resolve(), args.previous.resolve(), tools, args.trial, args.sky130_models, args.poly_model)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print(json.dumps(compact(report), indent=2))


if __name__ == "__main__":
    main()
