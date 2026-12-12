"""Measure and replay paired SKY130 current-mirror DC and turn-on mismatch."""
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
import csv
import io
import math
from pathlib import Path
import random
import statistics
import sys

import measure
import mos_table
from mos_model import SKY130
from native import join_spice_lines

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"))
from settling_diagnosis import settling_window


PARAMETERS = ("vth0", "toxe", "voff")
GEOMETRY = ("w=", "l=", "nf=1", "ad=", "as=", "pd=", "ps=")
RECIPE = dict(version=1, samples_per_corner=200, seed=20261210, samples_per_deck=20,
              local_parameters=list(PARAMETERS), output_sweep_V=[0.4, 1.2, 0.01],
              coverage="dc_current_error_only")
JOINT_RECIPE = dict(RECIPE, version=2, coverage="paired_dc_and_turn_on",
                    startup_output_V=0.8, max_step_ns=0.2, trigger_fraction=0.99, final_band_fraction=0.01,
                    crossing="linear_at_final_band_entry")
SAMPLE_FIELDS = ("candidate", "corner", "draw_id", "worst_error_pct", "settling_ns", "dc_pass", "turn_on_pass",
                 "joint_pass", "raw_directory")


def native_pair(source):
    devices = {}
    for line in join_spice_lines(source).splitlines():
        fields = line.split()
        if fields and fields[0].lower() in ("xref", "xmir"):
            name, *pins, model, w, l, nf, ad, a_s, pd, ps = fields
            name = name.lower()
            sizes = (w, l, nf, ad, a_s, pd, ps)
            drain = "iref" if name == "xref" else "iout"
            if (name in devices or [p.lower() for p in pins] != [drain, "iref", "vss", "vss"]
                    or model.lower() != SKY130.nmos or nf.lower() != "nf=1"
                    or any(not s.lower().startswith(k) for s, k in zip(sizes, GEOMETRY))):
                raise ValueError("Unexpected SKY130 mirror primitive: " + name)
            devices[name] = " ".join(sizes)
    if set(devices) != {"xref", "xmir"}:
        raise ValueError("Missing SKY130 reference or output MOS")
    return devices


def draws():
    rng = random.Random(RECIPE["seed"])
    samples = [("nominal", None), ("zero", (0,) * 6),
               ("plus", (1, 0, 0, 0, 0, 0)), ("minus", (-1, 0, 0, 0, 0, 0))]
    samples.extend(("s{:03d}".format(i), tuple(rng.gauss(0, 1) for _ in range(6)))
                   for i in range(RECIPE["samples_per_corner"]))
    return samples


def deck(source, state, req, samples, *, joint=False):
    corner, temperature, supply = state
    devices = native_pair(source)
    lines = ["SKY130 mirror local mismatch", '.lib "../../../../../models/sky130/mirror.lib.spice" ' + corner,
             ".temp {:g}".format(temperature), "VDD vdd 0 {:g}".format(supply), "VOUT out 0 0.8"]
    if joint:
        lines.append(".param ISET={:.12g}u".format(req["reference_uA"]))
        pulse = measure.reference_pulse(req["max_settling_ns"])
    vectors = []
    for label, values in samples:
        vectors.append("i(vsense{})".format(label))
        gate = "g" + label
        drain = "d" + label
        if joint:
            lines.append("IREF{} vdd {} DC 'ISET' {}".format(label, gate, pulse))
            lines.append("CREF{} {} 0 {:.12g}f m=1".format(label, gate, req["reference_load_fF"]))
        else:
            lines.append("IREF{} vdd {} {:.12g}u".format(label, gate, req["reference_uA"]))
        lines.append("VSENSE{} out {} 0".format(label, drain))
        for index, (branch, node) in enumerate((("xref", gate), ("xmir", drain))):
            model = SKY130.nmos
            instance = branch + label
            if values is None:
                lines.append("X{} {} {} 0 0 {} {}".format(instance, node, gate, model, devices[branch]))
                continue
            wrapper = "local_" + instance
            lines.extend(["X{} {} {} 0 0 {}".format(instance, node, gate, wrapper),
                          ".subckt " + wrapper + " d g s b"])
            for parameter, value in zip(PARAMETERS, values[3 * index:3 * (index + 1)]):
                lines.append(".param {}__{}_slope_spectre={:.12g}".format(model, parameter, value))
            lines.extend(["Xdevice d g s b {} {} mult=1".format(model, devices[branch]), ".ends " + wrapper])
    lines += [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=12",
              "dc VOUT 0.40 1.20 0.01", "wrdata currents.dat " + " ".join(vectors)]
    if joint:
        lines += ["tran 0.2n {:.12g}n 0 0.2n".format(measure.observation_ns(req["max_settling_ns"])),
                  "wrdata startup.dat v(out) v(vdd) i(vdd) " + " ".join(vectors)]
    lines += ["echo analysis_complete", "quit", ".endc", ".end", ""]
    return "\n".join(lines), vectors


