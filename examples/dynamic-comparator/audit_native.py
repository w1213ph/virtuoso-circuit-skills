"""Verify native OA readback, SI device parameters and the seven parent pin leads."""

import math
import re

from schematic import CORE, TB, PORTS, TOPOLOGY, MOS_MASTERS, ANCHORS
from native_si import outward_leads as _outward_leads, spice_number, parameters, by_name, saved_values


OUTWARD = {"INP": (-1, 0), "INN": (-1, 0), "OUTP": (1, 0), "OUTN": (1, 0),
           "VDD": (0, 1), "CLK": (0, -1), "VSS": (0, -1)}


def check_family(netlist, family):
    models = {d["instance"]: MOS_MASTERS[family][d["type"]] for d in TOPOLOGY["devices"]}
    actual = re.findall(r"(?m)^\s*(M\w+)\s+\([^)\n]+\)\s+(\w+)", netlist)
    if len(actual) != len(models) or dict(actual) != models:
        raise ValueError("Saved comparator MOS masters differ from the configured mos_family")


def outward_leads(shapes, instance, directions=OUTWARD):
    return _outward_leads(shapes, instance, directions)


def check_interface(symbol, dut):
    """The published bench uses an unrotated DUT. Check both ends of this contract."""
    if dut["orient"] != "R0":
        raise ValueError("Unexpected comparator transform")
    pins = {p["name"]: (p["direction"], p["xy"]) for p in symbol["ports"]}
    if len(pins) != len(symbol["ports"]) or pins != {p: (PORTS[p], list(xy)) for p, xy in ANCHORS.items()}:
        raise ValueError("Saved comparator symbol directions or anchors differ")
    x, y = dut["xy"]
    actual = {term["name"]: term["xy"] for term in dut["terms"]}
    if len(actual) != len(dut["terms"]) or actual != {p: [x+dx, y+dy] for p, (dx, dy) in ANCHORS.items()}:
        raise ValueError("Saved parent anchors differ from the comparator symbol")


def audit(expected, views, netlist, pdk):
    # Isolate the comparator before interpreting instance names in its parent.
    body = re.sub(r"\\\r?\n\s*", " ", netlist)
    start = re.search(r"(?m)^subckt " + CORE + r"\s+([^\n]+)\n", body)
    end = re.search(r"(?m)^ends " + CORE + r"\s*$", body)
    if not start or not end or end.start() <= start.end():
        raise ValueError("Cannot find the native comparator definition")
    subckt = body[start.end():end.start()]
    pin_order = start[1].split()
    parent = re.search(r"(?m)^XDUT\s+\(([^)]+)\)\s+" + CORE + r"\s*$", body[end.end():])
    if (len(pin_order) != len(PORTS) or set(pin_order) != set(PORTS) or not parent
            or parent[1].split() != ["0" if n == "VSS" else n for n in pin_order]):
        raise ValueError("SI top-level DUT terminal order or connections differ")
    report = {"mos_terminals": 0, "gate_area_um2": 0.0, "si_pin_order": pin_order}
    model_lines = {}
    for cell, definition in expected.items():
        view = views[(cell, "schematic")]
        ports = {p["name"]: (p["direction"], p["net"]) for p in by_name(view["ports"]).values()}
        if ports != {k: (direction, k) for k, direction in definition["ports"].items()}:
            raise ValueError(cell + " saved schematic port mismatch")
        instances = by_name([i for i in view["instances"] if i["lib"] != "basic"])
        if instances.keys() != definition["instances"].keys():
            raise ValueError(cell + " saved instance list mismatch")
        for name, actual in instances.items():
            planned = definition["instances"][name]
            terms = {t["name"]: t["net"] for t in by_name(actual["terms"]).values()}
            if (terms != planned["terms"] or actual["cell"] != planned["cell"]
                    or actual["lib"] != planned["lib"]):
                raise ValueError(cell + "/" + name + " saved terminals or master differ")
            props = saved_values(actual)
            sizes = planned["parameters"]
            if actual["lib"] != pdk:
                if any(props.get(key) != val for key, val in sizes.items()):
                    raise ValueError(name + " saved bench parameters differ")
                continue
            line = re.search(r"(?m)^\s*" + re.escape(name) + r"\s+\(([^)]+)\)\s+(\w+) (.+)$", subckt)
            if not line or line[1].split() != [terms[k] for k in "DGSB"] or line[2] != actual["cell"]:
                raise ValueError(name + " SI MOS model or connections differ")
            values = parameters(line[3])
            fw, nf, mult = spice_number(sizes["fw"]), int(sizes["fingers"]), int(sizes["m"])
            length = spice_number(sizes["l"])
            statistical = actual["cell"] in ("n18_ckt", "p18_ckt")
            if statistical and ("mismod" not in values or spice_number(values["mismod"]) != 1):
                raise ValueError(name + " native statistical device has mismatch disabled")
            multiplier_key = "mr" if statistical else "m"
            for key, value in {"w": fw * nf, "l": length, "nf": nf, multiplier_key: mult}.items():
                if key not in values or not math.isclose(spice_number(values[key]), value, rel_tol=1e-9):
                    raise ValueError(name + " SI geometry differs for " + key)
            if "fw" in props and not math.isclose(spice_number(props["fw"]), fw, rel_tol=1e-9):
                raise ValueError(name + " saved finger width differs")
            model_lines[name] = line[2] + " " + line[3]
            report["mos_terminals"] += len(terms)
            report["gate_area_um2"] += length * fw * nf * mult * 1e12
        if cell == TB:
            check_interface(views[(CORE, "symbol")], instances["XDUT"])
            report["parent_leads"] = outward_leads(view["shapes"], instances["XDUT"])
    report["gate_area_um2"] = round(report["gate_area_um2"], 9)
    return report, model_lines
