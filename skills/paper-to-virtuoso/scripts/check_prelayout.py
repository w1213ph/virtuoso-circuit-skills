"""Snapshot, replay, validate and compare pre-layout measurement records."""

import argparse
import csv
from functools import reduce
import hashlib
import itertools
import json
import math
import operator
from pathlib import Path
import statistics
from string import Template
import sys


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
PHASE_MARGIN_METHOD = "loop_phase_margin"
STATIC_TRANSFER_METHOD = "static_voltage_transfer"
STATIC_TRANSFER_METRICS = {
    "midpoint_offset": ("fit_midpoint_offset_mV", "mV"),
    "gain_error": ("fit_gain_error_pct", "%"),
    "endpoint_residual": ("max_fit_residual_mV", "mV"),
}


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


def validate_settling(spec, unit):
    from settling_diagnosis import SETTLING_TIME_UNITS

    fields = {"method", "file", "signal", "target", "tolerance", "stop_s", "max_step_s"}
    if set(spec) not in (fields | {"start_s"}, fields | {"trigger"}) or unit not in SETTLING_TIME_UNITS:
        raise ValueError("Declare a settling signal, band, sampling limit, stop and either a fixed start or a trigger")
    if not text_present(spec["signal"]) or spec["signal"] == "time":
        raise ValueError("Declare a waveform signal column distinct from time")
    if not all(finite_number(spec[key]) for key in ("target", "tolerance", "stop_s", "max_step_s")):
        raise ValueError("Settling target and observation parameters must be finite")
    if min(spec["tolerance"], spec["stop_s"], spec["max_step_s"]) <= 0:
        raise ValueError("Settling tolerance, stop and maximum step must be positive")
    if "start_s" in spec:
        if not finite_number(spec["start_s"]) or not 0 <= spec["start_s"] < spec["stop_s"]:
            raise ValueError("Settling start must be nonnegative and before stop")
    else:
        trigger = spec["trigger"]
        if (not isinstance(trigger, dict) or set(trigger) != {"column", "threshold", "direction"}
                or not text_present(trigger["column"]) or trigger["column"] in ("time", spec["signal"])
                or not finite_number(trigger["threshold"]) or trigger["direction"] not in ("rising", "falling")):
            raise ValueError("Declare a distinct trigger column, finite threshold and crossing direction")


def validate_loop_sweep(spec, unit):
    fields = {"method", "file", "real", "imag", "return_sign", "range_Hz", "max_step_decades"}
    if set(spec) != fields or unit != "deg":
        raise ValueError("Declare real and imaginary return-ratio columns, probe sign, sweep range and spacing, with result unit deg")
    columns = ("frequency_Hz", spec["real"], spec["imag"])
    if not all(text_present(column) for column in columns) or len(set(columns)) != len(columns):
        raise ValueError("Use distinct frequency_Hz, real and imaginary columns")
    if type(spec["return_sign"]) is not int or spec["return_sign"] not in (-1, 1):
        raise ValueError("return_sign must be +1 or -1 from the probe definition")
    span, spacing = spec["range_Hz"], spec["max_step_decades"]
    if (not isinstance(span, list) or len(span) != 2 or not all(finite_number(value) for value in span)
            or not 0 < span[0] < span[1] or not finite_number(spacing) or spacing <= 0):
        raise ValueError("Declare a positive increasing frequency range in Hz and positive spacing in decades")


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
    elif method == "settling_time":
        validate_settling(spec, unit)
    elif method == PHASE_MARGIN_METHOD:
        validate_loop_sweep(spec, unit)
    elif method == STATIC_TRANSFER_METHOD:
        validate_static_transfer(spec, unit)
    else:
        raise ValueError("Unknown raw evidence recompute method")


def validate_static_transfer(spec, unit):
    fields = {"method", "file", "input", "output", "range_V", "samples", "quantity"}
    if set(spec) != fields:
        raise ValueError("Declare the input and output columns, range_V, samples and transfer quantity")
    quantity = spec["quantity"]
    if (not text_present(quantity) or quantity not in STATIC_TRANSFER_METRICS
            or unit != STATIC_TRANSFER_METRICS[quantity][1]):
        raise ValueError("Use mV for offset or residual and % for gain error")
    columns = (spec["input"], spec["output"])
    if any(not text_present(column) or not column.endswith("_V") for column in columns) or columns[0] == columns[1]:
        raise ValueError("Use distinct input and output voltage columns ending in _V")
    interval, samples = spec["range_V"], spec["samples"]
    if (not isinstance(interval, list) or len(interval) != 2 or not all(finite_number(v) for v in interval)
            or not 0 < interval[1] - interval[0] < math.inf or type(samples) is not int or samples < 3):
        raise ValueError("Declare a finite increasing voltage interval and at least three sample points")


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


