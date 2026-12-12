"""Compare saved symbol strokes in parent coordinates against routed wires, in DBU."""

import math


# R90 after MX or MY. Verify every transformed pin against the saved parent
# before using any graphics. A matching cell name alone is not sufficient.
MATRIX = {"R0": (1, 0, 0, 1), "R90": (0, -1, 1, 0), "R180": (-1, 0, 0, -1),
          "R270": (0, 1, -1, 0), "MX": (1, 0, 0, -1), "MY": (-1, 0, 0, 1),
          "MXR90": (0, 1, 1, 0), "MYR90": (0, -1, -1, 0)}


def grid_point(point, dbu):
    if (not isinstance(point, list) or len(point) != 2
            or any(type(value) not in (float, int) or not math.isfinite(value) for value in point)):
        raise ValueError("Expected a two-dimensional coordinate in user units")
    rounded = tuple(round(value * dbu) for value in point)
    if any(abs(value * dbu - integer) > 1e-5 for value, integer in zip(point, rounded)):
        raise ValueError("Coordinate does not resolve to the snapshot's native DBU grid")
    return rounded


def nearest(a, b, c, d):
    """Distance and closest points on two finite segments, including sloped outlines."""
    def delta(p, q):
        return q[0]-p[0], q[1]-p[1]

    def cross(u, v):
        return u[0]*v[1]-u[1]*v[0]

    def point(p, vector, t):
        return p[0]+t*vector[0], p[1]+t*vector[1]

    def project(p, q, vector):
        dx, dy = delta(q, p)
        x, y = vector
        length2 = x*x+y*y
        t = max(0, min(1, (dx*x+dy*y)/length2)) if length2 else 0
        return point(q, vector, t)

    u, v, w = delta(a, b), delta(c, d), delta(a, c)
    det = cross(u, v)
    if det:
        t, s = cross(w, v)/det, cross(w, u)/det
        if 0 <= t <= 1 and 0 <= s <= 1:
            p = point(a, u, t)
            return 0, p, p
    pairs = [(p, project(p, c, v)) for p in (a, b)] + [(project(q, a, u), q) for q in (c, d)]
    return min((math.hypot(*delta(p, q)), p, q) for p, q in pairs)


def box_distance(a, b, c, d):
    """Minimum distance from one axis-aligned segment to a filled box."""
    result, other = [], []
    for p, q, x, y in zip(a, b, c, d):
        lo, hi = min(x, y), max(x, y)
        pos = min(max(p, q), max(min(p, q), lo))
        result.append(pos)
        other.append(max(lo, min(pos, hi)))
    return math.hypot(*(p-q for p, q in zip(result, other))), tuple(result), tuple(other)


def by_name(rows):
    result = {item["name"]: item for item in rows}
    if len(result) != len(rows):
        raise ValueError("Repeated instance or terminal name")
    return result


