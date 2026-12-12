"""Run and replay a short SAR conversion sequence with a live SKY130 analog core."""

import argparse
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import subprocess

import front_end as fe
import sar


FIRST_FRAME = 160
CODES = (0, 255, 127, 128, 42, 213, 85, 170)
CAPTURE = (4.65, 5.15)
READ = 5.22
BREAK = 5.40
SWITCH = 5.65
RESET = 6.25
EDGE = .20
MAIN_VECTORS = ("v(vdd)", "v(vip)", "v(vin)", "v(tp)", "v(tn)", "v(ref)", "i(vreference)",
                "v(clk)", "v(clkc)", "v(outp)", "v(outn)", "v(valid)", "v(code)", "v(word_valid)")


def sequence(spec, config):
    period, strobes = sar.timing(spec)
    frames = [(FIRST_FRAME + period * index, code) for index, code in enumerate(config["codes"])]
    return period, strobes, frames, frames[-1][0] + period - 1


def vectors(spec):
    count = spec["bits"]
    return MAIN_VECTORS + tuple("v({}{})".format(node, index)
                                for node in ("d", "q", "bp", "bn")
                                for index in range(count if node in ("d", "q") else count - 1))


def sources(spec, config, rail, sampler):
    period, strobes, frames, _ = sequence(spec, config)
    ref = spec["reference_V"]
    levels = [[(0, 0)], [(0, 0)]]
    sample = [(0, 0)]
    sample_b = [(0, 0), (50, rail)]
    evaluate = [(0, 0), (50, rail)]
    half_edge = sampler["edge_ns"] / 2
    for start, code in frames:
        value = sar.differential(code, 2 ** spec["bits"], ref)
        for node, sign in zip(levels, (1, -1)):
            node.extend(((start-2, node[-1][1]), (start-1, (ref + sign*value)/2)))
        stop = start + spec["track_ns"]
        transitions = [(start-half_edge, 0), (start+half_edge, rail),
                       (stop-half_edge, rail), (stop+half_edge, 0)]
        sample.extend(transitions)
        sample_b.extend((time, rail-level) for time, level in transitions)
        for strobe in strobes:
            when = start + strobe
            evaluate.extend(((when-EDGE/2, rail), (when+EDGE/2, 0),
                             (when+RESET-EDGE/2, 0), (when+RESET+EDGE/2, rail)))
    return [fe.pwl("SUPPLY", "VDD", [(0, 0), (50, rail)]),
            fe.pwl("REFERENCE", "VR", [(0, 0), (50, ref+config.get("reference_offset_mV", 0)/1000)]),
            fe.pwl("BIAS", "VBIAS", [(0, 0), (50, rail-config["comparator_vsg"])]),
            fe.pwl("SAMPLE", "CLK", sample), fe.pwl("SAMPLEB", "CLKB", sample_b),
            fe.pwl("EVALUATE", "CLKC", evaluate),
            fe.pwl("IP", "VIP", levels[0]), fe.pwl("IN", "VIN", levels[1])]


def pulse(node, rail, start, end, period):
    return "V{0} {0} 0 PULSE(0 {1:g} {2:g}n .05n .05n {3:g}n {4:g}n)".format(
        node, rail, FIRST_FRAME+start, end-start-.05, period)