def sample_errors(path, vectors, req, nominal, calibrate, *, rows=None):
    if rows is None:
        rows = mos_table.table(path, vectors)
    if len(rows) != 81 or any(not math.isclose(row[0], (40+i)/100, abs_tol=1e-9)
                              for i, row in enumerate(rows)):
        raise ValueError("Incomplete 0.40–1.20 V mismatch sweep in " + str(path))
    reference = req["reference_uA"] * 1e-6
    errors = [[100 * (current / reference - 1) for current in row[1:]] for row in rows]
    worst = [max(map(abs, sample)) for sample in zip(*errors)]
    if (not math.isclose(worst[0], nominal, abs_tol=0.005)
            or any(not math.isclose(row[0], row[1], abs_tol=0.005) for row in errors)):
        raise ValueError("Zero mismatch did not reproduce the deterministic DC sweep: " + str(path))
    center = errors[40]
    shift_plus, shift_minus = center[2] - center[1], center[1] - center[3]
    if calibrate and not (0 < shift_plus and 0 < shift_minus):
        raise ValueError("Local threshold perturbation did not move the reference bias in both directions: " + str(path))
    return worst[4:], center[4:], worst[1], shift_plus, -shift_minus


def final_entry_ns(time, current, steady, start, stop, max_step):
    band = JOINT_RECIPE["final_band_fraction"] * steady
    result = settling_window(time, current, steady, band, start, stop, max_sample_interval=max_step)
    entry = result["permanent_entry_s"]
    if entry is None:
        return None
    right = bisect_left(time, start+entry-1e-15)
    left = right-1
    if right == 0 or abs(current[left]-steady) <= band:
        return 0.0
    boundary = steady + math.copysign(band, current[left]-steady)
    crossing = time[left] + (time[right]-time[left]) * (boundary-current[left]) / (current[right]-current[left])
    return max(0.0, crossing-start) * 1e9


def startup_times(path, vectors, req, supply, dc_at_0p8V, nominal_ns):
    rows = mos_table.table(path, ["v(out)", "v(vdd)", "i(vdd)", *vectors])
    time, output, vdd, source, *currents = zip(*rows)
    stop = measure.observation_ns(req["max_settling_ns"]) * 1e-9
    max_step = (JOINT_RECIPE["max_step_ns"] + 0.001) * 1e-9
    if (abs(time[0]) > 1e-12 or not math.isclose(time[-1], stop, rel_tol=0, abs_tol=1e-15)
            or any(b-a > max_step for a, b in zip(time, time[1:]))):
        raise ValueError("Incomplete or undersampled mismatch startup: " + str(path))
    if any(abs(v-0.8) > 1e-7 for v in output) or any(abs(v-supply) > 1e-7 for v in vdd):
        raise ValueError("Unexpected startup fixture supply or output voltage: " + str(path))
    # The pulsed references are the only loads on VDD and all have the same ideal waveform.
    reference = [-i / len(vectors) for i in source]
    target = req["reference_uA"] * 1e-6
    threshold = JOINT_RECIPE["trigger_fraction"] * target
    edge = next((i for i, value in enumerate(reference) if value >= threshold), None)
    if (not edge or any(abs(i) > 0.01*target for t, i in zip(time, reference) if t < 9e-9)
            or any(abs(i-target) > 0.011*target for i in reference[edge:])):
        raise ValueError("Reference pulse did not start from zero and hold its setting: " + str(path))
    left, right = edge-1, edge
    start = time[left] + (time[right]-time[left]) * (threshold-reference[left]) / (reference[right]-reference[left])
    if not 10e-9 < start < 11.1e-9 or start + req["max_settling_ns"]*1e-9 >= stop:
        raise ValueError("Incorrect reference edge timing or startup observation window: " + str(path))
    if any(not math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-11) for a, b in zip(currents[0], currents[1])):
        raise ValueError("Zero mismatch did not reproduce nominal startup: " + str(path))
    times = []
    for current, steady in zip(currents, dc_at_0p8V):
        if steady <= 0:
            raise ValueError("Invalid sample DC current at 0.80 V: " + str(path))
        times.append(final_entry_ns(time, current, steady, start, stop, max_step))
    if times[0] is None or times[1] is None or abs(times[0] - nominal_ns) > 0.25:
        raise ValueError("Batched nominal startup differs from the native single-device-pair fixture: " + str(path))
    return times[4:]


