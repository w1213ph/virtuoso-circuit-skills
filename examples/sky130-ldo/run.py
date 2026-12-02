"""Run the fixed SKY130 LDO test matrix on an exported native schematic netlist."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from ldo_measure import run_suite
from prepare_models import HERE, fetch_models, verify


def feedback_probe(netlist, topology):
    instance = {"direct": "XIN1", "buffered": "XIN2"}[topology]
    netlist, changed = re.subn(r"(?im)^(" + instance + r"\s+\S+\s+)FBSENSE(?=\s)", r"\g<1>FB", netlist)
    if changed != 1:
        raise ValueError("Expected one connection from the feedback divider to the input-pair gate")
    netlist, changed = re.subn(r"(?im)^\.ends LDO\s*$", "VLOOP FB FBSENSE DC 0 AC 1\n.ends LDO\n", netlist)
    if changed != 1:
        raise ValueError("Expected one LDO subcircuit terminator")
    return netlist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topology", choices=("direct", "buffered"))
    parser.add_argument("--mos", required=True, type=Path)
    parser.add_argument("--passives", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ngspice", default=os.environ.get("LDO_NGSPICE", "ngspice"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--quick", action="store_true", help="Reduced smoke matrix with 22 nF and three PVT points")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        mos = fetch_models.verify(args.mos.resolve())
        passives = verify(args.passives.resolve())
        binary = str(Path(args.ngspice).resolve()) if Path(args.ngspice).is_file() else args.ngspice
        source = HERE / args.topology / "native_dut.spice"
        raw = source.read_bytes()
        core = feedback_probe(raw.decode("ascii"), args.topology)
        version = subprocess.check_output([binary, "--version"], timeout=20).decode("utf-8").splitlines()[:8]
        report = run_suite(core, [mos, passives], args.out.resolve(), binary,
                           quick=args.quick, jobs=args.jobs)
        identity = {"native_dut_sha256": hashlib.sha256(raw).hexdigest(), "ngspice": version,
                    "mos_library_sha256": fetch_models.checksum(mos.read_bytes()),
                    "passive_library_sha256": fetch_models.checksum(passives.read_bytes())}
        (args.out / "inputs.json").write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, str(error) + "\n")
    metrics_failed = any(row["passed"] != row["planned"] for row in report["totals"].values())
    outside_model_range = any(row.get("stress", {}).get("outside_model_ranges")
                              for cases in report["cases"].values() for row in cases)
    return int(metrics_failed or outside_model_range)


if __name__ == "__main__":
    raise SystemExit(main())
