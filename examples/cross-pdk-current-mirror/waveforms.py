"""Plot the two measured curves that determine the delivered mirror's decision."""
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import transfer


def draw(out, process, name, case, req, destination):
    dc_corner, tran_corner = transfer.search.worst_traces(case)
    base = out / process / name
    columns = transfer.bench.measure.VECTORS + ("v(vdd)",)
    sweep = transfer.mos_table.table(base / dc_corner / "dc.dat", columns)
    tran = transfer.mos_table.table(base / tran_corner / "transient.dat", columns)
    dc = [row for row in sweep if 0.4 <= row[1] <= 1.2]
    ref = 0.99 * req["reference_uA"] * 1e-6
    index = next(i for i, row in enumerate(tran) if -row[4] >= ref)
    left, right = tran[index-1], tran[index]
    onset = left[0] + (ref + left[4]) / (left[4] - right[4]) * (right[0] - left[0])
    times = [(row[0] - onset) * 1e9 for row in tran]
    metrics = case["corners"][tran_corner]["metrics"]
    steady = metrics["output_current_uA_at_0p8V"] * 1e-6
    deadline = req["max_settling_ns"]
    elapsed = metrics["settling_ns"]

    figure, (a, b) = plt.subplots(1, 2, figsize=(9, 3.4), constrained_layout=True)
    a.plot([row[1] for row in dc], [abs(row[3] / row[4] - 1) * 100 for row in dc], color="#185c76", linewidth=2)
    a.axhline(req["max_error_pct"], color="#9b3e22", linestyle="--", label="Error limit")
    a.set(xlabel="Output voltage (V)", ylabel="Mirror error (%)", title="DC accuracy / " + dc_corner.upper(),
          xlim=(0.4, 1.2), ylim=(0, None))
    b.plot(times, [abs(-row[3] / steady - 1) * 100 for row in tran], color="#185c76", linewidth=2)
    b.set_yscale("symlog", linthresh=1)
    b.axhspan(0, 1, alpha=0.18, color="#44865d", label="Within 1% of steady current")
    b.axvline(deadline, color="#9b3e22", linestyle="--", label="Deadline")
    stop = times[-1] if elapsed is None else min(times[-1], 1.3 * max(elapsed, deadline))
    b.set(xlabel="Time since reference reached 99% (ns)", ylabel="Output settling error (%)",
          title="Turn-on at 0.80 V / " + tran_corner.upper(), xlim=(0, stop), ylim=(0, None))
    b.set_yticks([0, 1, 10, 100], labels=["0", "1", "10", "100"])
    for axes in (a, b):
        axes.grid(alpha=0.25)
        axes.legend(loc="best", fontsize=8)
    figure.savefig(destination, dpi=145)
    plt.close(figure)


def trace(path):
    with path.open(encoding="utf-8") as stream:
        columns = stream.readline().split()[1:]
    axis, *vectors = zip(*transfer.mos_table.table(path, columns))
    return axis, dict(zip(columns, vectors))


def draw_joint_failure(out, name, req, destination):
    with (out / "matching-samples.csv").open(encoding="utf-8", newline="") as stream:
        failed = [row for row in csv.DictReader(stream) if row["candidate"] == name and row["joint_pass"] == "False"]
    dc_failed = [row for row in failed if row["dc_pass"] == "False"]
    if dc_failed:
        row = max(dc_failed, key=lambda sample: float(sample["worst_error_pct"]))
    else:
        row = max(failed, key=lambda sample: float(sample["settling_ns"] or "inf"))
    case = out / row["raw_directory"]
    label = row["draw_id"]
    vector = "i(vsense" + label + ")"
    dc_path = case / "currents.dat"
    voltage, currents = trace(dc_path)
    dc = currents[vector]
    reference = req["reference_uA"] * 1e-6
    title = "{} / {} / {}".format(name, row["corner"].upper(), label)
    figure, axes = plt.subplots(figsize=(6.8, 3.1), constrained_layout=True)
    if dc_failed:
        path = dc_path
        errors = [abs(current / reference - 1) * 100 for current in dc]
        peak = max(range(len(errors)), key=errors.__getitem__)
        axes.plot(voltage, errors, color="#185c76", linewidth=2)
        axes.scatter(voltage[peak], errors[peak], color="#9b3e22", zorder=3)
        axes.axhline(req["max_error_pct"], color="#9b3e22", linestyle="--", label="Error limit")
        axes.set(xlabel="Output voltage (V)", ylabel="Mirror error (%)", xlim=(0.39, 1.21), ylim=(0, None))
        result = "输出 {:.2f} V 时电流误差 {:.2f}%".format(voltage[peak], errors[peak])
    else:
        path = case / "startup.dat"
        time, turn_on = trace(path)
        steady = dc[voltage.index(0.8)]
        copies = sum(key.startswith("i(vsense") for key in turn_on)
        source = [-i / copies for i in turn_on["i(vdd)"]]
        threshold = 0.99 * reference
        right = next(i for i, current in enumerate(source) if current >= threshold)
        left = right - 1
        start = time[left] + (time[right]-time[left]) * (threshold-source[left]) / (source[right]-source[left])
        elapsed_ns = [(t-start)*1e9 for t in time]
        error = [abs(i / steady - 1) * 100 for i in turn_on[vector]]
        axes.plot(elapsed_ns, error, color="#185c76", linewidth=2)
        axes.axhspan(0, 1, alpha=0.18, color="#44865d", label="Within 1% of steady current")
        axes.axvline(req["max_settling_ns"], color="#9b3e22", linestyle="--", label="Deadline")
        axes.set(xlabel="Time since reference reached 99% (ns)", ylabel="Output settling error (%)",
                 xlim=(0, elapsed_ns[-1]), ylim=(0, None), yscale="symlog")
        result = ("建立 {:.2f} ns".format(float(row["settling_ns"])) if row["settling_ns"] else "观察结束仍未建立")
    axes.set_title(title)
    axes.grid(alpha=0.25)
    axes.legend(loc="best", fontsize=8)
    figure.savefig(destination, dpi=145)
    plt.close(figure)
    return dict(sample=label, corner=row["corner"].upper(), result=result, path=path.relative_to(out).as_posix())
