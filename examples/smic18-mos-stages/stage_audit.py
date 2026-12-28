"""Cross-check saved cells and both native SI exports against the supplied MOS table."""
import math
import hashlib

from stage_views import LIB, CORE, TB, TAP, REG, HERE
from audit_schematic_geometry import audit
from plan_mos import plan
from spectre_backend import read_json
from symbol_spacing import by_name

from native_si import cdf_value, exported, hierarchy, saved_values
from smic18_devices import resistor_strip


def same(observed, intended, what):
    if observed != intended:
        raise ValueError("Unexpected " + what + ": " + str(observed)[:160])


def verify_source(path, expected):
    """Allow precisely the pre-handle-cleanup reader in an otherwise identical archive."""
    from emit_audit_skill import SKILL
    actual = path.read_text(encoding="utf-8")
    if actual == expected:
        return
    if expected.count(SKILL)==1:
        before, after = expected.split(SKILL)
        if actual.startswith(before) and actual.endswith(after):
            embedded = actual[len(before):len(actual)-len(after)]
            old = "0ba354c22afd11d2b399a60508c50e4cdfa82c077cb66284d5a2bd04ec2b93ef"
            if hashlib.sha256(embedded.encode()).hexdigest()==old:
                return
    raise ValueError("Unexpected archived drawing source in "+str(path))


def dimension(props, key, intended, name):
    v = cdf_value(props, key)
    # SI can write engineering suffixes or decimal units for the same number.
    if not math.isclose(v, intended, rel_tol=1e-8, abs_tol=1e-22):
        raise ValueError("Check {} / {} ({} instead of {})".format(name, key, v, intended))


def check_plate(name, requested, effective):
    """Report the full realized plate when a callback changed any dimension."""
    changes = []
    for key in ("w", "l", "m"):
        target, actual = (cdf_value(p, key) for p in (requested, effective))
        if not math.isclose(actual, target, rel_tol=1e-8, abs_tol=1e-22):
            scale, unit = (1, "") if key == "m" else (1e6, " um")
            changes.append(f"{key}: {target*scale:g} -> {actual*scale:g}{unit}")
    if changes:
        pf = cdf_value(effective, "c")*1e12
        raise ValueError(f"{name} requested -> effective CDF ({', '.join(changes)}), {pf:g} pF. "
                         "Check callback limits and the exported SI before ranking this point.")


def saved(folder, cell, view, library=LIB):
    file = cell + "-" + view
    old = read_json(folder/(file+".json"))
    data = read_json(folder/(file+"-geometry.json"))
    same((data["library"], data["cell"], data["view"], data["dbu"]), (library, cell, view, 160), file)
    same((old["cell"], old["dbu"], old["bbox"]), (cell, 160, data["bbox"]), file)
    # Independent reads may enumerate terminals in a different order.
    def pins(rows):
        return {k: (p["net"], p["xy"], p.get("direction")) for k, p in by_name(rows).items()}

    def instances(raw):
        return {k: (i["lib"], i["cell"], i["xy"], i["orient"], i["props"],
                    pins(i["terms"]) if i["lib"] != "basic" else {})
                for k, i in by_name(raw["instances"]).items()}

    # Native pins have no bound instTerms in the compact read. The geometry
    # snapshot additionally lists their master terminals. Compare actual ports.
    same(instances(old), instances(data), file+" instances")
    same(pins(old["ports"]), pins(data["ports"]), file+" ports")
    keys = ("lpp", "type", "points", "bbox", "text", "net")
    for raw in (old, data):
        if not raw["shapes"]:
            raise ValueError("No saved geometry for " + file)
    same([[s[k] for k in keys] for s in old["shapes"]],
         [[s[k] for k in keys] for s in data["shapes"]], file+" graphics")
    return data


