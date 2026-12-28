"""Virtuoso drawing primitives. Supply the destination library and actual port table."""
import argparse
import json
import math
from pathlib import Path


def q(value):
    return json.dumps(value)


def pt(x, y):
    return f"list({x:g} {y:g})"


def commutator_phases(arms, left, right):
    """Name the straight and crossed phases of a two-lane transmission gate.

    Each arm is (end1, end2, active high, active low). Supply each side in
    visual order. Pass only verified complementary switches. This recovers
    connectivity, not clock timing or body bias.
    """
    if (len(left) != 2 or len(right) != 2 or len(set(left) | set(right)) != 4
            or not all(left) or not all(right)):
        raise ValueError("Expected two distinct ordered ports on each side")
    by_phase = {}
    for x, y, gate, inverse in arms:
        if x in right:
            x, y = y, x
        if (x not in left or y not in right or not gate or not inverse
                or {gate, inverse}.intersection(left) or {gate, inverse}.intersection(right)):
            raise ValueError("Each switch must span the two sides with independent controls")
        by_phase.setdefault((gate, inverse), []).append((left.index(x), right.index(y)))
    if len(by_phase) != 2 or len({c for pair in by_phase for c in pair}) != 4:
        raise ValueError("Expected two distinct complementary control pairs")
    paths = {}
    for (gate, inverse), pairs in by_phase.items():
        if sorted(pairs) == [(0, 0), (1, 1)]:
            paths["straight"] = gate
        elif sorted(pairs) == [(0, 1), (1, 0)]:
            paths["crossed"] = gate
    if len(paths) != 2:
        raise ValueError("Need one straight and one crossed one-to-one connection")
    return paths

def draw_wire(points, net=None, at=None, justification="lowerLeft"):
    path = "list(" + " ".join(pt(*p) for p in points) + ")"
    if net is None:
        return f"cmpWire({path} nil nil nil)"
    return f"cmpWire({path} {q(net)} {pt(*(at or points[0]))} {q(justification)})"


def note(x, y, text, size=0.14, *, justify="lowerLeft"):
    return f'dbCreateLabel(cv list("text" "drawing") {pt(x, y)} {q(text)} {q(justify)} "R0" "roman" {size})'


def pulse_timing(props, *, show_fall=True):
    """Caption the first pulse from CDF delay, rise and high time in SI units."""
    from native_si import spice_number
    delay, rise = (spice_number(props[key]) for key in ("td", "tr"))
    if delay < 0 or rise < 0:
        raise ValueError("Expected nonnegative pulse delay and rise time")
    if not show_fall:
        return f"{delay*1e6:g} us delay   {rise*1e9:g} ns rise"
    width = spice_number(props["pw"])
    fall = spice_number(props["tf"])
    if width <= 0 or fall < 0:
        raise ValueError("Invalid pulse width or fall time")
    timing = f"{delay*1e6:g} / {(delay+rise+width)*1e6:g} us"
    if rise == fall:
        return timing + f"   {rise*1e9:g} ns edges"
    return timing + f"   {rise*1e9:g} / {fall*1e9:g} ns rise/fall"


def sampling_notes(props, read_s):
    """Two captions for an active-high, linear pulse and delayed hold read.

    Use the 50% crossings of the command. Real gate skew and the held
    waveform still need to be measured, including the next acquisition.
    """
    from native_si import spice_number
    rise, width, fall, period = (spice_number(props[k]) for k in ("tr","pw","tf","per"))
    high = width + (rise + fall) / 2
    if (min(rise, fall) < 0 or width <= 0 or rise+width+fall > period*(1+1e-12)
            or not math.isfinite(read_s) or not fall/2 < read_s < period-high-rise/2):
        raise ValueError("Read after the falling ramp and before the next rising ramp")
    return (f"Track {high*1e9:g} / {period*1e9:g} ns",
            f"Read +{read_s*1e9:g} ns after 50% fall")


def pulse_levels(props):
    """Describe numeric vpulse levels in mV, keeping the direction of each step."""
    from native_si import spice_number
    low, high = (spice_number(props[k])*1e3 for k in ("v1", "v2"))
    if low == high:
        return f"{low:g} V" if low == 0 else f"{low:g} mV"
    if high > 0 and low == -high:
        return f"+/-{high:g} mV"
    return f"{low:g} to {high:g} mV"


def matched_value_note(x, y, pair, field, scale, unit, size=.14, *, prefix=""):
    """Label the effective value once after both PDK callbacks, for a matched pair."""
    first, second = pair
    if first == second or not math.isfinite(scale) or scale <= 0:
        raise ValueError("Expected distinct devices and a positive unit scale")
    label = f'sprintf(nil "%.5g %s" car(values)*{scale:g} {q(unit)})'
    if prefix:
        label = f'strcat({q(prefix)} " " {label})'
    # This is a build-time snapshot. Never silently label unlike devices as equal.
    return "\n".join([
        "let((values param v)",
        f" values=foreach(mapcar name list({q(first)} {q(second)})",
        f"  param=cdfFindParamByName(cdfGetInstCDF(dbFindAnyInstByName(cv name)) {q(field)})",
        '  unless(param error("Missing CDF value for %s" name))',
        "  v=param~>value",
        "  if(numberp(v) v cdfParseFloatString(v)))",
        ' unless(numberp(car(values)) && car(values)>0 && equal(car(values) cadr(values))',
        '  error("Check paired values for %s and %s" ' + q(first) + ' ' + q(second) + '))',
        f' dbCreateLabel(cv list("text" "drawing") {pt(x, y)}',
        f'  {label} "lowerCenter" "R0" "roman" {size}))',
    ])


