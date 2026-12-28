"""Find unobstructed, aligned two-terminal detours in saved Manhattan schematics."""
from collections import defaultdict
from math import isfinite

from symbol_spacing import box_distance, grid_point


def stagger_tap(wires, junction, bend, shift, *, fixed, obstacles=()):
    """Convert an explicit four-arm junction into two tees, keeping the far pin fixed.

    Use on draft two-point segments. Select a branch ending at a free corner,
    shift it along the trunk, and extend its perpendicular leg. Supply all pin
    and label anchors and any keep-out rectangles. Recheck against native SI.
    """
    def point(p):
        if len(p)!=2 or not all(isfinite(x) for x in p):
            raise ValueError("Expected a finite XY point")
        return tuple(p)
    j,b=point(junction),point(bend)
    if not isfinite(shift) or not shift or (j[0]==b[0])==(j[1]==b[1]):
        raise ValueError("Select a straight arm and a nonzero perpendicular shift")
    along=int(j[0]==b[0])
    across=1-along
    adj=defaultdict(list)
    for i,wire in enumerate(wires):
        a,z=map(point,wire)
        if (a[0]==z[0])==(a[1]==z[1]):
            raise ValueError("Use nonzero Manhattan segments")
        adj[a].append((i,z))
        adj[z].append((i,a))
    if (len(adj[j])!=4 or len(adj[b])!=2 or b not in [p for _,p in adj[j]]
            or len({(p[0]>j[0],p[0]<j[0],p[1]>j[1]) for _,p in adj[j]})!=4):
        raise ValueError("Expected a split four-arm junction and a free bend")
    leg,end=next((i,p) for i,p in adj[b] if p!=j)
    trunk,limit=next((i,p) for i,p in adj[j] if (p[across]-j[across])*shift>0)
    if (end[along]!=b[along] or abs(shift)>=abs(limit[across]-j[across])
            or (end[across]-j[across])*shift>0 and abs(shift)>=abs(end[across]-j[across])):
        raise ValueError("Would collapse a segment or pass a tap")
    def move(p):
        q=list(p)
        q[across]+=shift
        return q
    def touches(a,z):
        return all(max(min(u,v),min(x,y))<=min(max(u,v),max(x,y))
                   for u,v,x,y in zip(j,move(b),a,z))
    local={i for i,_ in adj[j]} | {leg}
    if (any(touches(p,p) for p in map(point,fixed))
            or any(touches(point(a),point(z)) for a,z in obstacles)
            or any(touches(*wire) for i,wire in enumerate(wires) if i not in local)):
        raise ValueError("Tap movement blocked by a fixed anchor, shape or wire")
    arm=next(i for i,p in adj[j] if p==b)
    result=[[move(p) if (i in (arm,trunk) and tuple(p)==j or i in (arm,leg) and tuple(p)==b)
             else list(p) for p in wire] for i,wire in enumerate(wires)]
    return result+[[list(j),move(j)]]


def series_order(stages, first_net, last_net=None):
    """Trace an input/output chain. A named sink selects one path even at fanout."""
    if last_net is not None:
        drivers = defaultdict(list)
        for inst, (source, target) in stages.items():
            drivers[target].append((inst, source))
        net, visited, path = last_net, set(), []
        while net != first_net:
            if not net or net in visited or len(drivers[net]) != 1:
                raise ValueError("Missing, cyclic or multiply driven path at "+str(net))
            visited.add(net)
            inst, net = drivers[net][0]
            path.append(inst)
        return path[::-1]
    by_input = {}
    outputs = set()
    for inst, (source, target) in stages.items():
        if not source or not target or source in by_input or target in outputs or target == first_net:
            raise ValueError("Ambiguous, missing or returning series connection")
        by_input[source] = (inst, target)
        outputs.add(target)
    ordered, net = [], first_net
    while net in by_input:
        inst, net = by_input.pop(net)
        ordered.append(inst)
    if by_input or not ordered:
        raise ValueError("Disconnected series path or cycle")
    return ordered


