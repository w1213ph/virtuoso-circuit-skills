"""Export one SI cell and read the scalar Spectre subset used by the native fixtures.

This is a structural reader for generated views. It does not evaluate design
variables or compare arbitrary simulator decks.
"""
import math
import re

from audit_electrical import properties
from spectre_backend import execute
from symbol_spacing import by_name


def netlist(folder, site, cell, library):
    target = folder / cell
    target.mkdir()
    (target / ".cdsinit").write_text("; Isolated SI export\n", encoding="utf-8")
    (target / "si.env").write_text(
        f'simLibName="{library}"\nsimCellName="{cell}"\nsimViewName="schematic"\nsimSimulator="spectre"\n'
        'simNotIncremental=nil\nsimReNetlistAll=t\nsimViewList=list("spectre" "veriloga" "schematic")\n'
        'simStopList=list("spectre" "veriloga")\nsimNetlistHier=t\n', encoding="utf-8")
    execute([site["si"], "-batch", "-cdslib", folder / "cds.lib", "-command", "nl"], target, "si.stdout", 180)


def saved_values(instance):
    """Reject duplicate typed OA properties before discarding their types."""
    if not isinstance(instance.get("props"), list):
        raise ValueError("Expected typed native properties")
    return {name: pair[1] for name, pair in properties(instance, instance["name"]).items()}


def outward_leads(shapes, instance, directions):
    leads = {}
    terms = by_name(instance["terms"])
    if terms.keys() != directions.keys():
        raise ValueError("Incomplete parent port readback")
    for term in terms.values():
        origin = term["xy"]
        ends = []
        for shape in shapes:
            points = shape.get("points") or []
            if shape["net"] != term["net"]:
                continue
            for a, b in zip(points, points[1:]):
                if a == origin:
                    ends.append(b)
                elif b == origin:
                    ends.append(a)
        axis = directions[term["name"]]
        if tuple(axis) not in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            raise ValueError("Expected a cardinal pin direction")
        if len(origin) != 2 or not ends or any(
            len(end) != 2 or
            not all((b == a if sign == 0 else (b - a) * sign > 0)
                    for a, b, sign in zip(origin, end, axis)) for end in ends
        ):
            raise ValueError("Invalid parent wire at " + term["name"])
        leads[term["name"]] = {"anchor": origin, "first_endpoints": ends}
    return leads