def endpoint_fit(points):
    """Fit the line through the first and last members of an ordered voltage sweep."""
    (low, first), (high, last) = points[0], points[-1]
    gain = (last - first) / (high - low)
    midpoint = (low + high) / 2
    offset = first + gain * (midpoint - low) - midpoint
    residual, at = max((abs(output - (first + gain * (voltage - low))), voltage) for voltage, output in points)
    return {"input_interval_V": [low, high], "fit_midpoint_offset_mV": 1000 * offset,
            "fit_gain_error_pct": 100 * (gain - 1), "max_fit_residual_mV": 1000 * residual,
            "residual_at_input_V": at}


def static_voltage_transfer(path, spec, _unit):
    columns = (spec["input"], spec["output"])
    points = [tuple(numeric_sample(row, column) for column in columns) for row in measurement_rows(path, columns)]
    low, high = spec["range_V"]
    samples = spec["samples"]
    step = (high - low) / (samples - 1)
    tolerance = min(step / 10, 1e-8)
    if (len(points) != samples
            or any(abs(voltage - (low + index * step)) > tolerance for index, (voltage, _) in enumerate(points))
            or any(a[0] >= b[0] for a, b in zip(points, points[1:]))):
        raise ValueError("DC evidence must include each declared input voltage exactly once in order")
    fit = endpoint_fit(points)
    error, at = max((abs(output - voltage), voltage) for voltage, output in points)
    fit.update(max_uncalibrated_error_mV=1000 * error, uncalibrated_error_at_input_V=at)
    if not all(math.isfinite(value) for key, value in fit.items() if key != "input_interval_V"):
        raise ValueError("The voltage transfer fit or error exceeds the numeric range")
    result_field, _ = STATIC_TRANSFER_METRICS[spec["quantity"]]
    return fit[result_field], {**fit, "quantity": spec["quantity"], "sample_points": len(points)}


def loop_phase_margin(path, spec, _unit):
    """Measure a single descending 0 dB crossing in a sampled return ratio."""
    axis = "frequency_Hz"
    columns = (axis, spec["real"], spec["imag"])
    sign = spec["return_sign"]
    frequencies, log_frequencies, gains, phases = [], [], [], []
    max_spacing = 0.0
    ambiguous_phase = False
    for row in measurement_rows(path, columns):
        frequency, real, imag = (numeric_sample(row, column) for column in columns)
        if frequency <= 0 or (frequencies and frequency <= frequencies[-1]):
            raise ValueError("Return-ratio frequencies must be positive and strictly increasing")
        magnitude = math.hypot(real, imag)
        if not math.isfinite(magnitude) or magnitude == 0:
            raise ValueError(f"Return-ratio phase is undefined at {frequency:g} Hz")
        log_frequency = math.log10(frequency)
        phase = math.degrees(math.atan2(sign * imag, sign * real))
        if phases:
            max_spacing = max(max_spacing, log_frequency - log_frequencies[-1])
            phase += 360 * round((phases[-1] - phase) / 360)
            ambiguous_phase |= math.isclose(abs(phase - phases[-1]), 180, abs_tol=1e-8, rel_tol=0)
        frequencies.append(frequency)
        log_frequencies.append(log_frequency)
        gains.append(20 * math.log10(magnitude))
        phases.append(phase)

    low, high = spec["range_Hz"]
    if (len(frequencies) < 2 or not math.isclose(frequencies[0], low, rel_tol=1e-6)
            or not math.isclose(frequencies[-1], high, rel_tol=1e-6)):
        raise ValueError(f"Return-ratio sweep must cover {low:g} to {high:g} Hz")
    if max_spacing > spec["max_step_decades"] * (1 + 1e-6):
        raise ValueError(f"Return-ratio frequency spacing is too large ({max_spacing:.6g} decades)")

    crossings, contacts = [], []
    for index, (left, right) in enumerate(zip(gains, gains[1:])):
        if right == 0:
            after = gains[index + 2] if index + 2 < len(gains) else 0
            if left * after >= 0:
                contacts.append(frequencies[index + 1])
                continue
            fraction = 1.0
        elif left == 0 or (left > 0) == (right > 0):
            continue
        else:
            fraction = left / (left - right)
        frequency = (frequencies[index + 1] if fraction == 1.0 else
                     10 ** (log_frequencies[index] + fraction * (log_frequencies[index + 1] - log_frequencies[index])))
        phase = phases[index] + fraction * (phases[index + 1] - phases[index])
        crossings.append({"frequency_Hz": frequency, "phase_deg": phase, "phase_margin_deg": 180 + phase,
                          "direction": "down" if left > 0 else "up"})

    problems = []
    if abs(phases[0]) >= 90:
        problems.append("Low-frequency phase is inconsistent with the declared probe sign")
    if ambiguous_phase:
        problems.append("A 180-degree phase jump between samples makes phase unwrapping ambiguous")
    if not (gains[0] > 0 > gains[-1]):
        problems.append("The sweep must start above unity gain and end below it")
    if len(crossings) != 1 or crossings[0]["direction"] != "down" or contacts:
        problems.append("Expected exactly one descending 0 dB crossing without a tangency or plateau")
    detail = {"range_Hz": [frequencies[0], frequencies[-1]], "samples": len(frequencies),
              "max_step_decades": max_spacing, "return_sign": sign, "low_frequency_gain_dB": gains[0],
              "low_frequency_phase_deg": phases[0], "high_frequency_gain_dB": gains[-1],
              "crossings": crossings, "unity_contacts_Hz": contacts, "problems": problems}
    return (None if problems else crossings[0]["phase_margin_deg"]), detail


