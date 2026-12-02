"""Snapshot, validate and compare pre-layout measurement records."""

import argparse
import csv
import hashlib
import itertools
import json
import math
import operator
from pathlib import Path
import statistics


COMPARISONS = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
}

NOISE_DENSITIES = {"V/sqrt(Hz)": "_V_per_sqrt_Hz", "V2/Hz": "_V2_per_Hz"}
NOISE_RMS_UNITS = {"V RMS": 1, "mV RMS": 1e3, "uV RMS": 1e6, "nV RMS": 1e9}
VOLTAGE_UNITS = {"V": 1, "mV": 1e3}
SWEEP_METHODS = ("pvt_worst_case", "mc_statistics")


def validate_noise(spec, unit):
    if not isinstance(spec, dict) or set(spec) != {"method", "file", "axis", "density", "density_unit", "band_Hz"}:
        raise ValueError("Specify method, file, axis, density, density_unit and band_Hz for raw replay")
    if spec["method"] != "band_noise_rms" or unit not in NOISE_RMS_UNITS:
        raise ValueError("band_noise_rms requires a voltage RMS output unit")
    suffix = NOISE_DENSITIES.get(spec["density_unit"]) if isinstance(spec["density_unit"], str) else None
    if (not text_present(spec["file"]) or spec["axis"] != "frequency_Hz" or not suffix
            or not text_present(spec["density"]) or not spec["density"].endswith(suffix)):
        raise ValueError("Declare a frequency_Hz axis and a voltage-noise density column with matching units")
    band = spec["band_Hz"]
    if not isinstance(band, list) or len(band) != 2 or not all(finite_number(x) for x in band) or not 0 <= band[0] < band[1]:
        raise ValueError("band_Hz needs increasing nonnegative bounds in Hz")


def validate_voltage(spec, unit):
    fields = {"method", "file"}
    if spec["method"] == "mos_saturation_margin":
        if set(spec) != fields | {"vds", "vdsat", "axes"}:
            raise ValueError("Declare vds, vdsat and axes for the saturation sweep")
        axes = spec["axes"]
        validate_axes(axes)
        columns = [spec["vds"], spec["vdsat"]]
        if (not all(text_present(c) and c.endswith("_" + unit) for c in columns)
                or columns[0] == columns[1] or any(c in axes for c in columns)):
            raise ValueError("VDS and VDSAT must use distinct columns with the declared voltage unit suffix")
    else:
        if set(spec) != fields | {"positive", "negative", "bounds_V", "window_s", "max_step_s"}:
            raise ValueError("Declare two node columns, signed bounds_V, window_s and max_step_s")
        nodes = (spec["positive"], spec["negative"])
        if not all(text_present(c) and c.endswith("_V") for c in nodes) or nodes[0] == nodes[1]:
            raise ValueError("Expected distinct positive and negative node voltage columns ending in _V")
        for key in ("bounds_V", "window_s"):
            interval = spec[key]
            if (not isinstance(interval, list) or len(interval) != 2 or not all(finite_number(x) for x in interval)
                    or interval[0] >= interval[1]):
                raise ValueError(f"{key} needs two increasing finite values")
        if spec["window_s"][0] < 0 or not finite_number(spec["max_step_s"]) or spec["max_step_s"] <= 0:
            raise ValueError("Time window must start at nonnegative time with positive maximum step")


def validate_axes(axes):
    if not isinstance(axes, dict) or not axes or not all(text_present(k) for k in axes):
        raise ValueError("Declare each identifying column in axes")
    for key, values in axes.items():
        if (not isinstance(values, list) or not values or not all(text_present(v) for v in values)
                or len(values) != len(set(values))):
            raise ValueError(f"Expected distinct CSV strings for axis {key}")


