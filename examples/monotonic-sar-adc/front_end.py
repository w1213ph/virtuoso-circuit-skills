"""Run and replay the first transistor-level SAR sampling and decision benches."""

import argparse
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / example) for example in ("sky130-bootstrap-switch", "sky130-current-mirror")]
import sar
import check_prelayout as checks
import fetch_models
from mos_table import STATES, simulate, table
import run_prelayout
from switch_design import MODELS, circuit, geometries_text, geometry
from switch_measure import stress
from switch_models import MIM, check_extra, prepare_extra


EDGE = .20
STEP_NS = .0125
HALF_LOGIC = .50
LIMIT_FORWARD_V = .20
COMPARATOR_VSG = (1.12, 1.20)


def pwl(name, node, points):
    values = " ".join("{:.12g}n {:.12g}".format(time, value) for time, value in points)
    return "V{} {} 0 PWL({})".format(name, node, values)


def nominal_cap(name, positive, negative, ff):
    # M3 MIM nominal area and perimeter terms, with the pinned 0.025 µm width correction.
    side = (math.sqrt(.76**2 + 8 * ff) - .76) / 4 + .025
    side = round(side / .005) * .005
    return "X{} {} {} {} w={:.8g} l={:.8g} mf=1 m=1".format(name, positive, negative, MIM, side, side)


def mos(name, nodes, flavor, width, length):
    return "X{} {} sky130_fd_pr__{} {}".format(name, nodes, MODELS[flavor], geometries_text(geometry(width, length)))


def switch_core(design):
    plate, well = design["side_um"], design["well_side_um"]
    lines = [".subckt SAR_BST IN CLK CLKB WCLKB SAMPLE VDD VSS"]
    for name, (pins, model, size) in design["devices"].items():
        lines.append("{} {} sky130_fd_pr__{} {}".format(name, pins, MODELS[model], geometries_text(size)))
    lines += ["XCAP TOP BOT {} w={} l={} mf=1 m=1".format(MIM, plate, plate),
              "XWELL WELL VDD {} w={} l={} mf=1 m=1".format(MIM, well, well), ".ends SAR_BST"]
    return lines


def bootstrap_design(topology):
    design = circuit("compact", 16)
    devices = design["devices"]
    paper = topology.startswith("paper")
    if paper:
        # Fig. 7 uses a boosted input switch at the bottom plate and a stacked gate reset.
        # The two well selectors and thick-oxide devices are SKY130 adaptations.
        for name in ("XBOTN", "XBOTP", "XOFF"):
            del devices[name]
        devices.update(XLINK=("GATE CONTROL TOP WELL", "P5", geometry(4,.5)),
                       XFOLLOW=("BOT GATE IN VSS", "N5", geometry(8,.5)),
                       XPC=("CONTROL CLK VDD WELL", "P5", geometry(4,.5)),
                       XNC=("CONTROL CLK BOT VSS", "N5", geometry(8,.5)),
                       XHOLD=("CONTROL GATE BOT VSS", "N5", geometry(2,.5)),
                       XCLAMP=("GATE VDD RESET VSS", "N5", geometry(10,.5)),
                       XOFF=("RESET CLKB VSS VSS", "N18", geometry(5,.18)),
                       XZERO=("BOT CLKB VSS VSS", "N18", geometry(2,.18)))
    transitions = {
        "compact-ramp": (.8, 0, 0, .8),
        "paper-clamp": (.65, .45, 0, .7),
    }
    edge, lead, tail, well_edge = transitions.get(topology, (EDGE, 0, 0, EDGE))
    if paper:
        devices["XWBOOST"] = ("WELL WCLKB TOP WELL", "P5", geometry(14,.5))
        devices["XWREF"] = ("WELL CLK VDD WELL", "P5", geometry(6,.5))
        devices["XZERO"] = ("BOT CLKB VSS VSS", "N18", geometry(3,.18))
    design.update(edge_ns=edge, well_lead_ns=lead, well_tail_ns=tail, well_edge_ns=well_edge)
    design["gate_um2"] = sum(size["w"]*size["l"]*size["mult"] for _,_,size in devices.values())
    design["topology"] = topology
    return design