def complete_grid(path, axes, columns):
    """Yield each declared combination exactly once and reject partial evidence."""
    expected = reduce(operator.mul, (len(values) for values in axes.values()), 1)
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
    last = None
    outside = [0., 0.]
    continuous = [0., 0.]
    longest = 0.

    def observe(time, voltage):
        nonlocal worst, points, last, longest
        margin = min(voltage - low, high - voltage)
        if not math.isfinite(margin):
            raise ValueError("Terminal voltage or margin exceeds the numeric range")
        # Use only the clipped window. One interval can cross both bounds.
        if last is not None:
            t, v = last
            for side, (a, b) in enumerate(((low-v, low-voltage), (v-high, voltage-high))):
                if a <= 0 and b <= 0:
                    continuous[side] = 0.
                    continue
                dt = time-t
                if min(a, b) < 0:
                    dt *= max(a, b)/abs(b-a)
                outside[side] += dt
                continuous[side] += dt
                longest = max(longest, continuous[side])
                if b <= 0:
                    continuous[side] = 0.
        last = time, voltage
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
                    "below_s": outside[0], "above_s": outside[1], "longest_excursion_s": longest,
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


def sweep_fixed(group):
    """Keep template constants in the contract after expansion removes the template."""
    if "test_template" in group:
        if "fixed_conditions" in group or not isinstance(group["test_template"], dict):
            raise ValueError("Declare fixed conditions once in test_template.conditions")
        fixed = group["test_template"].get("conditions", {})
    else:
        fixed = group.get("fixed_conditions", {})
    if (not isinstance(fixed, dict) or fixed.keys() & group["axes"].keys()
            or any(not text_present(k) or condition_value(v) is None for k, v in fixed.items())):
        raise ValueError("Fixed conditions require named finite scalars distinct from sweep axes")
    return fixed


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
        sweep_fixed(sweep)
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
        fixed = {k: condition_value(v) for k, v in sweep_fixed(group).items()}
        values = {k: {condition_value(v): v for v in group["axes"][k]} for k in keys}
        needed = 1
        for axis in values.values():
            needed *= len(axis)
        planned = set()
        for test in plan["tests"]:
            if test["metric"] != group["metric"] or test.get("role") == "diagnostic":
                continue
            if any(condition_value(test["conditions"].get(k)) != v for k, v in fixed.items()):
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
        if fixed:
            contract.append(fixed)
        reports.append({"metric": group["metric"], "contract_sha256": record_hash(contract), "required": needed,
                        "planned": len(planned), "missing": missing, "missing_examples": examples})
    return reports


