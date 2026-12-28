"""Place the two rails, opposing mirrors, sensed startup and the actual degeneration chain."""
import re
from stage_views import CORE, LIB, finish_symbol, identifier, label, number, pitch
from native_drawing import draw_wire, note, place, pt, q


STRIPS = ("rhrpo", "rnposab", "rpposab", "rnwaa", "rpdifsab", "rndifsab")


def validate(data, layout):
    nets, outs = layout["nets"], layout["outputs"]
    ports = {nets["vdd"]: "inputOutput", nets["vss"]: "inputOutput", **dict.fromkeys(outs, "output")}
    if data["ports"] != ports or set(data) != {"ports", "resistors", "devices", "bench"}:
        raise ValueError("Expose both rails and all mirror drains")
    for r in data["resistors"]:
        if set(r) != {"type", "instance", "width_um", "length_um", "terminals"} or r["type"] not in STRIPS:
            raise ValueError("Select a supported two-terminal SMIC18 strip")
        identifier(r["instance"])
        for n in r["terminals"].values():
            identifier(n)
        for k in ("width_um", "length_um"):
            number(r[k], k, True)
    b = data["bench"]
    if set(b) != {"supply_v", "rise_ns", "loads"} or set(b["loads"]) != set(outs):
        raise ValueError("Specify a supply ramp and a load for each output")
    for k in ("supply_v", "rise_ns"):
        number(b[k], k, True)
    if b["rise_ns"] >= 1000:
        raise ValueError("Leave an off interval within the 4 us restart bench or lengthen the pulse period")
    for load in b["loads"].values():
        if set(load) != {"ohm", "cap_fF"}:
            raise ValueError("Specify the bench resistance and capacitance")
        for key, value in load.items():
            number(value, key, True)


