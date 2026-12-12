"""Draw the published comparator and its bench on the SMIC18 n18/p18 symbol grid."""

import json
import math
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "skills/paper-to-virtuoso/scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from plan_mos import plan


LIB = "CMP18_BENCH"
CORE = "CMP18_CMP_DYNAMIC"
TB = "TB_CMP18_CMP_DYNAMIC"
TOPOLOGY = json.loads((HERE / "topology.json").read_text(encoding="utf-8"))
PORTS = TOPOLOGY["ports"]


def q(value):
    return json.dumps(value)


def pt(x, y):
    return f"list({x:g} {y:g})"


def draw_wire(points, net=None, at=None, justification="lowerLeft"):
    path = "list(" + " ".join(pt(*p) for p in points) + ")"
    if net is None:
        return f"cmpWire({path} nil nil nil)"
    return f"cmpWire({path} {q(net)} {pt(*(at or points[0]))} {q(justification)})"


def note(x, y, text, size=0.14):
    return f'dbCreateLabel(cv list("text" "drawing") {pt(x, y)} {q(text)} "lowerLeft" "R0" "roman" {size})'


def pin(name, origin, orient, ports=PORTS):
    direction = ports[name]
    master = {"input": "ipin", "output": "opin", "inputOutput": "iopin"}[direction]
    return (f'schCreatePin(cv dbOpenCellViewByType("basic" {q(master)} "symbol" "" "r")'
            f' {q(name)} {q(direction)} nil {pt(*origin)} {q(orient)})')


def place(operations, instances, name, library, master, origin, orient, connections, parameters, use_cdf=False):
    operations.append(f'cmpInst({q(library)} {q(master)} {q(name)} {pt(*origin)} {q(orient)})')
    instances[name] = {
        "lib": library, "cell": master, "xy": origin, "orient": orient,
        "terms": connections, "parameters": parameters,
    }
    if use_cdf:
        pairs = " ".join(f"list({q(k)} {q(v)})" for k, v in parameters.items())
        operations.append(f"cmpSetParams(cv {q(name)} list({pairs}))")
    else:
        for key, value in parameters.items():
            operations.append(f'cmpProperty({q(name)} {q(key)} {q(value)})')


MOS_MASTERS = {"nominal": {"NMOS": "n18", "PMOS": "p18"},
               "statistical": {"NMOS": "n18_ckt", "PMOS": "p18_ckt"}}


WIDTH_GROUPS = plan(TOPOLOGY, ("INP", "INN"))["groups"]


def width_overrides(groups, roles=WIDTH_GROUPS):
    if not isinstance(groups, dict) or set(groups) - set(roles):
        raise ValueError("Specify candidate widths by symmetric device group: " + ", ".join(roles))
    widths = {}
    for group, width in groups.items():
        if isinstance(width, bool) or not isinstance(width, (int, float)) or not math.isfinite(width) or width <= 0:
            raise ValueError("Expected a finite positive total width in micrometres for " + group)
        widths.update(dict.fromkeys(roles[group], width))
    return widths


def core_schematic(variant, pdk, mos_family="nominal", candidate_widths_um=None):
    return draw_latch(TOPOLOGY, variant, pdk, mos_family, candidate_widths_um)


