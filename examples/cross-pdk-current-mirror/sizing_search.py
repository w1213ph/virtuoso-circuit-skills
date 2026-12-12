"""Build a finite, reproducible gm/ID search from measured TT curves."""
import math
import shlex
from decimal import Decimal

import matching
import mos_table
import native
import preflight_budget
from first_order_budget import charge_and_settle


LENGTHS = (("short", 0.50), ("long", 1.00))
WIDTH_RANGE = (0.50, 20.0)
TARGETS = (10, 12, 15, 18, 20, 22)


def recipe():
    return dict(version=1, lengths_um=[v for _, v in LENGTHS], gm_id_targets_per_V=list(TARGETS),
                width_range_um=list(WIDTH_RANGE), width_step_um=0.05,
                source=dict(corner="tt", polarity="N", vds_V=0.65, vbs_V=0), selection="min_gate_area")


def candidates(rows, process, current):
    designs, trials, geometries = {}, {}, {}
    # Keep the familiar short/long names when another target rounds to the same geometry.
    for label, length in LENGTHS:
        for target in (15,) + tuple(t for t in TARGETS if t != 15):
            name = label if target == 15 else "{}-g{}".format(label, target)
            sizing = mos_table.choose(rows, length, current, target, (0, math.inf))
            sizing.update(source_process=process, source_corner="tt")
            width = sizing["width_um"]
            entry = dict(target_gm_id_per_V=target, length_um=length, width_um=width,
                         continuous_width_um=sizing["continuous_width_um"], selected_row=sizing["selected_row"])
            if not WIDTH_RANGE[0] <= width <= WIDTH_RANGE[1]:
                entry["status"] = "outside_width_range"
            elif (length, width) in geometries:
                entry.update(status="same_geometry", design=geometries[length, width])
            else:
                entry.update(status="simulated", design=name)
                geometries[length, width] = name
                designs[name] = sizing
            trials[name] = entry
    return designs, trials


def selected_opener(name=None):
    relative_views = name + "/views" if name else "views"
    return ('#!/bin/sh\nset -eu\n'
            'base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
            'export MIRROR_SCHEMATIC_DIR="$base/' + relative_views + '"\n'
            'case "${1:-bench}" in\n  bench) cell=TB_BIAS_MIRROR.sch ;;\n'
            '  core) cell=BIAS_MIRROR.sch ;;\n  symbol) cell=BIAS_MIRROR.sym ;;\n'
            '  *) echo "Use bench, core, or symbol" >&2; exit 2 ;;\nesac\n'
            'exec "${XSCHEM:-xschem}" --tcl ' + shlex.quote(native.TCL_PATH) + ' "$MIRROR_SCHEMATIC_DIR/$cell"\n')


def area_rank(name, case):
    return (case["sizing"]["mirror_pair_gate_area_um2"], case["worst_error_pct"], case["worst_settling_ns"], name)


def minimum_joint_passes(samples, percent):
    return math.ceil(samples * Decimal(str(percent)) / 100)


def apply_joint_gate(report):
    percent = report["requirements"]["min_joint_pass_pct"]
    observed = report["matching"]["joint_all_corners"]
    for process, data in report["processes"].items():
        deterministic = data["selected"]
        gate = dict(deterministic_selected=deterministic, status="deterministic_over_limit")
        data["matching_gate"] = gate
        if deterministic is None:
            continue
        if process != "sky130":
            gate["status"] = "mismatch_not_evaluated"
            data.update(selected=None, diagnostic=deterministic)
            continue
        designs = data["designs"]
        candidates = [name for name, case in designs.items() if case["passed"]]
        if observed.keys() != set(candidates):
            raise ValueError("Missing paired mismatch evidence for deterministic SKY130 candidates")

        def passing_rank(name):
            return area_rank(name, designs[name])

        samples = matching.JOINT_RECIPE["samples_per_corner"]
        required = minimum_joint_passes(samples, percent)
        passing = [name for name in candidates if observed[name]["joint_passing"] >= required]
        gate.update(samples=samples, minimum_passing=required)
        if passing:
            gate["status"] = "passed"
            data.update(selected=min(passing, key=passing_rank), diagnostic=None)
        else:
            gate["status"] = "mismatch_over_limit"
            diagnostic = min(candidates, key=lambda name: (-observed[name]["joint_passing"], passing_rank(name)))
            data.update(selected=None, diagnostic=diagnostic)
    report["qualified_in_both"] = all(data["selected"] is not None for data in report["processes"].values())


