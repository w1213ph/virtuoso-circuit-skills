"""Rebuild and replay a differential 10-bit asynchronous SAR from editable OA views."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

from liu_circuit import LIB, TB, TOP
from liu_sim import (CENTRES, HOLDOUT, experiment, ideal, measure, measured_sweep, ramp_linearity,
                     read_psf, spectrum, supply_power)
from liu_views import HERE, q, sources
from first_order_budget import capacitive_tree
from stage_audit import audit, cdf_value, check_view, dimension, exported, hierarchy, same, saved
from ota_native import netlist
from spectre_run import (execute, mismatch_analysis, mismatch_traces, noise_readback, read_json, reference_draw,
                         run_analysis, run_spectre, save_json, sha256)


def nominal_kind(master):
    return master[:-4] if master in ("n18_ckt", "p18_ckt", "mim2_ckt") else master


def cards(name, actual, defs, spec):
    """Use SI's own formal terminal order. Check through every level down to D/G/S/B."""
    wanted = {k: d for k, d in spec[name]["devices"].items() if d["cell"] != "gnd"}
    same(set(actual), set(wanted), name+" SI inventory")
    for inst, (nodes, model, props) in actual.items():
        d = wanted[inst]
        kind, terms, params = d["cell"], d["terms"], d["parameters"]
        label = name+"/"+inst
        alias = {"cap": "capacitor", "vdc": "vsource", "vpulse": "vsource", "vsin": "vsource"}
        same(model, alias.get(kind, kind), label+" master")
        if nominal_kind(kind) != kind:
            kind = nominal_kind(kind)
            switch = "mismod_mim" if kind == "mim2" else "mismod"
            dimension(props, switch, 1, label)
            keys = {"mr": "m", "wr": "w", "lr": "l"}
            props = {keys.get(k, k): v for k, v in props.items()}
        if d["lib"] == LIB:
            order = defs[kind][0]
            same(props, {}, label+" child overrides")
        elif kind in ("n18", "p18"):
            order = "DGSB"
            fingers = int(params["fingers"])
            dimension(props, "w", cdf_value(params, "fw")*fingers, label)
            dimension(props, "nf", fingers, label)
            for k in ("l", "m"):
                dimension(props, k, cdf_value(params, k), label)
        else:
            order = ("PLUS", "MINUS")
            keys = dict(vdc="dc", v1="val0", v2="val1", td="delay", tr="rise", tf="fall",
                        pw="width", per="period", va="ampl", vo="sinedc")
            if model == "vsource":
                same(props["type"], "sine" if kind == "vsin" else kind[1:], label+" stimulus")
            for k in params:
                if k != "calculatedParam":
                    dimension(props, keys.get(k, k), cdf_value(params, k), label)
        same(nodes, ["0" if terms[k] == "gnd!" else terms[k] for k in order], label+" SI nets")


def sides(pins, orient):
    """Transform outgoing directions with the parent placement just like the anchors."""
    flip = {"R0": {}, "MX": {"up": "down", "down": "up"},
            "MY": {"left": "right", "right": "left"}}[orient]
    return {k: flip.get(p["side"], p["side"]) for k, p in pins.items()}


def array_budget(instances, effective):
    """Resolve the real bridge topology from SI. This PDK reports c per element."""
    caps = {k: nodes for k, (nodes, kind, _) in instances.items() if nominal_kind(kind) == "mim2"}
    floating = {pair[0] for pair in caps.values()}
    plates, links, area = {}, [], 0.
    for name, (a, b) in caps.items():
        cdf = effective[name]
        m = cdf_value(cdf, "m")
        c = cdf_value(cdf, "c")*m*1e15
        area += cdf_value(cdf, "w")*cdf_value(cdf, "l")*m*1e12
        if b in floating:
            links.append((a, b, c))
        else:
            plates[name] = a, c
    return dict(capacitive_tree("TP", plates, links), plate_area_um2=area)


