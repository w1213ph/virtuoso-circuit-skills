"""A real feedback cell and an optional closed-loop bench for the folded OTA."""
import sys

from stage_views import LIB, TAP, HERE, finish_symbol, label
from schematic import draw_wire, note, pin, place, pt, q, view_procedure

sys.path.insert(0, str(HERE.parent / "smic18-ota-sizing"))
from ota_views import Drawing


PORTS = dict(VS="input", REF="input", SEL="input", FB="output",
             VDD="inputOutput", VSS="inputOutput")


def tap_symbol():
    """Read from the output on the right back to the summing node on the left."""
    pins, ops = {}, []

    def line(*points):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(
            " ".join(pt(*point) for point in points)))

    def text(x, y, msg, role="pin name"):
        ops.append('schCreateSymbolLabel(cv {} {} {} "centerCenter" "R0" "roman" 0.1125 "normalLabel")'
                   .format(pt(x, y), q(role), q(msg)))

    line((.75, .5), (4.25, .5), (4.25, 2.25), (.75, 2.25), (.75, .5))
    for name, start, end, axis, mark in (
            ("FB", (0, 1.375), (.75, 1.375), "left", (.375, 1.5625)),
            ("VS", (5, 1.375), (4.25, 1.375), "right", (4.625, 1.5625)),
            ("VDD", (2.5, 2.75), (2.5, 2.25), "up", (2.875, 2.5)),
            ("VSS", (2.5, 0), (2.5, .5), "down", (2.875, .25)),
            ("SEL", (1, 0), (1, .5), "down", (1.375, .25)),
            ("REF", (4, 0), (4, .5), "down", (4.375, .25))):
        pins[name] = dict(xy=list(start), side=axis)
        line(start, end)
        text(*mark, name)
    # Keep the master independent of SEL. The bench marks the selected row.
    line((1, 1.375), (1.3125, 1.375))
    line((1.3125, 1), (1.3125, 1.75))
    for y, ratio in ((1.75, "1/2"), (1, "1/4")):
        line((1.3125, y), (1.8125, y+.25))
        ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
            pt(1.9375, y-.0625), pt(2.0625, y+.0625)))
        line((2.0625, y), (2.4375, y))
        text(2.875, y, ratio, "logical label")
    line((3.3125, 1.75), (3.5625, 1.75), (3.5625, 1), (3.3125, 1))
    line((3.5625, 1.375), (4, 1.375))
    return finish_symbol(ops, pins, PORTS, 5, TAP, 2.75)


