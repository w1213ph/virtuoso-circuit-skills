"""Test a pulsed SKY130 PMOS in the 275 fF reference node's charging path."""

import argparse
from functools import partial
import json
from pathlib import Path
import random
from shutil import copyfile

import refine_275ff as refine
import transfer
import fetch_models
import matching
import measure
import mos_table
import native
import transfer_bench as bench
from mos_model import SKY130


PMOS_WL = (1.26, 2.0)
PULSE_NS = (12, 18)
PMOS_SEED = 20261211
SAMPLE_IDS = [name for name, _ in matching.draws()[4:]]
_rng = random.Random(PMOS_SEED)
PMOS_DRAWS = {name: tuple(_rng.gauss(0, 1) for _ in matching.PARAMETERS) for name in SAMPLE_IDS}


def assisted_deck(content, state, samples, *, pulse, standalone=False, pmos_wl=PMOS_WL):
    _, _, supply = state
    header = '.control\n'
    if content.count(header) != 1:
        raise ValueError("Expected a single simulator control section")
    additions = ["VAUX aux_vdd 0 DC {:g}".format(supply),
                 "VEN assist_n 0 DC {0:g} PULSE({0:g} 0 10n 0.2n 0.2n {1:g}n 2u)".format(supply, pulse)]
    width, length = pmos_wl
    dimensions = "w={:g} l={:g} nf=1 ad={:g} as={:g} pd={:g} ps={:g}".format(
        width, length, width*0.30, width*0.30, 2*(width+0.30), 2*(width+0.30))
    currents = []
    for label, values in samples:
        gate = "iref" if standalone else "g" + label
        sense, drain = "VAM" + label, "aux_d" + label
        currents.append("i({})".format(sense.lower()))
        additions.append("{} {} {} 0".format(sense, drain, gate))
        prefix = "XAS{} {} assist_n aux_vdd aux_vdd ".format(label, drain)
        if values is None:
            additions.append(prefix + SKY130.pmos + " " + dimensions)
        else:
            wrapper = "aux_local_" + label
            additions.extend([prefix + wrapper, ".subckt " + wrapper + " d g s b"])
            for key, draw in zip(matching.PARAMETERS, PMOS_DRAWS.get(label, (0, 0, 0))):
                additions.append(".param {}__{}_slope_spectre={:.12g}".format(SKY130.pmos, key, draw))
            additions.extend(["Xdevice d g s b " + SKY130.pmos + " " + dimensions + " mult=1", ".ends " + wrapper])
    changed = content.replace(header, "\n".join(additions) + "\n" + header)
    if not standalone:
        ending = "\necho analysis_complete\n"
        if changed.count(ending) != 1:
            raise ValueError("Missing end of simulator analysis")
        changed = changed.replace(ending, "\nwrdata assist.dat v(assist_n) " + " ".join(currents) + ending)
    return changed


def nominal(case, req, sizing, pulse, tools, *, make_deck=assisted_deck):
    views = case / "views"
    fixture = req["reference_load_fF"], req["max_settling_ns"]
    if tools:
        case.mkdir(parents=True)
        native.build(views, sizing, tools["xschem"], *fixture, model=SKY130)
    netlist = (views / "TB_BIAS_MIRROR.spice").read_text(encoding="utf-8")
    width, length = sizing["width_um"], sizing["length_um"]
    readback, _ = native.audit(netlist, width, length, *fixture, SKY130, output_wl=sizing.get("output_wl_um"))
    readback["parent_leads"] = native.leads(views)
    corners = {}
    for state in refine.STATES:
        corner, _, supply = state
        folder = case / corner
        base = bench.circuit_deck("sky130", SKY130, state, netlist, req)
        content = make_deck(base, state, [("nominal", None)], pulse=pulse, standalone=True)
        if tools:
            folder.mkdir()
            mos_table.simulate(tools["ngspice"], folder, content)
        elif (folder / "input.spice").read_text(encoding="utf-8") != content:
            raise ValueError("Assist fixture or timing differs from the recorded design")
        vectors = measure.VECTORS + ("v(vdd)",)
        metrics = measure.sample_metrics(mos_table.table(folder / "dc.dat", vectors),
                                         mos_table.table(folder / "transient.dat", vectors), supply,
                                         req["reference_uA"], req["max_error_pct"], req["max_settling_ns"],
                                         allow_unsettled=True)
        corners[corner] = dict(metrics=metrics, operating_point=bench.operating_point(
            folder / "op.dat", SKY130, sizing, req, metrics))
    return dict(sizing=sizing, native_readback=readback, corners=corners)


