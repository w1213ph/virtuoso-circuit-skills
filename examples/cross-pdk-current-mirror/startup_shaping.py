"""Screen timed, series-limited SKY130 charging branches on the 275 fF fixture."""

import argparse
from functools import partial
import json
import os
from pathlib import Path
import random
from shutil import copyfile, copytree
from typing import NamedTuple

import refine_275ff as refine
import transfer
import fetch_models
import matching
import measure
import mos_table
import startup_assist as assist


class Branch(NamedTuple):
    name: str
    pulse_ns: float
    pmos_wl: tuple
    poly_length_um: float = 0


BRANCHES = (
    Branch("direct-12ns", 12, (1.26, 2.00)),
    Branch("direct-9ns", 9, (1.26, 2.00)),
    Branch("direct-10p5ns", 10.5, (1.26, 2.00)),
    Branch("poly10-13ns", 13, (1.26, 2.00), 10),
    Branch("poly18-8ns", 8, (2.52, 0.50), 18),
    Branch("poly18-10ns", 10, (2.52, 0.50), 18),
    Branch("poly22-10ns", 10, (2.52, 0.50), 22),
    Branch("poly50-6ns", 6, (2.52, 0.50), 50),
    Branch("poly65-7ns", 7, (2.52, 0.50), 65),
    Branch("poly80-8p5ns", 8.5, (2.52, 0.50), 80),
)
POLY_NAME = "sky130_fd_pr__res_high_po_0p35"
POLY_SOURCE = "cells/res_high_po/" + POLY_NAME + ".model.spice"
POLY_WIDTH_UM = 0.35
POLY_SEED = 20261212
LOCK_PATH = Path(__file__).resolve().parents[1] / "sky130-ldo/models-passives.lock.json"
_rng = random.Random(POLY_SEED)
POLY_DRAWS = {label: (_rng.gauss(0, 1), _rng.gauss(0, 1)) for label in assist.SAMPLE_IDS}


def recipe():
    return dict(revision=fetch_models.LOCK["revision"], resistor_model=POLY_NAME, resistor_width_um=POLY_WIDTH_UM,
                resistor_sha256=transfer.read_json(LOCK_PATH)["files"][POLY_SOURCE], resistor_seed=POLY_SEED,
                core="length-2p00", branches=[branch._asdict() for branch in BRANCHES])


def prepare_poly(out, model):
    lock = transfer.read_json(LOCK_PATH)
    if lock["revision"] != fetch_models.LOCK["revision"]:
        raise ValueError("The MOS and resistor must be from the same locked SKY130 revision")
    raw = model.read_bytes() if model else fetch_models.fetch(POLY_SOURCE, dict(lock, repository=fetch_models.LOCK["repository"]))
    if fetch_models.checksum(raw) != lock["files"][POLY_SOURCE]:
        raise ValueError("Unexpected SKY130 high-poly model hash")
    directory = out / "models/sky130"
    name = Path(POLY_SOURCE).name
    (directory / name).write_bytes(raw)
    prefixes = (".param sky130_fd_pr__res_high_po__", ".param crpf_precision=", ".param crpfsw_precision_1_1=")
    defaults = [line for line in lock["params"] if line.startswith(prefixes)]
    (directory / "charging-poly.spice").write_text("\n".join([*defaults, '.include "' + name + '"', ""]), encoding="ascii")


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Unexpected startup fixture: " + old)
    return source.replace(old, new)


