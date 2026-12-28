"""Infer paired MOS columns from four-terminal connections, independent of instance order."""

import argparse
import json
from collections import defaultdict, namedtuple
from pathlib import Path


Device = namedtuple("Device", "name kind d g s b")
Plate = namedtuple("Plate", "name plus minus")
MASTERS = {"n18": "NMOS", "n18_ckt": "NMOS", "p18": "PMOS", "p18_ckt": "PMOS"}


def map_master(row, models):
    """Translate library-specific terminal names before doing graph analysis.

    A library/cell key takes precedence over a generic cell. Keep the original
    role-to-terminal correspondence explicit even for source and drain.
    """
    master = row["lib"]+"/"+row["cell"]
    spec = models.get(master,models.get(row["cell"],"mim2" if row["cell"]=="mim2" else None))
    terms = {t["name"]:t["net"] for t in row["terms"]}
    if len(terms)!=len(row["terms"]):
        raise ValueError("Duplicate terminal on "+row["name"])
    if isinstance(spec,str):
        return spec,terms
    if not isinstance(spec,dict) or spec.get("type") not in ("NMOS","PMOS","R","C","probe"):
        raise ValueError("Unsupported master "+master)
    mapping = spec.get("terminals")
    roles = set("DGSB") if spec["type"] in ("NMOS","PMOS") else {"PLUS","MINUS"}
    if (not isinstance(mapping,dict) or set(mapping)!=roles or len(terms)!=len(roles)
            or not all(isinstance(v,str) and v for v in mapping.values())
            or set(mapping.values())!=set(terms)):
        raise ValueError("Supply a one-to-one terminal map for "+master)
    return spec["type"],{k:terms[v] for k,v in mapping.items()}


def _terminal_rows(data, masters):
    """Read a topology.json or a saved schematic snapshot. Never guess unrecognised masters."""
    if isinstance(data, dict) and "resistors" in data:
        raise ValueError("Use plan() to keep the series bias network")
    if not isinstance(data, dict) or not isinstance(data.get("devices", data.get("instances")), list):
        raise ValueError("Expected a device list or a saved schematic")
    rows = []
    if "devices" in data:
        for row in data["devices"]:
            rows.append((row["instance"], row["type"], row["terminals"]))
    else:
        # Some saved native example snapshots predate the explicit view field.
        if data.get("view") != "schematic" and ("view" in data or not {"dbu", "ports"} <= set(data)):
            raise ValueError("Supply a topology or a schematic snapshot")
        models = MASTERS if masters is None else masters
        if not isinstance(models, dict):
            raise ValueError("Expected a JSON map of MOS masters")
        for row in data["instances"]:
            if row["lib"] == "basic" and row["cell"] in ("ipin", "opin", "iopin"):
                continue
            kind,terms = map_master(row,models)
            rows.append((row["name"],kind,terms))
    seen = set()
    for name, kind, terms in rows:
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError("Invalid or duplicate instance name")
        seen.add(name)
        yield name, kind, terms


def _parts(data, masters=None):
    result = []
    plates = []
    for name, kind, terms in _terminal_rows(data, masters):
        if kind == "mim2":
            if (not isinstance(terms, dict) or set(terms) != {"PLUS", "MINUS"}
                    or any(not isinstance(n, str) or not n.strip() for n in terms.values())):
                raise ValueError("Expected one two-terminal MIM capacitor")
            plates.append(Plate(name, terms["PLUS"], terms["MINUS"]))
            continue
        if (kind not in ("NMOS", "PMOS") or not isinstance(terms, dict) or set(terms) != set("DGSB")
                or any(not isinstance(n, str) or not n.strip() for n in terms.values())):
            raise ValueError("Expected a connected four-terminal MOS at " + name)
        result.append(Device(name, kind, *(terms[k] for k in "DGSB")))
    return result, plates


def components(data, masters=None):
    rows, plates = _parts(data, masters)
    if len(plates) > 1:
        raise ValueError("Expected one two-terminal MIM capacitor")
    return rows, plates[0] if plates else None


