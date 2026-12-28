"""Keep every request, group only physically identical SI branches in one probe."""
import math
import re
from copy import deepcopy

from passive_probe import CELL, LIBRARY, sources
from stage_audit import check_view, dimension, saved, same, verify_source
from native_si import cdf_value, exported, hierarchy
from smic18_devices import resistor_strip
from spectre_backend import read_json, save_json, sha256


def warnings_by_device(log, names):
    hits = re.findall(r"(?m)^(?:\\o )?PROBE_(BEGIN|END) (X\d+)\s*$", log)
    same(hits, [(mark,n) for n in names for mark in ("BEGIN","END")], "probe markers")
    result = {}
    for name, block in re.findall(r"(?ms)^(?:\\o )?PROBE_BEGIN (X\d+)\s*$(.*?)^(?:\\o )?PROBE_END \1\s*$",log):
        result[name] = [line.split("*Warning*",1)[1].strip()
                        for line in block.splitlines() if "*Warning*" in line]
    same(list(result),names,"callback log order")
    return result


def effective_row(master, props):
    cap = master == "mim2"
    width, length, value = ("w","l","c") if cap else ("segW","segL","r")
    for key in (width,length,value):
        x = cdf_value(props,key)
        if not math.isfinite(x) or x<=0:
            raise ValueError(f"Invalid {master} effective {key}")
    for key in (("m",) if cap else ("m","segments")):
        dimension(props,key,1,master)
    return {label: float(f"{cdf_value(props,key)*scale:.12g}") for key,scale,label in
            [(width,1e6,"width_um"),(length,1e6,"length_um"),
             (value,1e15 if cap else 1,"capacitance_fF" if cap else "resistance_ohm")]}


def summarize(rows, cdf, warnings):
    names = [f"X{i+1}" for i in range(len(rows))]
    same(set(cdf),set(names),"CDF probe names")
    same(set(warnings),set(names),"warning coverage")
    results, groups = {}, {}
    for name,row in zip(names,rows):
        actual = effective_row(row["type"],cdf[name])
        changed = [k for k,v in row.items() if k!="type" and
                   not math.isclose(v,actual[k],rel_tol=1e-10)]
        width, length = actual["width_um"], actual["length_um"]
        results[name] = dict(request=row,effective=actual,changed=changed,
                             warnings=warnings[name],body_um2=round(width*length,12))
        # A target-R callback may retain a nominal R even when SI emits a
        # rounded length. Match ordered dimensions, never nominal R, C or area.
        groups.setdefault((row["type"],width,length),[]).append(name)
    unique = []
    for members in groups.values():
        clean = [n for n in members if not results[n]["changed"] and not results[n]["warnings"]]
        leader = (clean or members)[0]
        for n in members:
            results[n]["representative"] = leader
        if clean:
            unique.append(leader)
    return dict(requests=results,distinct=len(groups),unchanged_without_warning=unique)


def check_si(text, devices, cdf):
    defs, cards = hierarchy(text)
    same(set(cards), set(cdf)|{"V"+n[1:] for n in cdf}, "SI probe branches")
    used = set()
    for name,props in cdf.items():
        spec = devices[name]
        node = "A"+name[1:]
        vnodes,model,source = cards["V"+name[1:]]
        same((vnodes,model,source),([node,"0"],"vsource",dict(dc="0",mag="1",type="dc")),
             name+" AC test source")
        nodes,model,params = cards[name]
        if spec["cell"] == "mim2":
            same((nodes,model,set(params)),([node,"0"],"mim2",{"w","l","m"}),name+" SI plate")
            for key in ("w","l","m"):
                dimension(params,key,cdf_value(props,key),name)
        else:
            same(set(params),{"m","segL","segW"},name+" SI strip parameters")
            order,_ = resistor_strip(defs,model,params,spec,props)
            same(nodes,[node if pin=="PLUS" else "0" for pin in order],name+" SI strip order")
            used.add(model)
    same(used,set(defs),"SI wrappers")


def verify(folder, replay):
    data = read_json(folder/"probe.json")
    rows, pdk = data["rows"],data["pdk"]
    source, devices = sources(rows,pdk,data.get("origins"))
    verify_source(folder/"build.il",source)
    log = (folder/"build.log").read_text(encoding="utf-8",errors="replace")
    if "PROBE_BUILD_OK" not in log or f"CMP_CHECK {CELL} (0 0)" not in log:
        raise ValueError("Missing probe Check & Save")
    warnings = warnings_by_device(log, [f"X{i+1}" for i in range(len(rows))])
    cdf = read_json(folder/"effective.json")
    report = summarize(rows,cdf,warnings)
    if data.get("origins"):
        same(set(data["origins"]),set(cdf),"stage passive names")
        report["origins"] = data["origins"]
    # Deliberately probe out-of-range values. Compare the saved circuit to
    # the callback result here. The normal stage still requires the request.
    realized = deepcopy(devices)
    for name,props in cdf.items():
        params = realized[name]["parameters"]
        for key in params.keys() & props.keys():
            params[key] = cdf_value(props,key) if key=="r" else props[key]
    check_view(saved(folder,CELL,"schematic",LIBRARY),{},realized,cdf,LIBRARY)
    check_si(exported(folder,CELL),realized,cdf)
    files = ["probe.json","build.il","build.log","effective.json",CELL+"/netlist",CELL+"/si.stdout",
             CELL+"-schematic.json",CELL+"-schematic-geometry.json"]
    report["files"] = {file:sha256(folder/file) for file in files}
    if replay:
        same(read_json(folder/"review.json"),report,"probe review")
    else:
        save_json(folder/"review.json",report)
    print(len(rows),"requests,",report["distinct"],"distinct geometries by master.")
    print("Unchanged representatives without callback warnings:",
          ", ".join(report["unchanged_without_warning"]) or "none")
    print("Inspect review.json and build.log before simulation. No performance measured.")
    return report