def comparator_core():
    return [".subckt SAR_CMP INP INN CLKC VBIAS OUTP OUTN VALID VDD VSS",
            mos("MB", "BIAS_D VBIAS VDD VDD", "P18", 5, .60),
            mos("M7", "TAIL CLKC BIAS_D VDD", "P18", 8, .18),
            mos("M1", "DP INP TAIL VDD", "P18", 5, .24),
            mos("M2", "DN INN TAIL VDD", "P18", 5, .24),
            mos("M3", "DP DN VSS VSS", "N18", 1.8, .18),
            mos("M4", "DN DP VSS VSS", "N18", 1.8, .18),
            mos("M5", "DP CLKC VSS VSS", "N18", 2, .18),
            mos("M6", "DN CLKC VSS VSS", "N18", 2, .18),
            mos("M8", "OUTP DP VDD VDD", "P18", 2.4, .18),
            mos("M9", "OUTP DP VSS VSS", "N18", 1.2, .18),
            mos("M10", "OUTN DN VDD VDD", "P18", 2.4, .18),
            mos("M11", "OUTN DN VSS VSS", "N18", 1.2, .18),
            mos("VP", "VALID OUTP VDD VDD", "P18", 2, .18),
            mos("VN", "VALID OUTN VDD VDD", "P18", 2, .18),
            mos("NUP", "VALID OUTP MID VSS", "N18", 1.8, .18),
            mos("NDN", "MID OUTN VSS VSS", "N18", 1.8, .18), ".ends SAR_CMP"]


def controls(stop, vectors):
    return [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=12",
            "save " + " ".join(vectors), "tran {:.12g}n {:.12g}n 0 {:.12g}n".format(STEP_NS,stop,STEP_NS),
            "wrdata wave.dat " + " ".join(vectors), "echo analysis_complete", "quit", ".endc", ".end", ""]


def sampling_schedule(spec):
    period, _ = sar.timing(spec)
    return [(160 + period*k, 160 + period*k + spec["track_ns"], (-1)**k) for k in range(4)], period


def switch_setup(spec, rail, design):
    events, period = sampling_schedule(spec)
    clk = [(0, 0)]
    clkb = [(0, 0), (50, rail)]
    wclkb = [(0, 0), (50, rail)]
    level = spec["reference_V"]
    sides = [[(0, 0), (50, level)], [(0, 0), (50, 0)]]
    edge, well_half = design["edge_ns"]/2, design["well_edge_ns"]/2
    for rising, falling, target in events:
        edges = [(rising-edge, 0), (rising+edge, rail), (falling-edge, rail), (falling+edge, 0)]
        clk += edges
        clkb += [(time, rail-value) for time, value in edges]
        well_on = rising - design["well_lead_ns"]
        well_off = falling + design["well_tail_ns"]
        wclkb += [(well_on-well_half, rail), (well_on+well_half, 0), (well_off-well_half, 0), (well_off+well_half, rail)]
        for side, old in zip(sides, (level if target>0 else 0, 0 if target>0 else level)):
            side.extend(((falling+6, old), (falling+7, level-old)))
    return clk, clkb, wclkb, sides, events[-1][0] + period


SWITCH_VECTORS = ("v(vp)", "v(vn)", "v(inp)", "v(inn)", "v(sp)", "v(sn)", "v(clk)", "v(clkb)", "v(wclkb)", "v(vdd)",
                  "v(xp.gate)", "v(xp.top)", "v(xp.bot)", "v(xp.well)",
                  "v(xn.gate)", "v(xn.top)", "v(xn.bot)", "v(xn.well)")


def switch_vectors(design):
    return SWITCH_VECTORS + ("v(xp.control)", "v(xp.reset)", "v(xn.control)", "v(xn.reset)") if design["topology"].startswith("paper") else SWITCH_VECTORS