def validate_coverage(spec, unit):
    common = {"method", "file", "axes"}
    if spec["method"] == "pvt_worst_case":
        if set(spec) != common | {"value", "sense"} or spec["sense"] not in ("min", "max"):
            raise ValueError("Declare the value column and min or max sense for the PVT grid")
        if not text_present(spec["value"]):
            raise ValueError("Expected a named PVT measurement column")
        columns = [spec["value"]]
    else:
        if set(spec) != common | {"metrics"} or unit != "%":
            raise ValueError("Declare Monte Carlo metrics and use % for the joint pass rate")
        metrics = spec["metrics"]
        if not isinstance(metrics, dict) or not metrics:
            raise ValueError("Declare at least one Monte Carlo metric")
        for name, metric in metrics.items():
            if (not text_present(name) or not isinstance(metric, dict) or set(metric) != {"unit", "limits"}
                    or not text_present(metric["unit"]) or not valid_limits(metric["limits"])):
                raise ValueError("Every Monte Carlo metric needs a CSV column, unit and numerical limits")
        columns = list(metrics)
    validate_axes(spec["axes"])
    if (set(columns).intersection(spec["axes"]) or "run_status" in {*spec["axes"], *columns}
            or ("draw_id" in spec["axes"]) != (spec["method"] == "mc_statistics")
            or "draw_id" in columns):
        raise ValueError("Axes and metrics need distinct columns. Reserve draw_id for the Monte Carlo axis")


def validate_recompute(spec, unit):
    if not isinstance(spec, dict) or not text_present(spec.get("file")):
        raise ValueError("Declare the recompute method and its raw evidence file")
    method = spec.get("method")
    if method == "band_noise_rms":
        validate_noise(spec, unit)
    elif method in ("mos_saturation_margin", "terminal_voltage_margin"):
        if unit not in VOLTAGE_UNITS:
            raise ValueError("Voltage margin requires a result unit of V or mV")
        validate_voltage(spec, unit)
    elif method in SWEEP_METHODS:
        validate_coverage(spec, unit)
    else:
        raise ValueError("Unknown raw evidence recompute method")


def measurement_rows(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        header = rows.fieldnames or []
        if len(header) != len(set(header)) or not set(columns) <= set(header):
            raise ValueError("Missing or duplicate measurement data column")
        for row in rows:
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"Incomplete CSV row at line {rows.line_num}")
            yield row


def numeric_sample(row, column):
    value = float(row[column])
    if not math.isfinite(value):
        raise ValueError(f"Nonfinite value in {column}")
    return value


def complete_grid(path, axes, columns):
    """Yield each declared combination exactly once and reject partial evidence."""
    expected = math.prod(len(values) for values in axes.values())
    axis_values = [set(values) for values in axes.values()]
    seen = set()
    for row in measurement_rows(path, [*axes, *columns]):
        point = tuple(row[key] for key in axes)
        if point in seen or any(v not in values for v, values in zip(point, axis_values)):
            raise ValueError(f"Duplicate or undeclared operating point: {dict(zip(axes, point))}")
        seen.add(point)
        yield point, row
    if len(seen) != expected:
        raise ValueError(f"Incomplete operating point grid: measured {len(seen)} of {expected}")


def measured_grid(path, axes, metrics):
    for point, row in complete_grid(path, axes, ["run_status", *metrics]):
        if row["run_status"] == "measured":
            yield point, {name: numeric_sample(row, name) for name in metrics}
        elif row["run_status"] == "run_failed" and all(row[name] == "" for name in metrics):
            yield point, None
        else:
            raise ValueError(f"Use measured values or mark the point run_failed with empty metrics: {point}")


def pvt_worst_case(path, spec, unit):
    axes, column = spec["axes"], spec["value"]
    worst = None
    failures = []
    measured = 0
    direction = -1 if spec["sense"] == "max" else 1
    for point, values in measured_grid(path, axes, [column]):
        if values is None:
            failures.append(dict(zip(axes, point)))
            continue
        measured += 1
        candidate = direction * values[column], point
        if worst is None or candidate < worst:
            worst = candidate
    value = None if worst is None else worst[0] * direction
    record = {"measured_points": measured, "failed_points": failures, "measurement_unit": unit,
              "worst_measured_condition": None if worst is None else dict(zip(axes, worst[1])),
              "worst_measured_value": value}
    return (None if failures else value), record


