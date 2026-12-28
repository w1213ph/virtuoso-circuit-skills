"""Matched device placement and routing for the two-stage FDOTA."""

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from plan_mos import plan
from native_drawing import matched_value_note


# Device connectivity is independent of placement. This five-device input
# cell has a common PMOS control, not a diode-connected current mirror.
INPUT_BRANCHES = {
    "MINP": ("NMOS", ("XP", "INP", "TAIL", "VSS")),
    "MINN": ("NMOS", ("XN", "INN", "TAIL", "VSS")),
    "MTAIL": ("NMOS", ("TAIL", "BN", "VSS", "VSS")),
    "MLP": ("PMOS", ("XP", "PG", "VDD", "VDD")),
    "MLN": ("PMOS", ("XN", "PG", "VDD", "VDD")),
}


def rail(d, left, right, device_y, rail_y, port_y, net):
    center = (left + right) / 2
    d.wire((left, device_y), (left, rail_y), (center, rail_y), (right, rail_y), (right, device_y))
    d.port(net, center, port_y, "R90" if port_y > rail_y else "R270")
    d.wire((center, rail_y), (center, port_y))


def input_pair(d):
    topology = {"devices": [dict(instance=name, type=kind, terminals=dict(zip("DGSB", terms)))
                            for name, (kind, terms) in INPUT_BRANCHES.items()]}
    placement = plan(topology, ("INP", "INN"))
    nodes = placement["nets"]
    if any(INPUT_BRANCHES[m][0] != "NMOS" for m in placement["groups"]["input_pair"]):
        raise ValueError("The FDOTA requires an NMOS input pair")
    if (placement["topology"] != "common_gate_load" or nodes["load_gate"] != "PG"
            or nodes["control"] != "BN" or (nodes["supply"], nodes["load_supply"]) != ("VSS", "VDD")
            or nodes["internal"] != ["XP", "XN"] or nodes["common"] != "TAIL"):
        raise ValueError("The differential stage no longer matches the FDOTA interface")
    left, (tail,), right = placement["columns"]
    # Inputs face out, active loads face in. Keep PG and the shared tail on the same axis.
    for (sense, load), x, sign, edge in ((left, 3, -1, 1), (right, 7, 1, 9)):
        terms = INPUT_BRANCHES[sense][1]
        node, inp = terms[:2]
        d.mos(sense, "n", x, 2.75, sign, terms, "input", "input_pair")
        d.mos(load, "p", x, 4.75, -sign, INPUT_BRANCHES[load][1], "load")
        d.wire((x, 2.9375), (x, 3.75), (x, 4.5625))
        d.port(node, edge, 3.75, "R180" if sign < 0 else "R0")
        d.wire((x, 3.75), (edge, 3.75), net=node, label=(edge-sign*.625, 3.75))
        d.port(inp, edge, 2.75, "R0" if sign < 0 else "R180")
        d.wire((x+.25*sign, 2.75), (edge, 2.75), net=inp, label=(edge-sign*.625, 2.75))
    rail(d, 3, 7, 4.9375, 5.5, 6, "VDD")
    d.wire((3.25, 4.75), (5, 4.75), (6.75, 4.75))
    d.port("PG", 5, 4, "R90")
    d.wire((5, 4), (5, 4.75), net="PG", label=(5, 4.25))
    d.wire((3, 2.5625), (3, 2), (5, 2), (7, 2), (7, 2.5625), net="TAIL", label=(4, 2))
    d.mos(tail, "n", 5, 1.25, -1, INPUT_BRANCHES[tail][1], "tail")
    d.wire((5, 2), (5, 1.4375))
    d.port("BN", 3, 1.25, "R0")
    d.wire((3, 1.25), (4.75, 1.25), net="BN", label=(3.5, 1.25))
    d.port("VSS", 5, .5, "R270")
    d.wire((5, 1.0625), (5, .5))
    d.text(.875, 5.875, "Differential pair", .175)
    d.text(6.5, 5.875, "W/L in um", .125)