def switch_netlist(spec, state, extra_ff, design, libraries):
    corner, temperature, rail = state
    clk, clkb, wclkb, inputs, stop = switch_setup(spec, rail, design)
    load = 2 ** (spec["bits"]-1) * spec["unit_cap_fF"]
    lines = ["Differential SAR bootstrap sampling and hold", *('.lib "{}" {}'.format(lib, corner) for lib in libraries),
             ".temp {}".format(temperature), pwl("SUPPLY", "VDD", [(0, 0), (50, rail)]),
             pwl("CLK", "CLK", clk), pwl("CLKB", "CLKB", clkb), pwl("WCLKB", "WCLKB", wclkb),
             pwl("P", "VP", inputs[0]), pwl("N", "VN", inputs[1]),
             "RSP VP INP 50", "RSN VN INN 50", "XP INP CLK CLKB WCLKB SP VDD 0 SAR_BST", "XN INN CLK CLKB WCLKB SN VDD 0 SAR_BST",
             nominal_cap("HOLDP", "SP", "0", load), nominal_cap("HOLDN", "SN", "0", load)]
    if extra_ff:
        lines += [nominal_cap("CROSSP", "INP", "SN", extra_ff), nominal_cap("CROSSN", "INN", "SP", extra_ff)]
    return "\n".join(lines + switch_core(design) + controls(stop, switch_vectors(design)))


def compare_schedule(spec):
    ref = spec["reference_V"]
    half = ref / 2 ** spec["bits"]
    cm_values = [ref / 2 ** (bit+1) for bit in range(spec["bits"])] + [half/2]
    return [(104+spec["bit_ns"]*index, cm, polarity * half)
            for index, (cm, polarity) in enumerate((cm, polarity) for cm in cm_values for polarity in (1, -1))]


def comparator_setup(spec, rail, vsg):
    clk = [(0, 0), (50, rail)]
    sides = [[(0, 0)], [(0, 0)]]
    events = compare_schedule(spec)
    for k, (start, cm, diff) in enumerate(events):
        clk.extend(((start+1.4, rail), (start+1.6, 0), (start+spec["bit_ns"]-.3, 0), (start+spec["bit_ns"]-.1, rail)))
        for side, value in zip(sides, (cm+diff/2, cm-diff/2)):
            if k:
                side.append((start, side[-1][1]))
            side.append((start+.25, value))
    return [pwl("SUPPLY", "VDD", [(0, 0), (50, rail)]), pwl("BIAS", "VBIAS", [(0, 0), (50, rail-vsg)]),
            pwl("CLKC", "CLKC", clk), pwl("P", "INP", sides[0]), pwl("N", "INN", sides[1])]


MB = "@m.xcmp.xmb.msky130_fd_pr__pfet_01v8[vdsat]"
CMP_VECTORS = ("v(inp)", "v(inn)", "v(clkc)", "v(outp)", "v(outn)", "v(valid)", "v(vdd)", "v(vbias)",
               "v(xcmp.dp)", "v(xcmp.dn)", "v(xcmp.bias_d)", "v(xcmp.tail)", MB)


def comparator_netlist(spec, state, vsg, library):
    corner, temperature, rail = state
    stop = compare_schedule(spec)[-1][0]+spec["bit_ns"]
    return "\n".join(["PMOS-input SAR dynamic comparator", '.lib "{}" {}'.format(library, corner), ".temp {}".format(temperature),
                     *comparator_setup(spec, rail, vsg), "XCMP INP INN CLKC VBIAS OUTP OUTN VALID VDD 0 SAR_CMP",
                     "COP OUTP 0 5f", "CON OUTN 0 5f", "CV VALID 0 5f", *comparator_core(), *controls(stop, CMP_VECTORS)])


class Trace:
    def __init__(self, path, names, stop):
        raw = table(path, names)
        columns = list(zip(*raw))
        self.time = [1e9*t for t in columns[0]]
        self.vectors = dict(zip(names, columns[1:]))
        if abs(self.time[-1]-stop) > 1e-4 or max(b-a for a,b in zip(self.time,self.time[1:])) > .0251:
            raise ValueError("The recorded waveform misses the requested stop or time resolution")

    def value(self, name, time):
        right = bisect_left(self.time, time)
        if not 0 < right < len(self.time):
            raise ValueError("Observation falls outside the raw waveform")
        left = right - 1
        values = self.vectors[name]
        fraction = (time-self.time[left])/(self.time[right]-self.time[left])
        return values[left] + fraction*(values[right]-values[left])