def draw_latch(topology, variant, pdk, mos_family="nominal", candidate_widths_um=None):
    """Stack each input with its actual drain path. The outer columns are precharge."""
    layout = plan(topology, ("INP", "INN"))
    groups, nets = layout["groups"], layout["nets"]
    if (layout["topology"] != "clocked_latch" or nets["outputs"] != ["OUTN", "OUTP"]
            or (nets["control"], nets["supply"], nets["load_supply"]) != ("CLK", "VSS", "VDD")
            or topology["ports"] != PORTS):
        raise ValueError("The comparator interface or decision polarity differs from the bench")
    ops, instances, placements = [], {}, {}
    overrides = {} if candidate_widths_um is None else candidate_widths_um
    widths = width_overrides(overrides, groups) if variant == "candidate" else {}
    devices = {d["instance"]: d for d in topology["devices"]}

    def caption(name):
        spec = devices[name]
        text = "{}  {:g}u".format(name, widths.get(name, spec["total_width_um"][variant]))
        if len(text) <= 15:
            return [text]
        # Keep the suffix and value intact. Break a long hierarchical name
        # only at a natural boundary, leaving the OA instance name unchanged.
        cuts = [i+1 for i, ch in enumerate(name) if ch == "_"] + [len(name)]
        cut = min(cuts, key=lambda i: max(i, len(text)-i))
        return [text[:cut], text[cut:].lstrip()]

    # Keep each row symmetric even if only one instance has a long name.
    # Allow one grid pitch per character plus space for the nearest pin.
    def span(*roles):
        return max(len(row) for role in roles for name in groups.get(role, ()) for row in caption(name)) * .125

    half = max(2.25, span("latch_p")+.625, len(nets["common"])*.125+.75,
               max(map(len, nets["internal"]))*.125+.75)
    outer = half + max(2.5, span("input_pair", "latch_n")+.875)
    edge = outer + max(1.5, span("output_reset", "internal_reset")+.125)
    center = max(7, edge+.75)
    tail, pair, reset, lower, upper = 1.125, 2.625, 4, 5.125, 7.625
    q_y, x_y, source_y, rail = 6.375, 3.5, 1.9375, 8.4375
    low_return, high_return = 5.8125, 6.9375

    def wire(*points, net=None, at=None, right=False):
        ops.append(draw_wire(points, net, at, "lowerRight" if right else "lowerLeft"))

    def mos(role, i, x, y, gate):
        name = groups[role][i]
        spec = devices[name]
        nf, mult = spec["fingers"], spec["multiplier"]
        width = widths.get(name, spec["total_width_um"][variant])
        props = {"l": "{:g}n".format(spec["length_um"]*1000),
                 "fw": "{:g}u".format(width/(nf*mult)), "fingers": str(nf), "m": str(mult)}
        master = MOS_MASTERS[mos_family][spec["type"]]
        placements[name] = []
        place(placements[name], instances, name, pdk, master, (x+gate*.25, y), "MY" if gate > 0 else "R0",
              spec["terminals"], props, use_cdf=True)
        body = (x-gate*.75, y)
        wire((x, y), body, net=spec["terminals"]["B"], at=body, right=gate > 0)
        # The PDK shows per-finger values. This is the total drawn width at generation.
        # The lower regenerative gate runs upward through the usual label area.
        label_side = -gate if role == "latch_n" else gate
        justify = "lowerRight" if label_side < 0 else "lowerLeft"
        for j, row in enumerate(reversed(caption(name))):
            ops.append('dbCreateLabel(cv list("text" "drawing") {} {} {} "R0" "roman" 0.1125)'.format(
                pt(x+label_side*.25, y+.375+j*.21875), q(row), q(justify)))

    for i, sign in enumerate((-1, 1)):
        x, pre = center + sign*half, center + sign*outer
        port, gate = center + sign*edge, x - sign*1.125
        inp, out, node = (nets[key][i] for key in ("inputs", "outputs", "internal"))
        mos("input_pair", i, x, pair, sign)
        mos("latch_n", i, x, lower, -sign)
        mos("latch_p", i, x, upper, -sign)
        mos("output_reset", i, pre, upper, sign)
        ops.append(pin(inp, (port, pair), "R0" if sign < 0 else "R180"))
        ops.append(pin(out, (port, q_y), "R180" if sign < 0 else "R0"))
        wire((port, pair), (x+sign*.25, pair), net=inp, at=(port-sign*.5, pair), right=sign > 0)
        wire((port, q_y), (pre, q_y), (x, q_y), net=out, at=(port-sign*.5, q_y), right=sign > 0)
        wire((x, pair+.1875), (x, lower-.1875), net=node, at=(x, 3.25), right=sign > 0)
        wire((x, lower+.1875), (x, upper-.1875))
        wire((pre, upper-.1875), (pre, q_y))
        wire((x, upper+.1875), (x, rail))
        if "internal_reset" in groups:
            mos("internal_reset", i, pre, reset, sign)
            wire((pre, reset-.1875), (pre, x_y), (x, x_y))
            wire((pre, reset+.1875), (pre, reset+.875), net="VDD", at=(pre, reset+.875))
        for y in ([upper, reset] if "internal_reset" in groups else [upper]):
            end = (pre+sign*.875, y)
            wire((pre+sign*.25, y), end, net="CLK", at=end, right=sign < 0)

        # Keep both feedback paths visible. Leave the two non-junction crossings
        # in the open, separated from the actual T junctions on each gate spine.
        wire((x-sign*.25, upper), (gate, upper), (gate, lower), (x-sign*.25, lower))
        y = high_return if sign < 0 else low_return
        wire((gate, y), (center-sign*half, y), net=nets["outputs"][1-i], at=(center-.25, y))

    mos("tail", 0, center, tail, -1)
    left, right = center-half, center+half
    wire((left, pair-.1875), (left, source_y), (right, source_y), (right, pair-.1875),
         net=nets["common"], at=(center+.375, source_y))
    wire((center, source_y), (center, tail+.1875))
    wire((center-outer, upper+.1875), (center-outer, rail), (center+outer, rail),
         (center+outer, upper+.1875))
    ops += [pin("VDD", (center, 9), "R90"), pin("VSS", (center, .4375), "R270"),
            pin("CLK", (center-2, tail), "R0")]
    wire((center, 9), (center, rail), net="VDD", at=(center, 8.625))
    wire((center, tail-.1875), (center, .4375), net="VSS", at=(center, .625))
    wire((center-2, tail), (center-.25, tail), net="CLK", at=(center-1.625, tail))
    lengths = {d["length_um"] for d in devices.values()}
    legend = "Total W    L = {:g}n".format(1000*next(iter(lengths))) if len(lengths) == 1 else "Total MOS width"
    ops += [note(center-edge, 8.875, "Clocked comparator", .175),
            note(center+2, 8.875, legend, .125),
            note(center-.75, 3.1875, "Input pair", .125),
            note(center-edge, 1.25, "CLK low", .15),
            note(center-edge, .875, "Precharge high", .125),
            note(center+2.5, 1.25, "CLK high", .15),
            note(center+2.5, .875, "INP > INN  ->  OUTP high", .125)]
    # Keep the original SI instance order for repeatable mismatch experiments.
    ordered = [line for names in groups.values() for name in names for line in placements[name]]
    return ordered + ops, instances


