"""Place a direct PMOS regulator around the actual ports of its error amplifier."""
import re

from stage_views import LIB, CORE, REG, Stage, finish_symbol, identifier, number, pitch
from native_drawing import draw_wire, note, pin, place, pt, q, view_procedure


def value(owner, kind, x, y, size=.1375, align="centerLeft"):
    return f'vcsCreateCaption(cv {q(owner)} {q(kind)} {pt(x, y)} {q(align)} {size:g})'


def regulator_plan(data, amp):
    """Find the return node and compensator by their endpoints, without name hints."""
    if amp["topology"] != "mirror_load" or amp["n_input"] or "reference" not in amp["groups"]:
        raise ValueError("This PMOS pass stage uses a PMOS input pair with a mirrored bias")
    top = data["regulator"]
    if not isinstance(top, dict) or set(top) != {"ports", "devices"} or not isinstance(top["devices"], list):
        raise ValueError("Supply regulator ports and devices")
    vin, vss = amp["vdd"], amp["vss"]
    drive, bias = amp["outputs"][0], amp["controls"][0]
    # The pass transistor inverts. Increasing FB must raise its gate voltage.
    fb = amp["nets"]["noninverting"]
    ref, = [s for s in amp["signals"] if s != fb]
    by_name = {}
    for row in top["devices"]:
        if not isinstance(row, dict) or not {"instance", "type", "terminals"} <= row.keys():
            raise ValueError("Each regulator device needs instance, type and terminals")
        name, kind, nets = identifier(row["instance"]), row["type"], row["terminals"]
        if name in by_name or kind not in ("rhrpo", "PMOS", "mim2"):
            raise ValueError("Check regulator device "+name)
        by_name[name] = row
        if not isinstance(nets, dict) or set(nets) != (set("DGSB") if kind == "PMOS" else {"PLUS", "MINUS"}):
            raise ValueError("Check terminals at "+name)
        for n in nets.values():
            identifier(n)
        dims = {"rhrpo": ("ohm", "width_um", "segments"), "mim2": ("width_um", "length_um", "multiplier"),
                "PMOS": ("total_width_um", "length_um", "fingers", "multiplier")}[kind]
        if set(row) != {"instance", "type", "terminals", *dims}:
            raise ValueError("Check device fields at "+name)
        for k in dims:
            number(row[k], name+"/"+k, positive=True)
            if k in ("fingers", "multiplier", "segments") and type(row[k]) != int:
                raise ValueError("Expected integer "+k)
    def take(kind, *ends):
        matches = [k for k, row in by_name.items() if row["type"] == kind and
                   (not ends or set(row["terminals"].values()) == set(ends))]
        if len(matches) != 1:
            raise ValueError("Expected one "+kind+" for "+" ".join(ends))
        name, = matches
        return name, by_name.pop(name)["terminals"]

    power, terminals = take("PMOS")
    out = terminals["D"]
    if terminals != dict(D=out, G=drive, S=vin, B=vin):
        raise ValueError("Check pass gate, source and bulk")
    if top["ports"] != {vin: "inputOutput", vss: "inputOutput", ref: "input", out: "output"}:
        raise ValueError("Check the external reference and regulated output")
    roles = dict(pass_device=power, output=out, reference=ref, feedback=fb, drive=drive,
                 bias=take("rhrpo", bias, vss)[0], upper=take("rhrpo", out, fb)[0],
                 lower=take("rhrpo", fb, vss)[0])
    nets = [*data["ports"], out]
    if by_name:
        cap, plates = take("mim2")
        roles["capacitor"] = cap
        nodes = set(plates.values())
        if nodes != {drive, out}:
            if len(nodes) != 2 or out not in nodes:
                raise ValueError("Expected compensation between pass gate and output")
            mid, = nodes-{out}
            nets.append(mid)
            roles.update(series=take("rhrpo", drive, mid)[0], midpoint=mid)
    names = [row["instance"] for row in top["devices"]]+["XEA"]
    if by_name or len(set(k.lower() for k in nets+names)) != len(nets+names):
        raise ValueError("Unassigned device or aliased LDO name")
    b = data.get("bench")
    base = {"supply_V", "reference_V", "load_nF", "esr_ohm"}
    current, resistance = base|{"load_uA"}, base|{"load_ohm"}
    pulse = {"step_uA", "delay_us", "edge_us", "hold_us", "period_us"}
    startup = {"rise_us", "reference_delay_us", "hold_us", "period_us"}
    if not isinstance(b, dict) or set(b) not in (current, resistance, current|pulse, resistance|startup):
        raise ValueError("Use load_uA for a current step or load_ohm for startup, with complete timing fields")
    for k, value in b.items():
        number(value, k, positive=True)
    if b["reference_V"] >= b["supply_V"]:
        raise ValueError("Reference must be below supply")
    if "step_uA" in b and b["period_us"] <= b["hold_us"]+2*b["edge_us"]:
        raise ValueError("Allow both load transitions within a period")
    if "rise_us" in b and (b["period_us"] <= b["hold_us"]+2*b["rise_us"] or
                           b["reference_delay_us"] >= b["hold_us"]):
        raise ValueError("Check the reference ramp and supply interval")
    return roles