def gate_label(gate, *, english=False):
    label = {
        "passed": ("通过联合失配门槛", "JOINT MISMATCH PASS"),
        "mismatch_over_limit": ("未达到联合失配门槛", "JOINT MISMATCH BELOW THRESHOLD"),
        "mismatch_not_evaluated": ("缺少联合失配验证", "JOINT MISMATCH NOT EVALUATED"),
        "deterministic_over_limit": ("未通过确定性筛选", "DETERMINISTIC OVER LIMIT"),
    }
    return label[gate["status"]][english]


def worst_traces(case):
    metrics = {name: value["metrics"] for name, value in case["corners"].items()}
    dc = max(metrics, key=lambda c: metrics[c]["worst_error_pct"])
    def settling_key(c):
        row = metrics[c]
        return (row["settling_ns"] is None, row.get("settling_lower_bound_ns", row["settling_ns"]))
    return dc, max(metrics, key=settling_key)


def diagnostic_candidate(designs, req):
    """Choose a failed build to inspect without calling it a qualified design."""
    def priority(name):
        case = designs[name]
        error = case["worst_error_pct"]
        time = case["worst_settling_ns"]
        return (max(0, error - req["max_error_pct"]), time if time is not None else math.inf,
                case["sizing"]["mirror_pair_gate_area_um2"], name)
    return min(designs, key=priority, default=None)


def turn_on_budget(case, req):
    size = case["sizing"]
    row = size["selected_row"]
    ref = case["corners"]["ss"]["operating_point"]["reference"]
    capacitance = req["reference_load_fF"] + 2 * row["cgg_fF"] * size["width_um"] / row["width_um"]
    gm_uS = ref["gm_id_per_V"] * ref["current_uA"]
    budget = charge_and_settle(capacitance, ref["vgs_V"], req["reference_uA"], gm_uS)
    return budget["charge_ns"], budget["linear_settling_ns"]


def budget_lines(report):
    req = report["requirements"]
    lines = ["## 开启时间的一阶预算", "",
             "参考电流先给节点充电，约需 `C·VGS/IREF`。参考管导通后按一阶系统进入 1% 稳态带，约需 `ln(100)·C/gm`。"
             "C 包含外部负载和从 TT 查表行按宽度估算的两管 Cgg，VGS 和 gm 取慢角参考管工作点。"
             "这是一阶估算，开启判定以实际瞬态为准。", "",
             "| 工艺 / 候选 | 充电 (ns) | 线性建立 (ns) | 合计 (ns) | 慢角实测 (ns) |",
             "|---|---:|---:|---:|---:|"]
    for proc, data in report["processes"].items():
        for name, case in data["designs"].items():
            charge, linear = turn_on_budget(case, req)
            elapsed = case["corners"]["ss"]["metrics"]["settling_ns"]
            measured = "{:.2f}".format(elapsed) if elapsed is not None else "观察窗内未建立"
            lines.append("| {} / {} | {:.2f} | {:.2f} | {:.2f} | {} |".format(proc, name, charge, linear,
                                                                                 charge + linear, measured))
    lines += ["", "开启速度受参考节点充电及两管共用栅节点的建立限制。GF180 当前 3.3 V 器件的慢角 VGS 可直接从各支路工作点检查。"
                   "若充电已占去大部分时限，应先检查参考节点负载和启动电流，再评估改变两管结构的启动方案。", ""]
    return lines