def sweep_path(path, labels):
    if not text_present(path):
        raise ValueError("A sweep template path must be nonempty text")
    try:
        return Template(path).substitute(labels)
    except (KeyError, ValueError) as error:
        raise ValueError(f"Invalid sweep path template {path!r}: {error}") from error


def expand_sweeps(plan):
    """Generate explicit acceptance tests from the condition axes in the plan."""
    tests = list(plan["tests"])
    sweeps = []
    for group in required_sweeps(plan):
        sweeps.append({key: value for key, value in group.items() if key != "test_template"})
        if "test_template" not in group:
            continue
        template = group["test_template"]
        metric = group["metric"]
        if (not isinstance(template, dict) or not text_present(template.get("id"))
                or template.get("metric", metric) != metric or template.get("role", "acceptance") != "acceptance"):
            raise ValueError(f"{metric}: provide an acceptance test template with an ID prefix")
        fixed = sweep_fixed(group)
        axes = group["axes"]
        if fixed:
            sweeps[-1]["fixed_conditions"] = dict(fixed)
        for field in ("inputs", "reference_inputs"):
            if field in template:
                check_paths(template[field], f"{metric}.{field}")
        recompute = template.get("recompute")
        if "recompute" in template and not isinstance(recompute, dict):
            raise ValueError(f"{metric}: recompute must be an object")

        keys = sorted(axes)
        ordered = (sorted(axes[key], key=condition_value) for key in keys)
        traces = set()
        for index, point in enumerate(itertools.product(*ordered), 1):
            varied = dict(zip(keys, point))
            labels = {key: value if isinstance(value, str) else condition_value(value) for key, value in varied.items()}
            test = dict(template, id=f"{template['id']}_{index:04d}", metric=metric, conditions={**fixed, **varied})
            for field in ("inputs", "reference_inputs"):
                if field in template:
                    test[field] = [sweep_path(path, labels) for path in template[field]]
            if recompute is not None:
                trace = sweep_path(recompute.get("file"), labels)
                if trace in traces:
                    raise ValueError(f"{metric}: use a distinct raw measurement path for each expanded point: {trace}")
                traces.add(trace)
                test["recompute"] = dict(recompute, file=trace)
            tests.append(test)
    if len(tests) == len(plan["tests"]):
        raise ValueError("Add a test_template to at least one required sweep")
    return validate_plan(dict(plan, tests=tests, required_sweeps=sweeps))


def validate_plan(plan):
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


def load_plan(path):
    return validate_plan(json.loads(path.read_text(encoding="utf-8")))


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


def recompute_measurement(spec, unit, directory):
    method = spec["method"]
    path = directory / spec["file"]
    if method == "settling_time":
        from settling_diagnosis import sampled_settling

        return sampled_settling(path, spec, unit)
    return {"band_noise_rms": band_noise_rms, "mos_saturation_margin": mos_saturation_margin,
            "terminal_voltage_margin": terminal_voltage_margin, "pvt_worst_case": pvt_worst_case,
            "mc_statistics": mc_statistics, PHASE_MARGIN_METHOD: loop_phase_margin,
            STATIC_TRANSFER_METHOD: static_voltage_transfer}[method](path, spec, unit)


def replay_plan(plan, directory, contexts, hashes):
    """Record declared raw measurements for tests that do not have results yet."""
    results = dict(plan["results"])
    for test in plan["tests"]:
        test_id = test["id"]
        spec = test.get("recompute")
        context = contexts[test_id]
        if not spec or test_id in results or "error" in context or test.get("not_applicable_reason"):
            continue
        try:
            digest = file_hash(directory / spec["file"], hashes)
            value, detail = recompute_measurement(spec, test["unit"], directory)
        except (OSError, csv.Error, ValueError, OverflowError) as error:
            raise ValueError(f"{test_id}: {error}") from error
        result = {"context_sha256": context["context_sha256"], "unit": test["unit"],
                  "evidence": {spec["file"]: digest}}
        if spec["method"] in SWEEP_METHODS and (value is None or detail.get("failed_runs")):
            result.update(status="run_failed", reason="At least one required simulation did not return a measurement.")
        elif value is None and spec["method"] == "settling_time":
            result["status"] = "not_settled"
        elif value is None and spec["method"] == PHASE_MARGIN_METHOD:
            result["status"] = "loop_review_required"
        else:
            result.update(status="measured", value=value)
        results[test_id] = result
    return {**plan, "results": results}