def device_budget(defs, effective, root):
    """Accumulate expanded gate and plate areas separately. The PDK's w includes fingers."""
    totals = dict(mos_instances=0, gate_area_um2=0., mos_width_um=0., mim_plate_area_um2=0.)

    def visit(name):
        for inst, (_, model, _) in defs[name][1].items():
            model = nominal_kind(model)
            if model in defs:
                visit(model)
            elif model in ("p18", "n18", "mim2"):
                cdf = effective[name][inst]
                w, length, m = (cdf_value(cdf, k) for k in ("w", "l", "m"))
                if model == "mim2":
                    totals["mim_plate_area_um2"] += w*length*m*1e12
                    continue
                if not math.isclose(w, cdf_value(cdf, "fw")*cdf_value(cdf, "fingers"), rel_tol=1e-6):
                    raise ValueError(name+"/"+inst+" inconsistent effective finger width")
                totals["mos_instances"] += 1
                totals["gate_area_um2"] += w*length*m*1e12
                totals["mos_width_um"] += w*m*1e6
    visit(root)
    return {k: round(v, 8) for k, v in totals.items()}


def verify(folder, pdk, baseline=False, staged=False, latch=False, mim=False, tuned=False, dual=False,
           **variants):
    if (folder/"bench.json").is_file():
        variants["sine_bench"] = CASES[read_json(folder/"bench.json")["case"]]
    source, spec = sources(pdk, baseline, staged, latch, mim, tuned, dual, **variants)
    if (folder/"build.il").read_text(encoding="utf-8") != source:
        raise ValueError("Source differs. Check the PDK name and circuit variant.")
    log = (folder/"build.log").read_text(encoding="utf-8", errors="replace")
    same(set(re.findall(r"CMP_CHECK (\w+) \(0 0\)", log)), set(spec), "Check & Save")
    if "LIU_BUILD_OK" not in log:
        raise ValueError("Incomplete build")
    defs, bench = hierarchy(exported(folder, TB))
    children, top = hierarchy(exported(folder, TOP))
    same(set(defs), set(spec)-{TB}, "hierarchy")
    same(children, {k: v for k, v in defs.items() if k != TOP}, "standalone SI hierarchy")
    same(top, defs[TOP][1], "standalone core")
    symbols, geometry, effective = {}, {}, {}
    for name, row in spec.items():
        if name != TB:
            order, instances = defs[name]
            same(sorted(order), sorted(row["ports"]), name+" SI formals")
            sym = symbols[name] = saved(folder, name, "symbol", LIB)
            check_view(sym, row["ports"], {}, library=LIB)
            for port in sym["ports"]:
                same(port["xy"], row["pins"][port["name"]]["xy"], name+" symbol anchor")
        else:
            instances = bench
        cards(name, instances, defs, spec)
        sheet = saved(folder, name, "schematic", LIB)
        cdf = effective[name] = read_json(folder/(name+"-cdf.json"))
        check_view(sheet, row["ports"], row["devices"], cdf, LIB)
        children = {inst: d for inst, d in row["devices"].items() if d["lib"] == LIB}
        leads = {k: sides(spec[d["cell"]]["pins"], d["orient"]) for k, d in children.items()}
        masters = [symbols[n] for n in sorted({d["cell"] for d in children.values()})]
        opts = dict(symbols=masters, clearance_dbu=15) if masters else {}
        info = audit(sheet, leads, viewport=(2960, 1930), **opts)
        geometry[name] = dict(segments=info["checked_segments"], issues=info["issues"],
                              inspect=info["readability"]["inspect"])

    report = dict(device_budget(defs, effective, TOP), symbols=len(symbols), schematics=len(spec),
                  si_sha256={k: sha256(folder/k/"netlist") for k in (TOP, TB)}, drawings=geometry)
    if "CB1" in defs["LIU10_DAC"][1]:
        report["one_array"] = array_budget(defs["LIU10_DAC"][1], effective["LIU10_DAC"])
    return report