def distribution(values, metric):
    mean = statistics.mean(values)
    sigma = statistics.stdev(values) if len(values) > 1 else None
    if sigma is not None and not math.isfinite(sigma):
        raise ValueError("Sample standard deviation exceeds the numeric range")
    interval = None if sigma is None else [mean - 3 * sigma, mean + 3 * sigma]
    limits = metric["limits"]
    cpk = None
    if sigma:
        gaps = [threshold - mean if op in ("<", "<=") else mean - threshold for op, threshold in limits.items()]
        if "==" not in limits:
            cpk = min(gaps) / (3 * sigma)
        if not all(math.isfinite(v) for v in interval+([] if cpk is None else [cpk])):
            raise ValueError("Sample statistics exceed the numeric range")
    return {"unit": metric["unit"], "n": len(values), "mean": mean, "sample_sigma": sigma,
            "mean_plus_minus_3sigma": interval, "cpk": cpk}


def wilson_95(successes, total):
    """Two-sided Wilson interval for independent Bernoulli outcomes, in percent."""
    rate = successes / total
    z = 1.959963984540054
    center = rate + z*z/(2*total)
    half = z * math.sqrt((rate*(1-rate) + z*z/(4*total))/total)
    scale = 100/(1 + z*z/total)
    return [0 if not successes else scale*(center-half), 100 if successes == total else scale*(center+half)]


def mc_statistics(path, spec, _unit):
    axes, metrics = spec["axes"], spec["metrics"]
    draw_axis = list(axes).index("draw_id")
    conditions = [column for column in axes if column != "draw_id"]
    failures = {}
    solver_failures = []
    samples = {}
    for point, values in measured_grid(path, axes, metrics):
        draw = point[draw_axis]
        condition = point[:draw_axis]+point[draw_axis+1:]
        where = dict(zip(conditions, condition))
        if values is None:
            solver_failures.append({"draw_id": draw, **where})
            failures.setdefault(draw, []).append({"conditions": where, "reason": "run_failed"})
            continue
        samples.setdefault(condition, {})[draw] = values
        missed = {name: value for name, value in values.items() if not meets_limits(value, metrics[name]["limits"])}
        if missed:
            failures.setdefault(draw, []).append({"conditions": where, "failed_metrics": missed})
    draws = axes["draw_id"]
    rejected_solver = {row["draw_id"] for row in solver_failures}
    measured_draws = set(draws) - rejected_solver
    descriptions = []
    for condition, by_draw in sorted(samples.items()):
        if not measured_draws:
            break
        descriptions.append({"conditions": dict(zip(conditions, condition)),
                             "metrics": {name: distribution([by_draw[d][name] for d in draws if d in measured_draws], metric)
                                         for name, metric in metrics.items()}})
    passing = len(draws) - len(failures)
    value = 100 * passing / len(draws)
    return value, {"draws": len(draws), "fully_measured_draws": len(measured_draws), "joint_passed": passing,
                   "joint_pass_rate_percent": value,
                   "failed_draws": failures, "failed_runs": solver_failures,
                   "wilson_95_percent_if_independent": wilson_95(passing, len(draws)),
                   "statistics_by_condition": descriptions}


def mos_saturation_margin(path, spec, unit):
    """Measure the smallest VDS minus VDSAT in magnitude over the declared DC grid."""
    axes = spec["axes"]
    columns = (spec["vds"], spec["vdsat"])
    worst = None
    below_zero = 0
    points = 0
    for point, row in complete_grid(path, axes, columns):
        vds, vdsat = (numeric_sample(row, name) for name in columns)
        margin = abs(vds) - abs(vdsat)
        below_zero += margin < 0
        points += 1
        if worst is None or margin < worst[0]:
            worst = margin, dict(zip(axes, point)), vds, vdsat
    margin, condition, vds, vdsat = worst
    return margin, {"points": points, "negative_margin_points": below_zero,
                    "worst_condition": condition, "vds": vds, "vdsat": vdsat, "voltage_unit": unit}