def series_rows(stages, first_net, spans, gap, available):
    """Balance a folded chain using its longest input-to-output pin span as a column."""
    order = series_order(stages, first_net)
    if set(spans) != set(order) or any(not isfinite(v) or v <= 0 for v in (*spans.values(), gap, available)):
        raise ValueError("Expected positive stage spans, clearance and row width")
    capacity = int((available+gap)//(max(spans.values())+gap))
    if not capacity:
        raise ValueError("A single stage exceeds the row width")
    rows = (len(order)+capacity-1)//capacity
    each, extra = divmod(len(order), rows)
    result, start = [], 0
    for i in range(rows):
        stop = start+each+(i < extra)
        result.append(order[start:stop])
        start = stop
    return result


def cross_coupled_returns(branches, pitch):
    """Tap two parallel outputs into the opposite, inward-facing feedback pins.

    Each branch provides (out, feedback) anchors as (xy, side, net). The caller
    draws the main leads out past both taps. The two return paths cross once.
    """
    if len(branches) != 2 or not isfinite(pitch) or pitch <= 0:
        raise ValueError("Expected a pair and a positive routing pitch")
    top, bottom = sorted(branches, key=lambda pair: pair[0][0][1], reverse=True)
    ((x, y), side, high), ((a, upper), down, peer_high) = top
    ((u, v), other, low), ((b, lower), up, peer_low) = bottom
    if not high or not low or high == low or (peer_high, peer_low) != (low, high):
        raise ValueError("Feedback must come from the opposite branch")
    if not (side == other and side in ("left", "right") and (down, up) == ("down", "up")):
        raise ValueError("Outputs must face the same way and feedback pins must face each other")
    dx = pitch if side == "right" else -pitch
    if not (all(map(isfinite, (x, u, a, b, y, v, upper, lower))) and x == u and a == b
            and (x-a)*dx > 0 and y > upper >= lower+3*pitch and lower > v):
        raise ValueError("Align the pair and leave three routing pitches between feedback pins")
    outer, inner = x+2*dx, x+dx
    return {high: [(outer, y), (outer, lower+pitch), (b, lower+pitch), (b, lower)],
            low: [(inner, v), (inner, upper-pitch), (a, upper-pitch), (a, upper)]}


def mirrored_pair(branches, positive, center, gap):
    """Place two through paths around a common control wire, positive input above.

    Each branch supplies left, right and control anchors as (xy, side, net)
    in master coordinates. Mirror the lower symbol about the horizontal axis
    so the two controls face each other. gap includes room for their labels.
    """
    if len(branches) != 2 or not all(map(isfinite, (*center, gap))) or gap <= 0:
        raise ValueError("Need two paths, a centre and positive separation")
    x, y = center
    result, inputs, outputs, controls, spans = {}, set(), set(), set(), set()
    for inst, (left, right, control) in branches.items():
        ((a, b), s, i), ((u, v), t, o), ((c, d), face, clk) = left, right, control
        if (not all(map(isfinite, (a, b, u, v, c, d))) or not (i and o and clk) or
                (s, t) != ("left", "right") or not a < c < u or b != v or
                not ((face == "down" and d < b) or (face == "up" and d > b))):
            raise ValueError("Align the signal pins and expose the shared control above or below")
        inputs.add(i)
        outputs.add(o)
        controls.add(clk)
        spans.add((c-a, u-c, abs(b-d)))
        sign = 1 if i == positive else -1
        reflect = (face == "up") == (sign == 1)
        result[inst] = (x-c, y+sign*gap/2+(d if reflect else -d), "MX" if reflect else "R0")
    if (positive not in inputs or len(inputs | outputs | controls) != 5 or len(controls) != 1
            or len(spans) != 1):
        raise ValueError("Expected matched paths with distinct signal nets and one common control")
    return result


def facing_origin(anchor, side, target, gap):
    """Place a child so its local pin faces an existing anchor at the requested pitch."""
    if gap <= 0 or not all(isinstance(n, (float, int)) for n in (*anchor, *target["xy"])):
        raise ValueError("Need a positive gap and numeric anchors")
    vector = {("right", "left"): (1, 0), ("left", "right"): (-1, 0),
              ("up", "down"): (0, 1), ("down", "up"): (0, -1)}.get((side, target["side"]))
    if vector is None:
        raise ValueError("Pins must face each other")
    return tuple(a+gap*d-b for a, b, d in zip(anchor, target["xy"], vector))


def ordered_pins(terminals, slots, approaches, side):
    """Assign a new symbol's pins by their actual parent net approach order.

    terminals maps pin names to nets. approaches maps those nets to the last
    bend or far pin in parent coordinates. All slots are on one unrotated edge.
    Keep terminal identities and polarity. Do not reorder an installed symbol.
    """
    if side not in ("left", "right", "up", "down"):
        raise ValueError("Select one symbol edge")
    normal = int(side in ("up", "down"))
    along = 1-normal
    if (not terminals or len(slots) != len(terminals)
            or len(set(terminals.values())) != len(terminals)
            or set(terminals.values()) != set(approaches) or not all(approaches)):
        raise ValueError("Each terminal needs its own approaching net and slot")
    for points in (slots, approaches.values()):
        if (any(len(p) != 2 or not all(map(isfinite, p)) for p in points)
                or len({p[along] for p in points}) != len(terminals)):
            raise ValueError("Resolve ambiguous tracks before assigning pins")
    if len({p[normal] for p in slots}) != 1:
        raise ValueError("Expected slots on a single edge")
    names = sorted(terminals, key=lambda pin: approaches[terminals[pin]][along])
    return dict(zip(names, sorted(slots, key=lambda p: p[along])))


def facing_bank(first, second, side):
    """Pair two already placed pin banks by net. Coordinates include instance transforms.

    Both dictionaries map terminal IDs to (xy, outward side, net). Supply only the
    intended banks. Reversed ordering or fanout needs a deliberate routing plan.
    """
    other = {"left": "right", "right": "left", "up": "down", "down": "up"}[side]
    axis = 0 if side in ("left", "right") else 1
    sign = 1 if side in ("right", "up") else -1
    def collect(bank, direction):
        found = {}
        for key, (point, face, net) in bank.items():
            if face != direction or not net or net in found:
                raise ValueError("Wrong face, missing net or ambiguous branch")
            found[net] = key, point
        return found
    a, b = collect(first, side), collect(second, other)
    if not a or set(a) != set(b):
        raise ValueError("Pin banks do not carry the same nets")
    result = []
    tracks = set()
    for net, (key, x) in a.items():
        peer, y = b[net]
        track = x[1-axis]
        if track in tracks or track != y[1-axis] or sign*(y[axis]-x[axis]) <= 0:
            raise ValueError("Realign the bank before routing "+str(net))
        tracks.add(track)
        result.append((key, peer, tuple((u+v)/2 for u, v in zip(x, y))))
    return result


def chain(edges, start, end):
    """Walk by contact, independent of stored line order and drawing direction."""
    links = defaultdict(list)
    for _, _, a, b in edges:
        links[a].append(b)
        links[b].append(a)
    if any(len(links[p]) != 1 for p in (start, end)):
        return
    if any(len(neighbors) != 2 for p, neighbors in links.items() if p not in (start, end)):
        return
    path = [start]
    seen = {start}
    while path[-1] != end:
        choices = [p for p in links[path[-1]] if p not in seen]
        if len(choices) != 1:
            return
        path.append(choices[0])
        seen.add(choices[0])
    if len(path) == len(edges)+1:
        return path


def straight_routes(data, segments, issues, gap):
    """Offer a redraw only for a complete, simple net with two outward leads."""
    if not data.get("instances") or "ports" not in data:
        return
    if any(e["kind"] in ("unsupported_wire_shape", "diagonal_wire", "zero_length_wire", "missing_wire_net")
           for e in issues):
        return
    dbu = data["dbu"]
    points = defaultdict(list)
    contacts = []
    grouped = defaultdict(list)
    invalid = {e.get("net") for e in issues}
    rejected_leads = {(e.get("instance"), e.get("terminal")) for e in issues if e.get("instance")}
    for item in issues:
        if item["kind"] in ("different_net_contact", "different_net_overlap"):
            invalid.update(item["nets"])
    for edge in segments:
        grouped[edge[1]].append(edge)
    if not any(len(edges) >= 5 for edges in grouped.values()):
        return

    def terminal(name, t):
        net = t["net"]
        anchors = t.get("anchors")
        contacts.extend((net, grid_point(p, dbu)) for p in anchors or [])
        if not anchors or len(anchors) != 1:
            invalid.add(net)
            return
        points[net].append((grid_point(anchors[0], dbu), name))

    boxes = []
    for inst in data["instances"]:
        if not inst.get("bbox") or "terms" not in inst:
            return
        lo, hi = (grid_point(p, dbu) for p in inst["bbox"])
        boxes.append((lo, hi, {term["net"] for term in inst["terms"]}))
        for t in inst["terms"]:
            if (inst["name"], t["name"]) in rejected_leads:
                invalid.add(t["net"])
            terminal(inst["name"]+"/"+t["name"], t)
    for port in data["ports"]:
        terminal(port["name"], port)

    # Keep label-only branches, dots, notes, and pin boxes out of the
    # proposed corridor. Only connected wire labels on a retained lead can stay.
    obstacles = []
    for idx, shape in enumerate(data["shapes"]):
        if shape["lpp"] == ["wire", "drawing"] and shape["type"] == "line":
            continue
        if not shape.get("bbox"):
            return
        a, b = [grid_point(p, dbu) for p in shape["bbox"]]
        own = shape.get("net") if shape["lpp"] == ["wire", "label"] else None
        obstacles.append((idx, own, a, b))
    for net, edges in sorted(grouped.items()):
        if not net or net in invalid or net.endswith("!") or len(edges) < 5 or len(points[net]) != 2:
            continue
        (a, left), (b, right) = sorted(points[net])
        if (a[0] == b[0]) == (a[1] == b[1]):
            continue
        route = chain(edges, a, b)
        if route is None:
            continue
        axis = int(a[0] == b[0])
        # Preserve BOTH original departures. Moving a bend at a vertical
        # input to a horizontal face is a placement decision for the designer.
        c, d = route[1], route[-2]
        if (c[1-axis] != a[1-axis] or d[1-axis] != b[1-axis]
                or not a[axis] < c[axis] < d[axis] < b[axis]):
            continue
        length = sum(abs(u[0]-v[0])+abs(u[1]-v[1]) for _, _, u, v in edges)
        direct = b[axis]-a[axis]
        if length <= direct:
            continue

        def blocks(p, q, u, v):
            distance = box_distance(p, q, u, v)[0]
            return distance == 0 or distance < gap

        if any(blocks(a, b, u, v) for _, other, u, v in segments if other != net):
            continue
        if any(blocks(a, b, p, p) for other, p in contacts if other != net):
            continue
        # Only the portion between the old lead tips is new. The remaining
        # stretches necessarily touch the terminal-owning instances.
        if any(box_distance(c, d, u, v)[0] == 0 if net in owners else blocks(a, b, u, v)
               for u, v, owners in boxes):
            continue
        keep = []
        for idx, owner, u, v in obstacles:
            if net == owner:
                if not (box_distance(a, c, u, v)[0] <= 1 or box_distance(d, b, u, v)[0] <= 1):
                    break
                keep.append(idx)
            elif blocks(c, d, u, v):
                break
        else:
            yield dict(kind="aligned_pin_detour", net=net, terminals=[left, right],
                       at=[[p/dbu for p in xy] for xy in (a, b)],
                       shapes=sorted({idx for idx, _, _, _ in edges}), label_shapes=keep,
                       segments=len(edges), length_dbu=length, direct_dbu=direct, saved_dbu=length-direct)


def bulk_lead(gate, bulk, bbox, *, grid, clearance, return_to=None):
    """Exit away from the gate before folding around the displayed parameters.

    Use saved pin coordinates, including orientation, and the native instance
    bounds. With no return point, put the rail label at the returned endpoint.
    For a local body tie give the existing rail tap on the source/drain axis.
    This proposes points only. Check nearby wires and labels in the parent.
    """
    from math import ceil
    lo,hi = bbox
    points = [gate,bulk,lo,hi] + ([] if return_to is None else [return_to])
    if (not all(len(p)==2 and all(isfinite(x) for x in p) for p in points)
            or not all(isfinite(x) and x>0 for x in (grid,clearance))
            or any(lo[i]>=hi[i] or not lo[i]<=p[i]<=hi[i] for p in (gate,bulk) for i in (0,1))):
        raise ValueError("Expected saved pins inside a finite box and a positive routing grid")
    if (gate[0]==bulk[0])==(gate[1]==bulk[1]):
        raise ValueError("Expected opposite gate and body along one axis")
    if any(abs(x/grid-round(x/grid)) > 1e-7 for p in ([bulk] if return_to is None else [bulk,return_to]) for x in p):
        raise ValueError("The body and rail tap must lie on the routing grid")
    axis = int(gate[0]==bulk[0])
    sign = 1 if bulk[axis]>gate[axis] else -1
    start = list(bulk)
    bend = start.copy()
    edge = (hi if sign>0 else lo)[axis]
    bend[axis] = sign*ceil((sign*edge+clearance)/grid)*grid
    if return_to is None:
        return [start,bend]
    side = 1-axis
    if (return_to[axis]!=bulk[axis] or lo[side]<=return_to[side]<=hi[side]):
        raise ValueError("Return to the same column or row beyond the device")
    corner = bend.copy()
    corner[side] = return_to[side]
    return [start,bend,corner,list(return_to)]