def build(folder, pdk, baseline, site, staged=False, latch=False, mim=False, tuned=False, dual=False,
          bench_case=None, **variants):
    if bench_case:
        variants["sine_bench"] = CASES[bench_case]
    source, spec = sources(pdk, baseline, staged, latch, mim, tuned, dual, **variants)
    folder.mkdir(parents=True)
    if bench_case:
        save_json(folder/"bench.json", dict(case=bench_case))
    (folder/"build.il").write_text(source, encoding="utf-8")
    save_json(folder/"drawing.json", spec)
    (folder/"open.il").write_text("".join(
        f'geOpen(?lib "{LIB}" ?cell "{name}" ?view "{view}" ?mode "r")\n'
        for name, view in ((TOP, "schematic"), (TOP, "symbol"), (TB, "schematic"))), encoding="utf-8")
    if not site:
        return {"draft_only": True, "cells": list(spec)}
    (folder/"cds.lib").write_text("INCLUDE "+q(str(site["cds_lib"]))+"\n", encoding="utf-8")
    (folder/".cdsinit").write_text("; isolated SAR build\n", encoding="utf-8")
    execute([site["virtuoso"], "-nograph", "-restore", folder/"build.il", "-log", folder/"build.log"],
            folder, "build.stdout", 300)
    for cell in (TOP, TB):
        netlist(folder, site, cell, library=LIB)
    report = verify(folder, pdk, baseline, staged, latch, mim, tuned, dual, **variants)
    save_json(folder/"readback.json", report)
    return report


CASES = {
    "mid": dict(codes=(512, 511, 513, 510, 514, 509, 515, 508, 516, 507, 517, 506, 493, 530, 0, 1023)),
    "high": dict(sine="high"),
    "long-low": dict(sine="long-low"),
    "long-high": dict(sine="long-high"),
    "cal-long-low": dict(sine="long-low", ref=1.013),
    "cal-long-high": dict(sine="long-high", ref=1.013),
    "cal-midpoint": dict(codes=(511, 512, 512, 511), ref=1.013),
    "cal-spread": dict(codes=(109, 618, 405, 914), ref=1.013),
    "calibrated": dict(codes=CENTRES+HOLDOUT, ref=1.013),
    "ramp": dict(codes=tuple(range(1024))),
    "cal-ramp": dict(codes=tuple(range(1024)), ref=1.013),
    "linearity": dict(ramp=True),
    "cal-linearity": dict(ramp=True, ref=1.013),
    "cal-sine": dict(sine=True, ref=1.013),
    "cal-high": dict(sine="high", ref=1.013),
    "edges": dict(codes=(780, 790, 233, 399, 512, 511, 256, 767)),
    "sine": dict(sine=True),
    "anchor": {}, "nominal": dict(codes=CENTRES), "slow": dict(codes=CENTRES, period=25),
    "trim": dict(codes=CENTRES, ref=1.011),
    "blind-a": dict(codes=HOLDOUT[:8], ref=1.011), "blind-b": dict(codes=HOLDOUT[8:], ref=1.011),
    "wide-a": dict(codes=HOLDOUT[:8]), "wide-b": dict(codes=HOLDOUT[8:]),
}


def estimate_preset(frames, limit=7):
    """Use only completed, unsaturated training samples at the neutral strap setting."""
    if not frames or any(not r["complete"] or not 0 < r["word"] < 1023 for r in frames):
        return None
    offset = sum(r["word"]-r["input"] for r in frames)/len(frames)
    desired = -round(offset)
    return dict(offset_lsb=offset, preset=max(-limit, min(limit, desired)), clipped=abs(desired)>limit)


