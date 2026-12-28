"""Build in a new OA library, inspect the saved terminal maps and export the native Spectre netlists."""
import math
import re
import sys
from functools import wraps
from itertools import product
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from native_drawing import q
from native_si import (by_name, cards, cdf_value, exported, hierarchy, netlist as _netlist,
                       outward_leads, saved_values, spice_number)
from smic18_devices import resistor_strip
from spectre_backend import execute, read_json
from ota_views import BIAS, CMFB, CORE, INPUT, OUTPUT, PROBED, TB, LIB, interfaces, sources


_NUMBER = r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
_POINT = rf"list\({_NUMBER} {_NUMBER}\)"
_TEXT = r'"(?:[^"\\]|\\.)*"'
_SYMBOL_ARTWORK = re.compile(
    rf'dbCreate(?:Line|Ellipse|Rect)\(cv list\("device" "drawing"\) '
    rf'list\({_POINT}(?: {_POINT})*\)\)'
    rf'|dbCreateRect\(cv list\("instance" "drawing"\) list\({_NUMBER}:{_NUMBER} {_NUMBER}:{_NUMBER}\)\)'
    rf'|schCreateSymbolLabel\(cv {_POINT} "(?:pin name|logical label|instance label)" '
    rf'{_TEXT} "(?:centerCenter|lowerLeft|lowerRight)" "R0" "roman" {_NUMBER} "(?:normalLabel|NLPLabel)"\)'
)


def build_without_symbol_artwork(source):
    """Keep the generated schematic source and all interface statements exact."""
    lines = []
    in_symbol = False
    for line in source.splitlines(keepends=True):
        statement = line.rstrip("\r\n")
        if statement.startswith("procedure("):
            in_symbol = bool(re.fullmatch(r"procedure\(fdView\d+symbol\(\) let\(\(cv result\)", statement))
        if not in_symbol or not _SYMBOL_ARTWORK.fullmatch(statement):
            lines.append(line)
        if statement == "dbClose(cv) t))":
            in_symbol = False
    return "".join(lines)


# Keep the three-argument OTA call and let source-based runners inspect the
# standalone implementation with an explicit library.
@wraps(_netlist)
def netlist(folder, site, cell, library=LIB):
    return _netlist(folder, site, cell, library)


def build(folder, site, sizes):
    folder.mkdir()
    script, _ = sources(site["pdk_library"], sizes)
    (folder / "cds.lib").write_text("INCLUDE " + q(str(site["cds_lib"])) + "\n", encoding="utf-8")
    (folder / ".cdsinit").write_text("; Isolated OTA case\n", encoding="utf-8")
    (folder / "build.il").write_text(script, encoding="utf-8")
    execute([site["virtuoso"], "-nograph", "-restore", folder / "build.il", "-log", folder / "build.log"],
            folder, "build.stdout", 240)
    for cell in (TB, CORE):
        netlist(folder, site, cell)
    (folder / "open.il").write_text(
        "".join(f'geOpen(?lib "{LIB}" ?cell "{cell}" ?view "{view}" ?mode "r")\n'
                for cell, view in ((CORE, "schematic"), (CORE, "symbol"), (TB, "schematic"))), encoding="utf-8")