def _feedback_network(data, masters):
    models = {**MASTERS, "mim2": "C", "rhrpo": "R"} if masters is None else masters
    if not isinstance(data, dict):
        raise ValueError("Supply a topology or a schematic snapshot")
    pins = {p.get("net",p["name"]) if isinstance(p, dict) else p for p in data.get("ports", {})}
    uses, edges, mos = defaultdict(int), defaultdict(list), []
    for name, kind, terms in _terminal_rows(data, models):
        kind = {"mim2": "C", "rhrpo": "R"}.get(kind, kind)
        if kind not in ("PMOS", "NMOS", "C", "R", "probe"):
            raise ValueError("Unknown device type on " + name)
        active = kind in ("PMOS", "NMOS")
        keys = set("DGSB") if active else {"PLUS", "MINUS"}
        if (not isinstance(terms, dict) or set(terms) != keys
                or any(not isinstance(net, str) or not net.strip() for net in terms.values())):
            raise ValueError("Incomplete terminal mapping on " + name)
        for net in terms.values():
            uses[net] += 1
        if active:
            mos.append(Device(name,kind,*(terms[k] for k in "DGSB")))
        elif kind != "probe":
            a, b = terms["PLUS"], terms["MINUS"]
            if a != b:
                edges[a].append((b, kind, name))
                edges[b].append((a, kind, name))
    def paths(gate, drain):
        for mid, kind, first in sorted(edges[gate]):
            if mid == drain and kind == "C":
                yield dict(capacitor=first, resistor=None, via=[first], nets=[gate, drain])
            elif mid not in pins and uses[mid] == 2:
                for end, other, second in edges[mid]:
                    if end == drain and kind != other:
                        c, r = (first, second) if kind == "C" else (second, first)
                        yield dict(capacitor=c, resistor=r, via=[first, second], nets=[gate, mid, drain])
    return sorted(mos), paths


def miller_paths(data, masters=None):
    """Direct G-to-D candidates. Check inversion before applying a zero model."""
    mos, paths = _feedback_network(data, masters)
    return [dict(device=m.name, gate=m.g, drain=m.d, **path)
            for m in mos if len({m.g,m.d,m.s})==3 for path in paths(m.g,m.d)]


def output_feedback(data, outputs, masters=None):
    """List sensing gates and capacitor returns on one or two stacked MOS devices.

    Do not infer a loop sign or Miller zero from a shared gate. Probe pins count
    as connections, never as a series R or a transparent short.
    """
    if len(outputs)!=2 or len(set(outputs))!=2:
        raise ValueError("Give two distinct output nets")
    if masters is None:
        masters = {**MASTERS,"mim2":"C","rhrpo":"R","iprobe":"probe"}
    mos, paths = _feedback_network(data, masters)
    result = {}
    for output in outputs:
        drivers = [m for m in mos if m.d==output]
        if not drivers:
            raise ValueError("No MOS drain at "+output)
        returns = []
        for top in drivers:
            stacks = [[top]] + [[top,lower] for lower in mos
                                if lower.kind==top.kind and lower.d==top.s and lower.s not in (top.s,output)]
            for stack in stacks:
                gate = stack[-1].g
                if gate in (output,stack[-1].s,stack[-1].d):
                    continue
                for path in paths(gate,output):
                    returns.append(dict(stack=[m.name for m in stack], gate=gate, **path))
        result[output] = dict(sensing_gates=[m.name for m in mos if m.g==output],returns=returns)
    a,b = ({p["gate"] for p in result[n]["returns"]} for n in outputs)
    return dict(outputs=result, shared_return_gates=sorted(a & b))


def devices(data, masters=None):
    """MOS-only reader. Keep callers from silently dropping a passive."""
    rows, plate = components(data, masters)
    if plate:
        raise ValueError("Expected only four-terminal MOS devices")
    return rows