def summarize(batches, req):
    population = [error for batch in batches for error in batch[0]]
    center = [error for batch in batches for error in batch[1]]
    _, _, zero, shift_plus, shift_minus = batches[0]
    if len(population) != RECIPE["samples_per_corner"]:
        raise ValueError("Mismatch population differs from the supported sample count")
    return dict(samples=len(population), dc_passing=sum(value <= req["max_error_pct"] for value in population),
                sigma_at_0p8V_pct=round(statistics.stdev(center), 9), worst_error_pct=max(population),
                zero_worst_error_pct=zero, ref_vth_plus_shift_at_0p8V_pct=shift_plus,
                ref_vth_minus_shift_at_0p8V_pct=shift_minus)


def batch_eval(job):
    folder, content, vectors, req, metrics, state, sample_ids, joint, tool = job
    if tool:
        folder.mkdir(parents=True)
        mos_table.simulate(tool, folder, content)
    elif (folder / "input.spice").read_text(encoding="utf-8") != content:
        raise ValueError("Mismatch deck differs from the audited dimensions, fixtures or samples: " + str(folder))
    dc_path = folder / "currents.dat"
    dc = mos_table.table(dc_path, vectors)
    errors = sample_errors(dc_path, vectors, req, metrics["worst_error_pct"], state[0] == "tt", rows=dc)
    records = {}
    if joint:
        times = startup_times(folder / "startup.dat", vectors, req, state[2], dc[40][1:], metrics["settling_ns"])
        for label, error, t in zip(sample_ids, errors[0], times):
            dc_pass = error <= req["max_error_pct"]
            turn_on_pass = t is not None and t <= req["max_settling_ns"]
            records[label] = dict(worst_error_pct=error, settling_ns=t, dc_pass=dc_pass, turn_on_pass=turn_on_pass,
                                  joint_pass=dc_pass and turn_on_pass)
    return errors, records


def joint_counts(records):
    entries = list(records)
    return dict(samples=len(entries), dc_passing=sum(r["dc_pass"] for r in entries),
                turn_on_passing=sum(r["turn_on_pass"] for r in entries), joint_passing=sum(r["joint_pass"] for r in entries))


def all_corners_counts(corners):
    groups = list(corners.values())
    if any(g.keys() != groups[0].keys() for g in groups[1:]):
        raise ValueError("Mismatch sample identifiers differ across corners")
    return joint_counts({key: all(group[label][key] for group in groups)
                         for key in ("dc_pass", "turn_on_pass", "joint_pass")} for label in groups[0])