def review_unsettled(test, record):
    from settling_diagnosis import SETTLING_TIME_UNITS

    bound = (record["stop_s"] - record["start_s"]) * SETTLING_TIME_UNITS[test["unit"]]
    outcome = {"lower_bound": bound, "replay": record}
    target = test.get("target")
    if test.get("role") == "diagnostic":
        return {"status": "DIAGNOSTIC_MEASURED", **outcome}
    if target is None or not target["confirmed"]:
        return {"status": "TARGET_UNCONFIRMED", **outcome}
    limits = target["limits"]
    exceeded = any(op in ("<", "<=", "==") and limit <= bound for op, limit in limits.items())
    return {"status": "FAIL" if exceeded else "INCOMPLETE_OBSERVATION", "limits": limits, **outcome}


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
    unsettled = method == "settling_time" and result.get("status") == "not_settled" and value is None
    loop_review = method == PHASE_MARGIN_METHOD and result.get("status") == "loop_review_required" and value is None
    measured = result.get("status") == "measured" and finite_number(value)
    if not run_failed and (not (measured or unsettled or loop_review) or result.get("unit") != test["unit"]):
        return {"status": "INVALID_MEASUREMENT"}

    replay = {}
    if spec:
        noise = method == "band_noise_rms"
        if spec["file"] not in evidence:
            detail = "Bind the measured spectrum to this result." if noise else "Bind the measured CSV to this result."
            if method == "settling_time":
                detail = "Bind the measured transient to this result."
            elif method == PHASE_MARGIN_METHOD:
                detail = "Bind the complex return-ratio samples to this result."
            return {"status": "MISSING_EVIDENCE", "file": spec["file"], "detail": detail}
        try:
            computed, record = recompute_measurement(spec, test["unit"], directory)
            if not noise:
                record = {"method": method, "file": spec["file"], **record}
        except (OSError, csv.Error, ValueError, OverflowError) as error:
            invalid = {"band_noise_rms": "INVALID_SPECTRUM", "pvt_worst_case": "INVALID_SWEEP_DATA",
                       "mc_statistics": "INVALID_SWEEP_DATA", "settling_time": "INVALID_WAVEFORM",
                       PHASE_MARGIN_METHOD: "INVALID_LOOP_SWEEP", STATIC_TRANSFER_METHOD: "INVALID_TRANSFER_DATA"}.get(
                           method, "INVALID_VOLTAGE_DATA")
            return {"status": invalid, "file": spec["file"], "detail": str(error)}
        if coverage and (run_failed or computed is None or record.get("failed_runs")):
            return {"status": "RUN_FAILED", "replay": record,
                    "detail": result["reason"] if run_failed else "At least one required simulation did not return a measurement."}
        if unsettled and computed is None:
            return review_unsettled(test, record)
        if method == PHASE_MARGIN_METHOD and computed is None:
            return {"status": "LOOP_REVIEW_REQUIRED", "replay": record,
                    "detail": ". ".join(record["problems"]) + "."}
        if computed is None or value is None or not math.isclose(computed, value, rel_tol=1e-6):
            if noise:
                detail = "Check the selected port, band and ASD versus PSD representation."
            elif coverage:
                detail = "Check the measurement units, sampled conditions and limits."
            elif method == "settling_time":
                detail = "Check the trigger, settling band and observation window."
            elif method == PHASE_MARGIN_METHOD:
                detail = "Check the measured return ratio, sign and 0 dB crossing."
            elif method == STATIC_TRANSFER_METHOD:
                detail = "Check the DC input grid, output column and endpoint fit."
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