def graphics(inst, master, dbu):
    """Yield each visible segment or text/pin box. Selection frames are not ink."""
    if inst.get("orient") not in MATRIX:
        raise ValueError("Missing or unsupported orientation for " + inst["name"])
    a, b, c, d = MATRIX[inst["orient"]]
    ox, oy = grid_point(inst["xy"], dbu)

    def transform(xy):
        x, y = grid_point(xy, dbu)
        return ox+a*x+b*y, oy+c*x+d*y

    terms, ports = by_name(inst["terms"]), by_name(master["ports"])
    if not terms or terms.keys() != ports.keys():
        raise ValueError("Symbol and parent port sets differ at " + inst["name"])
    anchors = {}
    for name, term in terms.items():
        if not term.get("anchors") or not ports[name].get("anchors"):
            raise ValueError("Missing symbol or parent anchors at " + inst["name"] + "/" + name)
        saved = {grid_point(p, dbu) for p in term["anchors"]}
        if not saved or saved != {transform(p) for p in ports[name]["anchors"]}:
            raise ValueError("Symbol and parent anchors differ at " + inst["name"] + "/" + name)
        for p in saved:
            anchors.setdefault(p, set()).add((name, term["net"]))

    obstacles, skipped, dynamic = [], [], []
    for i, shape in enumerate(master["shapes"]):
        layer, purpose = shape["lpp"]
        kind = shape["type"]
        if layer == "instance" and purpose == "drawing":
            continue
        if kind == "label" and "[@" in (shape.get("text") or ""):
            # The template's bounding box is for the literal expression. It
            # can be much wider OR narrower than the actual rendered name.
            dynamic.append(dict(symbol_shape=i, expression=shape["text"]))
            continue
        if layer == "device" and kind in ("line", "polygon") and shape.get("points"):
            pts = [transform(p) for p in shape["points"]]
            if kind == "polygon" and pts[-1] != pts[0]:
                pts.append(pts[0])
            obstacles.extend((i, "stroke", x, y, None) for x, y in zip(pts, pts[1:]) if x != y)
        elif shape.get("bbox") and (kind == "label" or layer in ("device", "pin")):
            x, y = (transform(p) for p in shape["bbox"])
            role = "label" if kind == "label" else "pin" if layer == "pin" else "bound"
            obstacles.append((i, role, x, y, shape.get("text")))
        else:
            skipped.append(i)
    return anchors, obstacles, skipped, dynamic


def through_box(a, b, lower, upper, inset=2):
    """Clip a visible stroke to the inside of the label, including sloped edges."""
    start, end = 0, 1
    for p, q, lo, hi in zip(a, b, lower, upper):
        lo, hi = lo+inset, hi-inset
        if lo >= hi:
            return False
        if p == q:
            if not lo < p < hi:
                return False
            continue
        u, v = sorted(((lo-p)/(q-p), (hi-p)/(q-p)))
        start, end = max(start, u), min(end, v)
        if start >= end:
            return False
    return True


def inspect_symbol_text(name, obstacles, dbu):
    """Check static text once per placed symbol. Return locations in parent units."""
    labels, strokes = [], []
    for i, role, c, d, text in obstacles:
        if role == "stroke":
            strokes.append((i, c, d))
        if role != "label" or not text:
            continue
        lo = tuple(map(min, c, d))
        hi = tuple(map(max, c, d))
        box = [[z/dbu for z in p] for p in (lo, hi)]
        for j, other, u, v, other_box in labels:
            if all(min(b, y)-max(a, x) > 2 for a, b, x, y in zip(lo, hi, u, v)):
                yield dict(kind="symbol_text_overlap", instance=name, symbol_shapes=[j, i],
                           text=[other, text], bboxes=[other_box, box])
        labels.append((i, text, lo, hi, box))
    for i, text, lo, hi, box in labels:
        hits = {j for j, a, b in strokes if through_box(a, b, lo, hi)}
        if hits:
            yield dict(kind="symbol_stroke_through_text", instance=name, symbol_shape=i,
                       text=text, bbox=box, strokes=sorted(hits))


def inspect_outline(name, anchors, obstacles, dbu):
    """Spot a folded closed contour or a single terminal stroke ending in space."""
    paths = {}
    for index, role, a, b, _ in obstacles:
        if role == "stroke":
            paths.setdefault(index, []).append((a, b))
    closed = False
    for index, edges in paths.items():
        if len(edges) < 3 or edges[0][0] != edges[-1][1]:
            continue
        closed = True
        hits = set()
        for pos, (a, b) in enumerate(edges):
            for c, d in edges[pos+2:]:
                if a in (c, d) or b in (c, d):
                    continue
                distance, intersection, _ = nearest(a, b, c, d)
                if distance == 0:
                    hits.add(tuple(round(v/dbu, 6) for v in intersection))
        if hits:
            yield dict(kind="symbol_outline_crossing", instance=name, symbol_shape=index,
                       at=[list(p) for p in sorted(hits)])
    if not closed:
        return
    for index, edges in paths.items():
        if len(edges) != 1:
            continue
        a, b = edges[0]
        if (a in anchors) == (b in anchors):
            continue
        pin, tip = (a, b) if a in anchors else (b, a)
        for j, kind, c, d, _ in obstacles:
            if j == index or kind not in ("stroke", "bound"):
                continue
            # Arcs and ellipses are bounded conservatively. A one-grid-unit
            # tolerance also permits leads landing on a rounded sloped edge.
            measure = nearest if kind == "stroke" else box_distance
            if measure(tip, tip, c, d)[0] <= 1:
                break
        else:
            yield dict(kind="symbol_lead_gap", instance=name, symbol_shape=index,
                       terminals=sorted(k for k, _ in anchors[pin]), at=[v/dbu for v in tip])