def evaluate(out, report, tool=None, *, joint=False, write_samples=False, candidates=None, configure_deck=None):
    req = report["requirements"]
    sky = report["processes"]["sky130"]
    samples = draws()
    controls, population = samples[:4], samples[4:]
    size = RECIPE["samples_per_deck"]
    results, jobs, keys = {}, [], []
    for name, case in sky["designs"].items():
        if not (case["passed"] if candidates is None else name in candidates):
            continue
        design = out / "sky130" / name
        source = (design / "views/TB_BIAS_MIRROR.spice").read_text(encoding="utf-8")
        results[name] = {}
        for state in sky["states"]:
            corner = state[0]
            folder = design / corner / "matching"
            metrics = case["corners"][corner]["metrics"]
            keys.append((name, corner))
            for i in range(0, len(population), size):
                group = population[i:i+size]
                group_with_controls = controls + group
                content, vectors = deck(source, state, req, group_with_controls, joint=joint)
                if configure_deck is not None:
                    content = configure_deck(content, state, group_with_controls)
                jobs.append((folder / "batch-{:03d}".format(i), content, vectors, req, metrics, state,
                             [label for label, _ in group], joint, tool))
    if tool:
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(batch_eval, jobs))
    else:
        batches = list(map(batch_eval, jobs))
    stride = RECIPE["samples_per_corner"] // size
    output = dict(sky130=results, gf180="not_evaluated")
    observed = {}
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, SAMPLE_FIELDS, lineterminator="\n")
    writer.writeheader()
    for i, (name, corner) in enumerate(keys):
        group = batches[i*stride:(i+1)*stride]
        summary = summarize([errors for errors, _ in group], req)
        results[name][corner] = summary
        if joint:
            records = {}
            for j, (_, paired) in enumerate(group):
                if records.keys() & paired.keys():
                    raise ValueError("Duplicate paired mismatch samples")
                records.update(paired)
                folder = jobs[i*stride+j][0].relative_to(out).as_posix()
                for label, row in paired.items():
                    writer.writerow(dict(candidate=name, corner=corner, draw_id=label, raw_directory=folder, **row))
            if records.keys() != {label for label, _ in population}:
                raise ValueError("Missing paired mismatch samples")
            observed.setdefault(name, {})[corner] = records
            summary.update(joint_counts(records.values()))
            finite_times = [r["settling_ns"] for r in records.values() if r["settling_ns"] is not None]
            summary.update(worst_measured_settling_ns=max(finite_times, default=None),
                           unsettled_samples=len(records)-len(finite_times))
    if joint:
        output["joint_all_corners"] = {name: all_corners_counts(corners) for name, corners in observed.items()}
        evidence = out / "matching-samples.csv"
        rendered = stream.getvalue().encode("utf-8")
        if tool or write_samples:
            evidence.write_bytes(rendered)
        elif evidence.read_bytes() != rendered:
            raise ValueError("Reported paired mismatch samples differ from the raw-data replay")
    return output


def status(report, process, name, *, english=False):
    matching_report = report.get("matching", {})
    results = matching_report.get(process)
    if not isinstance(results, dict) or name not in results:
        return "Local mismatch not evaluated" if english else "未验证局部失配"
    corners = results[name]
    joint = matching_report.get("joint_all_corners", {}).get(name) if process == "sky130" else None
    if joint:
        rows = [corners[c] for c in ("tt", "ff", "ss")] + [joint]
        counts = ["{}/{}".format(row["joint_passing"], row["samples"]) for row in rows]
        if english:
            return "Paired DC and turn-on pass: TT {}, FF {}, SS {}, all three {}".format(*counts)
        return "直流与开启同时通过，TT {}、FF {}、SS {}、三工况共同 {}".format(*counts)
    counts = ", ".join("{} {}/{}".format(c.upper(), corners[c]["dc_passing"], corners[c]["samples"])
                       for c in ("tt", "ff", "ss"))
    failing = any(r["dc_passing"] < r["samples"] for r in corners.values())
    if english:
        label = "Local DC mismatch over limit in some samples" if failing else "Local DC mismatch within limit in all samples"
        return "{} ({})".format(label, counts)
    label = "局部失配直流有样本超差" if failing else "局部失配直流抽样均在限值内"
    return "{}（{}）".format(label, counts)


def joint_result_lines(report):
    result = report["matching"]
    joint = result["joint_all_corners"]
    lines = ["#### 同一样本的直流精度与开启建立", "",
             "两项测试使用同一组局部失配参数。直流按 0.40–1.20 V 范围内的最坏误差判定。"
             "开启在 0.80 V 测量，以该样本自己的直流电流为稳态目标。从参考电流达到 99% 起算，"
             "首次进入 ±1% 后若再次越界，取最后一次进带时间。最大采样间隔为 0.2 ns，最后一次进带在相邻样点间线性插值。", "",
             "| 尺寸 | 工况 | 直流通过 | 开启通过 | 联合通过 |", "|---|---|---:|---:|---:|"]
    for name, corners in result["sky130"].items():
        groups = [(c.upper(), corners[c]) for c in ("tt", "ff", "ss")] + [("三工况共同", joint[name])]
        for label, row in groups:
            lines.append("| {} | {} | {dc_passing}/{samples} | {turn_on_passing}/{samples} | {joint_passing}/{samples} |"
                         .format(name, label, **row))
    qualified = [name for name, row in joint.items() if row["joint_passing"] == row["samples"]]
    lines += ["", "这批样本在三个工况全部通过的尺寸为 {}。".format("、".join(qualified) if qualified else "0 个"),
              "[逐样本结果和原始数据位置](matching-samples.csv) · [固定抽样配方](matching-recipe.json)", ""]
    return lines