def divider(pdk, resistance):
    d = Drawing(TAP, pdk, dict(length_um=.35, n=2, p=4))
    for name, x, y, orient in (("VS", 13, 10.5, "R270"), ("REF", 13, .125, "R90"),
                               ("SEL", .5, 4.5, "R0"), ("FB", 5, 4.5, "R180"),
                               ("VDD", 2.5, 7.5, "R270"), ("VSS", 2.5, 1.5, "R90")):
        d.ops.append(pin(name, (x, y), orient, PORTS))
    # Four equal resistors. Only the OTA gate loads the selected tap.
    nodes = ["VS", "T3", "T2", "T1", "REF"]
    start = 10.5
    for i, y in enumerate((9.75, 8.625, 4.6875, .9375)):
        d.resistor("R"+str(i+1), (13, y), nodes[i], nodes[i+1], resistance, label_x=13.875, width_um=1)
        if i < 2:
            d.wire((13, start), (13, y), net=nodes[i], label=(13, y+.25))
        else:
            d.wire((13, start), (13, y))
        start = y-.375
    d.wire((13, start), (13, .125), net="REF", label=(13, .25))

    def mos(name, kind, x, y, side, upper, gate, lower):
        terminals = (upper, gate, lower, "VSS") if kind == "n" else (lower, gate, upper, "VDD")
        d.mos(name, kind, x, y, side, terminals, kind, caption_size=None)
        d.ops.append(label(x+side*.25, y+.375, name, "lowerRight" if side < 0 else "lowerLeft", .125))

    mos("MPB", "p", 2.5, 6, -1, "VDD", "SEL", "SELB")
    mos("MNB", "n", 2.5, 3, -1, "SELB", "SEL", "VSS")
    d.wire((2.5, 7.5), (2.5, 6.1875), net="VDD", label=(2.5, 6.75))
    d.wire((2.5, 2.8125), (2.5, 1.5), net="VSS", label=(2.5, 2))
    d.wire((2.25, 3), (1.5, 3), (1.5, 6), (2.25, 6))
    d.wire((.5, 4.5), (1.5, 4.5), net="SEL", label=(.875, 4.5))
    d.wire((2.5, 5.8125), (2.5, 3.1875))
    d.wire((2.5, 4.5), (3.75, 4.5), net="SELB", label=(3, 4.5))
    for y, row, high, low, enable, inverse in (
            (6, "2", "T2", "FB", "SELB", "SEL"), (3, "4", "FB", "T1", "SEL", "SELB")):
        for kind, x, side, gate in (("n", 7, -1, enable), ("p", 10, 1, inverse)):
            mos("M"+kind.upper()+row, kind, x, y, side, high, gate, low)
            d.wire((x+side*.25, y), (x+side*1.625, y), net=gate, label=(x+side*1.375, y),
                   justify="lowerLeft" if side < 0 else "lowerRight")
    for x in (7, 10):
        d.wire((x, 7.5), (x, 6.1875))
        d.wire((x, 5.8125), (x, 3.1875))
        d.wire((x, 2.8125), (x, 1.5))
    for y, node in ((7.5, "T2"), (1.5, "T1")):
        d.wire((7, y), (13, y), net=node, label=(11.375, y))
    # Two explicit T-junctions. An uninterrupted crossing can leave the
    # NMOS pair floating even after a clean schematic check.
    d.wire((7, 5), (10, 5))
    d.wire((5, 4.5), (7, 4.5), net="FB", label=(5.875, 4.5))
    d.text(.5, 9.5, "Select", .1875)
    d.text(.5, 8.875, "SELB = NOT SEL", .1375)
    d.text(5.25, 9.5, "Feedback taps", .1875)
    d.text(5.25, 8.875, "SEL = 0    T2    1/2", .1375)
    d.text(5.25, 8.5, "SEL = 1    T1    1/4", .1375)
    artwork, pins = tap_symbol()
    return (dict(devices=d.instances, ports=PORTS, pins=pins),
            [view_procedure("tapCore", TAP, "schematic", d.ops, LIB),
             view_procedure("tapSymbol", TAP, "symbol", artwork, LIB)])


def close_loop(ops, items, tap, anchor, unique, device, ground, layout, b, x0):
    ret = layout["signals"][1]
    out = layout["outputs"][0]
    x, y = anchor(out)
    left = x0-.875
    x0 = (x0+x-5)/2
    y0 = -2.75

    def port(key):
        u, v = tap["pins"][key]["xy"]
        return x0+u, y0+v

    terms = dict(VDD=layout["vdd"], VSS="gnd!", VS=out, FB=ret, REF="REF", SEL="SEL")
    place(ops, items, unique("XTAP"), LIB, TAP, (x0, y0), "R0", terms, {})
    right = x+1.25
    ops.append(draw_wire([(right, y), (right, port("VS")[1]), port("VS")]))
    ops.append(draw_wire([port("FB"), (left, port("FB")[1]), (left, anchor(ret)[1]), anchor(ret)],
                         ret, (left, .375), "lowerRight"))
    u, v = port("VDD")
    ops.append(draw_wire([(u, v), (u, v+.625)], layout["vdd"], (u, v+.5)))
    ground("T", port("VSS"), .625)
    for key, voltage in (("SEL", b["select"]*b["supply_V"]), ("REF", b["reference_V"])):
        u, v = port(key)
        device("V"+key, "vdc", (u, v-1), key, "gnd!", vdc="{:.12g}".format(voltage))
        ops.append(draw_wire([(u, v), (u, v-1)], key, (u, v-.625)))
        ground(key, (u, v-1.375))
        ops.append(label(u, v-2.125, "{:g} mV".format(1000*voltage), "centerCenter", .125))
    ops.extend([note(.875, 3.375, "Input around REF", .1375),
                note(.875, 3, "dVin = {:g} mV".format(1000*(b["input_V"]-b["reference_V"])), .1375),
                note(.625, -.875, "SEL   Tap   Ideal", .1375),
                note(.625, -1.375, " 0    T2     2x", .1375),
                note(.625, -1.75, " 1    T1     4x", .1375),
                note(.375, -1.375-b["select"]*.375, ">", .1375),
                note(x+1.875, 3.5, "Measure dVout", .15),
                note(x+1.875, 3.0625, "V("+out+") - V(REF)", .125),
                note(x+1.875, -.875, "Divider", .15),
                note(x+1.875, -1.375, "4 x {:g} kOhm".format(b["tap_kohm"]), .1375)])
