"""Editable reference follower and independent bench using the existing MOS stage primitives."""
import argparse
import json
import math
import re
from pathlib import Path
from stage_views import HERE, SHARED, SKILL, emit
from schematic import note, draw_wire, place, view_procedure
from buffer_views import follower

LIB, CORE, TB = "VREF18_DEMO", "VREF18_BUFFER", "TB_VREF18_BUFFER"


def circuit(nf=12, m=4, copies=1, cap_m=4, sink_fingers=12, pair_fingers=2, tail_fingers=3,
            bias_length=.36, sink_width=4, input_length=.36, load_fingers=3, cap_side=8,
            load_length=.36, output_width=192):
    for count in (nf, m, copies, cap_m, sink_fingers, pair_fingers, tail_fingers, load_fingers):
        if type(count) is not int or count <= 0:
            raise ValueError("finger, multiplier and bank counts must be positive integers")
    for size in (output_width, sink_width, bias_length, input_length, load_length, cap_side):
        if not math.isfinite(size) or size <= 0:
            raise ValueError("expected finite positive physical dimensions in micrometres")
    rows = []

    def add(name, kind, width, fingers, length, nodes, mult=1):
        rows.append(dict(instance=name, type=kind, total_width_um=width*fingers*mult,
                         length_um=length, fingers=fingers, multiplier=mult,
                         terminals=dict(zip("DGSB", nodes.split(), strict=True))))
    add("MBP", "PMOS", 2, 1, bias_length, "VB VB VDD VDD")
    add("MBN", "NMOS", 4, 1, .36, "VB VB VSS VSS")
    add("MT", "NMOS", 4, tail_fingers, .36, "TAIL VB VSS VSS")
    add("MIN", "NMOS", 4, pair_fingers, input_length, "DRV IN TAIL VSS")
    add("MFB", "NMOS", 4, pair_fingers, input_length, "MIR OUT TAIL VSS")
    add("MPL", "PMOS", 4, load_fingers, load_length, "DRV MIR VDD VDD")
    add("MPR", "PMOS", 4, load_fingers, load_length, "MIR MIR VDD VDD")
    for j in range(copies):
        add("MP"+str(j+1), "PMOS", output_width/(nf*m*copies), nf, .18, "OUT DRV VDD VDD", m)
    add("MSK", "NMOS", sink_width, sink_fingers, .36, "OUT VB VSS VSS")
    return dict(pins=["IN", "OUT", "VDD", "VSS"], devices=rows, compensation=dict(
        instance="CC", width_um=cap_side, length_um=cap_side, multiplier=cap_m))


def bench(pins):
    ops, devices = [], {}
    def unit(name, cell, x, y, net, attrs):
        place(ops, devices, name, "analogLib", cell, (x, y), "R0", dict(PLUS=net, MINUS="gnd!"), attrs)
        ground(name, x, y-.375)
    def ground(name, x, y):
        place(ops, devices, "G"+name, "analogLib", "gnd", (x, y-.625), "R0", {"gnd!": "gnd!"}, {})
        ops.append(draw_wire([(x, y), (x, y-.625)]))
    place(ops, devices, "XBUF", LIB, CORE, (4, 3), "R0", dict(IN="IN", OUT="OUT", VDD="VDD", VSS="gnd!"), {})
    def at(n):
        a, b = pins[n]["xy"]
        return 4+a, 3+b
    ground("B", *at("VSS"))
    unit("VIN", "vdc", 1.75, 4.5, "IN", dict(vdc="1.009"))
    unit("VDD0", "vdc", 3.5, 7.25, "VDD", dict(vdc="1.2"))
    unit("CL", "cap", 10.125, 4.5, "OUT", dict(c="2p"))
    ops += [draw_wire([(1.75, 4.5), at("IN")], "IN", (2.5, 4.5)),
            draw_wire([at("OUT"), (10.125, 4.5)], "OUT", (8.75, 4.5)),
            draw_wire([(3.5, 7.25), (5.5, 7.25), at("VDD")], "VDD", (4.5, 7.25)),
            note(1.25, 8.125, "Reference follower    /    DC and load test", .225),
            note(1.25, 5.375, "Setpoint   1.009 V", .15),
            note(8.625, 5.375, "REF pin   2 pF", .15),
            note(6.25, 7, "Supply   1.2 V", .15)]
    return devices, view_procedure("bufferBench", TB, "schematic", ops, LIB)