def analysis_decks(plan, bench, native):
    """Use the checked parent SI export. Only the loop copy gets a series probe."""
    if "regulator" not in plan:
        raise ValueError("LDO decks require a verified regulator and its bench")
    r = plan["regulator"]
    fb = r["feedback"]
    header = ('simulator lang=spectre\nglobal 0\ninclude "models.scs"\nsimulator lang=spectre\n'
              'opt options temp=27 reltol=1e-5 vabstol=1e-7 iabstol=1e-13\n')
    nets = [plan["vdd"], r["reference"], r["output"], "XDUT."+r["drive"], "XDUT."+fb, "VSUP:p"]
    def deck(text, analysis, ops=()):
        return header+text+"\nsaveOptions options save=selected\nsave "+" ".join([*nets, *ops])+"\n"+analysis+"\n"

    decks = {}
    if "rise_us" not in bench:
        ops = ["XDUT."+r["pass_device"]+":"+k for k in ("id", "vgs", "vds", "vdsat", "gm")]
        decks["dc"] = deck(native, "dc dc", ops)
        # The error amp uses the same nets as its pins. No assumption about SI pin order.
        names = set(re.findall(r"\w+", native.lower()))
        node, probe = "RET_PROBE", "PSENSE"
        while node.lower() in names or probe.lower() in names:
            node, probe = node+"_X", probe+"_X"
        match, = re.finditer(r"(?m)^([ \t]*XEA\s*\()([^)]+)(\)\s*"+CORE+r"\b)", native)
        inputs, count = re.subn(r"\b"+re.escape(fb)+r"\b", node, match[2])
        if count != 1:
            raise ValueError("Cannot isolate the error amplifier feedback input")
        tapped = (native[:match.start(2)]+inputs+match[3]+"\n    "+probe+" ("+fb+" "+node+") iprobe"
                  +native[match.end():])
        decks["stb"] = deck(tapped, "stb stb start=1 stop=1G dec=60 probe=XDUT."+probe)
    if "step_uA" in bench or "rise_us" in bench:
        end = (bench["delay_us"]+2*bench["edge_us"]+bench["hold_us"] if "step_uA" in bench
               else bench["reference_delay_us"]+bench["rise_us"])
        decks["tran"] = deck(native, f"tran tran stop={max(360, end+100):.12g}u maxstep=10n "
                             "strobeperiod=50n strobeoutput=strobeonly errpreset=conservative")
    return decks