def schmitt_plan(rows, drive):
    """Trace a complementary restoring stage outward from the common drains.

    Recover topology, not switching thresholds. A finite input ramp can
    produce an apparent window even when there is no static state retention.
    """
    if not isinstance(drive,str) or not drive:
        raise ValueError("Expected a single input net")
    def unique(items,role):
        choices = list(items)
        if len(choices)!=1:
            raise ValueError("Expected one "+role)
        return choices[0]
    kinds = ("PMOS","NMOS")
    rails = [unique({m.b for m in rows if m.kind==k},k+" bulk rail") for k in kinds]
    sides = [[m for m in rows if m.kind==k] for k in kinds]
    drains = [{m.d for m in side if m.g==drive} for side in sides]
    sense = unique(drains[0]&drains[1],"common drain of input devices")
    inner = [unique((m for m in side if m.d==sense and m.g==drive),"input device") for side in sides]
    taps = [m.s for m in inner]
    used = {drive,sense,*rails,*taps}
    if len(used)!=6:
        raise ValueError("Shorted stack, input or power rail")
    assigned = {m.name for m in inner}
    stages, buffers = [sense], []
    while True:
        loads = [[m for m in side if m.g==stages[-1] and m.s==rails[i]]
                 for i,side in enumerate(sides)]
        targets = [{m.d for m in load} for load in loads]
        if not targets[0]&targets[1]:
            break
        output = unique(targets[0]&targets[1],"restoring inverter")
        if output in used:
            raise ValueError("Cyclic or shorted buffer")
        pair = [unique((m.name for m in load if m.d==output),"buffer transistor") for load in loads]
        used.add(output)
        assigned.update(pair)
        stages.append(output)
        buffers.append(pair)
    legs = []
    for i,side in enumerate(sides):
        # The gate stack may consist of several series devices or terminate
        # in a diode. Identify the parallel bypass by its actual gate.
        rail,tap = rails[i],taps[i]
        control = stages[1] if buffers else None
        stack,midpoints = [],[]
        node = tap
        while node!=rail:
            series = [m for m in side if m.d==node and m.g==drive]
            if not series:
                break
            m = unique(series,"series input transistor")
            stack.append(m.name)
            node = m.s
            if node!=rail:
                if node in used:
                    raise ValueError("Loop or short in input stack")
                used.add(node)
                midpoints.append(node)
        diode = bypass = None
        if node!=rail:
            diode = unique((m.name for m in side if m.d==m.g==node and m.s==rail),"rail diode")
            if stack:
                bypass = unique((m.name for m in side if m.d==node and m.g==control and m.s==rail),
                                "controlled diode bypass")
        opposite = [m for m in side if m.g==sense and m.s==tap and m.d in (rails[1-i],taps[1-i])]
        assist = [m for m in side if m.g==control and m.d==tap and m.s==rail]
        feedback = unique(opposite+assist,"feedback device on "+tap)
        roles = stack+[feedback.name]+[n for n in (diode,bypass) if n]
        if assigned.intersection(roles) or len(set(roles))!=len(roles):
            raise ValueError("Reused device")
        assigned.update(roles)
        legs.append(dict(stack=stack,midpoints=midpoints,diode=diode,bypass=bypass,
                         feedback=feedback.name,feedback_gate=feedback.g,
                         return_to=feedback.d if opposite else feedback.s,
                         arrangement="cross" if opposite else "parallel"))
    if len(assigned)!=len(rows):
        raise ValueError("Unassigned device in feedback network")
    nets = dict(input=drive,output=stages[-1],sense=sense,vdd=rails[0],vss=rails[1],
                stack=taps,stages=stages)
    groups = dict(inner=[m.name for m in inner],legs=legs,buffers=buffers)
    return dict(topology="schmitt",groups=groups,nets=nets,inverting=len(stages)%2==1)


def logic_plan(rows, inputs):
    """Recognise a complementary inverter or a two-input NAND/NOR from D/G/S/B."""
    size = len(rows)//2
    if (not isinstance(inputs, (list, tuple)) or len(inputs) != size
            or any(not isinstance(k, str) or not k.strip() for k in inputs) or len(set(inputs)) != size):
        raise ValueError("List the distinct logic gate inputs in display order")
    nets = dict(inputs=list(inputs))
    sides, rail = {}, {}
    for kind, key in (("NMOS", "vss"), ("PMOS", "vdd")):
        branch = [r for r in rows if r.kind == kind]
        if len(branch) != size or set(r.g for r in branch) != set(inputs) or len({r.b for r in branch}) != 1:
            raise ValueError("Expected complementary gates with one body rail per polarity")
        rail[kind] = nets[key] = branch[0].b
        sides[kind] = sorted(branch, key=lambda r: inputs.index(r.g))
    outputs = {m.d for m in sides["NMOS"]} & {m.d for m in sides["PMOS"]}
    if len(outputs) != 1:
        raise ValueError("Expected one output drain shared by the pull-up and pull-down")
    y, = outputs
    nets["outputs"] = [y]
    external = set(inputs)|{y, nets["vdd"], nets["vss"]}
    if len(external) != size+3:
        raise ValueError("Aliased supply, output or input gate")

    def parallel(kind):
        return all(m.d == y and m.s == rail[kind] for m in sides[kind])

    if size == 1:
        if not all(parallel(k) for k in sides):
            raise ValueError("Expected an inverter with both sources on their respective rails")
        kind = "inverter"
        column = [sides["PMOS"][0].name, sides["NMOS"][0].name]
        groups = {"pull_up": column[:1], "pull_down": column[1:]}
        columns = [column]
    else:
        if parallel("PMOS") == parallel("NMOS"):
            raise ValueError("Expected one parallel pair and one series pair")
        stack, pair = ("NMOS", "PMOS") if parallel("PMOS") else ("PMOS", "NMOS")
        kind = "nand2" if stack == "NMOS" else "nor2"
        a, b = sorted(sides[stack], key=lambda r: r.d != y)
        if a.d != y or a.s != b.d or b.s != rail[stack] or a.s in external:
            raise ValueError("Broken series path or shorted intermediate node")
        nets["internal"] = a.s
        # The gate nearest the output is the short, directly strapped route.
        ordered = sorted(sides[pair], key=lambda r: r.g != a.g)
        groups = {"series": [a.name, b.name], "parallel": [r.name for r in ordered]}
        columns = [[ordered[0].name], groups["series"], [ordered[1].name]]

    # Derive the ideal table independently from conducting source/drain paths.
    table = []
    for code in range(1 << size):
        state = {gate: int(bit) for gate, bit in zip(inputs, format(code, "0{}b".format(size)))}
        active = [r for r in rows if state[r.g] == int(r.kind == "NMOS")]
        reached = {y}
        for _ in active:
            for r in active:
                if r.d in reached or r.s in reached:
                    reached.update((r.d, r.s))
        high, low = nets["vdd"] in reached, nets["vss"] in reached
        if high == low:
            raise ValueError("Floating or contending output under the ideal switch model")
        table.append([state[k] for k in inputs]+[int(high)])
    return dict(topology=kind, groups=groups, nets=nets, columns=columns, ideal_table=table)