def views(folder, site, sizes):
    pdk = site["pdk_library"]
    script, expected = sources(pdk, sizes)
    recorded = (folder / "build.il").read_text(encoding="utf-8")
    if recorded != script and build_without_symbol_artwork(recorded) != build_without_symbol_artwork(script):
        # Match a known historical presentation, including its parent wire locations.
        recorded_structure = build_without_symbol_artwork(recorded)
        revisions = ("legacy_passive_notes", "legacy_output_vss", "legacy_parent_layout", "legacy_sheet_layout")
        if "Check paired values" not in recorded_structure:
            revisions += ("legacy_measurement_notes",)
        if "source_trim" in sizes or sizes.get("fullscale_bench"):
            revisions += ("legacy_control_layout",)
        for flags in product((False, True), repeat=len(revisions)):
            legacy = {key: True for key, active in zip(revisions, flags) if active}
            if not legacy:
                continue
            candidate = dict(sizes, **legacy)
            candidate_script, candidate_expected = sources(pdk, candidate)
            if build_without_symbol_artwork(candidate_script) == recorded_structure:
                sizes, expected = candidate, candidate_expected
                break
        else:
            raise ValueError("Native drawing source differs from the frozen sizes")
    pin_maps = interfaces(sizes)
    log = (folder / "build.log").read_text(encoding="utf-8", errors="replace")
    if "FDOTA_BUILD_OK" not in log:
        raise ValueError("Native build did not finish")
    measured = {}
    for cell, instances in expected.items():
        if re.findall(r"CMP_CHECK " + cell + r" (\([^\n]*\))", log) != ["(0 0)"]:
            raise ValueError("Missing clean Check & Save for " + cell)
        data = read_json(folder / (cell + "-schematic.json"))
        interface = pin_maps.get(cell, {})
        if {p["name"]:p["direction"] for p in by_name(data["ports"]).values()} != {n:t[0] for n,t in interface.items()}:
            raise ValueError("Unexpected native ports in " + cell)
        if interface:
            symbol = read_json(folder / (cell + "-symbol.json"))
            if {p["name"]:(p["direction"],p["xy"]) for p in by_name(symbol["ports"]).values()} != {
                n:(t[0],list(t[1])) for n,t in interface.items()
            }:
                raise ValueError("Unexpected symbol anchors or directions in " + cell)
        actual = by_name([i for i in data["instances"] if i["lib"] != "basic"])
        if actual.keys() != instances.keys():
            raise ValueError("Unexpected instance list in " + cell)
        for name, spec in instances.items():
            i = actual[name]
            terms = {t["name"]:t["net"] for t in by_name(i["terms"]).values()}
            if (i["lib"],i["cell"],i["xy"],i["orient"],terms) != (
                spec["lib"],spec["cell"],list(spec["xy"]),spec["orient"],spec["terms"]
            ):
                raise ValueError("{} / {} native connectivity differs: {} vs {}".format(cell, name, terms, spec["terms"]))
            if spec["lib"] == LIB:
                outward_leads(data["shapes"], i, {n:t[2] for n,t in pin_maps[spec["cell"]].items()})
        measured[cell] = actual
    return measured