def regulator_symbol(plan):
    """Power path above the sample return, with one minus and one plus input."""
    reg = plan["regulator"]
    ref, out = reg["reference"], reg["output"]
    vin, vss = plan["vdd"], plan["vss"]
    left = max(.875, pitch(len(ref)*.125+.375))
    width = left+3.875+max(.875, pitch(len(out)*.125+.375))
    ops, pins = [], {}

    def line(*points):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(
            " ".join(pt(*p) for p in points)))

    def text(x, y, value, role="pin name"):
        ops.append('schCreateSymbolLabel(cv {} {} {} "centerCenter" "R0" "roman" .125 "normalLabel")'
                   .format(pt(x, y), q(role), q(value)))

    right, power = left+3.875, left+2.875
    line((left, .625), (left, 3.125), (right, 3.125), (right, .625), (left, .625))
    for key, anchor, end, side, caption in (
            (ref, (0, 2.125), (left, 2.125), "left", (left/2, 2.3125)),
            (out, (width, 1.75), (right, 1.75), "right", ((right+width)/2, 1.9375)),
            (vin, (power, 3.75), (power, 3.125), "up", (power-.25-.0625*len(vin), 3.4375)),
            (vss, (power, 0), (power, .625), "down", (power-.25-.0625*len(vss), .3125))):
        pins[key] = dict(xy=list(anchor), side=side)
        line(anchor, end)
        text(*caption, key)
    text(left+.5625, 2.8125, "LDO", "logical label")
    x = left+1
    line((left+.25, 2.125), (x, 2.125))
    line((x, 1.3125), (x, 2.5), (x+1.125, 1.9375), (x, 1.3125))
    for y in (2.125, 1.6875):
        line((x+.125, y), (x+.3125, y))
    line((x+.21875, 1.59375), (x+.21875, 1.78125))
    line((x+1.125, 1.9375), (power-.5, 1.9375), (power-.5, 2.25), (power-.4375, 2.25))
    ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
        pt(power-.4375, 2.15625), pt(power-.25, 2.34375)))
    line((power-.25, 2), (power-.25, 2.5))
    line((power-.125, 2), (power-.125, 2.5))
    line((power, 2.9375), (power, 2.5), (power-.125, 2.5))
    line((power-.125, 2), (power, 2), (power, 1.75), (right-.25, 1.75))
    line((power, 1.75), (power, 1.0625), (x+1.25, 1.0625))
    line((x+1.25, .9375), (x+1.25, 1.1875), (x+.5, 1.1875), (x+.5, .9375), (x+1.25, .9375))
    line((x+.5, 1.0625), (x-.375, 1.0625), (x-.375, 1.6875), (x, 1.6875))
    ports = {vin: "inputOutput", vss: "inputOutput", ref: "input", out: "output"}
    return finish_symbol(ops, pins, ports, width, REG, 3.75)


