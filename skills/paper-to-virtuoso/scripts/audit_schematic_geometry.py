"""Check native schematic wire geometry and explicitly supplied parent pin directions."""
import argparse
from itertools import combinations
import json
import math
from pathlib import Path

from straight_routes import straight_routes
from symbol_spacing import check_symbol_space, grid_point


SIDES = {"left": (-1, 0), "right": (1, 0), "up": (0, 1), "down": (0, -1)}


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


def box_dbu(box, dbu):
    if not isinstance(box, list) or len(box) != 2:
        raise ValueError("Expected a bounding box from --include-geometry")
    (l, b), (r, t) = (grid_point(p, dbu) for p in box)
    if l >= r or b >= t:
        raise ValueError("Expected a nonempty bounding box")
    return l, b, r, t


def crossing_context(data, issues):
    """Locate visible dot boxes near a crossing. This never changes the electrical report."""
    dbu = data["dbu"]
    dots = [(i, box_dbu(shape["bbox"], dbu)) for i, shape in enumerate(data["shapes"])
            if shape["lpp"] == ["wire", "drawing"] and shape["type"] == "ellipse" and shape.get("bbox")]
    result = []
    for issue in issues:
        if issue["kind"] != "different_net_crossing":
            continue
        x, y = issue["at_dbu"][0]
        hits = [i for i, (l, b, r, t) in dots if l <= x <= r and b <= y <= t]
        nearest = min((math.hypot(x-(l+r)/2, y-(b+t)/2) for _, (l, b, r, t) in dots), default=None)
        result.append(dict(nets=issue["nets"], at=[x/dbu, y/dbu], dot_boxes_here=hits,
                           nearest_dot_center_dbu=nearest))
    return result


def reading_hints(data, segments, viewport, issues, symbols, clearance_dbu):
    """Locate places to inspect in a native screenshot. No pass/fail or quality score."""
    dbu = data["dbu"]
    labels, findings = [], []
    wires = list(segments)
    skipped, path_count = 0, 0
    for i, shape in enumerate(data["shapes"]):
        layer = shape["lpp"]
        if layer in (["wire", "label"], ["text", "drawing"]) and shape.get("text"):
            if not shape.get("bbox"):
                skipped += 1
                continue
            labels.append((i, shape, box_dbu(shape["bbox"], dbu)))
        elif layer == ["wire", "drawing"] and shape["type"] == "path" and shape.get("points"):
            # Width and connectivity are outside this display hint. Leave the original
            # unsupported_wire_shape issue and the parent lead checks untouched.
            points = [grid_point(p, dbu) for p in shape["points"]]
            for a, b in zip(points, points[1:]):
                if (a[0] == b[0]) != (a[1] == b[1]):
                    wires.append((i, shape["net"], a, b))
                    path_count += 1

    # Ignore frame-edge contact and very small font-box rounding differences.
    inset = 2
    for j, label, (l, b, r, t) in labels:
        for i, net, (x1, y1), (x2, y2) in wires:
            if not net or label.get("net") == net:
                continue
            if (max(x1, x2) > l+inset and min(x1, x2) < r-inset and
                    max(y1, y2) > b+inset and min(y1, y2) < t-inset):
                findings.append(dict(kind="wire_through_text_box", label=j, text=label["text"],
                                     wire=i, net=net, bbox=label["bbox"]))
    for (i, a, (l, b, r, t)), (j, other, (x, y, u, v)) in combinations(labels, 2):
        if min(r, u)-max(l, x) > inset and min(t, v)-max(b, y) > inset:
            findings.append(dict(kind="text_boxes_overlap", labels=[i, j], text=[a["text"], other["text"]],
                                 bboxes=[a["bbox"], other["bbox"]]))
    result = dict(checked_labels=len(labels), missing_boxes=skipped, crossings=crossing_context(data, issues),
                  path_center_segments=path_count, inspect=findings)
    if symbols is not None or clearance_dbu is not None:
        space = check_symbol_space(data, symbols, wires, 0 if clearance_dbu is None else clearance_dbu)
        findings.extend(space.pop("inspect"))
        result["symbols"] = space
    findings.extend(straight_routes(data, segments, issues, clearance_dbu or 0))
    if viewport is not None:
        if len(viewport) != 2 or any(type(n) is not int or n <= 0 for n in viewport):
            raise ValueError("Viewport requires positive integer width and height")
        l, b, r, t = box_dbu(data.get("bbox"), dbu)
        scale = min(viewport[0]/(r-l), viewport[1]/(t-b))
        result["viewport_px"] = list(viewport)
        result["fit_estimates"] = [
            dict(label=i, text=label["text"], bbox=label["bbox"],
                 short_side_px=round(min(u-x, v-y)*scale, 2))
            for i, label, (x, y, u, v) in labels]
        result["fit_estimates"].sort(key=lambda row: row["short_side_px"])
    return result


def audit(data, directions=None, *, readability=False, viewport=None, symbols=None, clearance_dbu=None):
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
    report = dict(cell=data["cell"], dbu_per_user_unit=dbu, checked_segments=len(segments), parent_leads=leads, issues=issues)
    if readability or viewport is not None or symbols is not None or clearance_dbu is not None:
        report["readability"] = reading_hints(data, segments, viewport, issues, symbols, clearance_dbu)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--directions", type=Path, help="JSON {instance: {terminal: left|right|up|down}} in parent coordinates")
    parser.add_argument("--readability", action="store_true", help="Locate possible wire/text and text/text collisions")
    parser.add_argument("--viewport", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"),
                        help="Include reading hints and estimate fitted label box sizes in pixels")
    parser.add_argument("--symbol", type=Path, action="append", help="Saved symbol geometry (repeat per master)")
    parser.add_argument("--clearance-dbu", type=int, help="Also flag gaps smaller than this distance in parent DBU")
    args = parser.parse_args()
    try:
        data = json.loads(args.snapshot.read_text(encoding="utf-8"))
        directions = json.loads(args.directions.read_text(encoding="utf-8")) if args.directions else None
        if args.directions and directions is None:
            raise ValueError("A directions file must contain an instance/port mapping")
        symbols = [json.loads(path.read_text(encoding="utf-8")) for path in args.symbol] if args.symbol else None
        report = audit(data, directions, readability=args.readability, viewport=args.viewport,
                       symbols=symbols, clearance_dbu=args.clearance_dbu)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        parser.exit(2, "Invalid geometry input: " + str(error) + "\n")
    print(json.dumps(report, indent=2))
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