def shaped_deck(content, state, samples, *, config, pulse, standalone=False):
    if pulse != config.pulse_ns:
        raise ValueError("Pulse does not match its frozen branch")
    generated = assist.assisted_deck(content, state, samples, pulse=pulse, standalone=standalone,
                                    pmos_wl=config.pmos_wl)
    if config.poly_length_um:
        prefix = "../../../" if standalone else "../../../../../"
        generated = replace_once(generated, ".control\n", '.include "' + prefix + 'models/sky130/charging-poly.spice"\n.control\n')
        dims = "w={:g} l={:g} mult=1".format(POLY_WIDTH_UM, config.poly_length_um)
        for label, values in samples:
            main_node = "iref" if standalone else "g" + label
            drain, sensed = "aux_d" + label, "aux_r" + label
            old = "VAM{} {} {} 0".format(label, drain, main_node)
            lines = ["VAM{} {} {} 0".format(label, sensed, main_node)]
            if values is None:
                lines.append("XRL{} {} {} 0 {} {}".format(label, drain, sensed, POLY_NAME, dims))
            else:
                rbody, rcontact = POLY_DRAWS.get(label, (0, 0))
                model = "poly_local_" + label
                lines.extend(["XRL{} {} {} 0 {}".format(label, drain, sensed, model),
                              ".subckt " + model + " p n b",
                              ".param sky130_fd_pr__res_high_po__slope_spectre={:.12g}".format(rbody),
                              ".param sky130_fd_pr__res_high_po__con_slope_spectre={:.12g}".format(rcontact),
                              "Xpoly p n b " + POLY_NAME + " " + dims, ".ends " + model])
            generated = replace_once(generated, old, "\n".join(lines))
    if standalone:
        save = "save v(iout) v(iref) i(vforce) i(vbias) v(vdd)\n"
        generated = replace_once(generated, save, save.rstrip("\n") + " i(vamnominal)\n")
        generated = replace_once(generated, "\necho analysis_complete\n",
                                 "\nwrdata nominal-assist.dat i(vamnominal)\necho analysis_complete\n")
    return generated


def reference_inputs(out, previous):
    out.mkdir(parents=True)
    for name in ("frozen-summary.json", "frozen-recipe.json", "frozen-samples.csv"):
        copyfile(previous / name, out / name)
    copyfile(previous / "matching-samples.csv", out / "direct-samples.csv")


def measure_branch(case, req, sizing, config, tools):
    report = assist.nominal(case, req, sizing, config.pulse_ns, tools,
                            make_deck=partial(shaped_deck, config=config))
    for corner, row in report["corners"].items():
        native = mos_table.table(case / corner / "transient.dat", measure.VECTORS + ("v(vdd)",))
        current = mos_table.table(case / corner / "nominal-assist.dat", ["i(vamnominal)"])
        if [r[0] for r in native] != [r[0] for r in current]:
            raise ValueError("Nominal output and branch waveforms must use the same time axis")
        row["peak_output_uA"] = max(-r[3] for r in native)*1e6
        row["peak_assist_uA"] = max(r[1] for r in current)*1e6
    return report


def screen(out, req, tools):
    width, length = refine.SIZES["length-2p00"]
    sizing = dict(width_um=width, length_um=length, fingers=1, mirror_pair_gate_area_um2=2*width*length)
    return {config.name: measure_branch(out / "sky130" / config.name, req, sizing, config, tools)
            for config in BRANCHES}


def batch_output_peaks(out, name):
    return output_peak_records(out, name)[0]


def output_peak_records(out, name):
    rows = refine.sample_rows(out / "matching-samples.csv")
    controls = [label for label, _ in matching.draws()[:4]]
    fixture = ["v(out)", "v(vdd)", "i(vdd)"]
    peaks = {}
    relative = {}
    by_folder = {}
    for row in rows:
        if row["candidate"] == name:
            by_folder.setdefault(row["raw_directory"], []).append(row)
    for path, group in by_folder.items():
        labels = controls + [row["draw_id"] for row in group]
        vectors = ["i(vsense" + label + ")" for label in labels]
        waveform = mos_table.table(out / path / "startup.dat", fixture + vectors)
        dc = mos_table.table(out / path / "currents.dat", vectors)
        for i, row in enumerate(group, start=1+len(controls)):
            peak = max(sample[i+len(fixture)] for sample in waveform)
            settled = dc[40][i]
            record = dict(draw_id=row["draw_id"], current_uA=peak*1e6, ratio_to_dc=peak/settled)
            corner = row["corner"]
            if corner not in peaks or record["current_uA"] > peaks[corner]["current_uA"]:
                peaks[corner] = record
            if corner not in relative or record["ratio_to_dc"] > relative[corner]["ratio_to_dc"]:
                relative[corner] = record
    return peaks, relative


