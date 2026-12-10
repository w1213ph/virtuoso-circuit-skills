"""Replay SKY130 local current-mirror mismatch on the deterministic candidates."""
from concurrent.futures import ThreadPoolExecutor
import math
import random
import statistics

import mos_table
from mos_model import SKY130


PARAMETERS = ("vth0", "toxe", "voff")
GEOMETRY = ("w=", "l=", "nf=1", "ad=", "as=", "pd=", "ps=")
RECIPE = dict(version=1, samples_per_corner=200, seed=20261210, samples_per_deck=20,
              local_parameters=list(PARAMETERS), output_sweep_V=[0.4, 1.2, 0.01],
              coverage="dc_current_error_only")


def native_pair(source):
    devices = {}
    for line in source.splitlines():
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


def deck(source, state, req, samples):
    corner, temperature, supply = state
    devices = native_pair(source)
    lines = ["SKY130 mirror local mismatch", '.lib "../../../../../models/sky130/mirror.lib.spice" ' + corner,
             ".temp {:g}".format(temperature), "VDD vdd 0 {:g}".format(supply), "VOUT out 0 0.8"]
    vectors = []
    for label, values in samples:
        vectors.append("i(vsense{})".format(label))
        gate = "g" + label
        drain = "d" + label
        lines.extend(["IREF{} vdd {} {:.12g}u".format(label, gate, req["reference_uA"]),
                      "VSENSE{} out {} 0".format(label, drain)])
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
              "dc VOUT 0.40 1.20 0.01", "wrdata currents.dat " + " ".join(vectors),
              "echo analysis_complete", "quit", ".endc", ".end", ""]
    return "\n".join(lines), vectors


def sample_errors(path, vectors, req, nominal, calibrate):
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
    folder, content, vectors, req, nominal, calibrate, tool = job
    if tool:
        folder.mkdir(parents=True)
        mos_table.simulate(tool, folder, content)
    elif (folder / "input.spice").read_text(encoding="utf-8") != content:
        raise ValueError("Mismatch deck differs from the audited dimensions, fixtures or samples: " + str(folder))
    return sample_errors(folder / "currents.dat", vectors, req, nominal, calibrate)


def evaluate(out, report, tool=None):
    req = report["requirements"]
    sky = report["processes"]["sky130"]
    samples = draws()
    controls, population = samples[:4], samples[4:]
    size = RECIPE["samples_per_deck"]
    results, jobs, keys = {}, [], []
    for name, case in sky["designs"].items():
        if not case["passed"]:
            continue
        design = out / "sky130" / name
        source = (design / "views/TB_BIAS_MIRROR.spice").read_text(encoding="utf-8")
        results[name] = {}
        for state in sky["states"]:
            corner = state[0]
            folder = design / corner / "matching"
            nominal = case["corners"][corner]["metrics"]["worst_error_pct"]
            keys.append((name, corner))
            for i in range(0, len(population), size):
                content, vectors = deck(source, state, req, controls + population[i:i+size])
                jobs.append((folder / "batch-{:03d}".format(i), content, vectors, req, nominal, corner == "tt", tool))
    if tool:
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(batch_eval, jobs))
    else:
        batches = list(map(batch_eval, jobs))
    stride = RECIPE["samples_per_corner"] // size
    for i, (name, corner) in enumerate(keys):
        results[name][corner] = summarize(batches[i*stride:(i+1)*stride], req)
    return dict(sky130=results, gf180="not_evaluated")


def status(report, process, name, *, english=False):
    results = report.get("matching", {}).get(process)
    if not isinstance(results, dict) or name not in results:
        return "Local mismatch not evaluated" if english else "未验证局部失配"
    corners = results[name]
    counts = ", ".join("{} {}/{}".format(c.upper(), corners[c]["dc_passing"], corners[c]["samples"])
                       for c in ("tt", "ff", "ss"))
    failing = any(r["dc_passing"] < r["samples"] for r in corners.values())
    if english:
        label = "Local DC mismatch over limit in some samples" if failing else "Local DC mismatch within limit in all samples"
        return "{} ({})".format(label, counts)
    label = "局部失配直流有样本超差" if failing else "局部失配直流抽样均在限值内"
    return "{}（{}）".format(label, counts)