def terminal_voltage_margin(path, spec, unit):
    """Find the least clearance to either signed voltage limit in the specified time window."""
    low, high = spec["bounds_V"]
    start, stop = spec["window_s"]
    step = spec["max_step_s"]
    columns = ("time_s", spec["positive"], spec["negative"])
    worst = previous = None
    points = 0

    def observe(time, voltage):
        nonlocal worst, points
        margin = min(voltage - low, high - voltage)
        if not math.isfinite(margin):
            raise ValueError("Terminal voltage or margin exceeds the numeric range")
        if worst is None or margin < worst[0]:
            worst = margin, time, voltage
        points += 1

    for row in measurement_rows(path, columns):
        time, positive, negative = (numeric_sample(row, name) for name in columns)
        voltage = positive - negative
        if not math.isfinite(voltage) or time < 0:
            raise ValueError("Expected finite terminal voltage on a nonnegative time axis")
        if time == start:
            observe(time, voltage)
        if previous is None:
            if time > start:
                raise ValueError("Waveform begins after the required window")
        else:
            t0, v0 = previous
            if time <= t0:
                raise ValueError("Waveform time must strictly increase")
            left, right = max(start, t0), min(stop, time)
            if left < right:
                if time - t0 > step * (1 + 1e-6):
                    raise ValueError("Waveform gap exceeds max_step_s inside the required window")
                if t0 < start < time:
                    fraction = (start - t0) / (time - t0)
                    observe(start, (1 - fraction) * v0 + fraction * voltage)
                if time <= stop:
                    observe(time, voltage)
                else:
                    fraction = (stop - t0) / (time - t0)
                    observe(stop, (1 - fraction) * v0 + fraction * voltage)
        previous = time, voltage
    if previous is None or previous[0] < stop or worst is None:
        raise ValueError("Waveform does not cover the required time window")
    margin, time, observed = worst
    result = margin * VOLTAGE_UNITS[unit]
    if not math.isfinite(result):
        raise ValueError("Voltage margin exceeds the numeric range")
    return result, {"points_evaluated": points, "time_s": time, "observed_V": observed,
                    "terminal_columns": list(columns[1:]), "bounds_V": [low, high],
                    "window_s": [start, stop]}


def band_noise_rms(path, spec, unit):
    """Integrate a one-sided voltage PSD, linear in power versus Hz between samples."""
    low, high = spec["band_Hz"]
    square = spec["density_unit"] == "V/sqrt(Hz)"
    first = previous = None
    intervals = []
    points = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        columns = next(rows, [])
        if (not columns or len(set(columns)) != len(columns) or
                spec["axis"] not in columns or spec["density"] not in columns):
            raise ValueError("Missing or duplicate CSV channel. Check the port and spectral density unit.")
        axis, channel = columns.index(spec["axis"]), columns.index(spec["density"])
        for row in rows:
            if len(row) != len(columns):
                raise ValueError(f"Incomplete CSV row at line {rows.line_num}")
            frequency, density = float(row[axis]), float(row[channel])
            power = density * density if square else density
            if (not math.isfinite(frequency) or frequency < 0 or not math.isfinite(power) or density < 0
                    or (previous and frequency <= previous[0])):
                raise ValueError(f"Invalid noise sample at line {rows.line_num}. Check frequency order and finite nonnegative density.")
            if first is None:
                first = frequency
            if previous:
                f0, p0 = previous
                left, right = max(f0, low), min(frequency, high)
                if left < right:
                    left_power = p0 + (power - p0) * ((left - f0) / (frequency - f0))
                    right_power = p0 + (power - p0) * ((right - f0) / (frequency - f0))
                    intervals.append((0.5 * left_power + 0.5 * right_power) * (right - left))
            previous = frequency, power
            points += 1
    if points < 2 or first > low or previous[0] < high:
        raise ValueError("The measured spectrum does not cover both limits. Extend the sweep or change the specified band.")
    value = math.sqrt(math.fsum(intervals)) * NOISE_RMS_UNITS[unit]
    if not math.isfinite(value):
        raise ValueError("Integrated noise exceeds the representable numeric range")
    return value, {"method": spec["method"], "file": spec["file"], "density": spec["density"],
                   "band_Hz": [low, high], "spectrum_points": points, "integrated_intervals": len(intervals)}


