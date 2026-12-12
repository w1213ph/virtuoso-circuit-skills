"""Size and simulate the same ADC bias interface in SKY130 and GF180MCU, or replay its evidence."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "sky130-current-mirror"
sys.path.insert(0, str(SHARED))

import fetch_models
import matching
import mos_table
import native
import preflight_budget as budget
import run as mirror
import sizing_search as search
import transfer_bench as bench
import transfer_models
from mos_model import GF180, SKY130


PROCESSES = (("sky130", SKY130, mos_table.STATES, fetch_models.LOCK),
             ("gf180", GF180, (("tt", 27, 3.3), ("ss", 85, 2.97), ("ff", -40, 3.3)), transfer_models.LOCK))
LENGTHS = search.LENGTHS
WIDTH_RANGE = search.WIDTH_RANGE
TARGET = 15.0
DEFAULT_REQ = SHARED / "adc-bias.example.json"
VIEW_FILES = {"bench": "TB_BIAS_MIRROR.sch", "core": "BIAS_MIRROR.sch", "symbol": "BIAS_MIRROR.sym"}
# Hash of the SKY130 wrapper generated from this revision's checksummed upstream options.
SKY130_LIBRARY_SHA256 = "c30ecfba52f7afa906e5542fb457449877281d757d1ec2b871f345c4b02cd15a"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def evidence_files(out):
    return {p.relative_to(out).as_posix(): mirror.digest(p) for p in sorted(out.rglob("*"))
            if p.is_file() and p.relative_to(out).parts[0] not in ("models", "evidence.json")}


def load_requirements(path):
    req, _defaults = mirror.load_requirements(path, optional_fields=("min_joint_pass_pct",))
    if req.get("assumed_fields") or req["selection"] != "min_gate_area":
        raise ValueError("Supply confirmed electrical requirements and selection=min_gate_area for this comparison")
    if "min_joint_pass_pct" in req:
        percent = req["min_joint_pass_pct"]
        if not mirror.check_prelayout.finite_number(percent) or not 0 < percent <= 100:
            raise ValueError("min_joint_pass_pct must be a finite number greater than 0 and at most 100")
    return req


def selected_launcher(out, process, selected, *, write=False):
    opener = out / process / "open.sh"
    if selected:
        content = search.selected_opener(selected)
        if write:
            opener.write_bytes(content.encode("utf-8"))
        elif opener.read_text(encoding="utf-8") != content:
            raise ValueError("Schematic launcher differs from selected design: " + process)
    elif opener.exists():
        raise ValueError("A process without a qualified design has a selected launcher: " + process)


def run_or_check_design(out, process, model, states, name, sizing, req, tools, optimize=False):
    folder = out / process / name
    if tools:
        folder.mkdir()
        mos_table.save_json(folder / "sizing.json", sizing)
    elif read_json(folder / "sizing.json") != sizing:
        raise ValueError("Sizing record differs from the specified source lookup: " + process + "/" + name)
    return bench.measure_design(folder, process, model, states, sizing, req, tools, allow_unsettled=optimize)


def evaluate(out, req, tools=None, optimize=False, *, estimate_startup=False):
    report = dict(processes={}, copied_control=None)
    sources = {}
    for process, model, states, lock in PROCESSES:
        root = out / process
        if tools:
            root.mkdir()
            (root / "lut").mkdir()
            shutil.copyfile(str(out / "models" / process / fetch_models.LIB), str(root / "model-library.spice"))
        library = (root / "model-library.spice").read_bytes()
        if process == "sky130" and fetch_models.checksum(library) != SKY130_LIBRARY_SHA256:
            raise ValueError("SKY130 wrapper differs from the pinned upstream geometry scaling and corners")
        if process == "gf180" and library != transfer_models.wrapper():
            raise ValueError("GF180 wrapper differs from the pinned deterministic corner recipe")
        lock_path = SHARED / "models.lock.json" if process == "sky130" else HERE / "gf180-models.lock.json"
        identity = dict(process=process, model_revision=lock["revision"], model_lock_sha256=mirror.digest(lock_path),
                        library_sha256=fetch_models.checksum(library), ngspice_version_sha256=mirror.digest(out / "ngspice-version.txt"))
        designs, points, trials = {}, {}, {}
        lengths = tuple(length for _, length in LENGTHS)
        for state in states:
            corner = state[0]
            if tools:
                rows, _record = mos_table.characterize(root / "lut", bench.library_path(process), tools["ngspice"],
                                                       state, identity, lengths=lengths, model=model)
            else:
                rows = bench.replay_table(root / "lut" / corner, process, model, state, lengths, identity)
            points[corner] = len(rows)
            if estimate_startup and corner == "ss":
                slow_rows = rows
            if corner != "tt":
                continue
            if optimize:
                designs, trials = search.candidates(rows, process, req["reference_uA"])
            else:
                for name, length in LENGTHS:
                    sizing = mos_table.choose(rows, length, req["reference_uA"], TARGET, WIDTH_RANGE)
                    sizing.update(source_process=process, source_corner="tt")
                    designs[name] = sizing
        if estimate_startup:
            predictions = budget.estimate(slow_rows, designs, req)
            preflight_path = root / "PRE_SIM_BUDGET.md"
            table = "\n".join(budget.before_lines(process, predictions, req))
            if tools:
                preflight_path.write_text(table, encoding="utf-8")
                print("{} pre-simulation budget: {}".format(process, preflight_path), flush=True)
            elif preflight_path.read_text(encoding="utf-8") != table:
                raise ValueError("Pre-simulation budget differs from the measured MOS table: " + process)
        results = {name:run_or_check_design(out, process, model, states, name, sizing, req, tools, optimize)
                   for name,sizing in sorted(designs.items())}
        selected = min((n for n in results if results[n]["passed"]),
                       key=lambda n: search.area_rank(n, results[n]), default=None)
        report["processes"][process] = dict(revision=lock["revision"], states=states, points=points,
                                            model=model.nmos, designs=results, selected=selected)
        if estimate_startup:
            report["processes"][process]["preflight_budget"] = predictions
        if optimize:
            report["processes"][process]["trials"] = trials
            report["processes"][process]["diagnostic"] = None if selected else search.diagnostic_candidate(results, req)
            if "min_joint_pass_pct" not in req:
                selected_launcher(out, process, selected, write=bool(tools))
        if selected:
            sources[process] = designs[selected]
        if process == "gf180" and "sky130" in sources:
            copy = dict(sources["sky130"], copied_from="sky130/" + report["processes"]["sky130"]["selected"])
            report["copied_control"] = run_or_check_design(out, process, model, states, "copy-sky130", copy, req, tools, optimize)
    if optimize:
        report["search"] = search.recipe()
    else:
        report["target_gm_id_per_V"] = TARGET
    report.update(requirements=req, width_range_um=WIDTH_RANGE,
                  qualified_in_both=all(p["selected"] is not None for p in report["processes"].values()))
    return report


def markdown(report):
    req = report["requirements"]
    lines = ["# 同一 ADC 偏置接口的跨工艺尺寸复核", "",
             "外部参考 {reference_uA:g} µA，参考节点 {reference_load_fF:g} fF。输出 0.40–1.20 V 时，"
             "镜像误差上限 {max_error_pct:g}%。输出固定 0.80 V，参考电流到达 99% 后，"
             "须在 {max_settling_ns:g} ns 内进入并保持在输出稳态值的 ±1%。".format(**req)]
    if "search" in report:
        return "\n".join(lines + search.result_lines(report))
    lines += ["", "| 工艺 / 尺寸来源 | 单管 W/L (µm) | 两管 ΣWL (µm²) | 查表 ID/W (µA/µm) | TT 参考支路 gm/ID (V⁻¹) | 三工况最大误差 (%) | 最慢建立 (ns) | 结果 |",
              "|---|---:|---:|---:|---:|---:|---:|---|"]
    def line(label, case):
        size = case["sizing"]
        row = size["selected_row"]
        return ("| {} | {:.2f} / {:.2f} | {:.2f} | {:.3f} | {:.2f} | {:.3f} | {:.2f} | {} |".format(
            label, size["width_um"], size["length_um"], size["mirror_pair_gate_area_um2"], row["id_per_width_uA_um"],
            case["corners"]["tt"]["operating_point"]["reference"]["gm_id_per_V"], case["worst_error_pct"],
            case["worst_settling_ns"], "达标" if case["passed"] else "超限"))
    for proc, data in report["processes"].items():
        for name, _length in LENGTHS:
            lines.append(line(proc + " / " + name, data["designs"][name]))
    if report["copied_control"]:
        lines.append(line("gf180 / 照搬 SKY130 尺寸与查表行", report["copied_control"]))
    lines += ["", "查表行取自各自来源的 TT、VDS = 0.65 V、VBS = 0 V、2 µm 参考管。"
              "原理图和 ngspice 工作点分别回读每只管的 W、L；ΣWL 合计两管的栅面积。", ""]
    for proc, data in report["processes"].items():
        chosen = data["selected"]
        if chosen:
            base = proc + "/" + chosen
            lines += ["**{}** 在两档本工艺候选中选中栅面积较小且全部达标的 {}。".format(proc, chosen) +
                      " [核心]({0}/views/BIAS_MIRROR.sch) · [父级测试台]({0}/views/TB_BIAS_MIRROR.sch) · "
                      "[查表工作点与尺寸]({0}/sizing.json)".format(base), ""]
        else:
            lines += ["**{} 的两个本工艺候选均未满足全部要求。**".format(proc), ""]
    lines.extend(["[全部工况、两支路工作点与父级端口回读](summary.json) · [原始文件的 SHA-256](evidence.json)", ""])
    return "\n".join(lines)


def verify_matching(out, report, tool=None):
    recipe = out / "matching-recipe.json"
    if tool:
        mos_table.save_json(recipe, matching.JOINT_RECIPE)
        mos_table.command([tool, "-n", "--version"], out, "matching-ngspice-version.txt")
    recorded = read_json(recipe)
    if recorded not in (matching.RECIPE, matching.JOINT_RECIPE):
        raise ValueError("Mismatch recipe differs from the supported tests and frozen sample population")
    if "min_joint_pass_pct" in report["requirements"] and recorded != matching.JOINT_RECIPE:
        raise ValueError("min_joint_pass_pct requires the paired DC and startup mismatch recipe")
    report["matching"] = matching.evaluate(out, report, tool, joint=recorded == matching.JOINT_RECIPE)
    report["matching"]["ngspice_version_sha256"] = mirror.digest(out / "matching-ngspice-version.txt")


def finish_selection(out, report, *, write=False):
    if "min_joint_pass_pct" in report["requirements"]:
        search.apply_joint_gate(report)
        for process, data in report["processes"].items():
            selected_launcher(out, process, data["selected"], write=write)


def run(args):
    req = load_requirements(args.requirements)
    optimize = args.optimize or "min_joint_pass_pct" in req
    tools = {k:mirror.resolve_tool(k) for k in ("ngspice", "xschem")}
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    mos_table.save_json(out / "requirements.json", req)
    mos_table.command([tools["ngspice"], "-n", "--version"], out, "ngspice-version.txt")
    mos_table.command([tools["xschem"], "--version"], out, "xschem-version.txt")
    fetch_models.prepare(out / "models/sky130", args.sky130_models)
    transfer_models.prepare(out / "models/gf180", args.gf180_models)
    if optimize:
        mos_table.save_json(out / "search.json", search.recipe())
        mos_table.save_json(out / "budget-recipe.json", budget.RECIPE)
    report = evaluate(out, req, tools, optimize=optimize, estimate_startup=optimize)
    if optimize:
        verify_matching(out, report, tools["ngspice"])
    finish_selection(out, report, write=True)
    mos_table.save_json(out / "summary.json", report)
    (out / "RESULTS.md").write_text(markdown(report), encoding="utf-8")
    mos_table.save_json(out / "evidence.json", evidence_files(out))
    return report


def verify(out):
    if read_json(out / "evidence.json") != evidence_files(out):
        raise ValueError("Evidence files differ from their recorded SHA-256 inventory")
    req = load_requirements(out / "requirements.json")
    optimize = (out / "search.json").exists()
    has_matching = (out / "matching-recipe.json").is_file()
    if "min_joint_pass_pct" in req and not (optimize and has_matching):
        raise ValueError("min_joint_pass_pct requires the sizing search and paired mismatch evidence")
    if optimize and read_json(out / "search.json") != search.recipe():
        raise ValueError("Search recipe differs from the supported grid and sizing rules")
    budget_recipe = out / "budget-recipe.json"
    has_budget = budget_recipe.is_file()
    if has_budget and (not optimize or read_json(budget_recipe) != budget.RECIPE):
        raise ValueError("Startup budget recipe differs from the supported pre-simulation estimate")
    report = evaluate(out, req, optimize=optimize, estimate_startup=has_budget)
    if has_matching:
        verify_matching(out, report)
    finish_selection(out, report)
    if read_json(out / "summary.json") != json.loads(json.dumps(report)) or (
            out / "RESULTS.md").read_text(encoding="utf-8") != markdown(report):
        raise ValueError("Published result differs from the independent raw-data replay")
    return report


def locate_view(out, process, kind):
    data = read_json(out / "summary.json")["processes"][process]
    name = data["selected"] or data.get("diagnostic")
    if name is None:
        raise ValueError("No selected or diagnostic schematic for {}. See {}".format(process, out / "RESULTS.md"))
    if not isinstance(name, str) or Path(name).name != name or name in ("", ".", "..") or name not in data["designs"]:
        raise ValueError("Invalid candidate in summary.json for " + process)
    view = (out / process / name / "views" / VIEW_FILES[kind]).resolve()
    if out not in view.parents or not view.is_file():
        raise ValueError("Missing native view inside the output directory: " + str(view))
    return view, bool(data["selected"])


def main(argv=None, *, requirements=DEFAULT_REQ, optimize=False):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    run_cli = commands.add_parser("run", help="Build native views, characterize both PDKs and simulate")
    run_cli.add_argument("--requirements", type=Path, default=requirements)
    run_cli.add_argument("--optimize", action="store_true", default=optimize,
                         help="Sweep legal candidates, then screen paired SKY130 DC and startup mismatch")
    run_cli.add_argument("--sky130-models", type=Path, help="Offline upstream SKY130 inputs matching models.lock.json")
    run_cli.add_argument("--gf180-models", type=Path, help="Offline upstream GF180 tree matching gf180-models.lock.json")
    run_cli.add_argument("--out", type=Path, required=True, help="New output directory")
    commands.add_parser("verify", help="Recompute from the artifact using only Python").add_argument("--out", type=Path, required=True)
    open_cli = commands.add_parser("open", help="Open the selected or diagnostic native view in Xschem")
    open_cli.add_argument("process", choices=tuple(name for name, *_ in PROCESSES))
    open_cli.add_argument("view", choices=tuple(VIEW_FILES), nargs="?", default="bench")
    open_cli.add_argument("--out", type=Path, required=True, help="Existing design output directory")
    open_cli.add_argument("--locate", action="store_true", help="Print the editable file path without launching Xschem")
    args = parser.parse_args(argv)
    if not args.action:
        parser.error("Choose run or verify")
    try:
        args.out = args.out.expanduser().resolve()
        if args.action == "open":
            view, qualified = locate_view(args.out, args.process, args.view)
            report = read_json(args.out / "summary.json")
            data = report["processes"][args.process]
            gate = data.get("matching_gate")
            label = (search.gate_label(gate, english=True) if gate else
                     "DETERMINISTIC PASS" if qualified else "DETERMINISTIC OVER LIMIT")
            print("{}: {}".format(label, view), flush=True)
            print(matching.status(report, args.process, data["selected"] or data.get("diagnostic"), english=True), flush=True)
            if not args.locate:
                xschem = mirror.resolve_tool(os.environ.get("XSCHEM", "xschem"))
                env = dict(os.environ, MIRROR_SCHEMATIC_DIR=str(view.parent))
                subprocess.run([xschem, "--tcl", native.TCL_PATH, str(view)], cwd=str(view.parent), env=env, check=True)
            return 0
        summary = run(args) if args.action == "run" else verify(args.out)
        for proc, data in summary["processes"].items():
            gate = data.get("matching_gate")
            print(proc, "selection:" if gate else "deterministic selection:", data["selected"],
                  "| measured MOS points:", sum(data["points"].values()))
            if gate:
                note = search.gate_label(gate, english=True)
                if "minimum_passing" in gate:
                    note += " | requires at least {minimum_passing}/{samples} paired draws".format(**gate)
                print("  " + note)
            name = data["selected"] or data.get("diagnostic")
            if name:
                case = data["designs"][name]
                dc, tran = search.worst_traces(case)
                metrics = case["corners"][tran]["metrics"]
                elapsed = ("{:.2f}".format(metrics["settling_ns"]) if metrics["settling_ns"] is not None
                           else ">{:.2f}".format(metrics["settling_lower_bound_ns"]))
                print("  {} {} | pair gate area {:.2f} um^2 | error {:.3f}% ({}) | settling {} ns ({})".format(
                    "DETERMINISTIC PASS" if case["passed"] else "DETERMINISTIC OVER LIMIT", name, case["sizing"]["mirror_pair_gate_area_um2"],
                    case["worst_error_pct"], dc, elapsed, tran))
            elif "search" in summary:
                print("  No candidate inside the allowed width range.")
            screened = summary.get("matching", {}).get("joint_all_corners", {}) if proc == "sky130" else {}
            if screened:
                for candidate in screened:
                    print("  " + candidate, "|", matching.status(summary, proc, candidate, english=True))
            else:
                print("  " + matching.status(summary, proc, name, english=True))
        coverage = ("The SKY130 mismatch screen pairs DC current error and startup on each draw."
                    if "joint_all_corners" in summary.get("matching", {}) else "")
        limit = "all requested limits" if "min_joint_pass_pct" in summary["requirements"] else "deterministic limits"
        print("Exit code 0/1 reflects {} in both PDKs.".format(limit), coverage)
        return 0 if summary["qualified_in_both"] else 1
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, subprocess.SubprocessError) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    sys.exit(main())