def check_view(data, ports, devices, cdf=None, library=LIB):
    terms = by_name(data["ports"])
    same({k: t["direction"] for k, t in terms.items()}, ports, data["cell"]+" ports")
    for name, term in terms.items():
        same((term["net"], term["anchors"]), (name, [term["xy"]]), name+" port")
    items = by_name([a for a in data["instances"] if a["lib"] != "basic"])
    same(set(items), set(devices), data["cell"]+" instances")
    for name, item in items.items():
        wanted = devices[name]
        for key in ("lib", "cell", "xy", "orient"):
            same(item[key], wanted[key], name+"/"+key)
        terms = by_name(item["terms"])
        same({k: t["net"] for k, t in terms.items()}, wanted["terms"], name+" terminal nets")
        for key, t in terms.items():
            same(t["anchors"], [t["xy"]], name+"/"+key+" anchors")
        props = saved_values(item)
        if cdf is not None and item["lib"] not in (library, "analogLib"):
            # The OA instance may omit parameters equal to PDK defaults.
            # Verify the actual effective value, plus any explicit override.
            effective = cdf[name]
            if item["cell"] in ("rhrpo", "rnposab", "rpposab", "rpdifsab", "rndifsab", "rnwaa"):
                driven = "r" if wanted["parameters"]["calculatedParam"] == "Resistance" else "segL"
                for key in ("segW", "segL", "segments", "m", "r"):
                    target = cdf_value(effective, key)
                    if not math.isfinite(target) or target <= 0:
                        raise ValueError("Invalid effective resistor parameter "+key)
                    if key != driven:
                        dimension(wanted["parameters"], key, target, name)
                    if key in props:
                        dimension(props, key, target, name)
                continue
            if item["cell"] in ("mim2", "mim2_ckt"):
                check_plate(name, wanted["parameters"], effective)
                for key in ("w", "l", "m"):
                    target = cdf_value(wanted["parameters"], key)
                    if key in props:
                        dimension(props, key, target, name)
                capacitance = cdf_value(effective, "c")
                if not math.isfinite(capacitance) or capacitance <= 0:
                    raise ValueError("Invalid MIM capacitance at " + name)
                if "c" in props:
                    dimension(props, "c", capacitance, name)
                continue
            if item["cell"] in ("n18_ckt", "p18_ckt"):
                dimension(effective, "mismod", 1, name)
                if "mismod" in props:
                    dimension(props, "mismod", 1, name)
            for key in wanted["parameters"]:
                dimension(effective, key, cdf_value(wanted["parameters"], key), name)
            dimension(effective, "w", cdf_value(effective, "fw")*cdf_value(effective, "fingers"), name)
            props = dict(effective, **props)
        elif item["lib"] != "analogLib" and item["cell"] in ("n18", "p18"):
            props.setdefault("m", 1)
            props.setdefault("fingers", 1)
        for key in wanted["parameters"]:
            dimension(props, key, cdf_value(wanted["parameters"], key), name)
    return items


def check_feedback(defs, feedback, standalone, cdf, cell=TAP):
    wrappers, devices = hierarchy(standalone)
    pins, nested = defs[cell]
    same(sorted(pins), sorted(feedback["ports"]), "feedback pin list")
    same(nested, devices, "standalone and nested feedback")
    if cell == REG:
        same(wrappers.pop(CORE), defs[CORE], "embedded error amplifier")
    same({k: v for k, v in defs.items() if k not in (cell, CORE)}, wrappers, "resistor wrappers")
    same(set(devices), set(feedback["devices"]), "feedback devices")
    used, strips = set(), {}
    for name, spec in feedback["devices"].items():
        nodes, model, values = devices[name]
        if spec["cell"] == "rhrpo":
            order, strips[name] = resistor_strip(wrappers, model, values, spec, cdf[name])
            used.add(model)
        elif spec["cell"] == CORE:
            order = defs[CORE][0]
            same((model, values), (CORE, {}), name+" amplifier")
        elif spec["cell"] == "mim2":
            order = ["PLUS", "MINUS"]
            same(model, "mim2", name+" plate")
            for key in ("w", "l", "m"):
                dimension(values, key, cdf_value(cdf[name], key), name)
        else:
            order = "DGSB"
            same(model, spec["cell"], name+" MOS")
            for key, prop in (("w", "w"), ("l", "l"), ("nf", "fingers"), ("m", "m")):
                dimension(values, key, cdf_value(cdf[name], prop), name)
        same(nodes, [spec["terms"][k] for k in order], name+" feedback terminals")
    same(used, set(wrappers), "referenced resistor wrappers")
    return strips