def text_present(value):
    return isinstance(value, str) and bool(value.strip())


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def valid_limits(limits):
    return (isinstance(limits, dict) and bool(limits)
            and all(op in COMPARISONS and finite_number(value) for op, value in limits.items()))


def meets_limits(value, limits):
    return all(COMPARISONS[op](value, threshold) for op, threshold in limits.items())


def check_paths(paths, label):
    if not isinstance(paths, list) or not all(text_present(path) for path in paths):
        raise ValueError(f"{label} must be an array of file paths")


def condition_value(value):
    # JSON booleans and numbers have distinct meanings for a mode selector.
    if type(value) is bool or text_present(value):
        return json.dumps(value, ensure_ascii=False)
    if finite_number(value):
        return str(int(value)) if type(value) is int or value.is_integer() else repr(value)
    return None


def required_sweeps(plan):
    sweeps = plan.get("required_sweeps", [])
    if not isinstance(sweeps, list):
        raise ValueError("required_sweeps must be a list")
    for sweep in sweeps:
        if not isinstance(sweep, dict) or not text_present(sweep.get("metric")):
            raise ValueError("Each required sweep needs a metric")
        axes = sweep.get("axes")
        if not isinstance(axes, dict) or not axes or not all(text_present(k) for k in axes):
            raise ValueError("A required sweep needs named condition axes")
        for key, values in axes.items():
            if not isinstance(values, list) or not values:
                raise ValueError(f"Empty or invalid sweep axis: {key}")
            keys = [condition_value(v) for v in values]
            if None in keys or len(keys) != len(set(keys)):
                raise ValueError(f"Sweep values must be distinct finite scalars: {key}")
    return sweeps


def sweep_coverage(plan):
    reports = []
    for group in required_sweeps(plan):
        keys = sorted(group["axes"])
        values = {k: {condition_value(v): v for v in group["axes"][k]} for k in keys}
        needed = 1
        for axis in values.values():
            needed *= len(axis)
        planned = set()
        for test in plan["tests"]:
            if test["metric"] != group["metric"] or test.get("role") == "diagnostic":
                continue
            point = tuple(condition_value(test["conditions"].get(k)) for k in keys)
            if all(v in values[k] for k, v in zip(keys, point)):
                planned.add(point)
        missing = needed - len(planned)
        examples = []
        if missing:
            absent = (pt for pt in itertools.product(*(values[k] for k in keys)) if pt not in planned)
            examples = [{k: values[k][v] for k, v in zip(keys, pt)} for pt in itertools.islice(absent, 8)]
        contract = [group["metric"], {k: sorted(values[k]) for k in keys}]
        reports.append({"metric": group["metric"], "contract_sha256": record_hash(contract), "required": needed,
                        "planned": len(planned), "missing": missing, "missing_examples": examples})
    return reports