def measurement_markdown(plan, report):
    definitions = {test["id"]: test for test in plan["tests"]}
    labels = {"PASS": "通过", "FAIL": "超限", "NOT_RUN": "待测", "NOT_APPLICABLE": "不适用",
              "DIAGNOSTIC_MEASURED": "诊断测值", "TARGET_UNCONFIRMED": "目标待确认",
              "INCOMPLETE_OBSERVATION": "观察窗口不足", "RUN_FAILED": "仿真失败",
              "LOOP_REVIEW_REQUIRED": "需复核环路", "INVALID_LOOP_SWEEP": "扫频数据无效"}

    def cell(value):
        return str(value).replace("|", r"\|").replace("\n", " ")

    lines = ["# 前仿验收报告", "", "本计划的验收项均通过。" if report["status"] == "RECORDED_LIMITS_MET"
             else "本计划还有需要复核的测量。", "",
             "| 测试 | 指标 | 实测 | 已确认的限值 | 判定 |", "|---|---|---:|---|---|"]
    details = []
    for row in report["tests"]:
        unit = "µs" if row["unit"] == "us" else row["unit"]
        if "value" in row:
            value = "{:.6g} {}".format(row["value"], unit)
        elif "lower_bound" in row:
            value = "> {:.6g} {}".format(row["lower_bound"], unit)
        else:
            value = "—"
        target = definitions[row["id"]].get("target")
        limits = "—"
        if target and target["confirmed"]:
            limits = "，".join("{} {:.6g} {}".format(op, v, unit) for op, v in target["limits"].items())
        status = labels.get(row["status"], row["status"])
        lines.append("| {} |".format(" | ".join(map(cell, (row["id"], row["metric"], value, limits, status)))))
        if row.get("detail"):
            details.append("- `{}` · {}".format(row["id"], row["detail"]))
        replay = row.get("replay", {})
        if replay.get("method") == PHASE_MARGIN_METHOD:
            for crossing in replay["crossings"]:
                direction = "下降" if crossing["direction"] == "down" else "上升"
                details.append("- `{}` 在 {:.6g} Hz {}交越 0 dB。".format(row["id"], crossing["frequency_Hz"], direction))
        if replay.get("method") == STATIC_TRANSFER_METHOD and replay.get("quantity") == "endpoint_residual":
            details.append("- `{}` 的最大端点拟合残差位于输入 {:.6g} V。校准前最大绝对误差 {:.6g} mV。".format(
                row["id"], replay["residual_at_input_V"], replay["max_uncalibrated_error_mV"]))
    for sweep in report.get("coverage", []):
        if sweep["missing"]:
            details.append("- {}缺少 {} 个工况组合。".format(sweep["metric"], sweep["missing"]))
    if details:
        lines += [""] + details
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["expand", "snapshot", "replay", "check", "compare"])
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--baseline", type=Path, help="Baseline plan for compare")
    parser.add_argument("--out", type=Path, help="New plan in the same directory (expand or replay)")
    parser.add_argument("--markdown", action="store_true", help="Human-readable report for replay or check")
    args = parser.parse_args()
    if (args.operation == "compare") != (args.baseline is not None):
        parser.error("Use --baseline with compare")
    if args.out is not None and (args.operation not in ("expand", "replay")
                                 or args.plan.resolve().parent != args.out.resolve().parent):
        parser.error("Use --out with expand or replay and keep the output alongside the input plan")
    if args.operation == "expand" and args.out is None:
        parser.error("Use --out to save expanded tests to a new plan")
    if args.markdown and args.operation not in ("replay", "check"):
        parser.error("Use --markdown with replay or check")
    try:
        hashes = {}
        plan = load_plan(args.plan)
        if args.operation == "expand":
            plan = expand_sweeps(plan)
        else:
            contexts = snapshot(plan, args.plan.parent, hashes)
            if args.baseline is not None:
                baseline, baseline_contexts = load_records(args.baseline, hashes)
            if args.operation == "replay":
                plan = replay_plan(plan, args.plan.parent, contexts, hashes)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.operation == "expand":
        report = {"status": "PLAN_EXPANDED", "tests": len(plan["tests"]), "coverage": sweep_coverage(plan)}
        complete = all(not group["missing"] for group in report["coverage"])
    elif args.operation == "snapshot":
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
    if args.out is not None:
        try:
            serialized = json.dumps(plan, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
            with args.out.open("x", encoding="utf-8") as destination:
                destination.write(serialized)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    if args.markdown:
        sys.stdout.buffer.write(measurement_markdown(plan, report).encode("utf-8"))
    else:
        print(json.dumps(report, indent=2, allow_nan=False))
    raise SystemExit(0 if complete else 1)


if __name__ == "__main__":
    main()