def assess_switching(out, name, pulse):
    result = {}
    draws = matching.draws()
    size = matching.RECIPE["samples_per_deck"]
    for corner, _, supply in refine.STATES:
        peak, late = 0.0, 0.0
        for i in range(0, len(SAMPLE_IDS), size):
            labels = [name for name, _ in draws[:4]] + SAMPLE_IDS[i:i+size]
            folder = out / "sky130" / name / corner / "matching" / "batch-{:03d}".format(i)
            rows = mos_table.table(folder / "assist.dat", ["v(assist_n)", *("i(vam"+label+")" for label in labels)])
            if (not any(row[0] > 10e-9 and abs(row[1]) < 1e-6 for row in rows)
                    or any(abs(row[1]-supply) > 1e-6 for row in rows
                           if row[0] < 9e-9 or row[0] >= (11+pulse)*1e-9)):
                raise ValueError("Measured assist switch does not return to its off state")
            peak = max(peak, max(max(row[6:]) for row in rows))
            late = max(late, max(max(map(abs, row[6:])) for row in rows if row[0] >= 100e-9))
        result[corner] = dict(peak_charging_uA=peak*1e6, late_abs_current_nA=late*1e9)
    return result


def study(out, tools=None):
    req, old_pass = refine.frozen_baseline(out)
    control = transfer.read_json(out / "assist-plan.json")
    if control != plan(control["candidate"]):
        raise ValueError("The pulse and independent PMOS draw recipe differs from the supported study")
    width, length = refine.SIZES[control["candidate"]]
    sizing = dict(width_um=width, length_um=length, fingers=1, mirror_pair_gate_area_um2=2*width*length)
    pilots = {str(pulse): nominal(out / "sky130" / ("assist-{:g}ns".format(pulse)), req, sizing, pulse, tools)
              for pulse in control["pulse_choices_ns"]}
    def worst(pulse):
        times = [row["metrics"]["settling_ns"] for row in pilots[str(pulse)]["corners"].values()]
        return max(float("inf") if t is None else t for t in times)

    pulse = min(PULSE_NS, key=lambda item: (worst(item) > req["max_settling_ns"],
                                          item if worst(item) <= req["max_settling_ns"] else worst(item)))
    name = "assist-{:g}ns".format(pulse)
    report = dict(requirements=req, candidate=control["candidate"], chosen_pulse_ns=pulse, nominal_pilots=pilots,
                  processes={"sky130": dict(states=refine.STATES, designs={name:pilots[str(pulse)]})})
    report["matching"] = matching.evaluate(out, report, tools["ngspice"] if tools else None, joint=True,
                                         candidates=(name,), configure_deck=partial(assisted_deck, pulse=pulse))
    report["switching"] = assess_switching(out, name, pulse)
    passing = refine.passes_by_case(refine.sample_rows(out / "matching-samples.csv"))[name]
    unassisted = refine.passes_by_case(row for row in refine.sample_rows(out / "unassisted-samples.csv")
                                      if row["candidate"] == control["candidate"])[control["candidate"]]
    report["paired_vs_baseline"] = dict(gained=sorted(passing-old_pass), lost=sorted(old_pass-passing))
    report["paired_vs_unassisted"] = dict(gained=sorted(passing-unassisted), lost=sorted(unassisted-passing))
    return report


def plan(name):
    if name not in refine.SIZES:
        raise ValueError("Choose a measured geometry from the 275 fF comparison")
    return dict(candidate=name, pmos_wl_um=list(PMOS_WL), pulse_choices_ns=list(PULSE_NS), pmos_seed=PMOS_SEED)


def run(out, size_study, candidate, sky130_models):
    tools = {key: transfer.mirror.resolve_tool(key) for key in ("ngspice", "xschem")}
    out.mkdir(parents=True)
    for name in ("frozen-summary.json", "frozen-recipe.json", "frozen-samples.csv"):
        copyfile(size_study / name, out / name)
    copyfile(size_study / "matching-samples.csv", out / "unassisted-samples.csv")
    fetch_models.prepare(out / "models/sky130", sky130_models)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    mos_table.save_json(out / "assist-plan.json", plan(candidate))
    report = study(out, tools)
    mos_table.save_json(out / "summary.json", report)
    mos_table.save_json(out / "evidence.json", transfer.evidence_files(out))
    return verify(out)


def verify(out):
    if transfer.read_json(out / "evidence.json") != transfer.evidence_files(out):
        raise ValueError("Assist-study evidence differs from its manifest")
    result = study(out)
    if transfer.read_json(out / "summary.json") != json.loads(json.dumps(result)):
        raise ValueError("Raw switch and mismatch evidence differs from the report")
    return result


def print_report(report):
    for pulse, pilot in report["nominal_pilots"].items():
        times = {c: record["metrics"]["settling_ns"] for c, record in pilot["corners"].items()}
        print("Pulse {} ns, nominal corner settling (ns): {}".format(pulse, times))
    print("Geometry:", report["candidate"], "| selected pulse (ns):", report["chosen_pulse_ns"])
    print("Paired counts:", report["matching"]["joint_all_corners"])
    print("Switch-current evidence:", report["switching"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    experiment = commands.add_parser("run", help="Measure the two nominal pulses and one paired population")
    experiment.add_argument("--sizes", type=Path, required=True)
    experiment.add_argument("--candidate", choices=tuple(refine.SIZES), required=True)
    experiment.add_argument("--sky130-models", type=Path)
    experiment.add_argument("--out", type=Path, required=True)
    commands.add_parser("verify", help="Review the saved assist waveforms").add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        report = run(args.out.resolve(), args.sizes.resolve(), args.candidate, args.sky130_models)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print_report(report)


if __name__ == "__main__":
    main()
