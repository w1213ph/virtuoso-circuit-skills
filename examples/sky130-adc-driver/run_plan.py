"""Rebuild a frozen ADC driver and use the common executor and acceptance plan."""

import argparse
from functools import partial
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "sky130-current-mirror"), str(HERE.parents[1] / "skills/paper-to-virtuoso/scripts")]
import bench
import check_prelayout as checks
import driver
import fetch_models
from mos_table import simulate, table
import precision
import run_prelayout


LOOP = "ADC 环路相位裕量"
TRACK = "ADC 跟踪建立"
HOLD = "ADC 保持误差余量"
STATIC_MEASUREMENTS = (
    ("midpoint_offset", "ADC 静态中点偏移", "两端点拟合线在输入中点处相对单位增益线的偏移", "max_midpoint_offset_mV"),
    ("gain_error", "ADC 静态增益误差", "两端点拟合线的斜率相对单位增益的误差", "max_gain_error_pct"),
    ("endpoint_residual", "ADC 静态端点拟合残差", "采样电压与两端点拟合线之间的最大误差", "max_endpoint_residual_mV"),
)


def conditions(spec, requirements):
    points = spec.get("operating_points")
    if not isinstance(points, list) or not points:
        raise ValueError("Declare the ADC operating points as corner, temperature and supply tuples")
    keys = ("corner", "temperature_C", "supply_V")
    seen = set()
    for point in points:
        if (not isinstance(point, dict) or set(point) != set(keys) or point["corner"] not in fetch_models.CORNERS
                or not all(checks.finite_number(point[key]) for key in keys[1:])
                or point["supply_V"] <= requirements["input_high_V"]):
            raise ValueError("Each ADC point needs a supported model corner, finite temperature and supply above the input")
        key = tuple(point[key] for key in keys)
        if key in seen:
            raise ValueError("ADC operating points must be distinct")
        seen.add(key)
    return points


def full_scale_static(spec, requirements, points):
    budgets = [field for _, _, _, field in STATIC_MEASUREMENTS]
    if not isinstance(spec, dict) or set(spec) != {"range_V", "samples", *budgets}:
        raise ValueError("Specify full_scale_static using full-scale-static.example.json")
    interval, samples = spec["range_V"], spec["samples"]
    if (not isinstance(interval, list) or len(interval) != 2 or not all(checks.finite_number(v) for v in interval)
            or not 0 <= interval[0] <= requirements["input_low_V"] < requirements["input_high_V"] <= interval[1]
            or interval[1] >= min(point["supply_V"] for point in points)
            or not math.isclose(interval[1] - interval[0], requirements["full_scale_span_V"], rel_tol=1e-9)):
        raise ValueError("The DC range must span full scale, include both dynamic input levels and fit each supply")
    if type(samples) is not int or samples < 3 or not all(checks.finite_number(spec[key]) and spec[key] > 0 for key in budgets):
        raise ValueError("Declare at least three DC levels and positive static error limits")
    return spec