def sample_metrics(path, spec, state, design):
    events, period = sampling_schedule(spec)
    trace = Trace(path, switch_vectors(design), events[-1][0]+period)
    rail, ref = state[2], spec["reference_V"]
    frames = []
    for rising, falling, direction in events:
        target = direction*ref
        if abs(trace.value("v(clk)", falling)-HALF_LOGIC*rail) > 1e-6:
            raise ValueError("The sampling clock differs from the registered fixture")
        if abs(trace.value("v(vp)", falling)-trace.value("v(vn)", falling)-target) > 1e-8:
            raise ValueError("The recorded source differs from the scheduled aperture input")
        dp = lambda t: trace.value("v(sp)", t) - trace.value("v(sn)", t)
        past = falling+1
        before, after, held = dp(falling-design["edge_ns"]/2-.05), dp(past), dp(rising+period-2)
        track_gate, hold_gate, precharge = [], [], []
        for side, node in (("p", "inp"), ("n", "inn")):
            track_gate.append(trace.value("v(x{}.gate)".format(side), falling-1)-trace.value("v({})".format(node), falling-1))
            hold_gate.append(abs(trace.value("v(x{}.gate)".format(side), past)))
            precharge.append(trace.value("v(x{}.top)".format(side), rising-1)-trace.value("v(x{}.bot)".format(side), rising-1))
        frames.append(dict(target_V=target, pre_aperture_error_V=abs(before-target), aperture_error_V=abs(after-target),
                           end_hold_error_V=abs(held-target), held_pickup_V=held-after, min_track_vgs_V=min(track_gate),
                           max_hold_gate_abs_V=max(hold_gate), min_precharge_V=min(precharge)))
    terminal = {}
    failures = []
    forward = []
    for side, vin, sample in (("p", "inp", "sp"), ("n", "inn", "sn")):
        names = {name: "v(x{}.{})".format(side, name) for name in ("gate", "top", "bot", "well")}
        if design["topology"].startswith("paper"):
            names.update({name: "v(x{}.{})".format(side, name) for name in ("control", "reset")})
        names.update({"in": "v({})".format(vin), "sample": "v({})".format(sample), "vdd": "v(vdd)",
                      "clk": "v(clk)", "clkb": "v(clkb)", "wclkb": "v(wclkb)"})
        metrics, plates, bad, _, published = stress(trace.time, {pin: trace.vectors[vector] for pin, vector in names.items()},
                                                   design, LIMIT_FORWARD_V)
        terminal[side] = {"devices": metrics, "plates": plates, "model_range_excursions": published}
        failures.extend(side + "." + name for name in bad)
        for name, (_,flavor,_) in design["devices"].items():
            for pair in ("BS", "BD"):
                event = metrics[name][pair]
                if flavor.startswith("P"):
                    forward.append((-event["min_V"], side, name, pair, event["min_at_ns"]))
                else:
                    forward.append((event["max_V"], side, name, pair, event["max_at_ns"]))
    metrics = {key: max(row[key] for row in frames) for key in ("pre_aperture_error_V", "aperture_error_V", "end_hold_error_V")}
    peak, side, name, pair, time = max(forward)
    metrics["peak_forward_V"] = peak
    metrics["terminal_limit_failures"] = len(failures)
    metrics["phase_failures"] = sum(row["min_track_vgs_V"] < .70*rail or row["max_hold_gate_abs_V"] > .1
                                    or row["min_precharge_V"] < .95*rail for row in frames)
    return metrics, {"frames": frames, "terminal": terminal, "terminal_limit_failures": failures,
                     "peak_forward_junction": {"V":peak,"time_ns":time,"device":side+"."+name,"pair":pair}}


def comparison_metrics(path, spec, state):
    events = compare_schedule(spec)
    trace = Trace(path, CMP_VECTORS, events[-1][0]+spec["bit_ns"])
    rail = state[2]
    observations = []
    for start, cm, diff in events:
        reset = start+.8
        reset_ok = min(trace.value(net, reset) for net in ("v(outp)", "v(outn)")) >= .8*rail and trace.value("v(valid)", reset) <= .2*rail
        falling, deadline = start+1.5, start+spec["bit_ns"]-.5
        a,b = trace.value("v(inp)", falling), trace.value("v(inn)", falling)
        if max(abs(a-b-diff), abs((a+b)/2-cm), abs(trace.value("v(clkc)", falling)-rail/2)) > 1e-8:
            raise ValueError("Recorded comparator clock or differential stimulus does not match the fixture")
        high, low = ("v(outp)", "v(outn)") if diff > 0 else ("v(outn)", "v(outp)")
        indexes = range(bisect_left(trace.time, falling), bisect_left(trace.time, deadline))
        late = [i for i in indexes if trace.vectors[high][i] < .8*rail or trace.vectors[low][i] > .2*rail
                or trace.vectors["v(valid)"][i] < .8*rail]
        final = late[-1]+1 if late else indexes.start
        valid = final < indexes.stop
        delay = trace.time[final]-falling if valid else spec["bit_ns"]
        bias_margin = rail-trace.value("v(xcmp.bias_d)", falling+max(.1, min(delay/2, .6)))-abs(trace.value(MB, falling+max(.1, min(delay/2, .6))))
        observations.append(dict(common_mode_V=cm, differential_V=diff, delay_ns=delay,
                                 reset_ok=reset_ok, decision_ok=valid, mb_saturation_margin_V=bias_margin))
    result = dict(max_delay_ns=max(row["delay_ns"] for row in observations),
                  decision_failures=sum(not row["decision_ok"] for row in observations),
                  reset_failures=sum(not row["reset_ok"] for row in observations))
    return result, {"decisions": observations}