def evaluate(out, names, tools=None):
    req, _ = refine.frozen_baseline(out)
    pilots = screen(out, req, tools)
    outcome = dict(requirements=req, recipe=recipe(), pilots=pilots, paired={})
    for config in BRANCHES:
        if config.name in names:
            candidate = pilots[config.name]
            if any(row["metrics"]["settling_ns"] is None for row in candidate["corners"].values()):
                raise ValueError("Choose a branch that settles in the nominal observation window: " + config.name)
            study = out / ("paired-" + config.name)
            if tools:
                case = study / "sky130" / config.name
                case.mkdir(parents=True)
                copytree(out / "sky130" / config.name / "views", case / "views")
                os.symlink(str(out / "models"), str(study / "models"), target_is_directory=True)
            report = dict(requirements=req, processes={"sky130": dict(states=refine.STATES,
                                                                     designs={config.name: candidate})})
            boundary = partial(shaped_deck, config=config, pulse=config.pulse_ns)
            report["matching"] = matching.evaluate(study, report, tools["ngspice"] if tools else None, joint=True,
                                                     candidates=(config.name,), configure_deck=boundary)
            report["assist_current"] = assist.assess_switching(study, config.name, config.pulse_ns)
            report["output_peaks"] = batch_output_peaks(study, config.name)
            before = refine.passes_by_case(refine.sample_rows(out / "direct-samples.csv"))["assist-12ns"]
            after = refine.passes_by_case(refine.sample_rows(study / "matching-samples.csv"))[config.name]
            report["paired_vs_direct"] = dict(gained=sorted(after-before), lost=sorted(before-after))
            outcome["paired"][config.name] = report
    return outcome


def capture(out, previous, models, poly_model, names):
    tools = {key: transfer.mirror.resolve_tool(key) for key in ("ngspice", "xschem")}
    reference_inputs(out, previous)
    fetch_models.prepare(out / "models/sky130", models)
    prepare_poly(out, poly_model)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    report = evaluate(out, names, tools)
    mos_table.save_json(out / "summary.json", report)
    mos_table.save_json(out / "evidence.json", evidence_files(out))
    return verify(out)


def evidence_files(out):
    return {name: digest for name, digest in transfer.evidence_files(out).items() if "models" not in Path(name).parts}


def verify(out):
    if transfer.read_json(out / "evidence.json") != evidence_files(out):
        raise ValueError("The archived waveforms differ from their manifest")
    expected = transfer.read_json(out / "summary.json")
    measured = evaluate(out, expected["paired"])
    if expected != json.loads(json.dumps(measured)):
        raise ValueError("Raw transient replay differs from the shaping report")
    return measured


def compact(report):
    result = {name: {corner: tuple(round(v, 3) if v is not None else None for v in (
        values["metrics"]["settling_ns"], values["peak_output_uA"], values["peak_assist_uA"]))
        for corner, values in pilot["corners"].items()} for name, pilot in report["pilots"].items()}
    paired = {name: {"all_corners": case["matching"]["joint_all_corners"][name],
                     "corner_settling_ns": {corner: round(row["worst_measured_settling_ns"], 4)
                                            if row["worst_measured_settling_ns"] is not None else None
                                            for corner, row in case["matching"]["sky130"][name].items()},
                     "switch_peak": case["assist_current"], "output_peak": case["output_peaks"],
                     "lost": case["paired_vs_direct"]["lost"], "gained": case["paired_vs_direct"]["gained"]}
              for name, case in report["paired"].items()}
    return {"pilot_ns_output_uA_assist_uA": result, "paired": paired}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    run = commands.add_parser("run", help="Screen the branches and run selected ones on the frozen draws")
    run.add_argument("--previous", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--sky130-models", type=Path)
    run.add_argument("--poly-model", type=Path)
    run.add_argument("--paired", nargs="*", default=[], choices=tuple(branch.name for branch in BRANCHES))
    commands.add_parser("verify", help="Recompute the archived pilot and paired results").add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "run":
        report = capture(args.out.resolve(), args.previous.resolve(), args.sky130_models, args.poly_model, args.paired)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print(json.dumps(compact(report), indent=2))


if __name__ == "__main__":
    main()