def check_si(data, expected, core, parent, tap=None, tap_cdf=None, core_cdf=None):
    sub, mos = hierarchy(core)
    defs, top = hierarchy(parent)
    if "resistors" not in data:
        same(sub, {}, "standalone subcircuits")
    feedback = {}
    if "feedback" in expected:
        feedback["feedback_resistors"] = check_feedback(defs, expected["feedback"], tap, tap_cdf)
    elif "regulator" in expected:
        strips = check_feedback(defs, expected["regulator"], tap, tap_cdf, REG)
        roles = expected["plan"]["regulator"]
        power = tap_cdf[roles["pass_device"]]
        total = cdf_value(power, "w")*cdf_value(power, "m")*1e6
        feedback.update(regulator_resistors=strips, pass_width_um=round(total, 9),
                        pass_gate_um2=round(total*cdf_value(power, "l")*1e6, 9))
        if "capacitor" in roles:
            cc = tap_cdf[roles["capacitor"]]
            feedback.update(compensation_cdf_pF=round(cdf_value(cc, "c")*1e12, 9),
                            compensation_plate_um2=round(cdf_value(cc, "l")*cdf_value(cc, "w")*cdf_value(cc, "m")*1e12, 9))
    elif "resistors" in data:
        same({k: v for k, v in defs.items() if k != CORE}, sub, "resistor wrappers")
        seen, strips = set(), {}
        for row in data["resistors"]:
            name = row["instance"]
            nodes, master, params = mos[name]
            spec = expected["devices"][name]
            order, strips[name] = resistor_strip(sub, master, params, spec, core_cdf[name])
            same(nodes, [row["terminals"][t] for t in order], name+" strip terminals")
            seen.add(master)
        same(seen, set(sub), "used resistor wrappers")
        feedback["feedback_resistors" if expected["plan"]["topology"] == "shunt_tia" else "bias_resistors"] = strips
    else:
        same(set(defs), {CORE}, "parent subcircuits")
    pins, inst = defs[CORE]
    same(sorted(pins), sorted(expected["ports"]), "SI pin list")
    same(inst, mos, "standalone and parent device cards")
    same(set(mos), set(expected["devices"]), "core instance list")
    area = 0
    plate = {}
    for d in data["devices"]:
        name, nets = d["instance"], d["terminals"]
        nodes, model, values = mos[name]
        if d["type"] == "mim2":
            same((nodes, model), ([nets["PLUS"], nets["MINUS"]], "mim2"), name+" MIM plates")
            for key, target in (("w", d["width_um"]*1e-6), ("l", d["length_um"]*1e-6), ("m", 1)):
                dimension(values, key, target, name)
            plate["mim_plate_um2"] = round(plate.get("mim_plate_um2", 0) +
                                           cdf_value(values, "w")*cdf_value(values, "l")*1e12, 12)
            continue
        same(nodes, [nets[k] for k in "DGSB"], name+" D/G/S/B")
        same(model, "n18" if d["type"] == "NMOS" else "p18", name+" model")
        for key, value in (("w", d["total_width_um"]*1e-6/d["multiplier"]),
                           ("l", d["length_um"]*1e-6), ("nf", d["fingers"]), ("m", d["multiplier"])):
            dimension(values, key, value, name)
        area += cdf_value(values, "w")*cdf_value(values, "l")*cdf_value(values, "m")*1e12
    # analogLib/gnd contributes the ground net but has no separate SI card.
    bench = {k: v for k, v in expected["bench"].items() if v["cell"] != "gnd"}
    same(set(top), set(bench), "bench instance list")
    for name, device in bench.items():
        nodes, model, params = top[name]
        child = device["cell"]
        order = defs[child][0] if child in (CORE, TAP, REG) else ["PLUS", "MINUS"]
        nets = [device["terms"][k] for k in order]
        same(nodes, ["0" if n == "gnd!" else n for n in nets], name+" exported connection")
        if child in (CORE, TAP, REG):
            same((model, params), (child, {}), name+" subcircuit")
            continue
        if child == "iprobe":
            same((model, params), ("iprobe", {}), name+" current probe")
            continue
        if child == "res":
            same(model, "resistor", name+" resistor")
            dimension(params, "r", cdf_value(device["parameters"], "r"), name)
            continue
        if child == "vsin":
            same((model, params.get("type")), ("vsource", "sine"), name+" sine")
            for prop, key in (("vdc", "dc"), ("vo", "sinedc"), ("va", "ampl"), ("freq", "freq")):
                dimension(params, key, cdf_value(device["parameters"], prop), name)
            # A phase shift can reverse the signed IF even with identical amplitudes.
            for key in ("sinephase", "delay", "damp"):
                if key in params:
                    dimension(params, key, 0, name)
            continue
        if child in ("ipulse", "vpulse"):
            prefix = child[0]
            same((model, params.get("type")), (prefix+"source", "pulse"), name+" pulse")
            if "acm" in device["parameters"]:
                dimension(params, "mag", cdf_value(device["parameters"], "acm"), name)
                if "phase" in params:
                    dimension(params, "phase", 0, name)
            for prop, key in ((prefix+"dc", "dc"), (prefix+"1", "val0"), (prefix+"2", "val1"), ("td", "delay"),
                              ("tr", "rise"), ("tf", "fall"), ("pw", "width"), ("per", "period")):
                if key == "dc" and prop not in device["parameters"] and key not in params:
                    continue
                dimension(params, key, cdf_value(device["parameters"], prop), name)
            continue
        master, key = {"vdc": ("vsource", "vdc"), "idc": ("isource", "idc"), "cap": ("capacitor", "c")}[child]
        same(model, master, name+" source")
        if key != "c":
            same(params.get("type"), "dc", name+" source type")
        dimension(params, "c" if key == "c" else "dc", cdf_value(device["parameters"], key), name)
    passive = sum(d["type"] == "mim2" for d in data["devices"]) + len(data.get("resistors", []))
    count = len(mos)-passive
    return dict(mos_count=count, terminals=4*count+2*passive, gate_area_um2=round(area, 12),
                port_order=pins, bench_cards=len(bench), **plate, **feedback)