def sources(pdk, design):
    if design["pins"] != ["IN", "OUT", "VDD", "VSS"]:
        raise ValueError("The example bench uses IN, OUT, VDD, VSS in that order")
    p, methods = follower(design, pdk, LIB, CORE)
    devices, tb = bench(p["pins"])
    reader = (HERE/"effective.il").read_text().replace('outfile("effective.json")', f'outfile("{CORE}-cdf.json")')
    reader = reader.replace("@CDF_KEYS@", "if(equal(ii~>cellName \"mim2\") '(\"w\" \"l\" \"m\" \"c\") '(\"fw\" \"w\" \"l\" \"fingers\" \"m\"))")
    targets = [(CORE, "schematic"), (CORE, "symbol"), (TB, "schematic")]
    code = [(SHARED/"native_helpers.il").read_text(), SKILL, reader, *methods, tb]
    reads = [emit(LIB, n, v, n+"-"+v+"-geometry.json", True)[len(SKILL):] for n, v in targets]
    code.append(f'''procedure(liuBuild() let((lib dest)
        cmpCheckPDK("{pdk}")
        dest=strcat(getWorkingDir() "/{LIB}")
        when(ddGetObj("{LIB}") || isDir(dest) error("Choose a new directory"))
        lib=ddCreateLib("{LIB}" dest)
        unless(lib && equal(lib~>readPath dest) error("Cannot create library"))
        techBindTechFile(lib "{pdk}")
        bufferCore() bufferSymbol() bufferBench()
        {" ".join(reads)}
        stageReadEffective("{LIB}" "{CORE}" "{pdk}")
        printf("LIU_BUILD_OK\\n") t))
      unless(errset(liuBuild() t) exit(3))
      exit(0)''')
    return "\n".join(code)+"\n", targets, dict(cells={CORE: p}, bench=devices, design=design)


def verify(folder, expected):
    import stage_audit as a
    log = (folder/"build.log").read_text(encoding="utf-8", errors="replace")
    if "LIU_BUILD_OK" not in log or any("CMP_CHECK "+n+" (0 0)" not in log for n in (CORE, TB)):
        raise ValueError("Check native generation and Check & Save for both views")
    plan = expected["cells"][CORE]
    sch = a.saved(folder, CORE, "schematic", LIB)
    symbol = a.saved(folder, CORE, "symbol", LIB)
    parent = a.saved(folder, TB, "schematic", LIB)
    cdf = a.read_json(folder/(CORE+"-cdf.json"))
    a.check_view(sch, plan["ports"], plan["devices"], cdf, LIB)
    a.check_view(parent, {}, expected["bench"], library=LIB)
    a.same({t["name"]: t["xy"] for t in symbol["ports"]},
           {k: item["xy"] for k, item in plan["pins"].items()}, "symbol contacts")
    cells, calls = a.hierarchy(a.exported(folder, TB))
    _, flat = a.hierarchy(a.exported(folder, CORE))
    order, core = cells[CORE]
    a.same(flat, core, "standalone and parent SI")
    a.same(set(flat), set(plan["devices"]), "devices")
    a.same(set(calls), {"XBUF", "CL", "VIN", "VDD0"}, "testbench parts")
    a.same(calls["XBUF"], (["0" if n == "VSS" else n for n in order], CORE, {}), "parent nets")
    for name, net, model, key, value in [("VIN", "IN", "vsource", "dc", 1.009),
                                         ("VDD0", "VDD", "vsource", "dc", 1.2),
                                         ("CL", "OUT", "capacitor", "c", 2e-12)]:
        a.same(calls[name][:2], ([net, "0"], model), name)
        a.dimension(calls[name][2], key, value, name)
    gate = plates = cap = 0.
    for name, (nodes, model, props) in flat.items():
        part, effective = plan["devices"][name], cdf[name]
        mos = model in ("n18", "p18")
        pins = "DGSB" if mos else ("PLUS", "MINUS")
        a.same((nodes, model), ([part["terms"][t] for t in pins], part["cell"]), name)
        for param in ("w", "l", "m"):
            a.dimension(props, param, a.cdf_value(effective, param), name)
        area = 1e12*a.cdf_value(props, "w")*a.cdf_value(props, "l")*a.cdf_value(props, "m")
        if mos:
            a.dimension(props, "nf", a.cdf_value(effective, "fingers"), name)
            gate += area
        else:
            plates += area
            cap += 1e15*a.cdf_value(effective, "c")*a.cdf_value(props, "m")
    direct = {"XBUF": {n: v["side"] for n, v in plan["pins"].items()}}
    diagrams = {}
    for view, leads, symbols in ((sch, {}, []), (parent, direct, [symbol])):
        options = dict(symbols=symbols, clearance_dbu=15) if symbols else {}
        check = a.audit(view, leads, viewport=(2960, 1930), **options)
        diagrams[view["cell"]] = dict(segments=check["checked_segments"], issues=check["issues"],
                                      inspect=check["readability"]["inspect"])
    return dict(gate_um2=gate, plate_um2=plates, compensation_fF=cap, drawings=diagrams)