def replay(folder, result, case, site=None, timing=False, corner="tt", temperature=27, noise=None,
           statistical=False, mismatch=None, repeat_draw=None):
    """Use only the tested native testbench. Never replace the SAR by an ideal oracle."""
    settings = CASES[case]
    long_run = settings.get("sine") in ("long-low", "long-high") or settings.get("ramp")
    si = (folder/TB/"netlist").read_text(encoding="utf-8")
    if corner not in ("tt", "ss", "ff"):
        raise ValueError("Unsupported model sections")
    if statistical and corner != "tt":
        raise ValueError("The statistical model sections replace the deterministic corner pair")
    if statistical and not all(re.search(r"\b"+k+r"_ckt\b", si) for k in ("n18", "p18")):
        raise ValueError("Use a statistical OA build before testing device mismatch")
    reference = None
    if repeat_draw is not None:
        if mismatch is not None:
            raise ValueError("Choose a new mismatch family or a matched retest")
        directory, index = repeat_draw
        reference = reference_draw(Path(directory), int(index))
        mismatch = (1, reference["seed"])
    if mismatch is not None and (not statistical or noise is not None):
        raise ValueError("Use --statistical and separate seeded transient noise from mismatch")
    sections = ("mos_mc", "mim_mc") if statistical else (corner, "mim_"+corner)
    native_sine = (folder/"bench.json").is_file()
    if native_sine and read_json(folder/"bench.json")["case"] != case:
        raise ValueError("The sine bench retains its native sources. Use its saved case or build a new bench.")
    body = experiment(si, temperature=temperature, noise=noise, native_sine=native_sine, **settings)
    if mismatch is not None:
        body = mismatch_analysis(body, *mismatch, first=reference["index"] if reference else None)
    deck = result/"input.scs"
    if site:
        result.mkdir(parents=True)
        model = site["model_file"]
        header = "simulator lang=spectre\nglobal 0\n"+"".join(
            f"include {q(str(model))} section={s}\n" for s in sections)
        deck.write_text(header+body, encoding="utf-8")
        timeout = (360000 if long_run else
                   max(1200, 10*len(settings.get("codes", ()))))
        if mismatch is not None:
            dependencies, warnings = run_analysis(site["spectre"], result, model, aps=True,
                                                  timeout=timeout*mismatch[0])
        else:
            _, dependencies, warnings = run_spectre(site["spectre"], result, model,
                  ("tran.tran.tran", "tran.tran"), aps=True, timeout=timeout)
        save_json(result/"sha.json", dependencies)
    text = deck.read_text(encoding="utf-8")
    header = (r'simulator lang=spectre\nglobal 0\ninclude "([^"\n]+)" section={}\n'
              r'include "\1" section={}\n').format(*sections)
    match = re.match(header, text)
    if not match or text[match.end():] != body or match[1] not in read_json(result/"sha.json"):
        raise ValueError("Expected exact native SI, model, analysis and stimulus")
    log = (result/"spectre.out").read_text(encoding="utf-8", errors="replace")
    summary = re.search(r"spectre completes with 0 errors?, (\d+) warnings?", log, re.I)
    if not summary:
        raise ValueError("Missing successful Spectre completion")
    receipt = dict(case=case, deck=sha256(deck), warnings=int(summary[1]),
                   dependencies=sha256(result/"sha.json"))
    if mismatch is not None:
        family, evidence = mismatch_traces(result, mismatch[0], reference)
        receipt.update(evidence, runs=mismatch[0], seed=mismatch[1],
                       raw={str(i): sha256(p) for i, p in family.items()})
    else:
        raw, = [p for p in (result/"psf"/"tran.tran.tran", result/"psf"/"tran.tran") if p.is_file()]
        receipt["raw"] = sha256(raw)
    if site:
        save_json(result/"receipt.json", receipt)
    elif (result/"receipt.json").exists():
        same(receipt, read_json(result/"receipt.json"), "simulation receipt")
    report = dict(receipt=receipt)
    if mismatch is not None:
        report["samples"] = [dict(observe(p, settings, timing, long_run), index=i)
                             for i, p in sorted(family.items())]
    else:
        report.update(observe(raw, settings, timing, long_run))
    if noise is not None:
        report["noise"] = noise_readback(log, *noise)
    if statistical or corner != "tt" or temperature != 27:
        report["conditions"] = dict(sections=list(sections), temperature_C=temperature)
    return report


