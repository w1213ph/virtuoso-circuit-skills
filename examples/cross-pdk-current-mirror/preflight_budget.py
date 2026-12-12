"""Use the measured MOS table to budget the unassisted bias before circuit simulation."""

from first_order_budget import charge_and_settle


RECIPE = dict(version=1, corner="ss", unassisted=True, startup_output_V=0.8, final_fraction=0.01,
              estimation="interpolate_vds_then_diode_current_at_candidate_width")
FIELDS = ("abs_id_uA", "gm_uS", "cgg_fF")


def interpolate(left, right, fraction):
    return tuple(a + fraction*(b-a) for a, b in zip(left, right))


def at_drain(rows, voltage):
    for left, right in zip(rows, rows[1:]):
        lo, hi = left["vds_V"], right["vds_V"]
        if lo <= voltage <= hi:
            fraction = (voltage-lo)/(hi-lo)
            a = [left[key]/left["width_um"] for key in FIELDS]
            b = [right[key]/right["width_um"] for key in FIELDS]
            return interpolate(a, b, fraction)
    return None


def diode_sweep(rows, length):
    curves = {}
    for row in rows:
        if row["polarity"] == "N" and row["length_um"] == length and row["vbs_V"] == 0:
            curves.setdefault(row["abs_vgs_V"], []).append(row)
    sweep = []
    for gate, points in sorted(curves.items()):
        points.sort(key=lambda row: row["vds_V"])
        reference = at_drain(points, gate)
        output = at_drain(points, RECIPE["startup_output_V"])
        if reference and output:
            sweep.append((reference[0], gate, reference[1], reference[2], output[2]))
    return sweep


def candidate_budget(sweep, width, req):
    current = req["reference_uA"]
    density = current/width
    for low, high in zip(sweep, sweep[1:]):
        if low[0] <= density <= high[0] and low[0] < high[0]:
            fraction = (density-low[0])/(high[0]-low[0])
            _, gate, gm_per_width, c_ref, c_out = interpolate(low, high, fraction)
            gate_cap = width*(c_ref+c_out)
            capacitance = req["reference_load_fF"] + gate_cap
            gm = gm_per_width*width
            result = charge_and_settle(capacitance, gate, current, gm, RECIPE["final_fraction"])
            allowed_load = capacitance*req["max_settling_ns"]/result["estimated_ns"]-gate_cap
            return dict(status="estimated", lookup_vgs_V=gate, lookup_gm_uS=gm, gate_cap_fF=gate_cap,
                        reference_load_fF=req["reference_load_fF"], estimated_load_ceiling_fF=allowed_load, **result)
    return dict(status="outside_table", reason="No measured diode-bias interval brackets target current density")


def estimate(rows, designs, req):
    sweeps = {length: diode_sweep(rows, length) for length in {size["length_um"] for size in designs.values()}}
    return {name: candidate_budget(sweeps[size["length_um"]], size["width_um"], req) for name, size in sorted(designs.items())}


def before_lines(process, estimates, req):
    lines = [f"# {process.upper()} 候选仿真前的开启预算", "",
             "在慢角器件表中插值二极管连接参考管的 VGS 和 gm，再按候选宽度估算两管的 Cgg。"
             "总电容包含参考端负载，输出管 Cgg 取 0.80 V。", "",
             f"参考电流 {req['reference_uA']:g} µA，外接 {req['reference_load_fF']:g} fF，开启时限 {req['max_settling_ns']:g} ns。"
             "充电项采用 `C·VGS/IREF`，尾项采用 `ln(100)·C/gm`。", "",
             "| 候选 | VGS (V) | gm (µS) | 两管 Cgg (fF) | 充电 (ns) | 尾项 (ns) | 估算 (ns) | 参考端外接电容估算上限 (fF) |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, row in estimates.items():
        if row["status"] == "estimated":
            lines.append("| {} | {:.3f} | {:.2f} | {:.1f} | {:.2f} | {:.2f} | {:.2f} | {:.1f} |".format(
                name, row["lookup_vgs_V"], row["lookup_gm_uS"], row["gate_cap_fF"], row["charge_ns"],
                row["linear_settling_ns"], row["estimated_ns"], row["estimated_load_ceiling_fF"]))
        else:
            lines.append(f"| {name} | 超出器件表支撑范围 | — | — | — | — | — | — |")
    lines += ["", "该预算用于决定先查负载、充电电流还是电路结构。最终判定使用原始开启波形。", ""]
    return lines


def comparison_lines(report):
    lines = ["## 仿真前预算与实测开启", "",
             "候选仿真前的估算来自慢角器件表。候选仿真结束后，对照慢角开启时间。"
             "最后一列取实测减去仿真前估算。", "",
             "| 工艺 / 候选 | 充电 (ns) | 线性建立 (ns) | 仿真前估算 (ns) | 慢角实测 (ns) | 偏差 (ns) |",
             "|---|---:|---:|---:|---:|---:|"]
    for process, design in report["processes"].items():
        for name, prediction in design["preflight_budget"].items():
            measured = design["designs"][name]["corners"]["ss"]["metrics"]["settling_ns"]
            time = f"{measured:.2f}" if measured is not None else "观察窗内未建立"
            if prediction["status"] == "estimated":
                delta = f"{measured-prediction['estimated_ns']:+.2f}" if measured is not None else "—"
                lines.append(f"| {process} / {name} | {prediction['charge_ns']:.2f} | {prediction['linear_settling_ns']:.2f} | "
                             f"{prediction['estimated_ns']:.2f} | {time} | {delta} |")
            else:
                lines.append(f"| {process} / {name} | — | — | 超出器件表支撑范围 | {time} | — |")
    lines += ["", "[SKY130 仿真前预算](sky130/PRE_SIM_BUDGET.md) · [GF180 仿真前预算](gf180/PRE_SIM_BUDGET.md)", ""]
    return lines
