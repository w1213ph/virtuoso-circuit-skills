"""Independently recompute the saved worst-case output noise without ngspice."""
import hashlib
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "skills/paper-to-virtuoso/scripts"))
from check_prelayout import band_noise_rms


def replay():
    evidence = json.loads((HERE / "noise-evidence.json").read_bytes())
    measurements = json.loads((HERE / "development-review.json").read_bytes())
    case = max(measurements["direct"]["cases"]["noise"], key=lambda row: row["output_noise_uV_RMS"])
    spectrum = HERE / "output-noise.csv"
    if case["folder"] != evidence["case"] or hashlib.sha256(spectrum.read_bytes()).hexdigest() != evidence["sha256"]:
        raise ValueError("Noise data does not match the recorded worst case")
    spec = {"method": "band_noise_rms", "file": spectrum.name, "axis": "frequency_Hz", "density": "output_V_per_sqrt_Hz",
            "density_unit": "V/sqrt(Hz)", "band_Hz": case["band_Hz"]}
    value, _details = band_noise_rms(spectrum, spec, "uV RMS")
    if not math.isclose(value, case["output_noise_uV_RMS"], rel_tol=1e-7):
        raise ValueError("Saved noise and integrated spectrum disagree")
    return case["folder"], value


def main():
    folder, value = replay()
    print(f"{folder}  {value:.6f} uV RMS  {'PASS' if value <= 200 else 'FAIL'}")
    return int(value > 200)


if __name__ == "__main__":
    raise SystemExit(main())