ANCHORS = {"INP": (0, 1.875), "INN": (0, .625), "OUTP": (3.25, 1.875),
           "OUTN": (3.25, .625), "CLK": (.875, 0), "VDD": (1.625, 2.5), "VSS": (1.75, 0)}


def symbol():
    ops = []
    def line(points):
        ops.append('dbCreateLine(cv list("device" "drawing") list(' + " ".join(pt(*p) for p in points) + "))")
    def label(x, y, value, role="logical label", kind="normalLabel", size=0.1, justify="centerCenter"):
        ops.append(f'schCreateSymbolLabel(cv {pt(x, y)} {q(role)} {q(value)} {q(justify)} "R0" "roman" {size} {q(kind)})')
    # A clock notch and two straight, level outputs distinguish a dynamic
    # comparator from a continuous amplifier. The seven OA anchors stay fixed.
    for points in [
        [(.5625, .1875), (.5625, 2.3125), (2.625, 1.875), (2.625, .625),
         (.5625, .1875)],
        [(.70625, .21875), (.875, .46875), (1.04375, .2875)],
        [ANCHORS["INP"], (.5625, 1.875)], [ANCHORS["INN"], (.5625, .625)],
        [(2.625, 1.875), ANCHORS["OUTP"]], [(2.625, .625), ANCHORS["OUTN"]],
        [ANCHORS["CLK"], (.875, .25625)], [ANCHORS["VDD"], (1.625, 2.0875)],
        [ANCHORS["VSS"], (1.75, .4375)],
    ]:
        line(points)
    for x in (.8125, 2.375):
        for y in (1.8125, .6875):
            line([(x-.075, y), (x+.075, y)])
        line([(x, 1.7375), (x, 1.8875)])
    label(1.575, 1.25, "CMP", size=.1875)
    for name, (x, y) in ANCHORS.items():
        p1, p2 = pt(x - 0.0125, y - 0.0125), pt(x + 0.0125, y + 0.0125)
        ops.append(f'cmpSymbolPin({q(name)} {q(PORTS[name])} list({p1} {p2}))')
    # Center side labels over their own leads. Keep both output pin names
    # inside the pin span and leave the supply riser clear of the instance name.
    for name in ("INP", "INN", "OUTP", "OUTN"):
        x, y = ANCHORS[name]
        edge = .5625 if x == 0 else 2.625
        label((x+edge)/2, y+.15, name, role="pin name")
    for x, y, name in [(1.125, .1375, "CLK"), (1.39, 2.3, "VDD"), (2, .1375, "VSS")]:
        label(x, y, name, role="pin name")
    label(2.125, 2.625, "[@instanceName]", role="instance label", kind="NLPLabel", size=.1125, justify="lowerLeft")
    ops.append('dbCreateRect(cv list("instance" "drawing") list(0:0 3.25:2.5))')
    names = "list(" + " ".join(q(port) for port in PORTS) + ")"
    ops.append(f'dbReplaceProp(cv "portOrder" "ILList" {names})')
    ops.append(f'unless(schSymbolToPinList("{LIB}" "{CORE}" "symbol") error("Symbol pin list failed"))')
    ops.append(f'unless(equal(schGetPinOrder(cv) {names}) error("Effective pin order differs"))')
    return ops