def load_plan(path):
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or type(plan.get("schema_version")) is not int:
        raise ValueError("The plan must be an object with schema_version 1")
    if plan["schema_version"] != 1:
        raise ValueError(f"Unsupported schema_version {plan['schema_version']}")
    check_paths(plan.get("inputs"), "inputs")
    check_paths(plan.get("reference_inputs", []), "reference_inputs")
    if not isinstance(plan.get("tests"), list) or not isinstance(plan.get("results"), dict):
        raise ValueError("The plan requires a tests array and a results object")

    ids = set()
    for test in plan["tests"]:
        fields = ("id", "metric", "unit", "testbench", "analysis", "measurement")
        if not isinstance(test, dict) or not all(text_present(test.get(key)) for key in fields):
            raise ValueError(f"Each test requires text fields: {', '.join(fields)}")
        test_id = test["id"]
        if test.get("role", "acceptance") not in ("acceptance", "diagnostic"):
            raise ValueError(f"{test_id}: role must be acceptance or diagnostic")
        if "not_applicable_reason" in test:
            if (test.get("role") != "diagnostic" or not text_present(test["not_applicable_reason"])
                    or test_id in plan["results"]):
                raise ValueError(f"{test_id}: only an unrun diagnostic may be declared inapplicable, with a reason")
        if test_id in ids:
            raise ValueError(f"Duplicate test ID: {test_id}")
        ids.add(test_id)
        if not isinstance(test.get("conditions"), dict) or not test["conditions"]:
            raise ValueError(f"{test_id}: describe the test conditions")
        check_paths(test.get("inputs", []), f"{test_id}.inputs")
        check_paths(test.get("reference_inputs", []), f"{test_id}.reference_inputs")
        if "recompute" in test:
            validate_recompute(test["recompute"], test["unit"])
        target = test.get("target")
        if target is None:
            continue
        if not isinstance(target, dict) or not text_present(target.get("source")):
            raise ValueError(f"{test_id}: specify the target source")
        limits = target.get("limits")
        if not isinstance(target.get("confirmed"), bool) or not isinstance(limits, dict) or not limits:
            raise ValueError(f"{test_id}: target requires confirmed and numeric limits")
        if not valid_limits(limits):
            raise ValueError(f"{test_id}: invalid operator or limit")
        spec = test.get("recompute", {})
        if spec.get("method") == "pvt_worst_case":
            allowed = ("<", "<=") if spec["sense"] == "max" else (">", ">=")
            if any(op not in allowed for op in limits):
                raise ValueError(f"{test_id}: bound must match PVT sense. Check the lower and upper bounds separately.")
    if plan["results"].keys() - ids:
        raise ValueError("Every result must reference a test ID in the plan")
    required_sweeps(plan)
    return plan


def file_hash(path, hashes):
    path = path.resolve()
    if path not in hashes:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        hashes[path] = digest.hexdigest()
    return hashes[path]


def record_hash(data):
    record = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(record.encode("utf-8")).hexdigest()


def snapshot(plan, directory, hashes):
    contexts = {}
    for test in plan["tests"]:
        inputs = dict.fromkeys(plan["inputs"] + test.get("inputs", []))
        references = dict.fromkeys(
            plan.get("reference_inputs", []) + test.get("reference_inputs", [])
        )
        try:
            if not inputs:
                raise ValueError("Declare the design inputs used for this test")
            files = {name: file_hash(directory / name, hashes) for name in inputs}
            reference_files = {name: file_hash(directory / name, hashes) for name in references}
            test_definition = {
                key: value for key, value in test.items() if key not in ("inputs", "reference_inputs")
            }
            # Omitting the default and explicitly spelling it have the same meaning in existing plans.
            if test_definition.get("role") == "acceptance":
                del test_definition["role"]
            reference_hash = record_hash({"test": test_definition, "files": reference_files})
            contexts[test["id"]] = {
                "context_sha256": record_hash({"reference_sha256": reference_hash, "files": files}),
                "reference_sha256": reference_hash if references else None,
                "files": files,
                "reference_files": reference_files,
            }
        except (OSError, RuntimeError, ValueError) as error:
            contexts[test["id"]] = {"error": str(error)}
    return contexts