def bit_circuit(index, weight, strobe, period, spec, config, rail):
    """Sample the comparator outputs and use the captured result to steer a DAC weight."""
    signal = "D{}".format(index)
    ready = "Q{}".format(index)
    latch = "L{}".format(index)
    lines = [pulse(latch, rail, strobe+CAPTURE[0], strobe+CAPTURE[1], period)]
    for node, output in ((signal, "RX_DECISION"), (ready, "RX_VALID")):
        lines.extend(("S{0} {1} {0} {2} 0 SW_LATCH".format(node, output, latch),
                      "C{0} {0} 0 10f".format(node), "R{0} {0} 0 1e13".format(node)))
    if weight:
        opening, dropping = "OPEN{}".format(index), "DROP{}".format(index)
        lines.extend((pulse(opening, rail, strobe+BREAK, period-.65, period),
                      pulse(dropping, rail, strobe+SWITCH, period-.90, period)))
        for side, sign in (("P", ">"), ("N", "<")):
            tag = "{}{}".format(side, index)
            bottom = "B" + tag
            selected = "(v({}){}LOGIC/2)*(v({})>LOGIC/2)".format(signal, sign, ready)
            lines.extend(("BGR{0} GR{0} 0 V={{v(VDD)-v({1})*{2}}}".format(tag, opening, selected),
                          "BGG{0} GG{0} 0 V={{v({1})*{2}}}".format(tag, dropping, selected)))
            width = max(.65, 6 * weight / 64) * config.get("bottom_width_scale", 1)
            lines.extend((fe.mos("REF"+tag, "{} GR{} REF 0".format(bottom, tag), "N18", width, .18),
                          fe.mos("GND"+tag, "{} GG{} 0 0".format(bottom, tag), "N18", width, .18)))
            lines.extend(fe.nominal_cap("C"+tag+"_"+str(unit), "T"+side, bottom, spec["unit_cap_fF"])
                         for unit in range(weight))
    return lines