def core(s, layout):
    g, n = layout["groups"], layout["nets"]
    ref, ratio = g["n_reference"][0], g["degenerated"][0]
    strips = {r["instance"]: r for r in s.data["resistors"]}
    start = g.get("startup")
    nb, pb, hi, lo = (n[key] for key in ("n_gate", "p_gate", "vdd", "vss"))
    gap = max(3.125, s.margin(s.rows)+1.125, pitch(.125*max(map(len, (nb, pb, hi, lo)))+2))
    # The diode straps face one another. Leave a track above each lower gate.
    left = gap*2 if start else 0
    right = left+gap
    top, bot, up, down = 2.5, -1.5, 1.5, -.5
    vdd, vss = top+1.375, bot-.875-1.125*len(strips)
    head = max(len(g["source"]), len(g["sink"]))
    mid = (left+right)/2

    def title(x, text):
        s.ops.append(label(*s.at(x, vdd+.375), text, "centerCenter", .17))

    def crossing(a, b, x, y):
        s.crossings.append(dict(nets=[a, b], at=list(s.at(x, y))))

    def transistor(name, x, y, facing, side):
        s.mos(name, x, y, facing, caption=side, above=True, show_fingers=True)

    title(left, "Mirror")
    title(right, "Set current")
    for x, upper, lower, gate, cap in [(left, g["load"][0], ref, 1, -1),
                                       (right, g["p_reference"][0], ratio, -1, 1)]:
        transistor(upper, x, top, gate, cap)
        transistor(lower, x, bot, gate, cap)
        s.wire((x, vdd), (x, top+.1875))
        s.wire((x, top-.1875), (x, bot+.1875))
    s.wire((left, bot-.1875), (left, vss))
    s.wire((left+.25, top), (right-.25, top), net=pb, at=(mid-.375, top))
    s.wire((right-.875, top), (right-.875, up), (right, up))
    s.wire((left+.25, bot), (right-.25, bot), net=nb, at=(mid-.375, bot))
    s.wire((left+.875, bot), (left+.875, down), (left, down))
    y0 = bot-.1875
    for i, key in enumerate(g["degeneration"]):
        r = strips[key]
        y = bot-.875-1.125*i
        width, length = r["width_um"], r["length_um"]
        pars = dict(calculatedParam="Resistance", m="1", segments=1, segW=f"{width:g}u", segL=f"{length:g}u")
        place(s.ops, s.items, key, s.pdk, r["type"], s.at(right, y), "R0", r["terminals"], pars, use_cdf=True)
        s.wire((right, y0), (right, y), net=r["terminals"]["PLUS"], at=(right, y+.25))
        s.ops += [label(*s.at(right-.5, y-.0625), key, "lowerRight"),
                  label(*s.at(right-.5, y-.3125), f"{r['type']}  {width:g} x {length:g}", "lowerRight", .1125)]
        y0 = y-.375
    s.wire((right, y0), (right, vss))

    if start:
        sense_p, sense_n, kick = start
        title(gap*.5, "Start and release")
        transistor(sense_p, 0, top, 1, -1)
        transistor(sense_n, 0, bot, 1, -1)
        transistor(kick, gap, .375, -1, 1)
        s.wire((0, vdd), (0, top+.1875))
        s.wire((0, top-.1875), (0, bot+.1875))
        s.wire((0, bot-.1875), (0, vss))
        s.wire((.25, top), (1, top), (1, bot), (.25, bot))
        s.wire((0, .375), (gap-.25, .375), net=n["start"], at=(1.375, .375))
        s.wire((gap, .1875), (gap, vss))
        # Offset the gate feedback taps so a diode cannot look like a four-way crossing.
        s.wire((1, down+.375), (left, down+.375))
        s.wire((gap, .5625), (gap, up), (right-.875, up))
        crossing(nb, n["start"], 1, .375)
        crossing(nb, lo, gap, down+.375)
        crossing(nb, pb, left, up)
    begin = 0 if start else left
    for rail, y, sign in [(hi, vdd, 1), (lo, vss, -1)]:
        end = right+gap*len(g["source" if sign == 1 else "sink"])
        s.wire((begin, y), (end, y))
        s.wire((mid, y), (mid, y+sign*.625))
        s.port(rail, mid, y+sign*.625, "R90" if sign == 1 else "R270")

    for i in range(head):
        title(right+(i+1)*gap, "Output" if head == 1 else "Output "+str(i+1))
    for sign, kind, rail, row, bus, refnode in [(1, "source", vdd, top, up, pb), (-1, "sink", vss, bot, down, nb)]:
        # Sink copies follow the sensing gate. Keep both types on the same column when paired.
        if not g[kind]:
            continue
        if sign < 0:
            # Leave a full caption row above the degenerated branch and its replicas.
            bus = down+.125
            s.wire((right-.875, bot), (right-.875, bus), (right+gap-.875, bus))
            crossing(nb, pb, right, bus)
        else:
            bus += .375
            s.wire((right, bus), (right+gap-.875, bus))
        for i, key in enumerate(g[kind]):
            x = right+gap*(i+1)
            output = s.rows[key]["terminals"]["D"]
            transistor(key, x, row, -1, 1)
            s.wire((x, rail), (x, row+sign*.1875))
            s.wire((x-.875, bus), (x-.875, row), (x-.25, row))
            if i:
                s.wire((x-gap-.875, bus), (x-.875, bus))
                crossing(refnode, s.rows[g[kind][i-1]]["terminals"]["D"], x-gap, bus)
            out_y = bus-sign*.625
            end = x+max(1, pitch(.125*len(output)+.375))
            s.wire((x, row-sign*.1875), (x, out_y), (end, out_y))
            s.port(output, end, out_y, "R0")
    s.ops.append(label(*s.at(begin, vss-.5), "Finger W/L (um)     nf  fingers     m  copies", "centerLeft", .125))