def testbench():
    ops, instances = [], {}

    def component(name, master, xy, pins, parameters, orientation="R0"):
        place(ops, instances, name, "analogLib", master, xy, orientation, pins, parameters)

    # Derive the bench from the symbol, including both input and output lanes.
    x0, y0 = 5, 3

    def anchor(name):
        x, y = ANCHORS[name]
        return x+x0, y+y0

    dut = {p: "gnd!" if p == "VSS" else p for p in PORTS}
    place(ops, instances, "XDUT", LIB, CORE, (x0, y0), "R0", dut, {})
    grounds = []
    for suffix, polarity in (("P", "+"), ("N", "-")):
        vin, out, source = "IN"+suffix, "OUT"+suffix, "SRC_"+suffix
        y, tap = anchor(vin)[1], anchor(out)[1]
        component("VIN_"+suffix, "vdc", (1, y), {"PLUS": source, "MINUS": "gnd!"},
                  {"vdc": "VCM"+polarity+"VDIFF/2"})
        component("RS_"+suffix, "res", (2.75, y), {"PLUS": source, "MINUS": vin}, {"r": "RSRC"}, "R90")
        component("CL_"+suffix, "cap", (10.625, tap), {"PLUS": out, "MINUS": "gnd!"}, {"c": "CLVAL"})
        ops += [draw_wire([(1, y), (2.75, y)], source, (1.75, y)),
                draw_wire([(3.125, y), anchor(vin)], vin, (3.875, y)),
                draw_wire([anchor(out), (10.625, tap)], out, (9.125, tap))]
        grounds += [((1, y-.375), (1, y-.6875)), ((10.625, tap-.375), (10.625, tap-.6875))]

    component("VSUP", "vpulse", (3.625, 6.625), {"PLUS": "VDD", "MINUS": "gnd!"},
              {"v1": "0", "v2": "VDDVAL", "td": "0", "tr": "TRSUP", "tf": "100p",
               "pw": "1u", "per": "2u"})
    component("VCLK", "vpulse", (3.625, 1.625), {"PLUS": "CLK", "MINUS": "gnd!"},
              {"v1": "0", "v2": "VDDVAL", "td": "8n", "tr": "100p", "tf": "100p",
               "pw": "4n", "per": "10n"})
    supply, clock, vss = anchor("VDD"), anchor("CLK"), anchor("VSS")
    ops += [draw_wire([(3.625, 6.625), (3.625, 7.125), (supply[0], 7.125), supply], "VDD", (5, 7.125)),
            draw_wire([clock, (clock[0], 2.125), (3.625, 2.125), (3.625, 1.625)], "CLK", (4.625, 2.125))]
    grounds += [((3.625, 6.25), (3.625, 5.9375)), ((3.625, 1.25), (3.625, .875)),
                (vss, (vss[0], 2.25))]
    for i, (start, end) in enumerate(grounds):
        component("VGND{}".format(i+1), "gnd", end, {"gnd!": "gnd!"}, {})
        ops.append(draw_wire([start, end]))
    ops += [note(.75, 7.125, "Transient test", .175),
            note(.75, 6.5, "Ramp to VDDVAL", .125), note(.75, 6.1875, "Rise time TRSUP", .125),
            note(.75, 5.4375, "VCM +/- VDIFF/2", .125),
            note(8.375, 5.4375, "CLVAL per output", .125),
            note(.75, 1.75, "100 MHz clock", .15),
            note(.75, 1.3125, "Low    precharge", .125), note(.75, 1, "High   evaluate", .125),
            note(7.875, 1.875, "Decision", .15),
            note(7.875, 1.4375, "VDIFF > 0   OUTP high", .125),
            note(7.875, 1.125, "VDIFF < 0   OUTN high", .125),
            note(7.875, 6.875, "Delay from CLK at 50%", .1375),
            note(7.875, 6.5, "Hold high >= 0.8 VDD", .125),
            note(7.875, 6.1875, "and low <= 0.2 VDD", .125)]
    return ops, instances


