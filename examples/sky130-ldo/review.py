"""Compare archived LDO measurements at matched operating conditions using only Python."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from replay_noise import replay

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "skills/paper-to-virtuoso/scripts"))
from paired_outcomes import compare_passes


STAGES = ("dc", "ac", "load", "startup", "noise")
CONDITION = ("corner", "temperature_C", "input_V", "load_uA", "cap_nF", "esr_ohm", "rise_us")
MODEL = ("tool_version", "model_revision", "mos_library_sha256", "passive_library_sha256")


def index_cases(report, stage):
    rows = {}
    for row in report["cases"][stage]:
        folder = row["folder"]
        checks = row["checks"]
        if (row["status"] != "measured" or not folder.startswith(stage + "/") or
                folder in rows or not checks or any(type(value) is not bool for value in checks.values())):
            raise ValueError(f"Expected unique measured cases and Boolean checks in {stage}")
        rows[folder] = row
    counts = report["totals"][stage]
    if counts != {"planned": len(rows), "measured": len(rows),
                  "passed": sum(all(row["checks"].values()) for row in rows.values())}:
        raise ValueError(f"Saved totals disagree with the measured roster in {stage}")
    return rows


def case_verdicts(stage, rows):
    for folder, row in rows.items():
        checks = row["checks"]
        if stage == "load":
            for direction in ("up", "down"):
                yield folder + "/" + direction, checks[direction + "_peak"] and checks[direction + "_settling"]
        else:
            yield folder, all(checks.values())


def compare(reports, baseline):
    candidate = "direct" if baseline == "buffered" else "buffered"
    before, after = (reports[name] for name in (baseline, candidate))
    if any(before[field] != after[field] for field in MODEL):
        raise ValueError("LDO cases use different simulator or model inputs")
    by_stage = {}
    for stage in STAGES:
        early = index_cases(before, stage)
        late = index_cases(after, stage)
        if early.keys() != late.keys() or any(
            tuple(row[field] for field in CONDITION) != tuple(late[folder][field] for field in CONDITION)
            or row["checks"].keys() != late[folder]["checks"].keys()
            or (stage == "noise" and row["band_Hz"] != late[folder]["band_Hz"])
            for folder, row in early.items()
        ):
            raise ValueError(f"LDO operating conditions or checks differ in {stage}")
        by_stage[stage] = compare_passes(case_verdicts(stage, early), case_verdicts(stage, late), include_keys=True)

    weakest_buffered = min(reports["buffered"]["cases"]["ac"], key=lambda row: row["phase_margin_deg"])
    weakest_folder = weakest_buffered["folder"]
    phase_margin = {name: next(row["phase_margin_deg"] for row in report["cases"]["ac"]
                               if row["folder"] == weakest_folder) for name, report in reports.items()}
    return {
        "baseline": baseline,
        "candidate": candidate,
        "checks": by_stage,
        "phase_margin_deg_at_buffered_worst_case": {"case": weakest_folder, **phase_margin},
        "outside_model_range_records": {name: len(report["outside_model_ranges"]) for name, report in reports.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", choices=("buffered", "direct"), default="buffered",
                        help="Reference topology. Use direct to examine the regressions when switching to buffered.")
    parser.add_argument("--json", action="store_true", help="Emit every changed operating condition.")
    args = parser.parse_args()
    try:
        reports = json.loads((HERE / "development-review.json").read_bytes())
        for name in ("direct", "buffered"):
            native = (HERE / name / "native_dut.spice").read_bytes()
            if hashlib.sha256(native).hexdigest() != reports[name]["native_dut_sha256"]:
                raise ValueError(f"The {name} netlist differs from the archived measurement")
        result = compare(reports, args.baseline)
        folder, value = replay()
        result["direct_noise_recomputed_uV_RMS"] = {"case": folder, "value": value, "limit": 200}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, str(error) + "\n")

    if args.json:
        print(json.dumps(result, indent=2, allow_nan=False))
        return
    print("Archived LDO measurements  " + result["baseline"] + " -> " + result["candidate"])
    print("Test      Baseline    Candidate    Kept    Gained    Lost    Both failed")
    for stage, counts in result["checks"].items():
        kept, gained, lost, failed = (counts[key] for key in ("kept_pass", "gained_pass", "lost_pass", "both_failed"))
        print(f"{stage:7} {kept + lost:10} {kept + gained:12} {kept:7} {gained:9} {lost:7} {failed:14}")
    phase = result["phase_margin_deg_at_buffered_worst_case"]
    print(f"{phase['case']}: direct {phase['direct']:.2f} deg, buffered {phase['buffered']:.2f} deg")
    print("Outside model range records:", result["outside_model_range_records"])
    print(f"Direct output noise recomputed from spectrum: {value:.6f} uV RMS (limit 200), {folder}")
    print("Use --json for the cases that gained or lost a pass.")


if __name__ == "__main__":
    sys.exit(main())