def regulator(data, layout, pins, pdk):
    roles = layout["regulator"]
    ref, out, fb, gate = (roles[k] for k in ("reference", "output", "feedback", "drive"))
    vin, vss = layout["vdd"], layout["vss"]
    bias, = layout["controls"]
    top = data["regulator"]
    sheet = Stage(top, dict(topology="regulator", groups={}, nets={}, n_input=True), pdk)
    ops, items = sheet.ops, sheet.items
    sheet.compact = True
    return_gap = max(2.25, pitch(.125*(len(roles["bias"])+10)+.625))
    x0 = return_gap+max(1.25, pitch(.125*max(len(ref), len(fb))+.875))
    y0 = 3.5
    def anchor(k):
        x, y = pins[k]["xy"]
        return x0+x, y0+y
    def wire(*points, net=None, at=None):
        ops.append(draw_wire(points, net, at))
    def port(k, x, y, orient):
        ops.append(pin(k, (x, y), orient, top["ports"]))
    def passive(key, x, y, upper):
        name = roles[key]
        row = sheet.rows[name]
        nets = row["terminals"]
        plus = nets["PLUS"] == upper
        kind = row["type"]
        if kind == "rhrpo":
            params = dict(segments=row["segments"], connection="Series", calculatedParam="Length", m="1",
                          segW="{:.12g}u".format(row["width_um"]), r="{:.12g}".format(row["ohm"]))
        else:
            params = dict(calculatedParam="Capacitance", w="{:.12g}u".format(row["width_um"]),
                          l="{:.12g}u".format(row["length_um"]), m=str(row["multiplier"]))
        place(ops, items, name, pdk, kind, (x, y if plus else y-.375), "R0" if plus else "MX",
              nets, params, use_cdf=True)
        left = key == "bias"
        ops.append(value(name, "strip" if kind == "rhrpo" else "plate",
                         x+(-.375 if left else .875), y-.1875, .125, "centerRight" if left else "centerLeft"))

    place(ops, items, "XEA", LIB, CORE, (x0, y0), "R0", {k:k for k in pins}, {})
    gx, gy = anchor(gate)
    tap = gx+max(1.5, pitch(.125*len(gate)+.875))
    power = roles["pass_device"]
    span = [len(roles[k]) for k in ("series", "capacitor") if k in roles]
    xp = tap+max(3, sheet.margin([power])+.5, pitch(.125*max(span, default=0)+2.625))
    xd = xp+max(2, pitch(.125*len(vin)+1.25))
    end = xd+max(2, pitch(.125*len(out)+1))
    sheet.mos(power, xp, gy-4, -1)
    wire(anchor(gate), (xp-.25, gy), net=gate, at=(gx+.375, gy))
    vx = anchor(vin)[0]
    supply = pitch((vx+xp)/2)
    port(vin, supply, 8.125, "R270")
    wire(anchor(vin), (vx, 7.5), (xp, 7.5), (xp, gy+.1875))
    wire((supply, 8.125), (supply, 7.5), net=vin, at=(supply, 7.6875))
    port(ref, .5, anchor(ref)[1], "R0")
    wire((.5, anchor(ref)[1]), anchor(ref), net=ref, at=(1.125, anchor(ref)[1]))
    port(out, end, 4, "R0")
    wire((xp, gy-.1875), (xp, 4), (end, 4), net=out, at=(xd+.5, 4))
    bx, sx = anchor(bias)[0], anchor(vss)[0]
    passive("bias", bx, 2.5, bias)
    wire(anchor(bias), (bx, 2.5), net=bias, at=(bx, 2.875))
    wire((bx, 2.125), (bx, 1.5), (sx, 1.5), anchor(vss), net=vss, at=(sx, 1.875))
    wire((xd, 4), (xd, 1.5))
    if "capacitor" in roles:
        if "series" in roles:
            passive("series", tap, 3.9375, gate)
            wire((tap, gy), (tap, 3.9375))
            wire((tap, 3.5625), (tap, 2.9375), net=roles["midpoint"], at=(tap, 3.125))
        else:
            wire((tap, gy), (tap, 2.9375))
        passive("capacitor", tap, 2.9375, roles.get("midpoint", gate))
        wire((tap, 2.5625), (tap, 2), (xd, 2))
    passive("upper", xd, 1.5, out)
    passive("lower", xd, -.1875, fb)
    wire((xd, 1.125), (xd, -.1875))
    wire((xd, .5), (x0-return_gap, .5), (x0-return_gap, anchor(fb)[1]), anchor(fb),
         net=fb, at=(xd-1.5, .5))
    port(vss, xd, -1.375, "R90")
    wire((xd, -.5625), (xd, -1.375), net=vss, at=(xd, -1.125))
    ops.extend([note(.5, 7.875, "Error amplifier", .1875),
                note(xp+.625, 7.375, "PMOS pass", .1875),
                value(power, "bank", xp+.625, 6.875),
                note(xp+.625, 6.4375, "Total W/L in um", .125),
                note(xd-2.375, -.4375, "Feedback", .15)])
    if "capacitor" in roles:
        ops.append(note(tap-2.625, 3.9375, "Compensation", .1375))
    artwork, reg_pins = regulator_symbol(layout)
    bench, parts = regulator_bench(layout, reg_pins, data["bench"])
    return (dict(devices=items, ports=top["ports"], pins=reg_pins),
            [view_procedure("regCore", REG, "schematic", ops, LIB),
             view_procedure("regSymbol", REG, "symbol", artwork, LIB)], bench, parts)