def pin(name, origin, orient, ports):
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


def view_procedure(name, cell, view, ops, library, *, dbu=160):
    if type(dbu) is not int or dbu<=0:
        raise ValueError("Expected positive DBU per user unit")
    if view not in ("symbol", "schematic"):
        raise ValueError("Only schematic and symbol views are supported")
    view_type = "schematicSymbol" if view == "symbol" else "schematic"
    lines = [
        f"procedure({name}() let((cv result)",
        f'when(ddGetObj("{library}" "{cell}" "{view}") error("View already exists"))',
        f'cv=dbOpenCellViewByType("{library}" "{cell}" "{view}" "{view_type}" "w")',
        f'unless(cv && cv~>DBUPerUU=={dbu} error("This drawing requires {dbu} DBU/UU"))',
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


def runtime(masters=None):
    """Load shared IL. Older checkouts stored it beside the comparator."""
    source = Path(__file__).resolve()
    asset = source.parents[1]/"assets/native_helpers.il"
    if not asset.is_file():
        asset = source.parents[3]/"examples/dynamic-comparator/native_helpers.il"
    text = asset.read_text(encoding="utf-8")
    if masters is None:
        return text
    common, marker, _ = text.partition("procedure(cmpCheckPDK(")
    if not marker:
        raise ValueError("Unknown drawing runtime")
    return common + master_check(masters)


def master_check(masters):
    """Generate a read-only symbol/anchor/CDF check for one explicitly named library."""
    if not isinstance(masters, dict) or not masters:
        raise ValueError("Expected library/cell master definitions")
    libraries = set()
    blocks = []
    for name, spec in masters.items():
        if not isinstance(name, str) or name.count("/") != 1 or not isinstance(spec, dict):
            raise ValueError("Use library/cell and a master definition")
        lib, cell = name.split("/")
        libraries.add(lib)
        terms, anchors = spec.get("terminals"), spec.get("anchors")
        fields, dbu = spec.get("cdf"), spec.get("dbu")
        if (spec.get("type") not in ("PMOS", "NMOS")
                or any(not isinstance(x,dict) or set(x)!=set("DGSB") for x in (terms,anchors))
                or not isinstance(fields,list) or not fields or type(dbu) is not int or dbu<=0):
            raise ValueError("Specify MOS type, DGSB terminals and anchors, CDF fields and DBU")
        if (any(not isinstance(n,str) or not n.strip() or not n.isprintable()
                for n in [lib,cell,*terms.values(),*fields])
                or len(set(terms.values()))!=4 or len(set(fields))!=len(fields)):
            raise ValueError("Check master, terminal and CDF names")
        checks = []
        for role in "DGSB":
            xy = anchors[role]
            if (not isinstance(xy,list) or len(xy)!=2 or
                    any(type(p) not in (int,float) or not math.isfinite(p)
                        or abs(p*dbu-round(p*dbu))>1e-7 for p in xy)):
                raise ValueError("Expected a finite anchor on the master DBU grid")
            checks.append("list("+q(terms[role])+f" list({xy[0]} {xy[1]}))")
        if len({tuple(v) for v in anchors.values()})!=4:
            raise ValueError("MOS anchors must be distinct")
        blocks.append(f'''  cell={q(cell)}
  cv=dbOpenCellViewByType(pdk cell "symbol" "" "r")
  unless(cv error("Missing symbol %s/%s" pdk cell))
  unwindProtect(
    progn(
      unless(cv~>DBUPerUU=={dbu} && length(cv~>terminals)==4 error("Unexpected grid or terminals for %s" cell))
      cdf=cdfGetBaseCellCDF(ddGetObj(pdk cell))
      foreach(key list({" ".join(map(q,fields))})
        unless(cdf && cdfFindParamByName(cdf key) error("Missing CDF %s/%s" cell key)))
      foreach(pair list({" ".join(checks)})
        terminal=dbFindTermByName(cv car(pair))
        unless(terminal && length(terminal~>pins)==1 && length(car(terminal~>pins)~>figs)==1 &&
               equal(cmpPinXY(nil terminal) cadr(pair))
          error("Check anchor %s/%s" cell car(pair))))
      printf("MASTER_CHECK_OK %s/%s\\n" pdk cell))
    dbClose(cv))''')
    if len(libraries)!=1:
        raise ValueError("Check one PDK library at a time")
    return ('procedure(cmpCheckPDK(pdk) let((cv cell terminal cdf)\n'
            + '  unless(equal(pdk '+q(next(iter(libraries)))+') error("Wrong library"))\n'
            + "\n".join(blocks) + "\n  t))\n")


def main():
    cli = argparse.ArgumentParser(description="Write a read-only Virtuoso MOS master check")
    cli.add_argument("--masters", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    def unique(pairs):
        result = dict(pairs)
        if len(result)!=len(pairs):
            raise ValueError("Duplicate master or field")
        return result
    masters = json.loads(args.masters.read_text(encoding="utf-8"), object_pairs_hook=unique)
    script = runtime(masters)
    library = next(iter(masters)).split("/")[0]
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(script + "cmpCheckPDK("+q(library)+")\n")


if __name__=="__main__":
    main()