def apply_selection(data, report, assignments):
    """Transfer only actual W and L to explicitly named single-body instances."""
    circuit = deepcopy(data)
    devices = circuit["devices"] + circuit.get("resistors", [])
    by_name = {d["instance"]:d for d in devices}
    if not assignments or len(by_name) != len(devices):
        raise ValueError("Provide explicit choices and unique stage instance names")
    selected = {}
    for item in assignments:
        name, sep, probe = item.partition("=")
        if not sep or name not in by_name or name in selected or probe not in report["requests"]:
            raise ValueError("Expected one INSTANCE=Xn per selected device, check "+item)
        row, d = report["requests"][probe], by_name[name]
        if d["type"] != row["request"]["type"] or not {"width_um","length_um"} <= d.keys():
            raise ValueError("Probe master and physical stage device differ at "+name)
        if row["changed"] or row["warnings"]:
            raise ValueError("Review altered or warned candidate "+probe+" before automatic transfer")
        selected[name] = dict(id=probe, original={k:d[k] for k in ("width_um","length_um")},
                              requested=row["request"], effective=row["effective"])
        for key in ("width_um","length_um"):
            d[key] = row["effective"][key]
    return circuit, selected


def from_probe(data, folder, pdk, assignments):
    report = verify(folder,True)
    same(read_json(folder/"probe.json")["pdk"],pdk,"probe PDK library")
    circuit, selected = apply_selection(data,report,assignments)
    return circuit, dict(review_sha256=sha256(folder/"review.json"),selected=selected)


def compare_selection(data, provenance, cdf):
    """A strip targeted by resistance is rebuilt by geometry. Show both CDF values."""
    by_name = {d["instance"]:d for d in data["devices"]+data.get("resistors",[])}
    result = {}
    for name,choice in provenance["selected"].items():
        d = by_name[name]
        before = choice["effective"]
        same(d["type"],choice["requested"]["type"],name+" probe master")
        now = effective_row(d["type"],cdf[name])
        for k in ("width_um","length_um"):
            same(d[k],before[k],name+" selected "+k)
            same(now[k],before[k],name+" saved "+k)
        k = "capacitance_fF" if d["type"]=="mim2" else "resistance_ohm"
        result[name] = dict(id=choice["id"], unit=k.split("_")[1],
                            probe=before[k], stage=now[k], body_um2=round(d["width_um"]*d["length_um"],12))
    return result


def currents(report):
    return ["V"+name[1:]+":p" for name in report["requests"]]


def ac_deck(folder, report):
    return ('simulator lang=spectre\nglobal 0\ninclude "models.scs"\nsimulator lang=spectre\n'
            'opt options temp=27 reltol=1e-5 vabstol=1e-7 iabstol=1e-13\n'
            + exported(folder,CELL) + '\nsaveOptions options save=selected\nsave '
            + ' '.join(currents(report)) + '\nac ac start=1 stop=1G dec=60\n')


def at_frequency(report, freq, values):
    """The SI check enforces 1 V AC per branch. Currents enter the sources."""
    if not math.isfinite(freq) or freq<=0:
        raise ValueError("Invalid frequency")
    same(set(values),set(currents(report)),"probe source currents")
    result = {}
    for name,row in report["requests"].items():
        y = -values["V"+name[1:]+":p"]
        if not (math.isfinite(y.real) and math.isfinite(y.imag)):
            raise ValueError("Invalid current at "+name)
        if row["request"]["type"]=="mim2":
            key, value = "capacitance_fF", y.imag*1e15/(2*math.pi*freq)
        else:
            key, value = "resistance_ohm", 1/y.real if y.real>0 else 0
        if not math.isfinite(value) or value<=0:
            raise ValueError("Check branch excitation and current polarity at "+name)
        result[name] = {key:value, "relative_to_cdf":value/row["effective"][key]-1}
    return result


def measure(folder, report, path):
    from ota_measure import samples
    # In the documented Spectre run directory, reject a stale or reordered
    # deck before associating the source numbers with a candidate table.
    run = path.parent.parent
    deck = run/"passives.scs"
    if deck.read_text(encoding="utf-8") != ac_deck(folder,report):
        raise ValueError("AC deck differs from the verified passive probe")
    signals = currents(report)
    ac = samples(path,"freq",signals)
    points = [dict(frequency_Hz=ac["freq"][i], devices=at_frequency(
        report,ac["freq"][i],{key:ac[key][i] for key in signals})) for i in (180,360,540)]
    return dict(points=points, origins=report.get("origins",{}),
                files={p.name:sha256(p) for p in (deck, run/"models.scs", path, folder/"review.json")})
