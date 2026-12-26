"""Try the circuit examples offline with the Python standard library."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
STAGES = EXAMPLES / "smic18-mos-stages"
DRAWINGS = {
    "ota": ("folded-n.json", ["--inputs", "INP", "INN"]),
    "bias": ("self-bias.json", []),
    "mixer": ("gilbert-n.json", ["--inputs", "RFP", "RFN", "LOP", "LON"]),
}
DEMOS = {
    "symbols": "Preview 18 functional symbols as SVG",
    "ota": "Draft a folded-cascode OTA, symbol and bench",
    "bias": "Draft a self-starting current source and restart test",
    "mixer": "Trace the RF and LO ports of a Gilbert mixer and draft its views",
    "ldo": "Compare two regulator designs under matching loads",
    "sar": "Trace a conversion error from the spectrum to two capacitor plates",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", choices=DEMOS, nargs="?", help="omit to list the examples")
    parser.add_argument("--out", type=Path, help="new directory for a drawing or symbol preview")
    parser.add_argument("--json", action="store_true", help="machine-readable list, LDO or SAR measurements")
    args = parser.parse_args()
    name = args.example
    if args.out and name not in (*DRAWINGS, "symbols"):
        parser.error("--out is for drawings and symbols only")
    if not name:
        print(json.dumps(DEMOS, indent=2) if args.json else
              "\n".join(f"python demo.py {key:<9} {value}" for key, value in DEMOS.items()))
        return
    if name == "sar":
        return sar_replay(args.json)
    if name == "ldo":
        cmd = [EXAMPLES/"sky130-ldo/review.py"] + (["--json"] if args.json else [])
    else:
        if args.json:
            parser.error("choose ldo or sar for JSON measurements")
        out = args.out or Path("build")/name
        if out.exists():
            parser.error(f"{out} already exists. Choose a new directory with --out.")
        if name == "symbols":
            cmd = [ROOT/"skills/paper-to-virtuoso/scripts/render_symbols.py"]
        else:
            filename, ports = DRAWINGS[name]
            cmd = [STAGES/"draw_stage.py", STAGES/filename, *ports]
        cmd.extend(["--out", out])
    return subprocess.call([sys.executable, "-B", "-S", *cmd])


def sar_replay(as_json):
    sys.path.insert(0, str(EXAMPLES/"monotonic-sar-adc"))
    from liu import peak_evidence, records

    result = peak_evidence(records()["noise_high"])
    if as_json:
        print(json.dumps(result, indent=2, allow_nan=False))
        return
    print("10-bit SAR ADC  |  50 MS/s  |  Spectre pre-layout replay")
    print(f"{result['samples']:,} samples  |  SNDR {result['sndr_dB']:.2f} dB  |  SFDR {result['sfdr_dB']:.2f} dB")
    print(f"Frame {result['frame']}  |  expected {result['target']}  |  read {result['word']}"
          f"  |  {result['error_lsb']:+d} LSB")
    print(f"\nD{result['bit']} after VALID     BITIN / DINN at +{result['write_ps']} ps     BP / BN at +{result['plates_ps']} ps")
    for name, trace in result["traces"].items():
        a, b = trace["write_V"]
        p, n = trace["plates_V"]
        print(f"{name:<20}{a:6.3f} / {b:5.3f} V           {p:5.3f} / {n:5.3f} V")
    noisy = result["traces"]["noise_high"]
    if min(noisy["write_V"]) >= 0.96 and max(noisy["plates_V"]) < 0.01:
        print("\nBoth write signals exceeded 0.96 V. Both bottom plates fell below 10 mV.")
    print("Inspect the 20 ps samples in examples/monotonic-sar-adc/liu-d3.csv")


if __name__ == "__main__":
    sys.exit(main())