def loop_deck(netlist, design, temp=27):
    """Instrument only the follower's sense gate. Keep the output stage, Cc and load connected."""
    from buffer_views import branches
    groups, nets = branches(design["devices"], *design["pins"])
    sense = groups["input_pair"][1]
    pattern = r"(?m)^(\s*" + re.escape(sense) + r" \(\S+ )OUT( \S+ VSS\))"
    pattern_core = rf"(?ms)^subckt {CORE} .*?^ends {CORE}$"
    core, = re.findall(pattern_core, netlist)
    if re.search(r"\b(?:FB|PFB)\b", core) or not math.isfinite(temp):
        raise ValueError("Check probe names and temperature")
    tapped, count = re.subn(pattern, r"\g<1>FB\2", core)
    if count != 1:
        raise ValueError("Expected one feedback device at the sensed output")
    tapped = tapped.replace("ends "+CORE, "    PFB (OUT FB) iprobe\nends "+CORE)
    saves = " ".join(f"XBUF.{row['instance']}:{key}" for row in design["devices"]
                     for key in ["id", "gm", "gds", "vds", "vgs", "vdsat", "cgg", "cgd"])
    internal = " ".join("XBUF."+nets[k] for k in ("drive", "bias", "diode", "tail"))
    return netlist.replace(core, tapped)+f"""
IZ (0 OUT) isource dc=0 mag=1
opts options temp={temp} reltol=1e-5 vabstol=1e-7 iabstol=1e-13
saveOptions options save=selected
save VDD0:p IN OUT {internal} {saves}
bias dc
stb stb start=1 stop=40G dec=60 probe=XBUF.PFB
ac ac start=1 stop=40G dec=60
onoise (OUT 0) noise start=1k stop=10G dec=40
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="new draft directory")
    mode.add_argument("--verify", type=Path, help="directory with native exports and expected.json")
    parser.add_argument("--pdk", default="smic18mmrf")
    parser.add_argument("--cds-lib", type=Path, help="enable native build in a new --out directory")
    parser.add_argument("--virtuoso")
    parser.add_argument("--si")
    parser.add_argument("--analysis", type=Path, help="with --verify, write a new Spectre analysis body")
    args = parser.parse_args()
    from draw_stage import native_site, build_views
    site = native_site(args)
    if args.verify and site:
        parser.error("--cds-lib is only used with --out")
    if args.out:
        if args.analysis:
            parser.error("--analysis requires --verify")
        source, targets, expected = sources(args.pdk, circuit())
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out/"build.il").write_text(source, encoding="utf-8")
        (args.out/"expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
        if site:
            build_views(args.out.resolve(), args, site, LIB, (CORE, TB))
            print(json.dumps(verify(args.out, json.loads(json.dumps(expected))), indent=2))
        else:
            print(json.dumps(dict(draft=targets, native=False)))
    else:
        import stage_audit as audit
        data = json.loads((args.verify/"expected.json").read_text(encoding="utf-8"))
        source, _, rebuilt = sources(args.pdk, data["design"])
        audit.same(data, json.loads(json.dumps(rebuilt)), "draft and expected geometry")
        audit.same((args.verify/"build.il").read_text(encoding="utf-8"), source, "draft source")
        print(json.dumps(verify(args.verify, data), indent=2))
        if args.analysis:
            body = loop_deck(audit.exported(args.verify, TB), data["design"])
            with args.analysis.open("x", encoding="utf-8") as out:
                out.write(body)