def identity(mos_library, switch_library):
    files = (mos_library, switch_library)
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in files if path is not None}


def acceptance(folder, key, metrics, spec):
    half_lsb = spec["reference_V"] / 2 ** spec["bits"]
    common = {"corners": [spot[0] for spot in STATES]}
    if key == "bootstrap":
        limits = {name: ("V", half_lsb) for name in ("pre_aperture_error_V", "aperture_error_V", "end_hold_error_V")}
        limits.update(peak_forward_V=("V", LIMIT_FORWARD_V), terminal_limit_failures=("count", 0), phase_failures=("count", 0))
    else:
        limits = dict(max_delay_ns=("ns", spec["bit_ns"]-2), decision_failures=("count", 0), reset_failures=("count", 0))
    tests = [dict(id=name, metric=name, unit=unit, analysis="tran", testbench="TB_SAR_"+key.upper(), conditions=common,
                  measurement="Worst measured sampling or decision result across the paired PVT points",
                  target=dict(source="8-bit SAR teaching fixture", confirmed=True, limits={"<=": maximum}),
                  recompute=dict(method="pvt_worst_case", file="metrics.csv", axes={"corner":common["corners"]}, value=name, sense="max"))
             for name,(unit,maximum) in limits.items()]
    plan = checks.validate_plan(dict(schema_version=1,
                                    inputs=["spec.json", "circuit.json", "models.json"] + [point[0]+"/input.spice" for point in STATES],
                                    tests=tests, results={}))
    names = list(limits)
    run_prelayout.write_csv(folder / "metrics.csv", ("corner", "run_status", *names),
                            ((corner, "measured", *(result[name] for name in names)) for corner,result in metrics))
    hashes = {}
    contexts = checks.snapshot(plan, folder, hashes)
    recorded = checks.replay_plan(plan, folder, contexts, hashes)
    traces = {"{}/{}".format(corner, file): checks.file_hash(folder/corner/file, hashes)
              for corner,_ in metrics for file in ("wave.dat", "ngspice.log", "diagnostics.json")}
    for result in recorded["results"].values():
        result["evidence"].update(traces)
    report = checks.check(recorded, folder, contexts, hashes)
    run_prelayout.write_json(folder / "recorded.json", recorded)
    run_prelayout.write_json(folder / "report.json", report)
    (folder / "ACCEPTANCE.md").write_bytes(checks.measurement_markdown(recorded, report).encode("utf-8"))
    return report


def evaluate(out, spec, libraries, solver, case):
    key, topology, value = case
    folder = out / ("{}-{}-{:g}".format(key,topology,value))
    folder.mkdir()
    design = bootstrap_design(topology) if key == "bootstrap" else None
    run_prelayout.write_json(folder/"spec.json", spec)
    run_prelayout.write_json(folder/"models.json", identity(*libraries))
    run_prelayout.write_json(folder/"circuit.json", dict(kind=key, parameter=value, devices=design if key=="bootstrap" else comparator_core()))
    metrics = []
    for state in STATES:
        corner = state[0]
        dot = folder / corner
        dot.mkdir()
        if key == "bootstrap":
            netlist = switch_netlist(spec,state,value,design,libraries)
            meter = partial(sample_metrics,design=design)
        else:
            netlist = comparator_netlist(spec,state,value,libraries[0])
            meter = comparison_metrics
        simulate(solver,dot,netlist)
        metric, diagnostic = meter(dot/"wave.dat",spec,state)
        run_prelayout.write_json(dot / "diagnostics.json", diagnostic)
        metrics.append((corner,metric))
    report = acceptance(folder,key,metrics,spec)
    return {"directory":folder.name,"kind":key,"topology":topology,"parameter":value,"status":report["status"],"corners":dict(metrics)}