def interface(ports, layout):
    names, nets, groups = layout["outputs"], layout["nets"], layout["groups"]
    width = max(2.625, pitch(1.875+.125*max(map(len, names+list(ports)))))
    # Allow a grounded RC below a source and an upper load above a sink in its parent.
    steps = [3.25 if i == len(groups["source"]) else 2.5 for i in range(1, len(names))]
    height = 2.5+sum(steps)
    art, pins = [], {}
    def line(*p):
        art.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(" ".join(pt(*a) for a in p)))
    def text(name, x, y, align):
        art.append(f'schCreateSymbolLabel(cv {pt(x, y)} "pin name" {q(name)} {q(align)} "R0" "roman" 0.125 "normalLabel")')
    line((.25, .25), (width-.25, .25), (width-.25, height-.25), (.25, height-.25), (.25, .25))
    for key, y, side, step in [("vdd", height, "up", -.25), ("vss", 0, "down", .25)]:
        pins[nets[key]] = dict(xy=[1, y], side=side)
        line((1, y), (1, y+step))
        text(nets[key], 1.25, y+1.75*step, "centerLeft")
    for j, key in enumerate(names):
        y = height-1.25-sum(steps[:j])
        pins[key] = dict(xy=[width, y], side="right")
        line((width-.25, y), (width, y))
        text(key, width-.4375, y, "centerRight")
        art.append(f'dbCreateEllipse(cv list("device" "drawing") list({pt(.5625, y-.4375)} {pt(1.4375, y+.4375)}))')
        sign = 1 if j < len(groups["source"]) else -1
        line((1-.25*sign, y), (1+.25*sign, y))
        line((1+.0625*sign, y+.125), (1+.25*sign, y), (1+.0625*sign, y-.125))
    return finish_symbol(art, pins, ports, width, height=height)


def fixture(b, layout, pins):
    ops, items = [], {}
    nets = layout["nets"]
    vdd, vss = nets["vdd"], nets["vss"]
    def at(name):
        x, y = pins[name]["xy"]
        return 4+x, 2+y
    def ground(key, x, y):
        place(ops, items, "G"+key, "analogLib", "gnd", (x, y-.5), "R0", {"gnd!": "gnd!"}, {})
        ops.append(draw_wire([(x, y), (x, y-.5)]))
    def part(name, cell, x, y, a, z, props):
        place(ops, items, name, "analogLib", cell, (x, y), "R0", {"PLUS": a, "MINUS": z}, props)
        if z == "gnd!":
            ground(name, x, y-.375)
    place(ops, items, "XREF", LIB, CORE, (4, 2), "R0", {k: "gnd!" if k == vss else k for k in pins}, {})
    ground("D", *at(vss))
    top = at(vdd)[1]+1
    dc, rise = b["supply_v"], b["rise_ns"]
    part("VS", "vpulse", 2, top-1.5, vdd, "gnd!",
         dict(v1="0", v2=f"{dc:g}", td="0", tr=f"{rise:g}n", tf=f"{rise:g}n", pw="2u", per="4u"))
    ops += [draw_wire([(2, top-1.5), (2, top), (at(vdd)[0], top), at(vdd)], vdd, (3, top)),
            note(1, top+.875, "Bias current     /     Power-up and restart", .225),
            note(1, top+.375, f"0 to {dc:g} V in {rise:g} ns     |     2 us on, 4 us period", .15)]
    for i, pin_name in enumerate(layout["outputs"]):
        load = b["loads"][pin_name]
        node, (x, y) = pin_name, at(pin_name)
        source = i < len(layout["groups"]["source"])
        a = x+max(2.125, pitch(.125*len(node)+1))
        c = a+2.375
        suffix = str(i+1) if len(layout["outputs"]) > 1 else ""
        r, cap = load["ohm"], load["cap_fF"]
        if source:
            part("RL"+suffix, "res", a, y-.5, node, "gnd!", dict(r=f"{r/1000:g}k"))
        else:
            part("RL"+suffix, "res", a, y+.875, vdd, node, dict(r=f"{r/1000:g}k"))
            ops.append(draw_wire([(a, y+.875), (a, y+1.375)], vdd, (a, y+1.375)))
        part("CL"+suffix, "cap", c, y-.5, node, "gnd!", dict(c=f"{cap:g}f"))
        caption = a-.375 if source else a+.75
        ops += [draw_wire([(x, y), (c, y), (c, y-.5)], node, (x+.5, y)),
                draw_wire([(a, y), (a, y-.5 if source else y+.5)]),
                note(caption, y+.3125, f"{r/1000:g} kOhm to {vss if source else vdd}   /   {cap:g} fF", .15),
                note(caption, y+.625, f"I = V({node}) / R" if source else f"I = V({vdd}, {node}) / R", .15)]
    return ops, items


def bias_views(stage, layout):
    core(stage, layout)
    art, pins = interface(stage.ports, layout)
    return (art, pins, *fixture(stage.data["bench"], layout, pins))