def deck(spec, config, state, libraries):
    corner, temperature, rail = state
    period, strobes, _, stop = sequence(spec, config)
    sampler = fe.bootstrap_design("compact-ramp")
    lines = ["Short sequence of monotonic SAR conversions with a transistor-level signal path",
             *('.lib "{}" {}'.format(lib, corner) for lib in libraries), ".temp {}".format(temperature),
             ".param LOGIC={:g}".format(rail), ".model SW_LATCH SW(Ron=25 Roff=1e13 Vt={LOGIC/2} Vh=.02)",
             *sources(spec, config, rail, sampler),
             "RREF VR REF {:g}".format(config["reference_ohm"]),
             fe.nominal_cap("REFDEC", "REF", "0", config["reference_decouple_pf"]*1000),
             "RSP VIP INP 50", "RSN VIN INN 50",
             "XP INP CLK CLKB CLKB TP VDD 0 SAR_BST", "XN INN CLK CLKB CLKB TN VDD 0 SAR_BST",
             "XCMP TP TN CLKC VBIAS OUTP OUTN VALID VDD 0 SAR_CMP",
             "COP OUTP 0 5f", "CON OUTN 0 5f", "CV VALID 0 5f",
             "ERX_DECISION RX_DECISION 0 OUTP 0 1", "ERX_VALID RX_VALID 0 VALID 0 1",
             "RTP TP 0 1e13", "RTN TN 0 1e13",
             *[fe.nominal_cap("DUMMY"+side, "T"+side, "REF", spec["unit_cap_fF"]) for side in ("P", "N")]]
    code_terms = []
    valid_terms = []
    for index, strobe in enumerate(strobes):
        bit = 2 ** (len(strobes)-1-index)
        lines.extend(bit_circuit(index, bit//2, strobe, period, spec, config, rail))
        code_terms.append("{}*(v(D{})>LOGIC/2)".format(bit, index))
        valid_terms.append("(v(Q{})>LOGIC/2)".format(index))
    lines.extend((pulse("WORD", rail, strobes[-1]+5.18, strobes[-1]+6, period),
                  "BCODE CODE 0 V={" + "+".join(code_terms) + "}",
                  "BWORD_VALID WORD_VALID 0 V={v(WORD)*" + "*".join(valid_terms) + "}"))
    return "\n".join(lines + fe.switch_core(sampler) + fe.comparator_core() + fe.controls(stop, vectors(spec)))


def measure_bit(trace, index, when, rail, bit, last, spec, config):
    value = trace.value
    read = when + READ
    before = when - .15
    captured = int(value("v(d{})".format(index), read) > rail/2)
    valid = (value("v(q{})".format(index), read) >= .8*rail
             and value("v(valid)", read) >= .8*rail)
    high, low = ("v(outp)", "v(outn)") if captured else ("v(outn)", "v(outp)")
    valid = valid and value(high, read) >= .8*rail and value(low, read) <= .2*rail
    reset = min(value("v(outp)", before), value("v(outn)", before)) >= .8*rail and value("v(valid)", before) <= .2*rail
    if abs(value("v(clkc)", when)-rail/2) > 1e-6:
        raise ValueError("Clock waveform disagrees with the declared evaluation time")
    start = bisect_left(trace.time, when-EDGE/2)
    stop = bisect_right(trace.time, read)
    columns = trace.vectors
    tp, tn = value("v(tp)", before), value("v(tn)", before)
    diff, cm = tp-tn, (tp+tn)/2
    dv = max(abs(columns["v(tp)"][n]-columns["v(tn)"][n]-diff) for n in range(start, stop))
    cv = max(abs((columns["v(tp)"][n]+columns["v(tn)"][n])/2-cm) for n in range(start, stop))
    unsettled = [n for n in range(start, stop) if columns[high][n] < .8*rail or
                 columns[low][n] > .2*rail or columns["v(valid)"][n] < .8*rail]
    first_valid = unsettled[-1]+1 if unsettled else start
    delay = trace.time[first_valid]-when if first_valid < stop and valid else None
    result = dict(bit=index+1, time_ns=when, expected=bit, captured=captured, valid=valid, reset=reset,
                  decision_ns=delay, pre_comparison_diff_V=diff, pre_comparison_cm_V=cm,
                  evaluation_diff_peak_V=dv, evaluation_cm_peak_V=cv)
    if not last:
        readback = when + spec["bit_ns"] - .15
        ref = spec["reference_V"]+config.get("reference_offset_mV", 0)/1000
        begin = bisect_left(trace.time, when + BREAK)
        end = bisect_right(trace.time, readback)
        threshold = spec["reference_V"]/2**(spec["bits"]+2)
        ref_bad = [n for n in range(begin, end) if abs(columns["v(ref)"][n]-ref) > threshold]
        recovery = 0
        if ref_bad:
            after = ref_bad[-1]+1
            recovery = max(0, trace.time[after]-when-SWITCH) if after < end else None
        bp, bn = (value("v(b{}{})".format(side,index), readback) for side in ("p", "n"))
        switched = abs(bp-ref*(1-captured)) <= .002 and abs(bn-ref*captured) <= .002
        result.update(ref_peak_V=max(abs(columns["v(ref)"][n]-ref) for n in range(begin, end)),
                      ref_next_V=value("v(ref)", readback)-ref,
                      ref_recovery_ns=recovery,
                      ref_peak_current_A=max(abs(columns["i(vreference)"][n]) for n in range(begin, end)),
                      bottom_p_V=bp, bottom_n_V=bn, bottom_switch_ok=switched)
    return result


def measurements(path, spec, config, state):
    _, strobes, frames, stop = sequence(spec, config)
    trace = fe.Trace(path, vectors(spec), stop)
    value = trace.value
    _, _, rail = state
    count, ref = 2 ** spec["bits"], spec["reference_V"]
    summaries = []
    for start, expected in frames:
        target = sar.differential(expected, count, ref)
        aperture = start+spec["track_ns"]
        first = start+strobes[0]-.15
        if abs(value("v(vip)", aperture)-value("v(vin)", aperture)-target) > 1e-8:
            raise ValueError("Waveform stimulus disagrees with the test sequence")
        if abs(value("v(clk)", aperture)-rail/2) > 1e-6:
            raise ValueError("Sampling aperture disagrees with the declared timing")
        decisions = [measure_bit(trace, index, start+strobe, rail, (expected >> (len(strobes)-index-1))&1,
                                 index == len(strobes)-1, spec, config) for index, strobe in enumerate(strobes)]
        word_time = start+strobes[-1]+5.65
        code = sar.decode(value("v(code)", word_time), count)
        packed = sum(row["captured"] << (len(strobes)-1-k) for k, row in enumerate(decisions))
        if packed != code:
            raise ValueError("Word disagrees with the actual captured decision bits")
        word_valid = value("v(word_valid)", word_time) >= .8*rail and all(row["valid"] for row in decisions)
        summaries.append(dict(stimulus_code=expected, captured_code=code, word_valid=word_valid,
                              sample_error_V=value("v(tp)", first)-value("v(tn)", first)-target,
                              aperture_error_V=value("v(tp)", aperture)-value("v(tn)", aperture)-target,
                              decisions=decisions))
    all_bits = [bit for frame in summaries for bit in frame["decisions"]]
    switched = [bit for bit in all_bits if "bottom_switch_ok" in bit]
    metrics = dict(code_errors=sum(row["captured_code"] != row["stimulus_code"] for row in summaries),
                   invalid_words=sum(not row["word_valid"] for row in summaries),
                   bit_errors=sum(row["captured"] != row["expected"] for row in all_bits),
                   decision_failures=sum(not row["valid"] for row in all_bits),
                   reset_failures=sum(not row["reset"] for row in all_bits),
                   bottom_errors=sum(not row["bottom_switch_ok"] for row in switched),
                   acquisition_error_V=max(abs(row["sample_error_V"]) for row in summaries),
                   reference_at_next_bit_V=max(abs(row["ref_next_V"]) for row in switched),
                   max_decision_ns=max((row["decision_ns"] for row in all_bits if row["decision_ns"] is not None), default=0),
                   max_ref_peak_V=max(row["ref_peak_V"] for row in switched),
                   max_evaluation_diff_V=max(row["evaluation_diff_peak_V"] for row in all_bits),
                   max_evaluation_cm_V=max(row["evaluation_cm_peak_V"] for row in all_bits))
    return metrics, summaries


def limits(spec):
    half_lsb = spec["reference_V"] / 2 ** spec["bits"]
    tests = {name: ("count", 0) for name in ("code_errors", "invalid_words", "bit_errors", "decision_failures",
                                               "reset_failures", "bottom_errors")}
    tests.update(acquisition_error_V=("V", half_lsb), reference_at_next_bit_V=("V", half_lsb/4))
    return tests


def acceptance(out, spec, data):
    fields = limits(spec)
    corners = [state[0] for state in fe.STATES]
    plan = fe.checks.validate_plan(dict(
        schema_version=1, inputs=["spec.json", "fixture.json", "models.json"]+
        [corner+"/input.spice" for corner in corners], results={},
        tests=[dict(id=name, metric=name, unit=unit, analysis="tran", testbench="TB_SAR_CDAC",
                    conditions={"corners": corners},
                    measurement="Actual analog core and captured bits in the same consecutive short sequence across the three paired PVT points",
                    target=dict(source="8-bit SAR integration example", confirmed=True, limits={"<=": bound}),
                    recompute=dict(method="pvt_worst_case", file="metrics.csv", axes={"corner": corners}, value=name, sense="max"))
               for name, (unit,bound) in fields.items()]))
    fe.run_prelayout.write_csv(out/"metrics.csv", ("corner", "run_status", *next(iter(data.values()))),
                               ((corner, "measured", *data[corner].values()) for corner in corners))
    hashes = {}
    contexts = fe.checks.snapshot(plan, out, hashes)
    recorded = fe.checks.replay_plan(plan, out, contexts, hashes)
    raw = {corner+"/"+name: fe.checks.file_hash(out/corner/name, hashes) for corner in corners
           for name in ("wave.dat", "diagnostics.json", "ngspice.log")}
    for result in recorded["results"].values():
        result["evidence"].update(raw)
    report = fe.checks.check(recorded, out, contexts, hashes)
    fe.run_prelayout.write_json(out/"recorded.json", recorded)
    fe.run_prelayout.write_json(out/"report.json", report)
    (out/"ACCEPTANCE.md").write_bytes(fe.checks.measurement_markdown(recorded, report).encode("utf-8"))
    return report["status"]


def run_corner(out, spec, config, tool, libraries, state):
    dot = out / state[0]
    dot.mkdir()
    fe.simulate(tool, dot, deck(spec, config, state, libraries))
    metrics, diagnostics = measurements(dot/"wave.dat", spec, config, state)
    fe.run_prelayout.write_json(dot/"diagnostics.json", diagnostics)
    print(state[0], json.dumps(metrics), flush=True)
    return state[0], metrics


def validate_fixture(spec, config):
    if not (spec["bits"] == 8 and spec["bit_ns"] == 8 and spec["track_ns"] == 20 and spec["reference_V"] == .5):
        raise ValueError("Use the validated 8-bit, 0.5 V reference, 20 ns track, 8 ns bit fixture")
    optional = {"reference_offset_mV", "bottom_width_scale"}
    if set(config) - optional != {"codes", "reference_ohm", "reference_decouple_pf", "comparator_vsg"}:
        raise ValueError("Incomplete fixture configuration")
    if (not config["codes"] or any(type(code) is not int or not 0 <= code < 256 for code in config["codes"])
            or any(not fe.checks.finite_number(config[name]) or config[name] <= 0
                   for name in ("reference_ohm", "reference_decouple_pf", "comparator_vsg"))
            or config["comparator_vsg"] >= min(state[2] for state in fe.STATES)
            or not fe.checks.finite_number(config.get("reference_offset_mV", 0))
            or abs(config.get("reference_offset_mV", 0)) > 20
            or not fe.checks.finite_number(config.get("bottom_width_scale", 1))
            or not .5 <= config.get("bottom_width_scale", 1) <= 4):
        raise ValueError("Invalid code sequence or reference and comparator bias configuration")


def verify(out):
    spec = sar.load_spec(out/"spec.json")
    config = json.loads((out/"fixture.json").read_bytes())
    validate_fixture(spec, config)
    summary = json.loads((out/"summary.json").read_bytes())
    plan, contexts = fe.checks.load_records(out/"recorded.json", {})
    report = fe.checks.check(plan, out, contexts, {})
    for state in fe.STATES:
        corner = state[0]
        metrics, diagnostics = measurements(out/corner/"wave.dat", spec, config, state)
        saved = json.loads((out/corner/"diagnostics.json").read_bytes())
        if diagnostics != saved or metrics != summary["corners"][corner]:
            raise ValueError("Raw replay differs from the archived diagnostic data in "+corner)
    if report != json.loads((out/"report.json").read_bytes()) or report["status"] != summary["status"]:
        raise ValueError("Recorded prelayout verdict differs from the replay")
    return report["status"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", nargs="?", choices=("run", "verify"), default="run")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--spec", type=Path, default=fe.HERE/"requirements.example.json")
    parser.add_argument("--core-models", type=Path)
    parser.add_argument("--switch-models", type=Path)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--codes", nargs="+", type=int, default=list(CODES))
    parser.add_argument("--reference-ohm", type=float, default=20)
    parser.add_argument("--reference-decouple-pf", type=float, default=10)
    parser.add_argument("--comparator-vsg", type=float, default=1.20)
    parser.add_argument("--unit-cap-ff", type=float)
    parser.add_argument("--reference-offset-mV", type=float, default=0)
    parser.add_argument("--bottom-width-scale", type=float, default=1)
    args = parser.parse_args()
    out = args.out.resolve()
    try:
        if args.operation == "verify":
            status = verify(out)
        else:
            spec = sar.load_spec(args.spec)
            if args.unit_cap_ff is not None:
                if not 10 <= args.unit_cap_ff <= 40:
                    raise ValueError("Use 10 to 40 fF nominal for a unit capacitor")
                spec["unit_cap_fF"] = args.unit_cap_ff
            names = ("codes", "reference_ohm", "reference_decouple_pf", "comparator_vsg",
                     "reference_offset_mV", "bottom_width_scale")
            config = {name: getattr(args, name) for name in names}
            validate_fixture(spec, config)
            version = subprocess.check_output([args.ngspice,"--version"], timeout=20).decode().splitlines()[:8]
            out.mkdir(parents=True)
            libraries = (fe.fetch_models.verify(args.core_models.resolve()) if args.core_models else fe.fetch_models.prepare(out/"models/mos"),
                         fe.check_extra(args.switch_models.resolve()) if args.switch_models else fe.prepare_extra(out/"models/switch"))
            for name, data in (("spec.json", spec), ("fixture.json", config), ("models.json", fe.identity(*libraries))):
                fe.run_prelayout.write_json(out/name, data)
            task = partial(run_corner, out, spec, config, args.ngspice, libraries)
            with ThreadPoolExecutor(max_workers=len(fe.STATES)) as pool:
                corner_data = dict(pool.map(task, fe.STATES))
            status = acceptance(out, spec, corner_data)
            fe.run_prelayout.write_json(out/"summary.json", dict(status=status, corners=corner_data, ngspice=version))
        print(status, flush=True)
        return int(status != "RECORDED_LIMITS_MET")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error)+"\n")


if __name__ == "__main__":
    raise SystemExit(main())