def regulator_bench(layout, pins, b):
    """Place the load and ESR on different physical branches of the output."""
    ref, out = (layout["regulator"][k] for k in ("reference", "output"))
    vin, vss = layout["vdd"], layout["vss"]
    ops, items = [], {}
    ground = "gnd!"
    x0, y0 = 4.125, 3.25
    def anchor(key):
        x, y = pins[key]["xy"]
        return x+x0, y+y0
    def device(name, kind, xy, pos, neg, **props):
        place(ops, items, name, "analogLib", kind, xy, "R0", dict(PLUS=pos, MINUS=neg), props)
    def gnd(name, x, y):
        place(ops, items, "GND"+name, "analogLib", "gnd", (x, y-.5), "R0", {"gnd!":ground}, {})
        ops.append(draw_wire([(x, y), (x, y-.5)]))
    place(ops, items, "XDUT", LIB, REG, (x0, y0), "R0",
          {vin: vin, ref: ref, vss: ground, out: out}, {})
    gnd("D", *anchor(vss))
    for key, name, level, y in ((vin, "VSUP", b["supply_V"], 7.375),
                                (ref, "VREFSRC", b["reference_V"], anchor(ref)[1])):
        if "rise_us" in b:
            delay = "0" if key == vin else "{reference_delay_us:.12g}u".format(**b)
            rise = "{rise_us:.12g}u".format(**b)
            device(name, "vpulse", (1, y), key, ground, vdc="0", v1="0", v2="{:.12g}".format(level),
                   td=delay, tr=rise, tf=rise, pw="{hold_us:.12g}u".format(**b), per="{period_us:.12g}u".format(**b))
            ops.extend([value(name, "ramp", 1.625, y-.25, .15), value(name, "timing", 1.625, y-.6875, .125)])
        else:
            device(name, "vdc", (1, y), key, ground, vdc="{:.12g}".format(level))
            ops.append(value(name, "voltage", 1.625, y-.25, .15))
        gnd(name, 1, y-.375)
        route = [(1, y), (1, 8.25), (anchor(vin)[0], 8.25)] if key == vin else [(1, y)]
        ops.append(draw_wire(route+[anchor(key)], key, (2.375, route[-1][1])))
    ox, oy = anchor(out)
    load_x = ox+max(2, pitch(.125*len(out)+1.25))
    cap_x = load_x+2.625
    ops.append(draw_wire([(ox, oy), (cap_x, oy), (cap_x, 4.125)], out, (ox+.5, oy)))
    internal = "CLOAD"
    while internal.lower() in {k.lower() for k in pins}:
        internal += "_X"
    device("RESR", "res", (cap_x, 4.125), out, internal, r="{:.12g}".format(b["esr_ohm"]))
    device("CEXT", "cap", (cap_x, 2.625), internal, ground, c="{:.12g}n".format(b["load_nF"]))
    ops.append(draw_wire([(cap_x, 3.75), (cap_x, 2.625)], internal, (cap_x, 3.125)))
    gnd("C", cap_x, 2.25)
    current = "{:.12g}u".format(b["load_uA"]) if "load_uA" in b else None
    if "step_uA" in b:
        edge = "{:.12g}u".format(b["edge_us"])
        device("ILOAD", "ipulse", (load_x, 3.375), out, ground, idc=current, i1=current,
               i2="{step_uA:.12g}u".format(**b), td="{delay_us:.12g}u".format(**b), tr=edge, tf=edge,
               pw="{hold_us:.12g}u".format(**b), per="{period_us:.12g}u".format(**b))
        ops.extend([note(.625, 2.75, "Load step", .1875), value("ILOAD", "step", .625, 2.25),
                    value("ILOAD", "edges", .625, 1.8125), value("ILOAD", "period", .625, 1.375)])
    elif "load_ohm" in b:
        # A current sink at zero supply would pull VOUT below ground through
        # the feedback ladder before either voltage source starts rising.
        device("RLOAD", "res", (load_x, 3.375), out, ground, r="{load_ohm:.12g}".format(**b))
        ops.append(value("RLOAD", "strip", load_x-1, 1.625))
        if "rise_us" in b:
            ops.extend([note(.625, 2.75, "Startup", .1875),
                        value("VSUP", "period", .625, 2.25)])
    else:
        device("ILOAD", "idc", (load_x, 3.375), out, ground, idc=current)
        ops.append(value("ILOAD", "dc", load_x-.9375, 1.625))
    ops.append(draw_wire([(load_x, oy), (load_x, 3.375)]))
    gnd("I", load_x, 3)
    ops.extend([note(ox+.5, 7.8125, "Read V("+out+")", .1875),
                value("CEXT", "external", ox+.5, 7.25), value("RESR", "esr", ox+.5, 6.8125),
                note(load_x-.5, 5.5, "Load", .15), note(cap_x-.5, 5.5, "ESR + C", .15)])
    return ops, items