def analysis_decks(plan, bench, native):
    """Use the physical ramp and loads for transient. Only the DC copies change sources."""
    native = native.lstrip("\r\n")
    g, nets, outs = plan["groups"], plan["nets"], plan["outputs"]
    rail, supply = nets["vdd"], bench["supply_v"]
    head = 'simulator lang=spectre\nglobal 0\ninclude "models.scs"\nsimulator lang=spectre\n'
    save = [rail, "VS:p"] + outs + ["XREF."+nets[k] for k in ("p_gate", "n_gate", "start") if nets.get(k)]
    if g.get("startup"):
        save += ["XREF."+key+":d" for key in g["startup"]]
    options = "\nopt options temp=27 reltol=1e-5 vabstol=1e-7 iabstol=1e-13\nsaveOptions options save=selected\n"
    observe = "save "+" ".join(save)
    ramp = head + native + options + observe + "\npower tran stop=6u maxstep=1n strobeperiod=1n strobeoutput=strobeonly\n"
    flat = re.sub(r"\\\r?\n\s*", " ", native)
    def replace_one(text, key, row):
        text, count = re.subn(r"(?m)^"+key+r" \(.*$", row, text)
        if count != 1:
            raise ValueError("Expected exactly one native fixture element "+key)
        return text
    fixed = replace_one(flat, "VS", f"VS ({rail} 0) vsource dc={supply:g} type=dc")
    op = ["XREF."+k+":"+param for group in ("n_reference", "degenerated", "load", "p_reference", "source", "sink")
          for k in g[group] for param in ("ids", "gm", "gds", "vgs", "vds", "vdsat")]
    drift = head + fixed + options + observe + "\nsave "+" ".join(op)+"\ndrift dc param=temp start=-20 stop=105 step=5\nbias dc\n"
    decks = {"restart": ramp, "drift": drift}
    for j, pin in enumerate(outs, 1):
        name = "RL"+(str(j) if len(outs) > 1 else "")
        one = replace_one(fixed, name, f"VTEST ({pin} 0) vsource dc=0 type=dc")
        decks[f"port{j}"] = (head + one + options + observe + " VTEST:p\n"
                            + f"load dc dev=VTEST param=dc start=0 stop={supply:g} lin=120\n")
    return decks


def measure(plan, bench, text):
    """Measure the two loaded plateaux. No current target or pass threshold is implied."""
    from spectre_psf import scalar_sweep
    from settling_diagnosis import settling_window
    rail = plan["nets"]["vdd"]
    outputs = plan["outputs"]
    starter = plan["groups"].get("startup")
    extra = ["XREF."+k+":d" for k in starter] if starter else []
    d = scalar_sweep(text, "time", [rail, "VS:p", *outputs, *extra])
    t, supply, rise = d["time"], bench["supply_v"], bench["rise_ns"]
    if len(t) != 6001 or any(abs(x-i*1e-9) > 1e-15 for i,x in enumerate(t)):
        raise ValueError("Expected both starts over 6 us on a 1 ns grid")
    for i,v in enumerate(d[rail]):
        phase = i % 4000
        level = max(0, min(phase/rise, 1, (2000+2*rise-phase)/rise))
        if abs(v-level*supply) > 1e-4:
            raise ValueError("Saved supply ramp differs from the native bench")

    def cycle(first):
        def mean(values):
            return sum(values[first+1700:first+1900])/200
        result = dict(power_W=-mean([u*i for u,i in zip(d[rail], d["VS:p"])]), outputs={})
        if extra:
            result.update(detector_A=-mean(d[extra[0]]), kick_terminal_A=mean(d[extra[-1]]))
        for j,pin in enumerate(outputs):
            r = bench["loads"][pin]["ohm"]
            source = j < len(plan["groups"]["source"])
            current = [(v if source else u-v)/r for v,u in zip(d[pin], d[rail])]
            final = mean(current)
            entry = None
            if final > 0:
                window = settling_window(t, current, final, .02*final, (first+rise)*1e-9,
                                         (first+1900)*1e-9, max_sample_interval=1.01e-9)
                entry = window["permanent_entry_s"]
            result["outputs"][pin] = dict(mean_A=final, peak_A=max(current[first:first+1901]),
                                           within_2pct_of_tail_s=entry)
        return result
    return dict(start=cycle(0), restart=cycle(4000))
