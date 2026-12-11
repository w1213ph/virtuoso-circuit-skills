"""Simulate and replay a differential top-plate-sampling monotonic SAR ADC."""

import argparse
import bisect
import csv
from functools import partial
import json
import math
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "sky130-current-mirror"), str(HERE.parents[1] / "skills/paper-to-virtuoso/scripts")]
import check_prelayout as checks
from mos_table import simulate, table
import run_prelayout


TRACE = ("v(vip)", "v(vin)", "v(tp)", "v(tn)", "v(code)", "v(valid)")
FIELDS = ("stimulus_code", "run_status", "measured_code", "code_error", "decision_errors", "top_plate_error_V", "final_common_mode_V")


def load_spec(path):
    spec = json.loads(path.read_bytes())
    fields = {"bits", "reference_V", "unit_cap_fF", "track_ns", "bit_ns"}
    if not isinstance(spec, dict) or set(spec) != fields:
        raise ValueError("Use the fields in requirements.example.json")
    if type(spec["bits"]) is not int or not 3 <= spec["bits"] <= 10:
        raise ValueError("Choose an integer resolution from 3 to 10 bits for the exhaustive midpoint test")
    if any(not checks.finite_number(spec[name]) or spec[name] <= 0 for name in fields - {"bits"}):
        raise ValueError("Use positive finite reference voltage, unit capacitance and timing")
    if spec["track_ns"] < 5 or spec["bit_ns"] < 5:
        raise ValueError("Allow at least 5 ns per track and bit for the fixture's nonoverlapping strobes")
    return spec


def timing(spec):
    track, bit = spec["track_ns"], spec["bit_ns"]
    strobes = [track + 3 + index * bit for index in range(spec["bits"])]
    return track + 5 + spec["bits"] * bit, strobes


def differential(code, count, reference):
    return reference * ((2 * code + 1) / count - 1)


def deck(spec):
    count, ref = 2 ** spec["bits"], spec["reference_V"]
    period, strobes = timing(spec)
    cm = ref / 2
    lines = ["Differential monotonic SAR with top plate sampling", ".param LOGIC=1.2",
             ".model SW_SAR SW(Ron=25 Roff=1e13 Vt=0.6 Vh=0.03)",
             "VSAMPLE SAMP 0 PULSE(0 {LOGIC} 1n .05n .05n %gn %gn)" % (spec["track_ns"], period),
             "VVALID VALID 0 PULSE(0 {LOGIC} %gn .05n .05n 2n %gn)" % (strobes[-1] + 1, period),
             "SSP VIP TP SAMP 0 SW_SAR", "SSN VIN TN SAMP 0 SW_SAR",
             "RTP TP 0 1e13", "RTN TN 0 1e13", "BCMP CMP 0 V={LOGIC*(v(TP)>v(TN))}",
             "CDUM_P TP VREF %gf" % spec["unit_cap_fF"], "CDUM_N TN VREF %gf" % spec["unit_cap_fF"],
             "VREFERENCE VREF 0 %.12g" % ref]
    for src, node, sign in (("VIP", "VIP", 1), ("VIN", "VIN", -1)):
        lines.append("V{} {} 0 PWL(".format(src, node))
        for code in range(count):
            voltage = cm + sign * differential(code, count, ref) / 2
            frame = code * period
            lines.append("+ %.12gn %.12g %.12gn %.12g" % (frame, voltage, frame + period - .2, voltage))
        lines.append("+ )")

    code_terms = []
    for index, strobe in enumerate(strobes):
        weight = 2 ** (len(strobes) - index - 1)
        lines += ["VL{0} L{0} 0 PULSE(0 {{LOGIC}} {1:g}n .05n .05n .55n {2:g}n)".format(index, strobe, period),
                  "SD{0} CMP D{0} L{0} 0 SW_SAR".format(index),
                  "CL{0} D{0} 0 10f".format(index), "RL{0} D{0} 0 1e13".format(index)]
        code_terms.append("{}*(v(D{})>0.6)".format(weight, index))
        if index == len(strobes) - 1:
            continue
        turn = strobe + 1.5
        lines.append("VE{0} E{0} 0 PULSE(0 {{LOGIC}} {1:g}n .05n .05n {2:g}n {3:g}n)".format(index, turn, period - turn - .3, period))
        for side, top, comparison in (("P", "TP", ">"), ("N", "TN", "<")):
            endpoint = "B{}{}".format(side, index)
            lines.append("B{0} {0} 0 V={{v(VREF)*(1-(v(E{1})>0.6)*(v(D{1}){2}0.6))}}".format(endpoint, index, comparison))
            lines.append("C{} {} {} {:.12g}f".format(endpoint, top, endpoint, weight * .5 * spec["unit_cap_fF"]))
    lines += ["BCODE CODE 0 V={" + "+".join(code_terms) + "}",
              ".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=12", "save " + " ".join(TRACE),
              "tran 0.2n {:.12g}n 0 0.2n".format(count * period), "wrdata conversion.dat " + " ".join(TRACE),
              "echo analysis_complete", "quit", ".endc", ".end", ""]
    return "\n".join(lines)


def decode(value, count):
    code = round(value)
    if not 0 <= code < count or abs(value - code) > 1e-5:
        raise ValueError("The recorded code did not reach a valid integer")
    return code