def self_bias(rows, strips):
    """Follow a complementary mirror loop, then its independent output and start branches."""
    def one(nodes, role):
        items = list(nodes)
        if len(items) != 1:
            raise ValueError("Need one unambiguous " + role + " in a self-biased mirror")
        return items[0]

    remaining = set(rows)
    def take(kind, role, **nets):
        item = one((m for m in remaining if m.kind == kind and
                    all(getattr(m, k) == v for k, v in nets.items())), role)
        remaining.remove(item)
        return item

    high, low = (one({r.b for r in rows if r.kind == k}, k + " bulk")
                 for k in ("PMOS", "NMOS"))
    p, n = (one((r for r in rows if r.kind == k and r.g == r.d and r.s == rail),
                k + " diode") for k, rail in (("PMOS", high), ("NMOS", low)))
    remaining.difference_update((p, n))
    copy = take("PMOS", "mirror load", g=p.g, d=n.d, s=high)
    wide = take("NMOS", "degenerated branch", g=n.g, d=p.d)
    node, path = wide.s, []
    internal = {p.g, n.g, high, low}
    if len(internal) != 4 or node in internal:
        raise ValueError("Check self-bias rails and branch nodes")
    chain = dict(strips)
    while node != low:
        if node in internal:
            raise ValueError("Resistor chain revisits a mirror node")
        internal.add(node)
        name = one((k for k, terms in chain.items() if terms["PLUS"] == node), "oriented series strip")
        path.append(name)
        node = chain.pop(name)["MINUS"]
    if chain or any(m.d in internal - {p.g, n.g} or m.g in internal - {p.g, n.g} or
                    m.s not in (high, low) for m in remaining):
        raise ValueError("Unsupported tap or load in the reference path")
    groups = dict(p_reference=[p.name], n_reference=[n.name], load=[copy.name],
                  degenerated=[wide.name], degeneration=path)
    nets = dict(vdd=high, vss=low, p_gate=p.g, n_gate=n.g)
    if any(m.d == p.g for m in remaining):
        kick = take("NMOS", "startup pull-down", d=p.g, s=low)
        if kick.g in internal:
            raise ValueError("Startup control must be separate")
        internal.add(kick.g)
        sensors = [take(kind, "startup sense leg", d=kick.g, g=n.g, s=rail)
                   for kind, rail in (("PMOS", high), ("NMOS", low))]
        groups["startup"] = [sensors[0].name, sensors[1].name, kick.name]
        nets["start"] = kick.g
    copies = sorted(remaining, key=lambda r: (r.kind == "NMOS", r.d, r.name))
    for r in copies:
        if r.d in internal or (r.g, r.s) != ((p.g, high) if r.kind == "PMOS" else (n.g, low)):
            raise ValueError("Unrecognised bias branch " + r.name)
    outputs = [r.d for r in copies]
    if not outputs or len(set(outputs)) != len(outputs):
        raise ValueError("Use distinct external mirror outputs")
    groups["source"] = [r.name for r in copies if r.kind == "PMOS"]
    groups["sink"] = [r.name for r in copies if r.kind == "NMOS"]
    return dict(topology="self_bias", signals=[], groups=groups, nets=nets, outputs=outputs)


