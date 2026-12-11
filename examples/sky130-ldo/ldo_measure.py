"""Predeclared SKY130 LDO measurements for a four-terminal, probe-enabled core."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import subprocess


PVT = tuple(itertools.product(("tt", "ss", "ff"), (-20, 27, 85), (1.50, 1.80, 1.89)))
REPRESENTATIVE = (("tt", 27, 1.80), ("ss", 85, 1.50), ("ff", -20, 1.89))
LOADS = (10, 100, 1000)
EXTERNAL = ((22, .10), (22, 1), (47, .10), (47, 1))
PROBE = re.compile(r"(?im)^[ \t]*VLOOP[ \t]+FB[ \t]+FBSENSE[ \t]+DC[ \t]+0[ \t]+AC[ \t]+1[ \t]*$")
MODEL_DOC = "https://skywater-pdk.readthedocs.io/en/main/rules/device-details.html"
ASD_DOC = "https://nmg.gitlab.io/ngspice-manual/analysesandoutputcontrol_batchmode/analyses/noise_noiseanalysis.html"
RETURN_RATIO = "https://doi.org/10.1109/101.900125"
STOP_LOAD_US = 602
LOAD_WINDOWS_US = (("up", 200, 401), ("down", 401, STOP_LOAD_US))
STEP_US = .05
NOMINAL = 1.20
BAND = (1.176, 1.224)
AC_SIGNALS = ("v(xldv.fb)", "v(xldv.fbsense)", "i(v.xldv.vloop)", "v(xldi.fb)", "v(xldi.fbsense)", "i(v.xldi.vloop)")
AC_COLUMNS = tuple(f"{part}({signal})" for signal in AC_SIGNALS for part in ("real", "imag"))


def core_devices(core):
    """Read terminal order from the exact deck given to ngspice."""
    lines = re.sub(r"\n\s*\+\s*", " ", core).splitlines()
    cards = {}
    for line in lines:
        fields = line.lower().split()
        if fields and fields[0].startswith("x") and len(fields) > 5 and re.fullmatch(
                r"sky130_fd_pr__[np]fet_[a-z0-9_]+", fields[5]):
            name, *pins, model = fields[:6]
            if name in cards:
                raise ValueError("Duplicate MOS instance " + name)
            cards[name] = tuple(pins), model
    if not cards:
        raise ValueError("No SKY130 MOS instances found")
    return cards


def validate_core(core):
    if (not re.search(r"(?im)^\.subckt\s+LDO\s+VIN\s+VREF\s+VOUT\s+VSS\s*$", core)
            or len(PROBE.findall(core)) != 1):
        raise ValueError("Require four pins and one DC-zero feedback probe: VLOOP FB FBSENSE DC 0 AC 1")
    if re.search(r"(?im)^\s*\.(?:include|control|end|lib)\b", core):
        raise ValueError("Core must contain only its self-contained subcircuit")
    return core_devices(core)


def includes(libraries, corner):
    if any('"' in str(path) or "\n" in str(path) for path in libraries):
        raise ValueError("Model library path has an unsupported character")
    return [f'.lib "{path}" {corner}' for path in libraries]


def spice_node(pin):
    if pin in ("0", "vss"):
        return None
    return f"v({pin})" if pin in ("vin", "vref", "vout") else f"v(xldo.{pin})"


def waveform_columns(devices):
    nodes = sorted({spice_node(node) for pins, _ in devices.values() for node in pins} - {None})
    return list(dict.fromkeys(["v(vin)", "v(vref)", "v(vout)", "i(vload)", *nodes]))


def stimulus(mode, vin, load, ramp_us=None):
    if mode == "startup":
        powers = [f"VVIN VIN 0 PWL(0 0 {ramp_us:g}u {vin:g})",
                  f"VVREF VREF 0 PWL(0 0 {ramp_us:g}u 0.6)"]
        demand = f"BLOAD VOUT LS I={{{load:g}u*max(0,min(1,v(VOUT)/0.2))}}"
        end = ramp_us + 200
        return powers, demand, end
    powers = [f"VVIN VIN 0 DC {vin:g}", "VVREF VREF 0 DC 0.6"]
    if mode == "load":
        demand = "ILOAD VOUT LS DC 10u PWL(0 10u 200u 10u 201u 1m 401u 1m 402u 10u 602u 10u)"
        return powers, demand, STOP_LOAD_US
    return powers, f"ILOAD VOUT LS DC {load:g}u", None


def deck(core, libraries, mode, pvt, load, external, devices, ramp_us=None):
    corner, temperature, vin = pvt
    capacitance, resistance = external
    powers, demand, end = stimulus(mode, vin, load, ramp_us)
    if mode == "noise":
        powers[0] += " AC 1"
        core = PROBE.sub("VLOOP FB FBSENSE DC 0 AC 0", core)
    prefix = [f"SKY130 LDO {mode}", *includes(libraries, corner), f".temp {temperature:g}", ".option reltol=1e-5"]
    controls = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=12"]
    suffix = ["echo analysis_complete", "quit", ".endc", ".end", ""]
    if mode == "ac":
        core_i = PROBE.sub("VLOOP FB FBSENSE DC 0 AC 0\nILOOP VSS FB DC 0 AC 1", core)
        core_i = re.sub(r"(?im)^\.(subckt|ends)\s+LDO\b", lambda m: "." + m[1] + " LDO_I", core_i)
        lines = [core, core_i, *powers, "XLDV VIN VREF OUTV 0 LDO", "XLDI VIN VREF OUTI 0 LDO_I"]
        for arm in ("V", "I"):
            lines.extend((f"R{arm} OUT{arm} CAP{arm} {resistance:g}", f"C{arm} CAP{arm} 0 {capacitance:g}n",
                          f"IL{arm} OUT{arm} 0 DC {load:g}u"))
        controls.extend(("op", "wrdata op.dat v(outv) v(outi) v(xldv.fb) v(xldi.fb)",
                         "ac dec 55 0.1 1G", "wrdata results.dat " + " ".join(AC_COLUMNS)))
        return "\n".join([*prefix, *lines, *controls, *suffix])
    # Keep the instance name stable for all raw hierarchical vector names.
    fixture = [core, *powers, "XLDO VIN VREF VOUT 0 LDO", demand, "VLOAD LS 0 DC 0",
               f"RESR VOUT VC {resistance:g}", f"CEXT VC 0 {capacitance:g}n"]
    fields = waveform_columns(devices)
    if mode == "dc":
        controls.extend(("op", "wrdata results.dat " + " ".join([*fields, "i(vvin)", "i(vvref)"])))
    elif mode == "noise":
        controls.extend(("unset sqrnoise", "noise v(vout) vvin dec 100 10 100k", "setplot noise1",
                         "wrdata results.dat onoise_spectrum"))
    else:
        options = " uic" if mode == "startup" else ""
        controls.extend((f"tran {STEP_US:g}u {end:g}u 0 {STEP_US:g}u{options}",
                         "wrdata results.dat " + " ".join(fields)))
    return "\n".join([*prefix, *fixture, *controls, *suffix])


def table(path, columns):
    """Read wrdata while checking storage mode, finiteness, and count."""
    with path.open(encoding="ascii") as stream:
        header = stream.readline().lower().split()
        if header[1:] != list(columns):
            raise ValueError(f"{path.name} columns differ: {header[1:]!r}")
        rows = [tuple(map(float, line.split())) for line in stream if line.strip()]
    if not rows or not all(len(row) == len(header) and all(map(math.isfinite, row)) for row in rows):
        raise ValueError(f"Missing or malformed rows in {path.name}")
    return rows


def transient_trace(path, devices, end_us, step_us=STEP_US):
    columns = waveform_columns(devices)
    rows = table(path, columns)
    times = [row[0] for row in rows]
    if not (0 <= times[0] <= step_us * 1e-6 and math.isclose(times[-1], end_us*1e-6, rel_tol=1e-8)
            and all(0 < b-a <= step_us * 1.001e-6 for a, b in zip(times, times[1:]))):
        raise ValueError("Incomplete transient or invalid sampling")
    return times, dict(zip(columns, zip(*(row[1:] for row in rows))))


def signed_model_bounds(model):
    """Documented signed model ranges for the two specific 1.8 V devices used."""
    if model == "sky130_fd_pr__nfet_01v8":
        return {"GS": (0, 1.95), "DS": (0, 1.95), "BS": (-1.95, .3)}
    if model == "sky130_fd_pr__pfet_01v8":
        return {"GS": (-1.95, 0), "DS": (-1.95, 0), "BS": (-.1, 1.95)}
    return {}


def device_stress(devices, times, columns):
    extrema, outside, unqualified = {}, [], []
    zero = (0.,) * len(times)
    for name, (pins, model) in devices.items():
        nodes = {term: zero if spice_node(pin) is None else columns[spice_node(pin)]
                 for term, pin in zip("DGSB", pins)}
        bounds = signed_model_bounds(model)
        results = {}
        for pair in ("GS", "DS", "GD", "GB", "BS", "BD"):
            values = [a-b for a, b in zip(nodes[pair[0]], nodes[pair[1]])]
            low = min(range(len(values)), key=values.__getitem__)
            high = max(range(len(values)), key=values.__getitem__)
            entry = dict(min_V=values[low], min_at_s=times[low], max_V=values[high], max_at_s=times[high])
            if pair in bounds:
                minimum, maximum = bounds[pair]
                excess = max(minimum-values[low], values[high]-maximum, 0)
                entry.update(bounds_V=list(bounds[pair]), outside_by_V=excess, bounds_source=MODEL_DOC)
                if excess > 1e-8:
                    outside.append((name, pair, excess))
            else:
                unqualified.append((name, pair))
            results[pair] = entry
        extrema[name] = {"model": model, "pins_DGSB": pins, "terminals": results}
    return {"extrema": extrema, "outside_model_ranges": outside, "pairs_without_limits": unqualified}


def measure_dc(path, devices, vin, load):
    fields = waveform_columns(devices) + ["i(vvin)", "i(vvref)"]
    values = table(path, fields)
    if len(values) != 1:
        raise ValueError("DC report requires one operating point")
    measured = dict(zip(fields, values[0][1:]))
    actual_load = measured["i(vload)"]*1e6
    if (not math.isclose(actual_load, load, abs_tol=1e-6)
            or not math.isclose(measured["v(vin)"], vin, abs_tol=1e-8)
            or not math.isclose(measured["v(vref)"], .6, abs_tol=1e-8)):
        raise ValueError("DC input, reference or load differs from the declared case")
    output = measured["v(vout)"]
    iq = -measured["i(vvin)"]*1e6 - actual_load
    ref = -measured["i(vvref)"]*1e6
    return {"output_V": output, "dropout_V": vin-output, "quiescent_uA": iq, "reference_uA": ref,
            "checks": {"output": BAND[0] <= output <= BAND[1], "iq": -.001 <= iq <= 60, "reference": abs(ref) <= 2},
            "stress": device_stress(devices, [0.], {k: [v] for k, v in measured.items()})}


def two_port(voltage_readings, current_readings):
    """Reconstruct the two Port-Y off-diagonal couplings at the probe."""
    ve, vf, i_voltage = voltage_readings
    ve_i, vf_i, i_current = current_readings
    if not (abs(ve-vf-1) < 1e-8 and abs(ve_i-vf_i) < 1e-8*max(1, abs(ve_i), abs(vf_i))):
        raise ValueError("Injection sources have the wrong sign or magnitude")
    # Currents entering the two circuit ports in the current-driven copy are
    # 1-Iloop and Iloop. In the voltage-driven copy they are -Iloop and Iloop.
    coupling = (1-i_current)*ve - i_current*vf + 2*i_voltage*ve_i
    if abs(1-coupling) < 1e-14:
        raise ValueError("Two-port normalization is ill-conditioned")
    return coupling / (1-coupling), None if not ve else -vf / ve


def crossing(a, b, wanted, frequencies, index):
    ratio = (wanted-a)/(b-a)
    frequency = math.exp(math.log(frequencies[index-1]) +
                         ratio*(math.log(frequencies[index])-math.log(frequencies[index-1])))
    return frequency, ratio


def return_ratio(folder):
    op = table(folder / "op.dat", ("v(outv)", "v(outi)", "v(xldv.fb)", "v(xldi.fb)"))
    if len(op) != 1 or abs(op[0][1]-op[0][2]) > 1e-8 or abs(op[0][3]-op[0][4]) > 1e-8:
        raise ValueError("The two return-ratio copies have different DC operating points")
    raw = table(folder / "results.dat", AC_COLUMNS)
    frequencies = [row[0] for row in raw]
    if not (math.isclose(frequencies[0], .1) and math.isclose(frequencies[-1], 1e9, rel_tol=1e-6)
            and all(a < b for a, b in zip(frequencies, frequencies[1:]))):
        raise ValueError("Incomplete return-ratio frequency sweep")
    samples = []
    for row in raw:
        phasors = [complex(*row[i:i+2]) for i in range(1, len(row), 2)]
        ratio, voltage_only = two_port(phasors[:3], phasors[3:])
        samples.append((row[0], ratio, voltage_only))
    return op[0][1], samples


def ac_metrics(folder):
    dc_bias, samples = return_ratio(folder)
    frequencies, gains, phases, separate = [], [], [], []
    for frequency, ratio, voltage_only in samples:
        frequencies.append(frequency)
        magnitude = max(abs(ratio), 1e-300)
        gain = 20*math.log10(magnitude)
        phase = math.degrees(math.atan2(ratio.imag, ratio.real))
        if phases:
            phase += 360*round((phases[-1]-phase)/360)
        gains.append(gain)
        phases.append(phase)
        separate.append(abs(ratio-voltage_only) if voltage_only is not None else None)
    unity, inverse = [], []
    for index, (a, b, pa, pb) in enumerate(zip(gains, gains[1:], phases, phases[1:]), 1):
        if (a > 0) != (b > 0):
            frequency, ratio = crossing(a, b, 0, frequencies, index)
            phase = pa + ratio*(pb-pa)
            unity.append({"frequency_Hz": frequency, "phase_deg": phase, "phase_margin_deg": 180+phase,
                          "direction": "down" if b < a else "up", "voltage_only_difference": separate[index]})
        lower, upper = sorted((pa, pb))
        for turn in range(math.floor((lower-180)/360), math.ceil((upper-180)/360)+1):
            target = 180+360*turn
            if lower < target <= upper:
                frequency, ratio = crossing(pa, pb, target, frequencies, index)
                inverse.append({"frequency_Hz": frequency, "phase_deg": target, "gain_margin_dB": -(a+ratio*(b-a))})
    pm = min((item["phase_margin_deg"] for item in unity), default=None)
    gm = min((item["gain_margin_dB"] for item in inverse), default=None)
    return {"unity_crossings": unity, "phase_crossings": inverse, "phase_margin_deg": pm, "gain_margin_dB": gm,
            "low_frequency_gain_dB": gains[0], "low_frequency_phase_deg": phases[0],
            "DC_bias_V": dc_bias, "frequencies": len(frequencies),
            "checks": {"phase_margin": pm is not None and pm >= 55 and len(unity) == 1 and gains[0] > 0
                       and abs(phases[0]) < 90 and gains[-1] < 0,
                       "gain_margin": None if gm is None else gm >= 8},
            "method_source": RETURN_RATIO}


def measure_noise(path):
    rows = table(path, ("onoise_spectrum",))
    frequencies, asd = tuple(zip(*rows))
    if not (math.isclose(frequencies[0], 10) and math.isclose(frequencies[-1], 1e5, rel_tol=1e-6)
            and min(asd) >= 0 and all(a < b for a, b in zip(frequencies, frequencies[1:]))):
        raise ValueError("Invalid ASD or missing 10 Hz to 100 kHz")
    power = math.fsum((b[0]-a[0])*(a[1]**2+b[1]**2)/2 for a, b in zip(rows, rows[1:]))
    microvolt = 1e6*math.sqrt(power)
    return {"output_noise_uV_RMS": microvolt, "points": len(rows), "band_Hz": [10, 100000],
            "spectrum_units": "V/sqrt(Hz)", "checks": {"output_noise": microvolt <= 200}, "source": ASD_DOC}


def settling(times, trace, edge_us, end_us):
    deadline = (edge_us+100)*1e-6
    samples = [(t, v) for t, v in zip(times, trace) if edge_us*1e-6 <= t <= end_us*1e-6 + 1e-15]
    if not samples or samples[-1][0] < deadline:
        raise ValueError("Insufficient post-edge observation")
    bad = max((i for i, (_, v) in enumerate(samples) if not BAND[0] <= v <= BAND[1]), default=-1)
    recovery = samples[bad+1][0] if bad+1 < len(samples) else None
    elapsed = None if recovery is None else max(0, recovery*1e6-edge_us)
    return {"settling_us": elapsed, "settling_met": recovery is not None and recovery <= deadline}


def dynamic_metrics(path, mode, devices, vin, load, ramp_us, step_us=STEP_US):
    end = STOP_LOAD_US if mode == "load" else ramp_us+200
    times, trace = transient_trace(path, devices, end, step_us)
    output = trace["v(vout)"]
    error = 0.
    if mode == "startup":
        for t, measured_vin, measured_ref, measured_load, vout in zip(
                times, trace["v(vin)"], trace["v(vref)"], trace["i(vload)"], output):
            progress = min(1, t*1e6/ramp_us)
            expected_load = load*1e-6*max(0, min(1, vout/.2))
            error = max(error, abs(measured_vin-vin*progress), abs(measured_ref-.6*progress),
                        1000*abs(measured_load-expected_load))
        if error > 1e-6 or abs(output[0]) > 1e-3:
            raise ValueError("Startup starts with different stimulus or charged output")
        entry = settling(times, output, ramp_us, end)
        peak = max(output)
        result = {"startup": entry, "peak_output_V": peak,
                  "checks": {"startup": entry["settling_met"], "overshoot": peak <= 1.32}}
    else:
        for t, current, supply in zip(times, trace["i(vload)"], trace["v(vin)"]):
            us = t*1e6
            shape = min(1, max(0, us-200))-min(1, max(0, us-401))
            error = max(error, abs(supply-vin), 1000*abs(current-(10+990*shape)*1e-6))
        if error > 1e-6:
            raise ValueError("Load transient does not contain the specified pair of edges")
        result = {}
        checks = {}
        for label, start, stop in LOAD_WINDOWS_US:
            entry = settling(times, output, start+1, stop)
            deviation = max(abs(v-NOMINAL) for t, v in zip(times, output) if start <= t*1e6 <= stop+1e-9)
            entry["peak_absolute_error_V"] = deviation
            checks[label+"_peak"] = deviation <= .12
            checks[label+"_settling"] = entry["settling_met"]
            result[label] = entry
        result["checks"] = checks
    result.update(points=len(times), stress=device_stress(devices, times, trace))
    return result


def experiment_cases(quick, stages):
    pvt, representative = (REPRESENTATIVE, REPRESENTATIVE) if quick else (PVT, REPRESENTATIVE)
    external = EXTERNAL[:1] if quick else EXTERNAL
    dc_loads = (10, 1000) if quick else LOADS
    return {
        stage: cases
        for stage, cases in (
            ("dc", [(p, load, external[0], None) for p, load in itertools.product(pvt, dc_loads)]),
            ("ac", [(p, load, ext, None) for p, load, ext in itertools.product(pvt, dc_loads, external)]),
            ("load", [(p, 10, ext, None) for p, ext in itertools.product(representative, external)]),
            ("startup", [(p, load, ext, ramp) for p, load, ext, ramp in
                         itertools.product(representative, (10, 1000), external, (1, 100))]),
            ("noise", [(p, load, external[0], None) for p, load in itertools.product(representative, (10, 1000))]),
        ) if stage in stages
    }


def run_deck(folder, ngspice):
    with (folder/"ngspice.log").open("w", encoding="utf8") as log:
        proc = subprocess.run([str(ngspice), "-n", "-b", "input.spice"], cwd=folder, stdout=log,
                              stderr=subprocess.STDOUT, timeout=180, check=False)
    log_text = (folder/"ngspice.log").read_text(errors="replace")
    if (proc.returncode or "analysis_complete" not in log_text
            or re.search(r"(?im)^\s*(?:Error|Fatal):|simulation interrupted|timestep too small", log_text)):
        raise ValueError("ngspice failed to complete this setup")


def run_suite(core, libraries, out, ngspice, quick=False, jobs=4, stages=("dc", "ac", "load", "startup", "noise")):
    devices = validate_core(core)
    out.mkdir(parents=True, exist_ok=False)
    (out/"core.spice").write_text(core, encoding="ascii")
    cases = experiment_cases(quick, stages)

    def simulate(task):
        mode, (pvt, load, external, ramp) = task
        corner, temperature, vin = pvt
        cap, esr = external
        name = f"{corner}_{temperature:g}C_{vin:g}V_{load:g}uA_{cap:g}nF_{esr:g}ohm"
        if ramp is not None:
            name += f"_{ramp:g}us"
        folder = out/mode/name
        folder.mkdir(parents=True)
        (folder/"input.spice").write_text(deck(core, libraries, mode, pvt, load, external, devices, ramp),
                                         encoding="ascii")
        fields = dict(corner=corner, temperature_C=temperature, input_V=vin, load_uA=load,
                      cap_nF=cap, esr_ohm=esr, rise_us=ramp, folder=f"{mode}/{name}")
        try:
            run_deck(folder, ngspice)
            path = folder/"results.dat"
            if mode == "dc":
                result = measure_dc(path, devices, vin, load)
            elif mode == "ac":
                result = ac_metrics(folder)
            elif mode == "noise":
                result = measure_noise(path)
            else:
                result = dynamic_metrics(path, mode, devices, vin, load, ramp)
        except (OSError, ValueError, ArithmeticError, subprocess.SubprocessError) as error:
            result = {"status": "run_failed", "reason": str(error)}
        else:
            result["status"] = "measured"
        result.update(fields)
        return result

    report = {"screening": quick, "cases": {}, "totals": {}}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for mode, tasks in cases.items():
            records = list(pool.map(simulate, [(mode, concrete) for concrete in tasks]))
            counts = dict(planned=len(records), measured=sum(row["status"] == "measured" for row in records),
                          passed=sum(row.get("checks") and all(row["checks"].values()) or False for row in records))
            report["cases"][mode] = records
            report["totals"][mode] = counts
            print(mode, counts, flush=True)
    (out/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    return report


def worst_terminal_margin(stress):
    observations = []
    for device, entry in stress["extrema"].items():
        for pair, values in entry["terminals"].items():
            bounds = values.get("bounds_V")
            if bounds is not None:
                lo, hi = bounds
                observations.append((min(values["min_V"]-lo, hi-values["max_V"]), device, pair))
    return min(observations) if observations else (None, None, None)


def refine_case(source, out, ngspice, case_folder=None):
    """Remeasure the limiting signed terminal stress from a completed suite at half time step."""
    devices = validate_core((source/"core.spice").read_text(encoding="ascii"))
    saved = json.loads((source/"summary.json").read_text(encoding="utf8"))["cases"]
    cases = [(mode, row) for mode in ("load", "startup") for row in saved.get(mode, [])
             if row["status"] == "measured" and worst_terminal_margin(row["stress"])[0] is not None]
    if case_folder is not None:
        cases = [entry for entry in cases if entry[1]["folder"] == case_folder]
    if not cases:
        raise ValueError("No measured dynamic case with documented device limits")
    mode, case = min(cases, key=lambda entry: worst_terminal_margin(entry[1]["stress"])[0])
    folder = (source/case["folder"]).resolve()
    if source not in folder.parents:
        raise ValueError("Saved case path must be inside the supplied suite")
    args = (mode, devices, case["input_V"], case["load_uA"], case["rise_us"])
    coarse = dynamic_metrics(folder/"results.dat", *args)
    if coarse["checks"] != case["checks"] or coarse["stress"] != case["stress"]:
        # JSON materializes tuples in the replay as lists.
        normalized = json.loads(json.dumps(coarse))
        if normalized["stress"] != case["stress"] or normalized["checks"] != case["checks"]:
            raise ValueError("Saved verification does not match its raw transient")
    text = (folder/"input.spice").read_text(encoding="ascii")
    step_us = STEP_US/2
    refined, count = re.subn(
        rf"(?m)^(tran ){STEP_US:g}u (\S+) 0 {STEP_US:g}u((?: uic)?)$",
        lambda m: f"{m[1]}{step_us:g}u {m[2]} 0 {step_us:g}u{m[3]}", text,
    )
    if count != 1:
        raise ValueError("Expected one recorded transient command to refine")
    out.mkdir(parents=True, exist_ok=False)
    (out/"input.spice").write_text(refined, encoding="ascii")
    run_deck(out, ngspice)
    fine = dynamic_metrics(out/"results.dat", *args, step_us=step_us)
    stress_delta, largest_device, largest_pair = max(
        (abs(fine["stress"]["extrema"][device]["terminals"][pair][key]-value), device, pair)
        for device, entry in coarse["stress"]["extrema"].items()
        for pair, values in entry["terminals"].items()
        for key, value in values.items() if key in ("min_V", "max_V")
    )
    report = {
        "original_case": case["folder"],
        "coarse_step_us": STEP_US, "refined_step_us": step_us,
        "coarse_wave_sha256": hashlib.sha256((folder/"results.dat").read_bytes()).hexdigest(),
        "refined_wave_sha256": hashlib.sha256((out/"results.dat").read_bytes()).hexdigest(),
        "coarse_worst_terminal": worst_terminal_margin(coarse["stress"]),
        "refined_worst_terminal": worst_terminal_margin(fine["stress"]),
        "largest_terminal_extremum_change_V": stress_delta,
        "largest_change_device": largest_device, "largest_change_pair": largest_pair,
        "coarse": coarse, "refined": fine,
    }
    (out/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print("Refined", case["folder"], "largest terminal extremum change (V)", stress_delta, flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description="Replay a saved LDO transient at half the maximum time step.")
    parser.add_argument("--ngspice", default=os.environ.get("LDO_NGSPICE", "ngspice"))
    parser.add_argument("--refine-from", required=True, type=Path)
    parser.add_argument("--case", help="Exact load or startup case folder from summary.json")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    binary = Path(args.ngspice)
    try:
        refine_case(args.refine_from.resolve(), args.out.resolve(),
                    str(binary.resolve()) if binary.is_file() else args.ngspice, args.case)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()
