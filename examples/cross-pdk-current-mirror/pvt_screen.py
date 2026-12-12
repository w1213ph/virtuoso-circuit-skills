"""Screen the frozen 275 fF SKY130 bias on an independent nominal PVT grid."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import product
import json
import math
from pathlib import Path
from shutil import copytree

import output_sensitivity
import startup_feedback
import startup_shaping as shaping
import startup_supply
from startup_shaping import fetch_models, matching, measure, mos_table, refine, transfer
import native
import transfer_bench as bench
from mos_model import SKY130


HERE = Path(__file__).resolve().parent
PLAN_PATH = HERE / "pvt-275ff.json"
SKEW_LOCK = HERE / "sky130-skew.lock.json"
CORNERS = fetch_models.CORNERS + ("sf", "fs")
STARTUP_DECKS = {"timed": shaping.shaped_deck, startup_feedback.CONTROL: startup_feedback.feedback_deck,
                 startup_supply.CONTROL: startup_supply.limited_deck}
STARTUP_CONTROLS = tuple(STARTUP_DECKS)


def startup_deck(plan):
    choice = plan.get("startup_control", "timed")
    if not isinstance(choice, str) or choice not in STARTUP_DECKS:
        raise ValueError("Unknown startup control: " + str(choice))
    return STARTUP_DECKS[choice]


def numeric_axis(values, name):
    if (not isinstance(values, list) or not values or any(type(x) not in (int, float) or not math.isfinite(x) for x in values)
            or len(set(values)) != len(values)):
        raise ValueError("Expected distinct finite points on " + name)
    return values


def scenarios(plan):
    corners = plan["process_corners"]
    if (not isinstance(corners, list) or not corners or any(corner not in CORNERS for corner in corners)
            or len(set(corners)) != len(corners)):
        raise ValueError("Choose distinct pinned SKY130 process corners")
    temps = numeric_axis(plan["temperature_C"], "temperature_C")
    supplies = numeric_axis(plan["supply_V"], "supply_V")
    if any(not 0 < value <= 1.95 for value in supplies):
        raise ValueError("This assist fixture uses SKY130 1.8 V devices within a 1.95 V supply ceiling")
    if plan["coverage"] != "nominal_devices":
        raise ValueError("This screen checks nominal devices at each PVT point")
    return list(product(corners, temps, supplies))


def case_name(state):
    corner, temperature, supply = state
    return "{}_{}C_{}V".format(corner, temperature, supply)


def prepare_models(out, previous, mos_models=None, skew_models=None, poly_model=None):
    base = out / "models/sky130"
    archived = previous / "models/sky130"
    if archived.is_dir() and mos_models is None:
        fetch_models.verify(archived)
        copytree(archived, base)
    else:
        fetch_models.prepare(base, mos_models)
    if poly_model is None and (archived / Path(shaping.POLY_SOURCE).name).is_file():
        poly_model = archived / Path(shaping.POLY_SOURCE).name
    shaping.prepare_poly(out, poly_model)
    lock = transfer.read_json(SKEW_LOCK)
    if lock["revision"] != fetch_models.LOCK["revision"]:
        raise ValueError("Skew corners must use the original SKY130 model revision")
    for name, checksum in lock["files"].items():
        raw = (skew_models / name).read_bytes() if skew_models else fetch_models.fetch(name, lock)
        if fetch_models.checksum(raw) != checksum:
            raise ValueError("Unverified SKY130 skew model " + name)
        (base / name).write_bytes(raw)
    library = fetch_models.model_library(base, corners=CORNERS)
    (base / fetch_models.LIB).write_bytes(library)
    (out / "model-library.spice").write_bytes(library)
    return dict(revision=lock["revision"], library_sha256=fetch_models.checksum(library),
                original_lock_sha256=transfer.mirror.digest(fetch_models.HERE / "models.lock.json"),
                skew_lock_sha256=transfer.mirror.digest(SKEW_LOCK), resistor_sha256=shaping.recipe()["resistor_sha256"])


def preserve_design(out, previous):
    original = output_sensitivity.verify(previous)
    name = original["candidate"]
    case = original["candidates"][name]
    if not case["counts"]["joint_passing"]:
        raise ValueError("Choose an archived mirror design with a measured baseline")
    copytree(previous / "sky130" / name / "views", out / "views")
    mos_table.save_json(out / "design.json", dict(name=name, requirements=original["requirements"], geometry=case["geometry"],
                                                 startup=case["startup"], reference_counts=case["counts"]))


def measure_case(out, design, netlist, state, tool=None, *, make_deck=shaping.shaped_deck):
    req = design["requirements"]
    trial = output_sensitivity.Trial(**design["startup"])
    branch = output_sensitivity.branch(design["name"], trial)
    folder = out / "sky130/pvt" / case_name(state)
    source = bench.circuit_deck("sky130", SKY130, state, netlist, req)
    deck = make_deck(source, state, [("nominal", None)], pulse=branch.pulse_ns, config=branch, standalone=True)
    if tool:
        folder.mkdir(parents=True)
        mos_table.simulate(tool, folder, deck)
    elif (folder / "input.spice").read_text(encoding="utf-8") != deck:
        raise ValueError("PVT testbench differs from the measured design and plan")
    vectors = measure.VECTORS + ("v(vdd)",)
    dc = mos_table.table(folder / "dc.dat", vectors)
    transient = mos_table.table(folder / "transient.dat", vectors)
    _, temp, vdd = state
    result = measure.sample_metrics(dc, transient, vdd, req["reference_uA"], req["max_error_pct"],
                                    req["max_settling_ns"], allow_unsettled=True)
    steady = result["output_current_uA_at_0p8V"]
    peak = max(-row[3] for row in transient)*1e6
    assist = mos_table.table(folder / "nominal-assist.dat", ["i(vamnominal)"])
    if [row[0] for row in assist] != [row[0] for row in transient]:
        raise ValueError("Assist and output data use different time axes")
    passes = dict(dc=result["worst_error_pct"] <= req["max_error_pct"], settling=result["settling_ns"] is not None
                  and result["settling_ns"] <= req["max_settling_ns"])
    record = dict(model_corner=state[0], temperature_C=temp, supply_V=vdd, metrics=result, peak_output_uA=peak,
                  overshoot_pct=100*(peak/steady-1), peak_assist_uA=max(row[1] for row in assist)*1e6, passed=passes,
                  raw_directory=folder.relative_to(out).as_posix())
    if make_deck == startup_supply.limited_deck:
        record["peak_aux_supply"] = startup_supply.nominal_peak(folder, transient)
    return record


def paired_campaign(out, report, tool=None, *, make_deck=shaping.shaped_deck):
    selection = transfer.read_json(out / "paired-plan.json")
    rows = {Path(row["raw_directory"]).name: row for row in report["cases"]}
    names = selection["conditions"]
    if (not isinstance(names, list) or not names or any(not isinstance(name, str) or name not in rows for name in names)
            or len(names) != len(set(names))
            or selection["recipe"] != matching.JOINT_RECIPE):
        raise ValueError("Select distinct PVT points and the frozen local-mismatch recipe")
    design = report["design"]
    name = design["name"]
    trial = output_sensitivity.Trial(**design["startup"])
    configure = partial(make_deck, config=output_sensitivity.branch(name, trial), pulse=trial.pulse_ns)
    result = {}
    joint = set(label for label, _ in matching.draws()[4:])
    for case in names:
        nominal = rows[case]
        corner = nominal["model_corner"]
        state = (corner, nominal["temperature_C"], nominal["supply_V"])
        stage = out / "paired" / case
        if tool:
            copytree(out / "views", stage / "sky130" / name / "views")
            copytree(out / "models", stage / "models")
        case_design = {name: {"corners": {corner: {"metrics": nominal["metrics"]}}}}
        fixture = dict(requirements=design["requirements"], processes={"sky130": dict(states=(state,), designs=case_design)})
        measured = matching.evaluate(stage, fixture, tool, joint=True, candidates=(name,), configure_deck=configure)
        absolute, relative = shaping.output_peak_records(stage, name)
        sample_rows = refine.sample_rows(stage / "matching-samples.csv")
        passed = {row["draw_id"] for row in sample_rows if row["joint_pass"] == "True"}
        joint &= passed
        result[case] = dict(matching=measured["sky130"][name][corner], peak_output=absolute[corner],
                            peak_relative_output=relative[corner], failing_draw_ids=sorted(
                                {row["draw_id"] for row in sample_rows} - passed))
        if make_deck == startup_supply.limited_deck:
            result[case]["peak_aux_supply"] = startup_supply.paired_peaks(stage, sample_rows, write=bool(tool))
    return dict(samples=matching.RECIPE["samples_per_corner"], joint_passing=len(joint),
                jointly_passing_ids=sorted(joint), conditions=result)


def evaluate(out, tool=None, *, paired_tool=None):
    plan = transfer.read_json(out / "pvt-plan.json")
    states = scenarios(plan)
    make_deck = startup_deck(plan)
    design = transfer.read_json(out / "design.json")
    geometry = design["geometry"]
    req = design["requirements"]
    netlist = (out / "views/TB_BIAS_MIRROR.spice").read_text(encoding="utf-8")
    native.audit(netlist, geometry["width_um"], geometry["length_um"], req["reference_load_fF"], req["max_settling_ns"],
                 output_wl=geometry.get("output_wl_um"))
    identity = transfer.read_json(out / "model-provenance.json")
    if (identity["library_sha256"] != transfer.mirror.digest(out / "model-library.spice")
            or identity["skew_lock_sha256"] != transfer.mirror.digest(SKEW_LOCK)):
        raise ValueError("The PVT library or corner lock differs from the measured model provenance")
    if tool:
        def run(state):
            return measure_case(out, design, netlist, state, tool, make_deck=make_deck)
        with ThreadPoolExecutor(max_workers=3) as pool:
            cases = list(pool.map(run, states))
    else:
        cases = [measure_case(out, design, netlist, state, make_deck=make_deck) for state in states]
    counts = dict(total=len(cases), dc=sum(row["passed"]["dc"] for row in cases),
                  settling=sum(row["passed"]["settling"] for row in cases), joint=sum(all(row["passed"].values()) for row in cases))
    report = dict(plan=plan, design=design, identity=identity, counts=counts, cases=cases)
    if make_deck == startup_feedback.feedback_deck:
        report["startup_configuration"] = startup_feedback.recipe()
    elif make_deck == startup_supply.limited_deck:
        report["startup_configuration"] = startup_supply.recipe()
    if (out / "paired-plan.json").is_file():
        report["paired"] = paired_campaign(out, report, paired_tool, make_deck=make_deck)
    return report


def capture(out, previous, tool, plan, mos_models=None, skew_models=None, poly_model=None):
    scenarios(plan)
    startup_deck(plan)
    if out == previous or previous in out.parents:
        raise ValueError("Use a new PVT directory outside the measured baseline")
    out.mkdir(parents=True)
    identity = prepare_models(out, previous, mos_models, skew_models, poly_model)
    preserve_design(out, previous)
    mos_table.save_json(out / "pvt-plan.json", plan)
    mos_table.save_json(out / "model-provenance.json", identity)
    mos_table.command([tool, "-n", "--version"], out, "ngspice-version.txt")
    result = evaluate(out, tool)
    mos_table.save_json(out / "summary.json", result)
    mos_table.save_json(out / "evidence.json", shaping.evidence_files(out))
    return verify(out)


def extend(out, measured, tool, conditions):
    if out == measured or measured in out.parents:
        raise ValueError("Use a new paired directory outside the nominal archive")
    nominal = verify(measured)
    if "paired" in nominal:
        raise ValueError("Use a nominal PVT archive as the start of the paired test")
    copytree(measured, out)
    if not (out / "models").is_dir() and prepare_models(out, measured) != nominal["identity"]:
        raise ValueError("The downloaded models differ from the nominal PVT provenance")
    mos_table.save_json(out / "paired-plan.json", dict(conditions=conditions, recipe=matching.JOINT_RECIPE))
    mos_table.command([tool, "-n", "--version"], out, "paired-ngspice-version.txt")
    report = evaluate(out, paired_tool=tool)
    mos_table.save_json(out / "summary.json", report)
    mos_table.save_json(out / "evidence.json", shaping.evidence_files(out))
    return verify(out)


def verify(out):
    if transfer.read_json(out / "evidence.json") != shaping.evidence_files(out):
        raise ValueError("PVT evidence differs from its recorded file hashes")
    result = evaluate(out)
    if result != transfer.read_json(out / "summary.json"):
        raise ValueError("PVT report differs from the waveform replay")
    return result


def compact(report):
    rows = report["cases"]
    def startup_order(row):
        measured = row["metrics"]
        return measured["settling_ns"] is None, measured.get("settling_lower_bound_ns", measured["settling_ns"])

    short = dict(counts=report["counts"], worst_dc=max(rows, key=lambda r: r["metrics"]["worst_error_pct"]),
                 worst_settling=max(rows, key=startup_order), peak_output=max(rows, key=lambda r: r["peak_output_uA"]))
    if "peak_aux_supply" in rows[0]:
        short["peak_aux_supply"] = max(rows, key=lambda row: row["peak_aux_supply"]["current_uA"])
    if "paired" in report:
        paired = report["paired"]
        short["paired"] = dict(samples=paired["samples"], joint_passing=paired["joint_passing"], conditions=paired["conditions"])
    return short


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    run = commands.add_parser("run")
    run.add_argument("--previous", required=True, type=Path)
    run.add_argument("--out", required=True, type=Path)
    run.add_argument("--plan", type=Path, default=PLAN_PATH)
    run.add_argument("--startup-control", choices=STARTUP_CONTROLS, help="Select the measured startup branch")
    run.add_argument("--sky130-models", type=Path)
    run.add_argument("--skew-models", type=Path)
    run.add_argument("--poly-model", type=Path)
    paired = commands.add_parser("paired", help="Extend a nominal run with the frozen 200 samples at selected PVT points")
    paired.add_argument("--nominal", required=True, type=Path)
    paired.add_argument("--out", required=True, type=Path)
    paired.add_argument("--condition", action="append", required=True)
    commands.add_parser("verify").add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "run":
        plan = transfer.read_json(args.plan)
        if args.startup_control:
            plan["startup_control"] = args.startup_control
        report = capture(args.out.resolve(), args.previous.resolve(), transfer.mirror.resolve_tool("ngspice"),
                         plan, args.sky130_models, args.skew_models, args.poly_model)
    elif args.action == "paired":
        report = extend(args.out.resolve(), args.nominal.resolve(), transfer.mirror.resolve_tool("ngspice"), args.condition)
    elif args.action == "verify":
        report = verify(args.out.resolve())
    else:
        parser.error("Choose run or verify")
    print(json.dumps(compact(report), indent=2))


if __name__ == "__main__":
    main()