def result_lines(report):
    lines = ["", "## 按当前规格搜索尺寸", "",
             "每种工艺在 0.50、1.00 µm 两档沟道长度上各查 6 个 gm/ID 目标（10、12、15、18、20、22 V⁻¹）。"
             "按实测 ID/W 求 W，再以 0.05 µm 取整。单指 W 限于 0.50–20 µm，相同 W/L 只测一次。"
             "每个入围尺寸均用独立的原理图、父级网表和三个工况检验。两管栅面积为 2WL。", ""]
    req = report["requirements"]
    scoped = "matching" in report
    gated = "min_joint_pass_pct" in req
    if gated:
        lines += ["尺寸先通过三个确定性工况，再按同一批样本在三个工况同时满足直流与开启的比例筛选。"
                  "联合通过门槛为 **{}%**，达到门槛的候选再按两管栅面积排序。"
                  "比例只适用于本次向量与工况。".format(req["min_joint_pass_pct"]), ""]
    planned = all("preflight_budget" in data for data in report["processes"].values())
    if planned:
        lines = [""] + preflight_budget.comparison_lines(report) + lines[1:]
    elif scoped:
        lines = [""] + budget_lines(report) + lines[1:]
    for proc, data in report["processes"].items():
        lines += ["### " + proc, ""]
        selected = data["selected"]
        gate = data.get("matching_gate")
        if gate and "minimum_passing" in gate:
            lines += ["本工艺至少需 {minimum_passing}/{samples} 个样本联合通过。".format(**gate), ""]
        if selected:
            size = data["designs"][selected]["sizing"]
            base = proc + "/" + selected
            outcome = "通过三个确定性工况且两管栅面积最小" if scoped else "在本次实测范围内达标且两管栅面积最小"
            if gate:
                outcome = "通过确定性工况及联合失配门槛，且两管栅面积最小"
            lines += ["**{}** {}，单管 W/L 为 {:.2f}/{:.2f} µm，两管合计 {:.2f} µm²。".format(
                          selected, outcome, size["width_um"], size["length_um"], size["mirror_pair_gate_area_um2"]),
                      "从结果目录运行 `sh " + proc + "/open.sh bench` 打开父级，将 `bench` 换成 `core` 或 `symbol` 查看核心或符号。"
                      " [核心]({0}/views/BIAS_MIRROR.sch) · [父级]({0}/views/TB_BIAS_MIRROR.sch) · [选中的表行和尺寸]({0}/sizing.json)".format(base), ""]
        elif data["designs"]:
            diagnostic = data["diagnostic"]
            base = proc + "/" + diagnostic
            if gate:
                reason = {
                    "mismatch_over_limit": "以下尺寸的实测联合通过数最高。",
                    "mismatch_not_evaluated": "本工艺的确定性通过尺寸可用来继续补测。",
                    "deterministic_over_limit": "直流达标时先检查最快建立的尺寸，直流均超限时先检查误差最小的尺寸。",
                }[gate["status"]]
                lines += ["**{}。** {} 可打开 **{}** 排查。".format(gate_label(gate), reason, diagnostic),
                          "从结果目录运行 `sh " + base + "/open.sh bench`。"
                          " [核心]({0}/views/BIAS_MIRROR.sch) · [父级测试台]({0}/views/TB_BIAS_MIRROR.sch)".format(base), ""]
            else:
                lines += ["**本次搜索的合法尺寸全部超限。** 可先打开 {} 排查。优先看直流误差达标且建立最快的一版，"
                          "直流均超限时先看误差最小的一版。".format(diagnostic),
                          "从结果目录运行 `sh " + base + "/open.sh bench`。"
                          " [超限的核心]({0}/views/BIAS_MIRROR.sch) · [超限的父级测试台]({0}/views/TB_BIAS_MIRROR.sch)".format(base), ""]
        else:
            lines += ["**全部查表尺寸都超出单指宽度范围，没有本工艺候选可仿真。**", ""]
        if data["designs"]:
            column = "确定性判定" if scoped else "判定"
            lines += ["| 候选 | W/L (µm) | 两管栅面积 (µm²) | 最大误差、输出电压、工况 | 最慢建立、工况 | " + column + " |",
                      "|---|---:|---:|---|---|---|"]
        for name, case in data["designs"].items():
            lines.append(case_line(proc, name, case, req))
        excluded = ["{} ({:.2f} µm)".format(n,t["width_um"]) for n,t in data["trials"].items()
                    if t["status"] == "outside_width_range"]
        duplicates = [n + " → " + t["design"] for n,t in data["trials"].items() if t["status"] == "same_geometry"]
        if excluded:
            lines += ["", "超出单指宽度范围的查表结果：" + "、".join(excluded) + "。"]
        if duplicates:
            lines += ["", "合并为相同 W/L 的候选：" + "、".join(duplicates) + "。"]
        lines.append("")
        if scoped:
            checked = report["matching"].get(proc)
            if isinstance(checked, dict) and checked:
                if "joint_all_corners" in report["matching"]:
                    lines.extend(matching.joint_result_lines(report))
                    if planned and not gated:
                        draws = report["matching"]["joint_all_corners"]
                        eligible = [name for name, count in draws.items() if count["joint_passing"] == count["samples"]]
                        if eligible:
                            qualified = min(eligible, key=lambda name: (data["designs"][name]["sizing"]["mirror_pair_gate_area_um2"], name))
                            lines += [f"整批样本联合通过的最小栅面积尺寸是 **{qualified}**。", ""]
                        else:
                            lines += ["**本次尺寸搜索未找到让整批样本同时满足静态精度和开启时限的尺寸。**", ""]
                else:
                    lines += ["局部失配以同一组抽样在三工况各扫描 0.40–1.20 V，按整段最坏直流误差计数。"
                              "建立时间沿用确定性结果。", ""]
                    lines.extend("- **{}**：{}。".format(name, matching.status(report, proc, name)) for name in checked)
                    lines.append("")
            else:
                lines += ["**未验证局部失配。**", ""]
    if report["copied_control"]:
        copied = "确定性筛选所选尺寸" if gated else "所选尺寸"
        lines += ["### 将 SKY130 {}直接用于 GF180 的对照".format(copied), "",
                  "| 尺寸来源 | W/L (µm) | 两管栅面积 (µm²) | 最大误差、输出电压、工况 | 最慢建立、工况 | 判定 |",
                  "|---|---:|---:|---|---|---|", case_line("gf180", "copy-sky130", report["copied_control"], req), ""]
    lines += ["ΣWL 只计两只 MOS 的栅面积。本次前仿覆盖表内离散尺寸和指定的三个工况。",
              "[输入规格](requirements.json) · [搜索设置](search.json) · [查表记录、工作点和每个工况的结论](summary.json) · [原始文件校验清单](evidence.json)", ""]
    return lines