def review_measurement(test, context, result, directory, hashes):
    if test.get("role") == "diagnostic" and test.get("not_applicable_reason") and result is None:
        return {"status": "NOT_APPLICABLE", "detail": test["not_applicable_reason"]}
    if "error" in context:
        return {"status": "INPUT_UNAVAILABLE", "detail": context["error"]}
    if result is None:
        return {"status": "NOT_RUN"}
    if not isinstance(result, dict):
        return {"status": "INVALID_RESULT"}
    if result.get("context_sha256") != context["context_sha256"]:
        return {"status": "STALE_RESULT"}
    evidence = result.get("evidence")
    if not isinstance(evidence, dict) or not evidence:
        return {"status": "MISSING_EVIDENCE"}
    for name, recorded_hash in evidence.items():
        if not text_present(name):
            return {"status": "INVALID_EVIDENCE_PATH"}
        try:
            actual_hash = file_hash(directory / name, hashes)
        except (OSError, RuntimeError, ValueError):
            return {"status": "MISSING_EVIDENCE", "file": name}
        if actual_hash != recorded_hash:
            return {"status": "CHANGED_EVIDENCE", "file": name}
    spec = test.get("recompute")
    method = spec["method"] if spec else None
    coverage = method in SWEEP_METHODS
    run_failed = result.get("status") == "run_failed" and text_present(result.get("reason"))
    if run_failed and not coverage:
        return {"status": "RUN_FAILED", "detail": result["reason"]}
    value = result.get("value")
    if not run_failed and (result.get("status") != "measured" or not finite_number(value) or result.get("unit") != test["unit"]):
        return {"status": "INVALID_MEASUREMENT"}

    replay = {}
    if spec:
        noise = method == "band_noise_rms"
        if spec["file"] not in evidence:
            detail = "Bind the measured spectrum to this result." if noise else "Bind the measured CSV to this result."
            return {"status": "MISSING_EVIDENCE", "file": spec["file"], "detail": detail}
        try:
            recompute = {"band_noise_rms": band_noise_rms, "mos_saturation_margin": mos_saturation_margin,
                         "terminal_voltage_margin": terminal_voltage_margin, "pvt_worst_case": pvt_worst_case,
                         "mc_statistics": mc_statistics}[method]
            computed, record = recompute(directory / spec["file"], spec, test["unit"])
            if not noise:
                record = {"method": method, "file": spec["file"], **record}
        except (OSError, csv.Error, ValueError, OverflowError) as error:
            invalid = {"band_noise_rms": "INVALID_SPECTRUM", "pvt_worst_case": "INVALID_SWEEP_DATA",
                       "mc_statistics": "INVALID_SWEEP_DATA"}.get(method, "INVALID_VOLTAGE_DATA")
            return {"status": invalid, "file": spec["file"], "detail": str(error)}
        if coverage and (run_failed or computed is None or record.get("failed_runs")):
            return {"status": "RUN_FAILED", "replay": record,
                    "detail": result["reason"] if run_failed else "At least one required simulation did not return a measurement."}
        if not math.isclose(computed, value, rel_tol=1e-6):
            if noise:
                detail = "Check the selected port, band and ASD versus PSD representation."
            elif coverage:
                detail = "Check the measurement units, sampled conditions and limits."
            else:
                detail = "Check the selected device, operating conditions and voltage convention."
            return {"status": "MEASUREMENT_MISMATCH", "reported": value, "recomputed": computed,
                    "replay": record, "detail": detail}
        value = computed
        replay["replay"] = record
    target = test.get("target")
    if test.get("role") == "diagnostic":
        review = {"status": "DIAGNOSTIC_MEASURED", "value": value, **replay}
        if target and target["confirmed"]:
            review["limits"] = target["limits"]
            review["within_limits"] = meets_limits(value, target["limits"])
        return review
    if target is None or not target["confirmed"]:
        return {"status": "TARGET_UNCONFIRMED", "value": value, **replay}
    limits = target["limits"]
    passed = meets_limits(value, limits)
    return {"status": "PASS" if passed else "FAIL", "value": value, "limits": limits, **replay}


def check(plan, directory, contexts, hashes):
    results = []
    for test in plan["tests"]:
        test_id = test["id"]
        review = review_measurement(
            test, contexts[test_id], plan["results"].get(test_id), directory, hashes
        )
        status = review["status"]
        if status != "DIAGNOSTIC_MEASURED":
            review["disposition"] = status if status in ("PASS", "FAIL", "NOT_RUN", "NOT_APPLICABLE") else "BLOCKED"
        if test.get("role") == "diagnostic":
            review["role"] = "diagnostic"
        results.append({
            "id": test_id,
            "metric": test["metric"],
            "unit": test["unit"],
            "reference_sha256": contexts[test_id].get("reference_sha256"),
            **review,
        })
    required = [row for row in results if row.get("role") != "diagnostic"]
    passed = bool(required) and all(test["status"] == "PASS" for test in required)
    report = {
        "status": "RECORDED_LIMITS_MET" if passed else "REVIEW_REQUIRED",
        "tests": results,
        "scope": "Declared input files, evidence digests and recorded measurements.",
    }
    if plan.get("required_sweeps"):
        report["coverage"] = sweep_coverage(plan)
        if any(group["missing"] for group in report["coverage"]):
            report["status"] = "REVIEW_REQUIRED"
    return report