def check_polarity(sym, parent, reference):
    """Read the four signs from their strokes alongside the actual pin leads."""
    def point(p):
        return tuple(round(v * sym["dbu"]) for v in p)

    pins = by_name(sym["ports"])
    lines = [tuple(map(point, s["points"])) for s in sym["shapes"]
             if s["type"] == "line" and s["lpp"] == ["device", "drawing"] and len(s["points"]) == 2]
    # Look for the signed diagram's short strokes relative to its pin tips.
    half = round(.0875 * sym["dbu"])
    offset = round(.375 * sym["dbu"])
    short = sorted(tuple(sorted((a, b))) for a, b in lines
                   if abs(a[0]-b[0])+abs(a[1]-b[1]) == 2*half)
    expected = []
    for role, name in reference.items():
        anchor = point(pins[name]["xy"])
        tips = [b if a == anchor else a for a, b in lines if anchor in (a, b)]
        same(len(tips), 1, name+" symbol lead")
        x, y = tips[0]
        same(y, anchor[1], name+" horizontal lead")
        x += offset if x > anchor[0] else -offset
        expected.append(((x-half, y), (x+half, y)))
        if role.endswith("_plus"):
            expected.append(((x, y-half), (x, y+half)))
    same(short, sorted(expected), "differential sign strokes")
    captions = [s["text"] for s in parent["shapes"] if s["lpp"] == ["text", "drawing"]]
    formula = "V({output_plus}) - V({output_minus})".format(**reference)
    same(captions.count(formula), 1, "differential output reference on testbench")
    invert = pins[reference["output_plus"]]["xy"][1] > pins[reference["output_minus"]]["xy"][1]
    same(captions.count(("Inverting" if invert else "Non-inverting")+" reference"), 1, "stage sign")