def case_line(process, name, case, req):
    size = case["sizing"]
    dc_corner, tran_corner = worst_traces(case)
    dc = case["corners"][dc_corner]["metrics"]
    tran = case["corners"][tran_corner]["metrics"]
    reasons = []
    if dc["worst_error_pct"] > req["max_error_pct"]:
        reasons.append("直流误差超限")
    if tran["settling_ns"] is None:
        elapsed = "&gt;{:.2f} ns".format(tran["settling_lower_bound_ns"])
        reasons.append("观察结束仍未建立")
    else:
        elapsed = "{:.2f} ns".format(tran["settling_ns"])
        if tran["settling_ns"] > req["max_settling_ns"]:
            reasons.append("建立超时")
    base = process + "/" + name
    return ("| [{name}]({base}/sizing.json) | {w:.2f} / {l:.2f} | {area:.2f} | "
            "[{error:.3f}% @ {v:.2f} V · {dc}]({base}/{dc}/dc.dat) | "
            "[{elapsed} · {tr}]({base}/{tr}/transient.dat) | {result} |").format(
                name=name, base=base, w=size["width_um"], l=size["length_um"], area=size["mirror_pair_gate_area_um2"],
                error=dc["worst_error_pct"], v=dc["worst_vout_V"], dc=dc_corner, elapsed=elapsed, tr=tran_corner,
                result="、".join(reasons) or "达标")