def measurements(path, spec):
    rows = table(path, TRACE)
    times = [row[0] * 1e9 for row in rows]
    count, ref = 2 ** spec["bits"], spec["reference_V"]
    period, strobes = timing(spec)
    if times[0] > .2 or times[-1] < count * period - .001 or max(b-a for a, b in zip(times, times[1:])) > .201:
        raise ValueError("Incomplete conversion waveform or transient grid")

    def read(time):
        right = bisect.bisect_left(times, time)
        a, b = times[right-1], times[right]
        weight = (time - a) / (b - a)
        return tuple((1 - weight) * lo + weight * hi for lo, hi in zip(rows[right-1][1:], rows[right][1:]))

    for expected in range(count):
        frame = expected * period
        states = [read(frame + strobe + 1) for strobe in strobes]
        vip, vin, tp, tn, _, _ = states[0]
        if abs(vip-vin-differential(expected, count, ref)) > 1e-8:
            raise ValueError("Recorded differential stimulus disagrees with the declared code midpoint")
        top_error = max(abs(tp - vip), abs(tn - vin))
        decision_errors = 0
        for index, state in enumerate(states):
            _, _, tp, tn, code, _ = state
            shift = len(states) - index - 1
            high = (decode(code, count) >> shift) & 1
            decision_errors += high != (tp > tn)
            if shift:
                after = states[index + 1]
                drop = ref / 2 ** (index + 1)
                top_error = max(top_error, abs(after[2] - (tp-drop*high)), abs(after[3] - (tn-drop*(1-high))))
        _, _, tp, tn, code, valid = read(frame + strobes[-1] + 1.7)
        if valid < 1.1:
            raise ValueError("The output word was observed outside VALID")
        code = decode(code, count)
        yield expected, "measured", code, abs(code - expected), decision_errors, top_error, (tp+tn)/2


def plan(spec):
    codes = {"stimulus_code": [str(code) for code in range(2 ** spec["bits"])]}
    tests = []
    for metric, field, unit, limit in (("码字误差", "code_error", "code", 0),
                                       ("逐位判决错误", "decision_errors", "count", 0),
                                       ("顶板采样与逐位切换误差", "top_plate_error_V", "V", .00002)):
        tests.append(dict(id=field, metric=metric, unit=unit, analysis="tran", testbench="TB_MONOTONIC_SAR",
                          conditions={"bits": spec["bits"], "reference_V": spec["reference_V"]},
                          inputs=["conversion/input.spice"], measurement="完整码区间的码中心瞬态，逐个核对有效码和顶板轨迹",
                          target=dict(source="单调切换教学案例", confirmed=True, limits={"<=": limit}),
                          recompute=dict(method="pvt_worst_case", file="conversion/codes.csv", axes=codes, value=field, sense="max")))
    return checks.validate_plan(dict(schema_version=1, inputs=["spec.json"], tests=tests, results={}))


def collect(folder, spec):
    trace = folder / "conversion.dat"
    run_prelayout.write_csv(folder / "codes.csv", FIELDS, measurements(trace, spec))
    return [trace]


def verify(folder):
    hashes = {}
    recorded, contexts = checks.load_records(folder / "recorded.json", hashes)
    spec = load_spec(folder / "spec.json")
    trace = folder / "conversion/conversion.dat"
    csv_path = trace.with_name("codes.csv")
    with csv_path.open(encoding="ascii", newline="") as stream:
        actual = list(csv.reader(stream, strict=True))
    expected = [FIELDS] + list(measurements(trace, spec))
    if len(actual) != len(expected) or tuple(actual[0]) != FIELDS:
        raise ValueError("Expected complete archived codes.csv")
    for row, calculated in zip(actual[1:], expected[1:]):
        if len(row) != len(FIELDS) or row[:5] != [str(value) for value in calculated[:5]] or any(
                not math.isclose(float(value), reference, abs_tol=1e-12) for value, reference in zip(row[5:], calculated[5:])):
            raise ValueError("The archived CSV differs from the raw transient at code " + str(calculated[0]))
    return checks.check(recorded, folder, contexts, hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("run", "verify"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--spec", default=HERE / "requirements.example.json", type=Path)
    parser.add_argument("--ngspice", default="ngspice")
    args = parser.parse_args()
    folder = args.out.resolve()
    try:
        if args.operation == "run":
            spec = load_spec(args.spec)
            fixture = deck(spec)
            version = subprocess.check_output([args.ngspice, "--version"], timeout=20).decode().splitlines()[:8]
            folder.mkdir(parents=True)
            run_prelayout.write_json(folder / "spec.json", spec)
            report = run_prelayout.run(folder, plan(spec), {"ngspice": version, "fixture": "behavioral comparison and control"},
                                       lambda _test: fixture, partial(simulate, args.ngspice), lambda case, _tests: collect(case, spec))
        else:
            report = verify(folder)
    except (OSError, ValueError, KeyError, csv.Error, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + "\n")
    print(report["status"], folder / "ACCEPTANCE.md")
    return int(report["status"] != "RECORDED_LIMITS_MET")


if __name__ == "__main__":
    raise SystemExit(main())