def shunt_channels(data, inputs, masters):
    """Resolve complementary gain cells with a parallel R and C from output to input.

    Keep each output with the driven gate. Which input sees the sensor current
    comes from the experiment, never from matching suffixes or device order.
    """
    if len(inputs) not in (1, 2) or len(set(inputs)) != len(inputs):
        raise ValueError("Specify the sensor gate and optional reference gate in bench order")
    bare = {k: v for k,v in data.items() if k != "resistors"}
    rows = list(_terminal_rows(bare, masters))
    active = [{"instance": name, "type": kind, "terminals": terms}
              for name, kind, terms in rows if kind != "mim2"]
    transistors = devices({"devices": active})
    caps = [(n,t) for n,k,t in rows if k == "mim2"]
    strips = [(r["instance"],r["terminals"]) for r in data["resistors"]]
    names = [n for n,_ in strips] + [n for n,_,_ in rows]
    if (len(set(names)) != len(names) or len(transistors) != 2*len(inputs)
            or len(caps) != len(inputs) or len(strips) != len(inputs)):
        raise ValueError("Expect one complementary pair and one distinct R and C per input")

    def unique(items, role):
        if len(items) != 1:
            raise ValueError("Expected a unique "+role)
        return items[0]

    groups = dict(pullup=[], pulldown=[], feedback=[], compensation=[])
    outputs, supplies = [], set()
    for gate in inputs:
        p, n = [unique([d for d in transistors if d.g == gate and d.kind == kind], kind+" at "+gate)
                for kind in ("PMOS", "NMOS")]
        if p.d != n.d or p.b != p.s or n.b != n.s:
            raise ValueError("Check common drains and body ties at "+gate)
        supplies.add((p.s, n.s))
        outputs.append(p.d)
        groups["pullup"].append(p.name)
        groups["pulldown"].append(n.name)
        for role, parts in (("feedback", strips), ("compensation", caps)):
            choices = [name for name,t in parts if set(t) == {"PLUS","MINUS"}
                       and {t["PLUS"],t["MINUS"]} == {gate,p.d}]
            groups[role].append(unique(choices, role+" from "+p.d+" to "+gate))
    vdd, vss = unique(list(supplies), "supply pair")
    if len({*inputs,*outputs,vdd,vss}) != 2*len(inputs)+2:
        raise ValueError("Each sensor channel needs independent input and output nets")
    return dict(topology="shunt_tia", signals=list(inputs), outputs=outputs,
                groups=groups, nets=dict(vdd=vdd, vss=vss))


def sample_bank(rows, plates, inputs):
    """Follow clock → local inverter → pass pair → grounded storage or input coupling."""
    count = len(plates)
    coupled = count == 1 and isinstance(inputs,(list,tuple)) and len(inputs)==3
    if (count not in (1,2) or not isinstance(inputs,(list,tuple)) or len(inputs)!=count+1+coupled
            or len(set(inputs))!=len(inputs) or len(rows)!=4*count):
        raise ValueError("Specify the sampled signal followed by one or two independent clock nets")
    signal, *clocks = [inputs[2], inputs[1]] if coupled else inputs
    def one(items):
        matches = list(items)
        if len(matches)!=1:
            raise ValueError("Expected unique pass pair, clock inverter and storage per lane")
        return matches[0]
    vdd, vss = [one({m.b for m in rows if m.kind==k}) for k in ("PMOS","NMOS")]
    groups = {k:[] for k in ("inv_p","inv_n","pass_n","pass_p","hold")}
    outputs, complements = [], []
    for clk in clocks:
        p,n = [one(m for m in rows if m.kind==k and m.g==clk and m.s==m.b)
               for k in ("PMOS","NMOS")]
        if p.d!=n.d:
            raise ValueError("Local clock inverter has split drains")
        a,b = [one(m for m in rows if m.kind==k and m.g==gate and signal in (m.s,m.d))
               for k,gate in (("NMOS",clk),("PMOS",p.d))]
        out = a.d if a.s==signal else a.s
        if {b.s,b.d}!={signal,out}:
            raise ValueError("Pass devices must share both signal endpoints")
        cap = one(c for c in plates if {c.plus,c.minus}=={out,inputs[0] if coupled else vss})
        for role,part in zip(groups,(p,n,a,b,cap)):
            groups[role].append(part.name)
        outputs.append(out)
        complements.append(p.d)
    if (len({vdd,vss,*inputs,*outputs,*complements})!=3+3*count+coupled or
            len({name for group in groups.values() for name in group})!=5*count):
        raise ValueError("Aliased sampling roles")
    return dict(topology="dc_restore" if coupled else "sample_bank", signals=list(inputs), outputs=outputs, groups=groups,
                nets=dict(vdd=vdd,vss=vss,complements=complements))