def output_pair(d):
    # Keep the two series Miller paths outside the gain devices, clear of the PCell text.
    for side, x, sign, edge in (("P", 4, -1, .75), ("N", 7.5, 1, 10.75)):
        node, out, z = "X" + side, "OUT" + side, "Z" + side
        d.mos("MO" + side, "p", x, 5.25, sign, (out, node, "VDD", "VDD"), "driver")
        d.mos("MS" + side, "n", x, 1.25, -sign, (out, "BN", "VSS", "VSS"), "sink")
        d.wire((x, 5.0625), (x, 2.125), (x, 1.4375))
        tap = x + sign * 1.5
        d.port(node, edge, 5.25, "R0" if sign < 0 else "R180")
        d.wire((edge, 5.25), (tap, 5.25), (x + .25*sign, 5.25), net=node, label=(edge-sign*.625, 5.25))
        dim = "{:g}u".format(d.sizes["plate_um"])
        d.device("CC" + side, d.pdk, "mim2", (tap, 4.5), "R0", {"PLUS": node, "MINUS": z},
                 dict(calculatedParam="Capacitance", w=dim, l=dim, m="1"), True)
        d.resistor("RZ" + side, (tap, 3.25), z, out, d.sizes["null_ohm"])
        d.wire((tap, 5.25), (tap, 4.5))
        d.wire((tap, 4.125), (tap, 3.25), net=z, label=(tap, 3.625))
        d.wire((tap, 2.875), (tap, 2.125))
        d.port(out, edge, 2.125, "R180" if sign < 0 else "R0")
        d.wire((edge, 2.125), (tap, 2.125), (x, 2.125), net=out, label=(edge-sign*.625, 2.125))
    d.wire((4.25, 1.25), (5.75, 1.25), (7.25, 1.25))
    d.port("BN", 5.75, 1.9375, "R270")
    d.wire((5.75, 1.9375), (5.75, 1.25), net="BN", label=(5.75, 1.5))
    rail(d, 4, 7.5, 5.4375, 6, 6.5, "VDD")
    rail(d, 4, 7.5, 1.0625, .5, 0, "VSS")
    d.text(.625, 6.375, "Miller compensation", .175)
    d.text(8.625, 6.375, "W/L in um", .125)
    plate = "{:g} um square".format(d.sizes["plate_um"])
    if d.sizes.get("legacy_measurement_notes"):
        d.text(4.5, 4, "CCP = CCN", .125)
        d.text(4.5, 3.6875, plate, .125)
        d.text(4.5, 3.125, "RZP = RZN", .125)
        d.text(4.5, 2.8125, "{:.3g} kOhm".format(d.sizes["null_ohm"]/1000), .125)
    else:
        mid = (4 + 7.5) / 2
        for y, caption in ((4.3125, "CCP = CCN"), (3.6875, plate), (3.125, "RZP = RZN")):
            d.text(mid, y, caption, .125, justify="lowerCenter")
        d.ops.append(matched_value_note(mid, 4, ("CCP", "CCN"), "c", 1e12, "pF"))
        d.ops.append(matched_value_note(mid, 2.8125, ("RZP", "RZN"), "r", .001, "kOhm"))


def detector(d):
    # Two matched pairs compare each output against the same reference. Only the
    # secondary load net RCG uses a labelled break across the PG collector.
    role = "cm_input" if "cm_input" in d.sizes else "input"
    for side, direction in (("P", -1), ("N", 1)):
        tail = "TC" + side
        center = 7 + direction * 3
        sense, ref = center + direction*1.5, center - direction*1.5
        d.mos("MDET"+side, "n", sense, 3, direction, ("PG", "OUT"+side, tail, "VSS"), role)
        d.mos("MCREF"+side, "n", ref, 3, -direction, ("RCG", "VCM", tail, "VSS"), role)
        edge = sense + 1.5*direction
        d.port("OUT"+side, edge, 3, "R0" if direction < 0 else "R180")
        d.wire((edge, 3), (sense+.25*direction, 3), net="OUT"+side, label=(edge-.625*direction, 3))
        d.wire((sense, 3.1875), (sense, 4.625))
        d.wire((ref, 3.1875), (ref, 3.875))
        d.wire((sense, 2.8125), (sense, 2.25), (center, 2.25), (ref, 2.25), (ref, 2.8125),
               net=tail, label=(center-.875, 2.25))
        d.mos("MCT"+side, "n", center, 1.375, -direction, (tail, "BN", "VSS", "VSS"), "reference", "cm_tails")
        d.wire((center, 2.25), (center, 1.5625))
    d.wire((5.75, 3), (7, 3), (8.25, 3))
    d.port("VCM", 7, 2.375, "R90")
    d.wire((7, 2.375), (7, 3), net="VCM", label=(7, 2.625))
    d.wire((4.25, 1.375), (7, 1.375), (9.75, 1.375))
    d.port("BN", 7, .8125, "R90")
    d.wire((7, .8125), (7, 1.375), net="BN", label=(7, 1))
    rail(d, 4, 10, 1.1875, .25, -.25, "VSS")
    bridge = d.sizes.get("cm_bridge_ohm")
    for x, name, drain, sign in ((4, "MCM", "PG", -1), (10, "MDMY", "RCG", 1)):
        gate = "RCG" if bridge else drain
        d.mos(name, "p", x, 6.25, -sign if bridge else sign, (drain, gate, "VDD", "VDD"), "load", "cm_loads")
        d.wire((x, 6.0625), (x, 5.5))
        if not bridge:
            d.wire((x+sign*.25, 6.25), (x+sign, 6.25), (x+sign, 5.5), (x, 5.5))
    rail(d, 4, 10, 6.4375, 7, 7.5, "VDD")
    if bridge:
        d.wire((4.25, 6.25), (7, 6.25), (9, 6.25), (9.75, 6.25))
        d.wire((9, 6.25), (9, 5.5), (10, 5.5))
        d.resistor("RREC", (7, 5.625), "RCG", "PG", bridge, label_x=7.875, width_um=1)
        d.wire((7, 6.25), (7, 5.625))
        d.wire((7, 5.25), (7, 4.625))
    d.wire((4, 5.5), (4, 4.625))
    d.wire((10, 5.5), (10, 5.125), net="RCG", label=(10, 5.125))
    d.wire((5.5, 3.875), (8.5, 3.875), net="RCG", label=(7, 3.875))
    d.port("PG", 13, 4.625, "R0")
    d.wire((2.5, 4.625), (4, 4.625), (11.5, 4.625), (13, 4.625), net="PG", label=(12, 4.625))
    d.text(.875, 7.375, "Common-mode detector", .175)
    d.text(10, 7.375, "W/L in um", .125)