def view_procedure(name, cell, view, ops, library=LIB):
    view_type = "schematicSymbol" if view == "symbol" else "schematic"
    lines = [
        f"procedure({name}() let((cv result)",
        f'when(ddGetObj("{library}" "{cell}" "{view}") error("View already exists"))',
        f'cv=dbOpenCellViewByType("{library}" "{cell}" "{view}" "{view_type}" "w")',
        'unless(cv && cv~>DBUPerUU==160 error("This drawing requires 160 DBU/UU"))',
        *ops,
    ]
    if view == "schematic":
        lines.extend([
            'result=schCheck(cv)',
            f'printf("CMP_CHECK {cell} %L\\n" result)',
            'unless(equal(result list(0 0)) error("Review Check & Save errors or warnings"))',
        ])
    lines.extend([
        'unless(dbSave(cv) error("Cannot save cell view"))',
        'dbClose(cv)',
        f'cv=dbOpenCellViewByType("{library}" "{cell}" "{view}" "" "r")',
        f'cmpReadView(cv "{cell}-{view}.json")',
        'dbClose(cv) t))',
    ])
    return "\n".join(lines)


def write_build(stage, variant, pdk, mos_family="nominal", candidate_widths_um=None):
    core_ops, core = core_schematic(variant, pdk, mos_family, candidate_widths_um)
    tb_ops, tb = testbench()
    text = "\n".join([
        (HERE / "native_helpers.il").read_text(encoding="utf-8"),
        view_procedure("cmpCore", CORE, "schematic", core_ops),
        view_procedure("cmpSymbol", CORE, "symbol", symbol()),
        view_procedure("cmpBench", TB, "schematic", tb_ops),
        f"""procedure(cmpBuild() let((lib dest)
          cmpCheckPDK({q(pdk)})
          dest=strcat(getWorkingDir() "/{LIB}")
          when(ddGetObj("{LIB}") || isDir(dest) error("Benchmark library name already exists"))
          lib=ddCreateLib("{LIB}" dest)
          unless(lib && equal(lib~>readPath dest) error("Cannot create isolated comparator library"))
          techBindTechFile(lib {q(pdk)})
          cmpCore() cmpSymbol() cmpBench()
          printf("CMP_BUILD_OK\\n")
          t))
        unless(errset(cmpBuild() t) exit(3))
        exit(0)""",
    ])
    (stage / "build.il").write_text(text + "\n", encoding="utf-8")
    return {CORE: {"ports": PORTS, "instances": core}, TB: {"ports": {}, "instances": tb}}
