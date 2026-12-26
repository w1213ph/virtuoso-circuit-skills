"""Exercise known drawing families under renaming, polarity swaps and rewiring."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import random
import sys

STAGES = Path(__file__).resolve().parents[1] / "examples/smic18-mos-stages"
sys.path.insert(0, str(STAGES))
from stage_views import CORE, sources


# The fixed interface is independent of the planner's inferred polarity.
CASES = (
    ("miller-n", ["INP", "INN"], "two_stage", ["OUT"]),
    ("folded-n", ["INP", "INN"], "folded_cascode", ["OUT"]),
    ("gilbert-n", ["RFP", "RFN", "LOP", "LON"], "gilbert", ["IFP", "IFN"]),
    ("self-bias", None, "self_bias", ["IOUT"]),
)


def parts(data):
    return data["devices"] + data.get("resistors", [])


def variant(original, inputs, seed):
    """Change identifiers and record order, preserving all physical values."""
    rng = random.Random(seed)
    data = deepcopy(original)
    nets = sorted(set(data["ports"]).union(*(d["terminals"].values() for d in parts(data))))
    rng.shuffle(nets)
    names = {n: f"N{i:02d}" for i, n in enumerate(nets)}
    devices = parts(data)
    rng.shuffle(devices)
    instances = {d["instance"]: f"X{i:02d}" for i, d in enumerate(devices)}
    for device in devices:
        device["instance"] = instances[device["instance"]]
        device["terminals"] = {k: names[v] for k, v in device["terminals"].items()}
    rng.shuffle(data["devices"])
    if "resistors" in data:
        rng.shuffle(data["resistors"])
    ports = list(data["ports"])
    rng.shuffle(ports)
    data["ports"] = {names[k]: original["ports"][k] for k in ports}
    for k in ("bias_V", "loads"):
        if isinstance(data["bench"].get(k), dict):
            data["bench"][k] = {names[n]: v for n, v in data["bench"][k].items()}
    return data, [names[n] for n in inputs] if inputs else None, names


def check_plan(data, expected, topology, outputs, names, swapped=False):
    plan = expected["plan"]
    if swapped and topology == "gilbert":
        outputs = outputs[::-1]
    if plan["topology"] != topology or plan["outputs"] != [names[k] for k in outputs]:
        return "topology or output polarity"
    positive = names.get("INN" if swapped else "INP")
    if topology in ("folded_cascode", "two_stage") and plan["nets"]["noninverting"] != positive:
        return "amplifier input sign"
    if topology == "gilbert" and plan["nets"]["lo"] != [names["LOP"], names["LON"]]:
        return "LO order"
    terms = {d["instance"]: d["terminals"] for d in parts(data)}
    if {k: v["terms"] for k, v in expected["devices"].items()} != terms:
        return "core wiring"
    if expected["ports"] != data["ports"] or set(expected["pins"]) != set(data["ports"]):
        return "symbol interface"
    parents = [d["terms"] for d in expected["bench"].values() if d["cell"] == CORE]
    if parents != [{n: "gnd!" if n == names["VSS"] else n for n in data["ports"]}]:
        return "parent wiring"
    return None


def polarity_swap(data, order):
    """Cross the last input pair at the MOS gates while keeping the bench fixed."""
    swapped = deepcopy(data)
    a, b = order[-2:]
    for d in swapped["devices"]:
        terms = d["terminals"]
        if terms.get("G") in (a, b):
            terms["G"] = b if terms["G"] == a else a
    return swapped


def sweep(data, order):
    """Redirect each terminal to every other existing net, one edit at a time."""
    nets = sorted(set(data["ports"]).union(*(d["terminals"].values() for d in parts(data))))
    attempts, accepted = 0, []
    for index, d in enumerate(parts(data)):
        for pin, original in d["terminals"].items():
            for net in nets:
                if net == original:
                    continue
                trial = deepcopy(data)
                parts(trial)[index]["terminals"][pin] = net
                attempts += 1
                try:
                    sources(trial, order, "smic18mmrf")
                except ValueError:
                    continue
                accepted.append([d["instance"], pin, original, net])
    return dict(attempts=attempts, accepted=accepted)


def run(count):
    rows = []
    for case, inputs, topology, outputs in CASES:
        original = json.loads((STAGES / (case + ".json")).read_text(encoding="utf-8"))
        for seed in range(count):
            data, order, nets = variant(original, inputs, seed)
            row = dict(case=case, seed=seed, valid=False)
            rows.append(row)
            try:
                _, draft = sources(deepcopy(data), order, "smic18mmrf")
                problem = check_plan(data, draft, topology, outputs, nets)
            except ValueError as exc:
                problem = str(exc)
            if problem:
                row["error"] = problem
                continue
            row["valid"] = True
            if order:
                swapped = polarity_swap(data, order)
                try:
                    _, draft = sources(deepcopy(swapped), order, "smic18mmrf")
                    problem = check_plan(swapped, draft, topology, outputs, nets, swapped=True)
                except ValueError as exc:
                    problem = str(exc)
                row["polarity"] = problem is None
                if problem:
                    row["error"] = problem
            # Renaming repeats the same graph. Count each possible edit only once.
            if seed == 0:
                row["rewiring"] = sweep(data, order)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=8, help="seeds 0 through N-1 per family")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    rows = run(args.seeds)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("Offline drawing plans only. Single-terminal edits use seed 0.")
        for case, inputs, *_ in CASES:
            group = [r for r in rows if r["case"] == case]
            signs = sum(r.get("polarity", False) for r in group)
            swap = f"{signs}/{len(group)}" if inputs else "n/a"
            edits = group[0].get("rewiring")
            kept = f"{len(edits['accepted'])}/{edits['attempts']}" if edits else "skipped"
            print(f"{case:12} valid {sum(r['valid'] for r in group)}/{len(group)}  "
                  f"swapped {swap}  rewires accepted {kept}")
    return int(any("error" in r or r.get("rewiring", {}).get("accepted") for r in rows))


if __name__ == "__main__":
    sys.exit(main())