def draft_plan(requirements, points, static=None):
    limits = bench.budget(requirements)
    half_lsb = limits["half_lsb_mV"] * 1e-3
    intervals, _ = bench.schedule(requirements)
    tests, sweeps = [], []
    for index, point in enumerate(points, 1):
        case = f"point-{index:03d}"
        fixed = dict(process="sky130", sample_cap_pF=requirements["sample_cap_pF"], output_cap_pF=bench.FIXED_OUTPUT_PF)
        axes = {key: [value] for key, value in point.items()}
        common = dict(testbench="TB_ADRV_SAMPLE")
        sweeps.append(dict(metric=LOOP, axes={**axes, "mode": ["track", "hold"]}, test_template={
            **common, "id": case + "-loop", "analysis": "ac", "unit": "deg", "conditions": fixed,
            "inputs": [case + "/${mode}/input.spice"], "measurement": "0 dB 下降交越处的相位裕量",
            "target": {"confirmed": True, "source": "ADC 规格", "limits": {">=": requirements["min_phase_margin_deg"]}},
            "recompute": {"method": "loop_phase_margin", "file": case + "/${mode}/return-ratio.csv", "real": "loop_real",
                          "imag": "loop_imag", "return_sign": 1, "range_Hz": [10, 1e10], "max_step_decades": .0167},
        }))
        for metric in (TRACK, HOLD):
            sweeps.append(dict(metric=metric, axes={**axes, "edge": ["up", "down"]}))
        for edge, (start, end), value in zip(("up", "down"), intervals,
                                             (requirements["input_high_V"], requirements["input_low_V"])):
            context = dict(fixed, **point, mode="track", edge=edge)
            transient = dict(common, analysis="tran", conditions=context, inputs=[case + "/track/input.spice"])
            s = 1e-9
            tests.append(dict(transient, id=f"{case}-track-{edge}", metric=TRACK, unit="ns",
                              measurement="采样电容在跟踪窗口最后一次进入半 LSB 带的时间",
                              target=dict(source="ADC 规格", confirmed=True, limits={"<=": requirements["track_ns"]}),
                              recompute=dict(method="settling_time", file=case + "/track/transient.dat", signal="v(sample)",
                                             target=value, tolerance=half_lsb, start_s=start*s, stop_s=end*s,
                                             max_step_s=1.01*bench.STEP_NS*s)))
            hold = end + bench.EDGE_NS
            hold_window = [hold*s, (hold + requirements["hold_ns"])*s]
            tests.append(dict(transient, id=f"{case}-hold-{edge}", metric=HOLD, unit="mV",
                              measurement="保持期内采样电压减输入电压，距 ±半 LSB 的最小余量",
                              target=dict(source="ADC 规格", confirmed=True, limits={">=": 0}),
                              recompute=dict(method="terminal_voltage_margin", file=case + "/track/sample.csv",
                                             positive="sample_V", negative="input_V", bounds_V=[-half_lsb, half_lsb],
                                             window_s=hold_window, max_step_s=1.01*bench.STEP_NS*s)))
        if static is not None:
            context = dict(fixed, **point, mode="static", input_range_V=static["range_V"], samples=static["samples"])
            for quantity, metric, measurement, budget in STATIC_MEASUREMENTS:
                maximum = static[budget]
                limits = {"<=": maximum}
                if quantity != "endpoint_residual":
                    limits[">="] = -maximum
                unit = checks.STATIC_TRANSFER_METRICS[quantity][1]
                sweeps.append(dict(metric=metric, axes=axes))
                tests.append(dict(common, id=f"{case}-dc-{quantity}", metric=metric, unit=unit,
                                  analysis="dc", conditions=context, inputs=[case + "/dc/input.spice"],
                                  measurement=measurement, target=dict(source="ADC 静态范围规格", confirmed=True, limits=limits),
                                  recompute=dict(method=checks.STATIC_TRANSFER_METHOD, file=case + "/dc/transfer.csv",
                                                 input="input_V", output="sample_V", range_V=static["range_V"],
                                                 samples=static["samples"], quantity=quantity)))
    return dict(schema_version=1, inputs=["requested.json", "sizing.json", "native.spice", "native-readback.json"],
                required_sweeps=sweeps, tests=tests, results={})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--sizing", type=Path, required=True, help="Frozen geometry from an existing native candidate")
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--xschem", default="xschem")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--jobs", default=2, type=int)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        spec = json.loads(args.spec.read_bytes())
        fields = {"requirements", "operating_points"}
        if not isinstance(spec, dict) or set(spec) not in (fields, fields | {"full_scale_static"}):
            raise ValueError("Specify requirements and operating_points, optionally with full_scale_static")
        req = bench.validate_requirements(spec["requirements"])
        points = conditions(spec, req)
        static = full_scale_static(spec["full_scale_static"], req, points) if "full_scale_static" in spec else None
        sizing = json.loads(args.sizing.read_bytes())
        mos = fetch_models.verify(args.models.resolve())
        draft = draft_plan(req, points, static)
        out = args.out.resolve()
        out.mkdir(parents=True)
        native, readback = driver.build(out / "views", args.xschem, sizing, req)
        run_prelayout.write_json(out / "requested.json", spec)
        run_prelayout.write_json(out / "sizing.json", sizing)
        run_prelayout.write_json(out / "native-readback.json", readback)
        (out / "native.spice").write_bytes(native.encode("utf-8"))
        versions = subprocess.check_output([args.ngspice, "--version"], timeout=20).decode("utf-8").splitlines()[:8]
        identity = dict(native_dut_sha256=sha256(native.encode("utf-8")).hexdigest(), ngspice=versions,
                        mos_library_sha256=fetch_models.checksum(mos.read_bytes()))

        def build_deck(test):
            c = test["conditions"]
            point = (c["corner"], c["temperature_C"], c["supply_V"])
            if c["mode"] == "static":
                return precision.dc_deck(native, mos, point, req, interval=c["input_range_V"], samples=c["samples"])
            return bench.deck(native, mos, point, req, c["mode"] == "track")

        def collect(folder, tests):
            c = tests[0]["conditions"]
            if c["mode"] == "static":
                transfer = precision.dc_transfer(folder, req, c["supply_V"], interval=c["input_range_V"], samples=c["samples"])
                header = ("input_V", "out_V", "sample_V")
                run_prelayout.write_csv(folder / "transfer.csv", header, ([row[key] for key in header] for row in transfer["points"]))
                return [folder / "dc.dat"]
            tracking = c["mode"] == "track"
            bench.loop_operating_point(folder, c["supply_V"], tracking, req)
            ac = folder / "ac.dat"
            path = folder / "return-ratio.csv"
            run_prelayout.write_csv(path, ("frequency_Hz", "loop_real", "loop_imag"), table(ac, ("loop", "loop")))
            paths = [folder / "op.dat", ac]
            if tracking:
                bench.transient_metrics(folder, req, c["supply_V"])
                transient = folder / "transient.dat"
                run_prelayout.write_csv(folder / "sample.csv", ("time_s", "sample_V", "input_V"),
                                        ((row[0], row[3], row[1]) for row in table(transient, bench.TRACE)))
                paths.append(transient)
            return paths

        report = run_prelayout.run(out, draft, identity, build_deck, partial(simulate, args.ngspice), collect, jobs=args.jobs)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + "\n")
    print(report["status"], out / "ACCEPTANCE.md")
    return int(report["status"] != "RECORDED_LIMITS_MET")


if __name__ == "__main__":
    raise SystemExit(main())
