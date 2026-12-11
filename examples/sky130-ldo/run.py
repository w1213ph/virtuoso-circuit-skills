"""Run the fixed SKY130 LDO test matrix on an exported native schematic netlist."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

import ldo_measure
from ldo_measure import run_suite
from prepare_models import HERE, fetch_models, verify

sys.path.insert(0, str(HERE.parents[1] / "skills/paper-to-virtuoso/scripts"))
import check_prelayout
import run_prelayout


def feedback_probe(netlist, topology):
    instance = {"direct": "XIN1", "buffered": "XIN2"}[topology]
    netlist, changed = re.subn(r"(?im)^(" + instance + r"\s+\S+\s+)FBSENSE(?=\s)", r"\g<1>FB", netlist)
    if changed != 1:
        raise ValueError("Expected one connection from the feedback divider to the input-pair gate")
    netlist, changed = re.subn(r"(?im)^\.ends LDO\s*$", "VLOOP FB FBSENSE DC 0 AC 1\n.ends LDO\n", netlist)
    if changed != 1:
        raise ValueError("Expected one LDO subcircuit terminator")
    return netlist


def run_plan(path, core, libraries, out, binary, identity, jobs):
    plan = check_prelayout.load_plan(path)
    devices = ldo_measure.validate_core(core)

    def build_deck(test):
        c = test["conditions"]
        corner = c.get("corner")
        fields = ("temperature_C", "input_V", "load_uA", "cap_nF", "esr_ohm")
        if (corner not in fetch_models.CORNERS or c.get("process") != "sky130" or c.get("reference_V") != .6
                or not all(check_prelayout.finite_number(c.get(key)) for key in fields)
                or min(c[key] for key in fields[1:]) <= 0):
            raise ValueError(f"{test['id']}: specify SKY130 corner, temperature, input, load, capacitance, ESR and 0.6 V reference")
        pvt = (corner, c["temperature_C"], c["input_V"])
        external = (c["cap_nF"], c["esr_ohm"])
        spec = test["recompute"]
        if test["analysis"] == "ac" and spec["method"] == "loop_phase_margin":
            return ldo_measure.deck(core, libraries, "ac", pvt, c["load_uA"], external, devices)
        if test["analysis"] == "tran" and spec["method"] == "settling_time":
            windows = {edge: ((start + 1) * 1e-6, stop * 1e-6) for edge, start, stop in ldo_measure.LOAD_WINDOWS_US}
            window = windows.get(c.get("edge"))
            steps = {"up": [10, 1000], "down": [1000, 10]}
            actual = (spec.get("start_s"), spec["stop_s"])
            correct_window = window is not None and all(check_prelayout.finite_number(x) and
                                                        math.isclose(x, y, abs_tol=1e-15, rel_tol=0)
                                                        for x, y in zip(actual, window))
            if (c["load_uA"] != 10 or c.get("load_step_uA") != steps.get(c.get("edge"))
                    or not correct_window
                    or spec["signal"] != "v(vout)" or Path(spec["file"]).name != "results.dat"):
                raise ValueError(f"{test['id']}: use the native 10 to 1000 uA load step and its observation window")
            return ldo_measure.deck(core, libraries, "load", pvt, c["load_uA"], external, devices)
        raise ValueError(f"{test['id']}: this LDO plan supports AC return ratio and load-step settling")

    def collect(folder, tests):
        if tests[0]["analysis"] == "ac":
            _, samples = ldo_measure.return_ratio(folder)
            for trace in {out / test["recompute"]["file"] for test in tests}:
                run_prelayout.write_csv(trace, ("frequency_Hz", "loop_real", "loop_imag"),
                                        ((f, z.real, z.imag) for f, z, _ in samples))
            return [folder / "op.dat", folder / "results.dat"]
        c = tests[0]["conditions"]
        ldo_measure.dynamic_metrics(folder / "results.dat", "load", devices, c["input_V"], c["load_uA"], None)
        return [folder / "results.dat"]

    out.mkdir(parents=True)
    (out / "core.spice").write_bytes(core.encode("ascii"))
    plan["inputs"] = list(dict.fromkeys([*plan["inputs"], "core.spice"]))
    return run_prelayout.run(out, plan, identity, build_deck,
                             lambda folder, _: ldo_measure.run_deck(folder, binary), collect, jobs=jobs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topology", choices=("direct", "buffered"))
    parser.add_argument("--mos", required=True, type=Path)
    parser.add_argument("--passives", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ngspice", default=os.environ.get("LDO_NGSPICE", "ngspice"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--quick", action="store_true", help="Reduced smoke matrix with 22 nF and three PVT points")
    parser.add_argument("--plan", type=Path, help="Execute the operating conditions declared in a prelayout plan")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.quick and args.plan is not None:
        parser.error("Choose the quick legacy matrix or a declared plan")
    try:
        mos = fetch_models.verify(args.mos.resolve())
        passives = verify(args.passives.resolve())
        binary = str(Path(args.ngspice).resolve()) if Path(args.ngspice).is_file() else args.ngspice
        source = HERE / args.topology / "native_dut.spice"
        raw = source.read_bytes()
        core = feedback_probe(raw.decode("ascii"), args.topology)
        version = subprocess.check_output([binary, "--version"], timeout=20).decode("utf-8").splitlines()[:8]
        identity = {"native_dut_sha256": hashlib.sha256(raw).hexdigest(), "ngspice": version,
                    "mos_library_sha256": fetch_models.checksum(mos.read_bytes()),
                    "passive_library_sha256": fetch_models.checksum(passives.read_bytes())}
        if args.plan is not None:
            report = run_plan(args.plan, core, (mos, passives), args.out.resolve(), binary, identity, args.jobs)
            print(report["status"], args.out / "ACCEPTANCE.md")
            return int(report["status"] != "RECORDED_LIMITS_MET")
        report = run_suite(core, [mos, passives], args.out.resolve(), binary,
                           quick=args.quick, jobs=args.jobs)
        (args.out / "inputs.json").write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + "\n")
    metrics_failed = any(row["passed"] != row["planned"] for row in report["totals"].values())
    outside_model_range = any(row.get("stress", {}).get("outside_model_ranges")
                              for cases in report["cases"].values() for row in cases)
    return int(metrics_failed or outside_model_range)


if __name__ == "__main__":
    raise SystemExit(main())
