"""Check native schematic wire geometry and explicitly supplied parent pin directions."""
import argparse
from itertools import combinations
import json
import math
from pathlib import Path


SIDES = {"left": (-1, 0), "right": (1, 0), "up": (0, 1), "down": (0, -1)}


def grid_point(point, dbu):
    if (not isinstance(point, list) or len(point) != 2
            or any(type(value) not in (float, int) or not math.isfinite(value) for value in point)):
        raise ValueError("Expected a two-dimensional coordinate in user units")
    rounded = tuple(round(value * dbu) for value in point)
    if any(abs(value * dbu - integer) > 1e-5 for value, integer in zip(point, rounded)):
        raise ValueError("Coordinate does not resolve to the snapshot's native DBU grid")
    return rounded


def intersection(a, b, c, d):
    """For Manhattan segments, return the geometry of a contact, crossing or overlap."""
    lo = tuple(max(min(x1, x2), min(y1, y2)) for x1, x2, y1, y2 in zip(a, b, c, d))
    hi = tuple(min(max(x1, x2), max(y1, y2)) for x1, x2, y1, y2 in zip(a, b, c, d))
    if any(x > y for x, y in zip(lo, hi)):
        return None
    if lo != hi:
        return "overlap", [lo, hi]
    return ("crossing" if lo not in (a, b, c, d) else "contact"), [lo]


def check_parent(directions, data, segments, dbu, issues):
    if not isinstance(directions, dict):
        raise ValueError("Expected directions as {instance: {terminal: side}}")
    instances = {inst["name"]: inst for inst in data["instances"]}
    if len(instances) != len(data["instances"]):
        raise ValueError("Repeated instance name")
    checked = []
    for name, pins in sorted(directions.items()):
        if name not in instances or not isinstance(pins, dict) or not pins:
            raise ValueError("Expected an existing instance and nonempty terminal mapping: " + name)
        terms = {term["name"]: term for term in instances[name]["terms"]}
        if len(terms) != len(instances[name]["terms"]):
            raise ValueError("Repeated terminal on " + name)
        for term, direction in sorted(pins.items()):
            if term not in terms or direction not in SIDES:
                raise ValueError("Invalid terminal or direction at " + name + "/" + term)
            port = terms[term]
            anchors = port.get("anchors")
            if not isinstance(anchors, list) or len(anchors) != 1 or not port["net"]:
                issues.append(dict(kind="missing_single_connected_anchor", instance=name, terminal=term))
                continue
            origin = grid_point(anchors[0], dbu)
            ends = [b if a == origin else a for _shape, net, a, b in segments
                    if net == port["net"] and origin in (a, b)]
            normal = SIDES[direction]
            lead = dict(instance=name, terminal=term, direction=direction, anchor_dbu=origin, ends_dbu=ends)
            checked.append(lead)
            for end in ends:
                dx, dy = (b - a for a, b in zip(origin, end))
                if dx * normal[0] + dy * normal[1] <= 0 or dx * normal[1] != dy * normal[0]:
                    issues.append(dict(kind="wrong_parent_lead_direction", **lead))
                    break
            if not ends:
                issues.append(dict(kind="missing_parent_lead", **lead))
    return checked


def audit(data, directions=None):
    if (not isinstance(data, dict) or data.get("view") != "schematic"
            or type(data.get("dbu")) is not int or data["dbu"] <= 0
            or not isinstance(data.get("shapes"), list)):
        raise ValueError("Supply a schematic snapshot emitted with --include-geometry")
    dbu = data["dbu"]
    issues, segments = [], []
    for position, shape in enumerate(data["shapes"]):
        if shape["lpp"] != ["wire", "drawing"] or shape["type"] == "ellipse":
            # Native wire junction dots are ellipse figures, separate from conductor segments.
            continue
        if shape["type"] != "line" or not isinstance(shape["points"], list) or len(shape["points"]) < 2:
            issues.append(dict(kind="unsupported_wire_shape", shape=position, shape_type=shape["type"]))
            continue
        net = shape["net"]
        if not isinstance(net, str) or not net:
            issues.append(dict(kind="missing_wire_net", shape=position))
            net = None
        points = [grid_point(point, dbu) for point in shape["points"]]
        for a, b in zip(points, points[1:]):
            if a == b:
                issues.append(dict(kind="zero_length_wire", shape=position, at_dbu=a))
            elif a[0] != b[0] and a[1] != b[1]:
                issues.append(dict(kind="diagonal_wire", shape=position, endpoints_dbu=[a, b]))
            else:
                segments.append((position, net, a, b))
    for (i, net_a, a, b), (j, net_b, c, d) in combinations(segments, 2):
        if not net_a or not net_b or net_a == net_b:
            continue
        hit = intersection(a, b, c, d)
        if hit:
            kind, where = hit
            issues.append(dict(kind="different_net_" + kind, shapes=[i, j], nets=[net_a, net_b], at_dbu=where))
    leads = check_parent(directions, data, segments, dbu, issues) if directions is not None else []
    return dict(cell=data["cell"], dbu_per_user_unit=dbu, checked_segments=len(segments), parent_leads=leads, issues=issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--directions", type=Path, help="JSON {instance: {terminal: left|right|up|down}} in parent coordinates")
    args = parser.parse_args()
    try:
        data = json.loads(args.snapshot.read_text(encoding="utf-8"))
        directions = json.loads(args.directions.read_text(encoding="utf-8")) if args.directions else None
        if args.directions and directions is None:
            raise ValueError("A directions file must contain an instance/port mapping")
        report = audit(data, directions)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.exit(2, "Invalid geometry input: " + str(error) + "\n")
    print(json.dumps(report, indent=2))
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