def check_routing(cell, report, planned=()):
    """Retain the raw findings. Only a planned interior crossing can lack a dot."""
    found = report["readability"]["crossings"]
    def keys(items):
        return sorted((sorted(x["nets"]), tuple(x["at"])) for x in items)
    if (len(report["issues"]) != len(found)
            or any(x["kind"] != "different_net_crossing" for x in report["issues"])
            or any(x["dot_boxes_here"] for x in found)
            or keys(found) != keys(planned)):
        raise ValueError(cell+" wiring: "+str(report["issues"][:2])+" expected crossings "+str(planned))


def verify_views(folder, data, inputs, expected, cdf=None):
    core, sym, parent = (saved(folder, *entry) for entry in (
        (CORE, "schematic"), (CORE, "symbol"), (TB, "schematic")))
    check_view(core, expected["ports"], expected["devices"], cdf)
    check_view(parent, {}, expected["bench"])
    tap, tap_cdf = None, None
    directions, symbols = {}, [read_json(folder/"gnd-symbol-geometry.json")]
    result = {CORE: audit(core, viewport=(1580, 1030))}
    def child(cell, symbol, spec, host):
        check_view(symbol, spec["ports"], {})
        for p in symbol["ports"]:
            same(p["xy"], spec["pins"][p["name"]]["xy"], p["name"]+" symbol anchor")
        inst, = [k for k, row in host.items() if row["lib"] == LIB and row["cell"] == cell]
        return {inst: {k: p["side"] for k, p in spec["pins"].items()}}

    if "regulator" not in expected:
        directions.update(child(CORE, sym, expected, expected["bench"]))
        symbols.insert(0, sym)
    if "feedback" in expected or "regulator" in expected:
        cell, key = (REG, "regulator") if "regulator" in expected else (TAP, "feedback")
        spec = expected[key]
        tap, tap_cdf = exported(folder, cell), read_json(folder/(key+".json"))
        same(set(tap_cdf), {k for k,i in spec["devices"].items() if i["lib"] != LIB}, key+" CDF")
        sch = saved(folder, cell, "schematic")
        check_view(sch, spec["ports"], spec["devices"], tap_cdf)
        symbols.insert(0, saved(folder, cell, "symbol"))
        directions.update(child(cell, symbols[0], spec, expected["bench"]))
        if cell == REG:
            leads = child(CORE, sym, expected, spec["devices"])
            result[REG] = audit(sch, leads, symbols=[sym], clearance_dbu=15, viewport=(1580, 1030))
        else:
            result[TAP] = audit(sch, viewport=(1580, 1030))
    if "voltage_reference" in expected["plan"]:
        check_polarity(sym, parent, expected["plan"]["voltage_reference"])
    observed = core
    if "resistors" in data:
        from self_bias_views import STRIPS
        rows = [r for r in core["instances"] if r["cell"] in STRIPS]
        resistors = [dict(instance=r["name"], terminals={t["name"]: t["net"] for t in r["terms"]}) for r in rows]
        observed = dict(core, instances=[r for r in core["instances"] if r not in rows], resistors=resistors)
    same(plan(observed, inputs), plan(data, inputs), "saved MOS branch roles")
    evidence = check_si(data, expected, exported(folder, CORE), exported(folder, TB), tap, tap_cdf, cdf)
    if "mim_plate_um2" in evidence:
        groups = expected["plan"]["groups"]
        caps = groups["hold"] if "hold" in groups else groups["compensation"]
        values = {cap: round(cdf_value(cdf[cap], "c")*1e12, 12) for cap in caps}
        if "hold" in groups:
            evidence["storage_pF"] = values
        elif len(caps) == 1:
            evidence["mim_pF"] = values[caps[0]]
        else:
            evidence["mim_each_pF"] = values
    result[TB] = audit(parent, directions, symbols=symbols, clearance_dbu=15, viewport=(1580, 1030))
    for cell, info in result.items():
        check_routing(cell, info, expected.get("crossings", ()) if cell == CORE else ())
    return dict(electrical=evidence, geometry=result,
                inspect=sum(len(item["readability"][key]) for item in result.values()
                            for key in ("inspect", "crossings")))