def observe(raw, settings, timing, long_run):
    """Apply the same completeness, power and spectrum definitions to every realization."""
    if long_run:
        frames, power = measured_sweep(raw, timing=timing, **settings)
    else:
        traces = read_psf(raw)
        frames = measure(traces, timing=timing, **settings)
    report = dict(frames=frames, complete=sum(r["complete"] for r in frames),
                  exact=sum(r["exact"] for r in frames))
    if settings.get("sine"):
        report["spectrum" if long_run else "short_record"] = spectrum(frames, settings["sine"])
    if settings.get("ramp"):
        report["linearity"] = ramp_linearity(frames)
    if long_run:
        report["rails"] = power
    elif settings.get("sine") or "VCLK:p" in traces:
        report["rails"] = supply_power(traces, settings.get("supply", 1.2), settings.get("ref", 1.))
    return report


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    sub = cmd.add_subparsers(dest="action")
    sub.required = True
    sub.add_parser("ideal").add_argument("--fft", action="store_true")
    for op in ("draft", "build", "verify", "run", "replay"):
        p = sub.add_parser(op)
        p.add_argument("--oa", type=Path, required=True)
        if op in ("draft", "build"):
            p.add_argument("--bench", choices=[k for k, v in CASES.items() if v.get("sine")],
                           help="place the actual differential sine sources and reference in the editable TB")
        timing = p.add_mutually_exclusive_group()
        timing.add_argument("--baseline", action="store_true", help="original 100/200 fF control timing")
        timing.add_argument("--staged", action="store_true", help="experimental S7-controlled reset load")
        timing.add_argument("--latch", action="store_true", help="transparent bit latches and staged reset")
        timing.add_argument("--mim", action="store_true", help="latches, 4+3+2 MIM CDAC and MOS delay loads")
        timing.add_argument("--mim-tuned", dest="tuned", action="store_true",
                            help="MIM with lighter transmission gates and stronger regeneration")
        timing.add_argument("--dual", action="store_true",
                            help="MIM with local dual-rail capture and self-timed bit advance")
        timing.add_argument("--compact", action="store_true",
                            help="derive the two hold phases from a single inverter chain")
        timing.add_argument("--preset", type=int, metavar="K",
                            help="compact control and physical low-plate preset straps, -7 to 7")
        p.add_argument("--statistical", action="store_true",
                       help="use statistical OA devices and nominal mos_mc / mim_mc sections")
        if op in ("build", "run"):
            p.add_argument("--site", type=Path, required=True)
        else:
            p.add_argument("--pdk", default="smic18mmrf")
        if op in ("run", "replay"):
            p.add_argument("--case", choices=CASES, required=True)
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--timing", action="store_true", help="measure sampled setup and plate discharge by bit")
            p.add_argument("--corner", choices=("tt", "ss", "ff"), default="tt",
                           help="use the matching MOS and mim_ sections in the local model file")
            p.add_argument("--temperature", type=float, default=27, help="bench temperature in degrees Celsius")
            p.add_argument("--noise", type=int, nargs=3, metavar=("SEED", "MIN_HZ", "MAX_HZ"),
                           help="enable transient noise and check the frequencies in the Spectre log")
            sampling = p.add_mutually_exclusive_group()
            sampling.add_argument("--mismatch", type=int, nargs=2, metavar=("RUNS", "SEED"),
                                  help="run local mismatch on the statistical build and retain all samples")
            sampling.add_argument("--repeat-draw", nargs=2, metavar=("ORIGINAL_OUT", "INDEX"),
                                  help="retest one saved draw and verify all sampled parameter values")
    args = cmd.parse_args()
    if args.action == "ideal":
        return ideal(args.fft)
    site = None
    if hasattr(args, "site"):
        sys.path.insert(0, str(HERE.parent/"smic18-bias-mirror"))
        from bias import config_for_site
        site = config_for_site(args.site.resolve())
    pdk = site["pdk_library"] if site else args.pdk
    folder = args.oa.resolve()
    options = dict(staged=args.staged, latch=args.latch, mim=args.mim, tuned=args.tuned, dual=args.dual,
                   statistical=args.statistical, compact=args.compact, preset=args.preset)
    if args.action in ("draft", "build"):
        return build(folder, pdk, args.baseline, site, bench_case=args.bench, **options)
    report = verify(folder, pdk, args.baseline, **options)
    if args.action == "verify":
        return report
    out = args.out.resolve()
    if args.action == "replay" and not (out/"receipt.json").is_file():
        raise ValueError("Missing receipt from run. Keep input, logs, PSF and receipt together.")
    result = replay(folder, out, args.case, site, args.timing, args.corner, args.temperature, args.noise,
                    args.statistical, args.mismatch, args.repeat_draw)
    if args.preset == 0 and args.case in ("cal-midpoint", "cal-spread"):
        for sample in result.get("samples", [result]):
            sample["estimate"] = estimate_preset(sample["frames"])
    if site:
        save_json(out/"frames.json", result)
    return result


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, allow_nan=False))