def plan(data, inputs=None, *, masters=None, legacy=False):
    """Keep drive order independent of the side feeding the next stage."""
    if isinstance(data, dict) and "resistors" in data:
        if inputs is not None and isinstance(data["resistors"], list):
            return shunt_channels(data, inputs, masters)
        if not isinstance(data["resistors"], list):
            raise ValueError("Self bias takes a resistor list and no external gate drive")
        rows = devices({k: v for k, v in data.items() if k != "resistors"}, masters)
        edges = {}
        names = {m.name for m in rows}
        for r in data["resistors"]:
            name, terms = r["instance"], r["terminals"]
            if (not isinstance(name, str) or not name or name in names or name in edges or
                    set(terms) != {"PLUS", "MINUS"} or not all(isinstance(v, str) and v for v in terms.values())):
                raise ValueError("Invalid or duplicate reference resistor")
            edges[name] = terms
        return self_bias(rows, edges)
    rows, plates = _parts(data, masters)
    if len(plates)>1 or (plates and len(rows)==4):
        return sample_bank(rows, plates, inputs)
    plate = plates[0] if plates else None
    if plate and inputs is None:
        raise ValueError("Supply --inputs with the two gate nets in bench order")
    if plate and len(rows) not in (7, 8):
        raise ValueError("Expected the Miller capacitor across a common-source second stage")
    if inputs is not None and len(rows) in (2, 4):
        return logic_plan(rows, inputs)
    if not plate and isinstance(inputs,(list,tuple)) and len(inputs)==1:
        return schmitt_plan(rows,inputs[0])

    def one(matches, description):
        found = list(matches)
        if len(found) != 1:
            raise ValueError("Expected one " + description + ", found " + str(len(found)))
        return found[0]

    def finish(kind, groups, nodes):
        names = {key: [m.name for m in group] for key, group in groups.items()}
        flat = [n for values in names.values() for n in values]
        inventory = {m.name for m in rows}
        if plate:
            inventory.add(plate.name)
        if len(flat) != len(set(flat)) or set(flat) != inventory:
            raise ValueError("Unassigned or reused devices in " + kind)
        if kind == "current_mirror":
            columns = [[n] for n in flat]
        else:
            # Outside to inside on the left, mirrored on the right. List each
            # column from the input device towards the output of the stack.
            def side(i, roles):
                return [names[key][i] for key in roles if key in names]

            stack = ("input_pair", "loads", "latch_n", "latch_p")
            precharge = ("internal_reset", "output_reset")
            if kind == "gilbert":
                # Two source-sharing switch pairs. The inner drains feed opposite outputs.
                columns = [[names["loads"][0], names["outer"][0]], side(0, ("inner", "input_pair")),
                           names["tail"], side(1, ("inner", "input_pair")),
                           [names["outer"][1], names["loads"][1]]]
            elif kind == "folded_cascode":
                i = nodes["branch"].index(nodes["mirror_gate"])
                outer = ("feed", "fold", "return_cascode", "mirror")
                columns = [side(i, outer), [names["input_pair"][i]], names["tail"],
                           [names["input_pair"][1-i]], side(1-i, outer)]
            elif kind == "two_stage" or (kind == "mirror_load" and not legacy):
                # Drive the second stage to the right without a return across the pair.
                i = nodes["internal"].index(nodes["load_gate"])
                columns = [side(i, stack), names["tail"], side(1-i, stack)]
                if "reference" in names:
                    at = 3 if kind == "two_stage" and "output_bias" not in nodes else 0
                    columns.insert(at, names["reference"])
                columns.extend([names.get("compensation", []), names.get("gain_branch", [])])
            else:
                columns = [names.get("reference", []), side(0, precharge), side(0, stack),
                           names["tail"], side(1, stack), side(1, precharge)]
        return dict(topology=kind, groups=names, nets=nodes, columns=[c for c in columns if c])

    if inputs is None:
        if len(rows) < 2 or len({(m.kind, m.g, m.s, m.b) for m in rows}) != 1:
            raise ValueError("Supply --inputs with the gate net(s) in bench order")
        ref = one((m for m in rows if m.d == m.g), "diode-connected reference")
        outputs = sorted((m for m in rows if m != ref), key=lambda m: (m.d, m.name))
        if ref.g == ref.s or any(m.d == ref.s for m in outputs):
            raise ValueError("Shorted mirror branch")
        return finish("current_mirror", {"reference": [ref], "copies": outputs},
                      dict(gate=ref.g, source=ref.s, drains=[m.d for m in outputs]))

    if (not isinstance(inputs, (list, tuple)) or len(inputs) not in (2, 4)
            or any(not isinstance(n, str) or not n.strip() for n in inputs) or len(set(inputs)) != len(inputs)):
        raise ValueError("Specify two distinct inputs, or RF+, RF-, LO+, LO- for a mixer")
    inputs, lo = inputs[:2], inputs[2:]
    pair = [one((m for m in rows if m.g == gate), "input device for " + gate) for gate in inputs]
    left, right = pair
    if (left.kind, left.s, left.b) != (right.kind, right.s, right.b) or left.d == right.d:
        raise ValueError("Inputs must share source, bulk and type with distinct drains")
    tail = one((m for m in rows if m.kind == left.kind and m.d == left.s and m.b == left.b), "tail")
    internal = [m.d for m in pair]
    if len(set(internal + list(inputs) + [left.s, tail.s, tail.g])) != 7:
        raise ValueError("Aliased differential stage nets")
    groups = dict(input_pair=pair, tail=[tail])
    nets = dict(inputs=list(inputs), internal=internal, common=left.s, control=tail.g, supply=tail.s)
    if lo:
        # Call the first LO gate's devices outer. Its complement must
        # exchange both drains, independent of switch polarity.
        def switches(gate):
            return [one((r for r in rows if r.s == node and r.g == gate and
                         (r.kind, r.b) == (left.kind, left.b)), "switch from "+node+" at "+gate)
                    for node in internal]

        outer, inner = map(switches, lo)
        drains = [r.d for r in outer]
        if drains[0] == drains[1] or [r.d for r in inner] != drains[::-1]:
            raise ValueError("LO must exchange the two RF branches at distinct output drains")
        loads = [one((r for r in rows if r.kind != left.kind and r.d == r.g == out),
                     "diode-connected load at "+out) for out in drains]
        rail = loads[0].s
        if (any(r.s != rail or r.b != rail for r in loads) or tail.s != tail.b or
                len(set([*inputs, *lo, *internal, *drains, rail, left.s, tail.g, tail.s])) != 12):
            raise ValueError("Check distinct mixer nodes and body rails")
        groups.update(outer=outer, inner=inner, loads=loads)
        # A positive RF increment lowers its conducting drain. For LO+ > LO-,
        # the outer NMOS switches or the inner PMOS switches conduct.
        outputs = drains[::-1] if left.kind == "NMOS" else drains
        nets.update(lo=list(lo), load_supply=rail, drains=drains, outputs=outputs)
        return finish("gilbert", groups, nets)
    if len(rows) == 3:
        return finish("differential_pair", groups, nets)
    opposite = [m for m in rows if m.kind != left.kind]
    if len(rows) in (5, 6, 7, 8):
        loads = [one((m for m in opposite if m.d == d), "active load at " + d) for d in internal]
        if (len({(m.g, m.s, m.b) for m in loads}) != 1
                or loads[0].s in (tail.s, left.s, tail.g, *inputs, *internal)
                or loads[0].g in (loads[0].s, tail.s, left.s, *inputs)):
            raise ValueError("Expected common-gate complementary loads")
        nets.update(load_gate=loads[0].g, load_supply=loads[0].s)
        groups["loads"] = loads
        if len(rows) in (6, 8):
            reference = one((m for m in rows if m.kind == tail.kind and m.d == m.g == tail.g
                             and (m.s, m.b) == (tail.s, tail.b)), "tail bias reference")
            groups["reference"] = [reference]
        if len(rows) in (7, 8):
            if loads[0].g not in internal:
                raise ValueError("Expected one diode-connected load sensing the input pair")
            j = 1-internal.index(loads[0].g)
            gain = one((m for m in opposite if m.g == internal[j] and
                        (m.s, m.b) == (loads[0].s, loads[0].b)), "common-source gain device")
            if gain.d in (*inputs, *internal, left.s, tail.s, tail.g, gain.s):
                raise ValueError("Output shorted to a first-stage node")
            bias = one((m for m in rows if m.kind == tail.kind and m.d == gain.d
                        and (m.s, m.b) == (tail.s, tail.b)), "output current source")
            if bias.g != tail.g:
                if bias.g in (*inputs, *internal, left.s, tail.s, gain.s, gain.d):
                    raise ValueError("Expected a separate bias or the tail mirror")
                nets["output_bias"] = bias.g
            groups["gain_branch"] = [gain, bias]
            if plate:
                if {plate.plus, plate.minus} != {gain.g, gain.d}:
                    raise ValueError("Miller plates must span the gain device gate and drain")
                groups["compensation"] = [plate]
                nets["plates"] = [plate.plus, plate.minus]
            # One more common-source inversion after the mirror-loaded pair.
            nets.update(interstage=gain.g, outputs=[gain.d], noninverting=inputs[j])
            return finish("two_stage", groups, nets)
        if loads[0].g in internal:
            # The load sensing the current in one branch drives the opposite
            # output. This holds for PMOS as well as NMOS input pairs.
            i = internal.index(loads[0].g)
            nets.update(outputs=[internal[1-i]], noninverting=inputs[i])
            return finish("mirror_load", groups, nets)
        nets["outputs"] = internal
        return finish("common_gate_load", groups, nets)

    if len(rows) in (9, 11) and any(m.s in internal for m in opposite):
        # Each input drain splits the supply current between the input
        # transistor and the SOURCE of a complementary common-gate device.
        def paired(role, nodes, matches):
            group = [one((m for m in rows if matches(m, node)), role+" at "+node)
                     for node in nodes]
            if group[0].g != group[1].g:
                raise ValueError("Expected a common gate for " + role)
            groups[role] = group
            return group

        fold = paired("fold", internal, lambda m, node: m.kind != left.kind and m.s == node)
        feed = paired("feed", internal, lambda m, node: m.kind != left.kind and m.d == node)
        rail = feed[0].s
        if (any(m.s != rail for m in feed) or
                any(m.b != (tail.s if m.kind == left.kind else rail) for m in rows)):
            raise ValueError("Check folded supply rails and bulk connections")
        branch = [m.d for m in fold]
        nets.update(branch=branch, load_supply=rail, feed_gate=feed[0].g, fold_gate=fold[0].g)
        drives = [tail.g, feed[0].g, fold[0].g]
        path = branch
        if len(rows) == 11:
            cas = paired("return_cascode", branch, lambda m, node: m.kind == left.kind and m.d == node)
            path = [m.s for m in cas]
            nets.update(cascode_gate=cas[0].g, mirror_drains=path)
            drives.append(cas[0].g)
        mirror = [one((m for m in rows if m.kind == left.kind and m.d == node and m.s == tail.s),
                      "mirror at "+node) for node in path]
        gate = mirror[0].g
        if gate not in branch or mirror[1].g != gate:
            raise ValueError("Mirror gates must sense the same folded branch")
        distinct = [rail, tail.s, left.s, *inputs, *internal, *branch, *drives]
        if "mirror_drains" in nets:
            distinct.extend(path)
        if len(set(distinct)) != len(distinct):
            raise ValueError("Check folded nodes and independent bias inputs")
        i = branch.index(gate)
        # A larger input current reduces the current left for its folded
        # branch. Sensing that branch relaxes the load on the other output.
        nets.update(mirror_gate=gate, outputs=[branch[1-i]], noninverting=inputs[i])
        groups["mirror"] = mirror
        return finish("folded_cascode", groups, nets)

    if len(rows) not in (9, 11) or left.kind != "NMOS":
        raise ValueError("Unsupported differential stage")
    # Follow the drain on each side up to its regenerative stack. P/N suffixes
    # cannot establish which sense node discharges which output.
    lower = [one((m for m in rows if m.kind == "NMOS" and m.s == d), "latch at " + d)
             for d in internal]
    outputs = [m.d for m in lower]
    if [m.g for m in lower] != outputs[::-1]:
        raise ValueError("Latch gates must sense opposite outputs")
    upper = [one((m for m in opposite if m.d == d and m.g == g), "PMOS latch at " + d)
             for d, g in zip(outputs, outputs[::-1])]
    vdd = upper[0].s
    if len(set(internal + outputs + list(inputs) + [vdd, tail.s, tail.g, left.s])) != 10:
        raise ValueError("Aliased latch nets")
    if any(m.b != tail.s for m in rows if m.kind == "NMOS") or any(m.s != vdd or m.b != vdd for m in opposite):
        raise ValueError("Unexpected latch supply or body connection")

    def reset(nodes):
        return [one((m for m in opposite if m.g == tail.g and m.d == d), "precharge at " + d) for d in nodes]

    groups.update(latch_n=lower, latch_p=upper)
    if len(rows) == 11:
        groups["internal_reset"] = reset(internal)
    groups["output_reset"] = reset(outputs)
    nets.update(outputs=outputs, load_supply=vdd)
    return finish("clocked_latch", groups, nets)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("circuit", type=Path, help="MOS topology JSON or saved schematic snapshot")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--inputs", nargs="+", metavar="NET", help="Bench order. Sampler uses signal then clocks. Mixer uses RF+ RF- LO+ LO-. Omit for a mirror")
    mode.add_argument("--miller-paths", action="store_true", help="Trace gate-to-drain C and RC paths without assigning a topology")
    mode.add_argument("--output-feedback", nargs=2, metavar=("PLUS","MINUS"),
                      help="Trace sensing gates and direct or cascoded C/RC returns at two outputs")
    p.add_argument("--masters", type=Path, help='Cell names to NMOS or PMOS. For --miller-paths also map C and R')
    args = p.parse_args()
    try:
        models = json.loads(args.masters.read_text(encoding="utf-8")) if args.masters else None
        data = json.loads(args.circuit.read_text(encoding="utf-8"))
        if args.output_feedback:
            result = output_feedback(data,args.output_feedback,models)
        else:
            result = miller_paths(data, models) if args.miller_paths else plan(data, args.inputs, masters=models)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        p.exit(2, "Cannot assign MOS roles: " + str(exc) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