def verify(out, kind):
    summary = json.loads((out / "summary.json").read_bytes())
    checked = []
    for row in summary["designs"]:
        key = row["kind"]
        if kind not in ("both", key):
            continue
        directory = Path(row["directory"])
        if directory.name != str(directory) or directory.name in ("", ".", ".."):
            raise ValueError("Unexpected bench directory in summary")
        folder = out / directory
        spec = sar.load_spec(folder / "spec.json")
        details = json.loads((folder / "circuit.json").read_bytes())
        design = details["devices"]
        if spec != summary["spec"] or details["kind"] != key or details["parameter"] != row["parameter"]:
            raise ValueError("The archived fixture differs from its summary")
        for state in STATES:
            corner = state[0]
            wave = folder / corner / "wave.dat"
            metrics, _ = sample_metrics(wave, spec, state, design) if key == "bootstrap" else comparison_metrics(wave, spec, state)
            original = row["corners"][corner]
            if metrics.keys() != original.keys() or any(not math.isclose(value, original[name], abs_tol=1e-11)
                                                        for name,value in metrics.items()):
                raise ValueError("Raw waveforms differ from the archived summary: " + directory.name + "/" + corner)
        hashes = {}
        plan, contexts = checks.load_records(folder / "recorded.json", hashes)
        reviewed = checks.check(plan, folder, contexts, hashes)
        expected = json.loads((folder / "report.json").read_bytes())
        if reviewed["status"] != row["status"] or reviewed["status"] != expected["status"]:
            raise ValueError("The rechecked verdict differs from the archived report")
        if len(reviewed["tests"]) != len(expected["tests"]) or any(
                a["id"] != b["id"] or a["status"] != b["status"]
                or not math.isclose(a.get("value", math.inf), b.get("value", -math.inf), abs_tol=1e-11)
                for a,b in zip(reviewed["tests"], expected["tests"])):
            raise ValueError("A rechecked metric differs from the archived test: " + directory.name)
        checked.append(row)
    if not checked:
        raise ValueError("No archived candidates match the requested block")
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", nargs="?", choices=("run", "verify"), default="run")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--core-models", type=Path)
    parser.add_argument("--switch-models", type=Path)
    parser.add_argument("--spec", type=Path, default=HERE / "requirements.example.json")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--kind", choices=("both", "bootstrap", "comparator"), default="both")
    args = parser.parse_args()
    try:
        out = args.out.resolve()
        if args.operation == "verify":
            reports = verify(out, args.kind)
        else:
            spec = sar.load_spec(args.spec)
            version = subprocess.check_output([args.ngspice,"--version"],timeout=20).decode().splitlines()[:8]
            out.mkdir(parents=True)
            core = fetch_models.verify(args.core_models.resolve()) if args.core_models else fetch_models.prepare(out/"models/mos")
            extra = None
            if args.kind != "comparator":
                extra = check_extra(args.switch_models.resolve()) if args.switch_models else prepare_extra(out/"models/switch")
            libraries = core, extra
            named = {("bootstrap", "compact"): (0,), ("bootstrap", "compact-ramp"): (0, 4),
                     ("bootstrap", "paper-clamp"): (0,)}
            named["comparator", "pmos-current-source"] = COMPARATOR_VSG
            cases = [(kind, topology, value) for kind,topology in named if args.kind in ("both",kind) for value in named[kind,topology]]
            with ThreadPoolExecutor(max_workers=4) as pool:
                reports = list(pool.map(partial(evaluate,out,spec,libraries,args.ngspice),cases))
            run_prelayout.write_json(out/"summary.json", dict(spec=spec,ngspice=version,designs=reports))
        for result in reports:
            print(result["directory"],result["status"],flush=True)
        kinds = {result["kind"] for result in reports}
        return int(any(not any(result["kind"]==kind and result["status"]=="RECORDED_LIMITS_MET" for result in reports) for kind in kinds))
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error)+"\n")


if __name__ == "__main__":
    raise SystemExit(main())