def audit(folder, site, sizes):
    actual = views(folder, site, sizes)
    pin_maps = interfaces(sizes)
    _, design = sources(site["pdk_library"], sizes)
    bench = exported(folder, TB)
    defs, parent = hierarchy(bench)
    plain_defs, plain = hierarchy(exported(folder, CORE))
    audited = {}
    probes = defs[PROBED][1].copy()
    if probes.pop("PCM", None) != (["CMG","PG"], "iprobe", {}):
        raise ValueError("CM feedback probe differs from the intended zero-volt series element")
    for name, (nets, master, params) in probes.items():
        probes[name] = (["PG" if n=="CMG" else n for n in nets], master, params)
    if probes != plain or {n:v for n,v in defs.items() if n != PROBED} != plain_defs:
        raise ValueError("Shorting the test probe must reproduce the independent ordinary OTA netlist")
    areas = dict(mos_gate_um2=0.0, resistor_strip_um2=0.0, mim_plate_um2=0.0)
    effective = {}
    if "source_trim" in sizes:
        values = read_json(folder/"trim-effective-cdf.json")
        effective = {n:(model,{"w":w,"l":l}) for n,model,w,l in values}
        names = {n for n,s in design[INPUT].items() if s["cell"] in ("n18","p18","n18_ckt","p18_ckt")}
        if len(effective)!=len(values) or set(effective)!=names:
            raise ValueError("Expected one effective CDF record for every input-stage MOS")
    for cell in (INPUT, OUTPUT, BIAS, CMFB, PROBED, TB):
        instances = parent if cell == TB else defs[cell][1]
        plans = {k:v for k,v in design[cell].items() if v["cell"] != "gnd"}
        if instances.keys() != plans.keys():
            raise ValueError("Unexpected SI instance inventory in " + cell)
        for name, (nets, master, params) in instances.items():
            spec = plans[name]
            terminals = {k:("0" if v=="gnd!" else v) for k,v in spec["terms"].items()}
            props = saved_values(actual[cell][name])
            device = spec["cell"]
            if device in ("n18", "p18", "n18_ckt", "p18_ckt"):
                order = list("DGSB")
                mult = "mr" if device.endswith("_ckt") else "m"
                values = {k:spice_number(params[k]) for k in ("w","l","nf",mult)}
                if cell==INPUT and name in effective:
                    model,dimensions = effective[name]
                    if model!=device or any(not math.isclose(cdf_value(props,k),cdf_value(dimensions,k)) for k in ("w","l") if k in props):
                        raise ValueError("Effective and explicitly stored CDF dimensions disagree on "+name)
                    props.update(dimensions)
                if (master != device or values["nf"] != 1 or values[mult] != 1
                        or (mult=="mr" and spice_number(params["mismod"])!=1)
                        or not all(math.isclose(values[k], cdf_value(props,k)) for k in ("w","l"))
                        or not math.isclose(values["w"], spice_number(spec["parameters"]["fw"]))
                        or not math.isclose(values["l"], spice_number(spec["parameters"]["l"]))):
                    raise ValueError("MOS model, width or length differs for " + name)
                areas["mos_gate_um2"] += values["w"] * values["l"] * 1e12
            elif device == "mim2":
                order = ["PLUS","MINUS"]
                if (master != device or spice_number(params["m"]) != 1 or not all(
                    math.isclose(spice_number(params[k]), sizes["plate_um"]*1e-6) and
                    math.isclose(cdf_value(props,k), spice_number(params[k])) for k in ("l","w"))):
                    raise ValueError("MIM dimensions differ for " + name)
                areas["mim_plate_um2"] += spice_number(params["l"]) * spice_number(params["w"]) * 1e12
                audited[name] = dict(capacitance_pF=cdf_value(props,"c")*1e12, side_um=sizes["plate_um"])
            elif device == "rhrpo":
                order, strip = resistor_strip(defs, master, params, spec, props)
                areas["resistor_strip_um2"] += strip["segment_length_um"] * strip["segment_width_um"] * strip["segments"]
                audited[name] = strip
            elif spec["lib"] == LIB:
                order = defs[master][0]
                if master != device or set(order) != set(pin_maps[device]) or len(set(order))!=len(order):
                    raise ValueError("Unexpected native hierarchy for " + name)
            else:
                order = ["PLUS","MINUS","NC+","NC-"] if device=="vcvs" else ["PLUS","MINUS"]
                masters = {"vpulse":"vsource", "vcvs":"vcvs", "cap":"capacitor", "iprobe":"iprobe"}
                if master != masters[device]:
                    raise ValueError("Unexpected fixture or probe model")
                if device=="vcvs" and params.get("gain")!=spec["parameters"]["egain"]:
                    raise ValueError("Incorrect feedback or common-mode gain")
                if device=="cap" and not math.isclose(cdf_value(params,"c"),2e-12):
                    raise ValueError("Expected 2 pF on each output")
                if device=="vpulse":
                    keys = {"vdc":"dc","v1":"val0","v2":"val1","td":"delay","tr":"rise","tf":"fall",
                            "pw":"width","per":"period","acm":"mag"}
                    if params.get("type")!="pulse" or any(params.get(keys[k])!=v for k,v in spec["parameters"].items()):
                        raise ValueError("Incorrect native source parameters for " + name)
            if nets != [terminals[n] for n in order]:
                raise ValueError("SI terminal order or node differs for " + cell + "/" + name)
    return bench, dict(area={k:round(v,6) for k,v in areas.items()}, passives=audited)