def compare(baseline, candidate):
    base_sweeps, trial_sweeps = (r.get("coverage", []) for r in (baseline, candidate))
    if (any(s["missing"] for s in base_sweeps + trial_sweeps) or
            {s["contract_sha256"] for s in base_sweeps} != {s["contract_sha256"] for s in trial_sweeps}):
        return {"status": "INCOMPARABLE", "passing_variants": [], "candidate_limits_met": False,
                "detail": "Both plans must cover the same required operating conditions."}
    base_tests = {test["id"]: test for test in baseline["tests"] if test.get("role") != "diagnostic"}
    candidate_tests = {test["id"]: test for test in candidate["tests"] if test.get("role") != "diagnostic"}
    if not base_tests or base_tests.keys() != candidate_tests.keys():
        return {"status": "INCOMPARABLE", "passing_variants": [], "candidate_limits_met": False,
                "detail": "The plans must cover the same nonempty set of acceptance tests."}

    comparisons = []
    for test_id, base in base_tests.items():
        trial = candidate_tests[test_id]
        entry = {"id": test_id, "baseline_status": base["status"], "candidate_status": trial["status"]}
        if not base["reference_sha256"] or base["reference_sha256"] != trial["reference_sha256"]:
            entry["status"] = "REFERENCE_MISMATCH"
        elif "value" not in base or "value" not in trial:
            entry["status"] = "MEASUREMENT_UNAVAILABLE"
        else:
            delta = trial["value"] - base["value"]
            entry.update(unit=trial["unit"], baseline=base["value"], candidate=trial["value"])
            if finite_number(delta):
                entry.update(status="COMPARABLE", delta=delta)
            else:
                entry["status"] = "DELTA_OUT_OF_RANGE"
        comparisons.append(entry)
    comparable = all(test["status"] == "COMPARABLE" for test in comparisons)
    passing = [name for name, report in (("baseline", baseline), ("candidate", candidate))
               if comparable and report["status"] == "RECORDED_LIMITS_MET"]
    return {
        "status": "COMPARABLE" if comparable else "INCOMPARABLE",
        "passing_variants": passing,
        "candidate_limits_met": "candidate" in passing,
        "tests": comparisons,
    }


def load_records(path, hashes):
    plan = load_plan(path)
    return plan, snapshot(plan, path.parent, hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["snapshot", "check", "compare"])
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--baseline", type=Path, help="Baseline plan for compare")
    args = parser.parse_args()
    if (args.operation == "compare") != (args.baseline is not None):
        parser.error("Use --baseline with compare")
    try:
        hashes = {}
        plan, contexts = load_records(args.plan, hashes)
        if args.baseline is not None:
            baseline, baseline_contexts = load_records(args.baseline, hashes)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.operation == "snapshot":
        report = {"tests": contexts}
        complete = bool(contexts) and all("error" not in context for context in contexts.values())
        if plan.get("required_sweeps"):
            report["coverage"] = sweep_coverage(plan)
            complete = complete and all(not s["missing"] for s in report["coverage"])
    else:
        records = check(plan, args.plan.parent, contexts, hashes)
        if args.operation == "compare":
            reference_records = check(baseline, args.baseline.parent, baseline_contexts, hashes)
            report = compare(reference_records, records)
            complete = report["status"] == "COMPARABLE"
        else:
            report = records
            complete = report["status"] == "RECORDED_LIMITS_MET"
    print(json.dumps(report, indent=2, allow_nan=False))
    raise SystemExit(0 if complete else 1)


if __name__ == "__main__":
    main()