def check_symbol_space(data, symbols, wires, gap):
    """Find closest visible geometry for each nearby wire segment and symbol."""
    dbu = data["dbu"]
    if type(gap) is not int or gap < 0:
        raise ValueError("Symbol clearance must be a nonnegative integer in DBU")
    if not symbols:
        raise ValueError("Supply a saved symbol snapshot to check symbol clearance")
    masters = {}
    for sym in symbols:
        if not isinstance(sym, dict) or sym.get("view") != "symbol" or not isinstance(sym.get("shapes"), list):
            raise ValueError("Supply a symbol snapshot emitted with --include-geometry")
        if type(sym.get("dbu")) is not int or sym["dbu"] <= 0:
            raise ValueError("Expected a positive symbol DBU scale")
        key = sym["library"], sym["cell"]
        if key in masters:
            raise ValueError("Repeated symbol " + "/".join(key))
        masters[key] = sym
    seen, checked, findings = set(), [], []
    for name, inst in sorted(by_name(data["instances"]).items()):
        key = inst["lib"], inst["cell"]
        if key not in masters:
            continue
        anchors, obstacles, skipped, dynamic = graphics(inst, masters[key], dbu)
        if not obstacles:
            raise ValueError("No symbol graphics at " + name)
        seen.add(key)
        info = dict(instance=name, orientation=inst["orient"], anchors=len(anchors),
                    features=len(obstacles), skipped=skipped, dynamic_labels=dynamic, nearest_dbu=None)
        checked.append(info)
        findings.extend(inspect_symbol_text(name, obstacles, dbu))
        findings.extend(inspect_outline(name, anchors, obstacles, dbu))
        for idx, net, a, b in wires:
            # Exclude only the pin and its own graphic lead at a valid same-net
            # departure. A bend, return or another net is checked independently.
            departures = {p for p in (a, b) if net and any(n == net for _, n in anchors.get(p, ()))}
            best = None
            for i, role, c, d, text in obstacles:
                if role == "stroke":
                    common = departures.intersection((c, d))
                    if common:
                        p = next(iter(common))
                        wire_tip, stub = (a if b == p else b), (c if d == p else d)
                        if sum((x-o)*(y-o) for x, y, o in zip(wire_tip, stub, p)) < 0:
                            continue
                    distance, at, near = nearest(a, b, c, d)
                else:
                    if role == "pin" and any(all(min(x, y) <= z <= max(x, y) for x, y, z in zip(c, d, p))
                                             for p in departures):
                        continue
                    distance, at, near = box_distance(a, b, c, d)
                if best is None or distance < best[0]:
                    best = distance, at, near, i, role, text
            if best is None:
                continue
            distance, at, near, i, role, text = best
            if info["nearest_dbu"] is None or distance < info["nearest_dbu"]:
                info["nearest_dbu"] = round(distance, 4)
            if distance > 0 and distance >= gap:
                continue
            findings.append(dict(kind="wire_on_symbol" if not distance else "wire_near_symbol",
                                 instance=name, wire=idx, net=net, at=[x/dbu for x in at],
                                 distance_dbu=round(distance, 4), feature=role, symbol_shape=i,
                                 near=[x/dbu for x in near], text=text))
    if masters.keys() - seen:
        raise ValueError("No matching parent instance for " + ", ".join("/".join(key) for key in sorted(masters.keys()-seen)))
    return dict(clearance_dbu=gap, checked=checked, inspect=findings)