_SCALE = {"": 1, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6,
          "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}


def spice_number(token):
    """Parse a finite scalar dimension in native Spectre notation."""
    text = str(token)
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    match = re.fullmatch(r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)([a-zA-Z]*)", text)
    if not match or match[2] not in _SCALE:
        raise ValueError("Unexpected SI dimension " + str(token))
    value = float(match[1]) * _SCALE[match[2]]
    if not math.isfinite(value):
        raise ValueError("Non-finite SI dimension " + str(token))
    return value


def cdf_value(props, key):
    return spice_number(props[key])


def parameters(text):
    """Keep assignments unambiguous. Refuse stray tokens and duplicate keys."""
    result = {}
    for token in text.split():
        match = re.fullmatch(r"(\w+)=(\([^()=\s]+\)|[^()=\s]+)", token)
        if not match or match[1] in result:
            raise ValueError("Unexpected or duplicated SI parameter: " + token)
        result[match[1]] = match[2]
    return result


def exported(folder, cell):
    target = folder / cell
    if not re.search(r"(?m)^End netlisting ", (target / "si.stdout").read_text(encoding="utf-8", errors="replace")):
        raise ValueError("SI did not complete for " + cell)
    text = (target / "netlist").read_text(encoding="utf-8")
    return re.sub(r"\\\r?\n\s*", " ", text)


def cards(body, *, defaults=None):
    result = {}
    for line in body.splitlines():
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        if line.lstrip().startswith("parameters "):
            # PCell wrappers declare scalar defaults. They only drop out of
            # the returned topology when every call explicitly overrides them.
            if defaults is None or defaults or result:
                raise ValueError("Unsupported parameter declaration: " + line)
            defaults.update(parameters(line.strip().split(None, 1)[1]))
            for value in defaults.values():
                spice_number(value)
            continue
        match = re.fullmatch(r"\s*(\w+)\s+\(([^)\n]*)\)\s+(\w+)\s*(.*?)\s*", line)
        if not match or match[1] in result:
            raise ValueError("Unexpected or duplicated native instance: " + line)
        pairs = parameters(match[4])
        result[match[1]] = (match[2].split(), match[3], pairs)
    return result


def hierarchy(text):
    defs, defaults = {}, {}
    pattern = re.compile(r"(?ms)^subckt (\w+) ([^\n]+)\n(.*?)^ends \1[ \t]*$")
    for m in pattern.finditer(text):
        if m[1] in defs:
            raise ValueError("Duplicated subcircuit " + m[1])
        pins = m[2].split()
        if len(pins) != len(set(pins)):
            raise ValueError("Duplicated formal terminal in " + m[1])
        defaults[m[1]] = {}
        defs[m[1]] = (pins, cards(m[3], defaults=defaults[m[1]]))
    parent = cards(pattern.sub("", text))
    for group in [parent] + [instances for _, instances in defs.values()]:
        for name, (_, model, params) in group.items():
            for key in defaults.get(model, ()):
                if key not in params:
                    raise ValueError("Unresolved SI default for " + name + "." + key)
                spice_number(params[key])
    return defs, parent


def cell_counts(defs, parent, cells):
    """Count reachable occurrences of named design cells in hierarchy() output.

    Pass every design cell, leaving process wrappers opaque. Count each
    definition's devices once per occurrence, with leaf m/fingers separate.
    """
    from collections import Counter
    cells = set(cells)
    if cells - defs.keys():
        raise ValueError("Unknown design cell")
    cache = {}
    def visit(group, stack):
        counts = Counter()
        for nets, model, params in group.values():
            if model not in cells:
                continue
            if model in stack or len(nets) != len(defs[model][0]):
                raise ValueError("Recursive cell or wrong port count for " + model)
            if params:
                raise ValueError("Parameterized blocks need explicit expansion: " + model)
            if model not in cache:
                cache[model] = visit(defs[model][1], stack | {model})
            counts[model] += 1
            counts.update(cache[model])
        return counts
    return dict(visit(parent, set()))


def terminal_current(defs, parent, instance, terminal, *, expected_net):
    """Map a named subcircuit terminal to a numbered Spectre PSF current.

    Resolve the path in actual SI order. Check the connected net in the
    immediate parent. Keep save-by-name and read-by-index distinct.
    """
    group = parent
    for part in instance.split("."):
        if part not in group or group[part][1] not in defs:
            raise ValueError("Expected a path through native subcircuits")
        nets, master, _ = group[part]
        pins, group = defs[master]
        if len(nets) != len(pins) or len(pins) != len(set(pins)):
            raise ValueError("Inconsistent subcircuit pin list")
    if terminal not in pins or nets[pins.index(terminal)] != expected_net:
        raise ValueError("Check the terminal and its local net")
    return "{}:{}".format(instance, pins.index(terminal)+1)

def pulse_at(group, positive, negative):
    """Find one oriented, literal Spectre pulse by terminals, in CDF spelling."""
    sources = [(name, p) for name, (nets, model, p) in group.items()
               if model == "vsource" and list(nets) == [positive, negative]]
    if positive == negative or len(sources) != 1 or sources[0][1].get("type") != "pulse":
        raise ValueError("Expected one pulse on the ordered terminal pair")
    name, params = sources[0]
    fields = dict(v1="val0", v2="val1", td="delay", tr="rise", tf="fall", pw="width", per="period")
    if not set(fields.values()) <= params.keys():
        raise ValueError("Need explicit levels, timing and period")
    props = {k:params[v] for k,v in fields.items()}
    t = {k:spice_number(v) for k,v in props.items()}
    if (min(t["td"], t["tr"], t["tf"]) < 0 or t["pw"] <= 0
            or t["tr"] + t["pw"] + t["tf"] > t["per"] * (1 + 1e-12)):
        raise ValueError("Invalid or overlapping pulse timing")
    return name, props
