"""Draft a MOS stage, or build and verify it in a fresh local SMIC18 library."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import subprocess
import sys

from stage_views import CORE, TB, LIB, TAP, REG, q, sources
from stage_audit import same, verify_views, verify_source
from native_si import netlist
from spectre_backend import execute, save_json, sha256


def read(path):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate key in " + path.name)
        return result
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def extra_cell(data):
    return REG if "regulator" in data else TAP if "select" in data["bench"] else None


def cells(extra):
    return (CORE, TB, extra) if extra else (CORE, TB)


def views(feedback):
    return [(cell, view) for cell in cells(feedback)
            for view in (("schematic",) if cell == TB else ("schematic", "symbol"))]


def artifacts(effective=False, feedback=None):
    names = ["input.json", "drawing.json", "build.il", "build.log", "gnd-symbol-geometry.json"]
    if feedback:
        names.append("regulator.json" if feedback == REG else "feedback.json")
    for cell, kind in views(feedback):
        view = cell+"-"+kind
        names.extend([view+".json", view+"-geometry.json"])
    for cell in cells(feedback):
        names.extend([cell+"/si.stdout", cell+"/netlist"])
    return names+(["effective.json"] if effective else [])


def verify(folder, replay):
    values = read(folder/"input.json")
    data = values["circuit"]
    inputs = values["inputs"]
    effective = values.get("effective_cdf") is True
    feedback = extra_cell(data)
    if not effective and not replay:
        raise ValueError("New runs require the saved instance CDF")
    if replay:
        receipt = read(folder/"review.json")
        same(receipt["files"], {n: sha256(folder/n) for n in artifacts(effective, feedback)}, "archived inputs or readback")
    signed = values.get("signed_outputs", False)
    if type(signed) is not bool or (not replay and not signed):
        raise ValueError("Invalid differential port convention")
    revision = values.get("layout_version", 1)
    if revision not in (1, 2, 3, 4) or (not replay and revision != 4):
        raise ValueError("Unexpected drawing version")
    script, expected = sources(data, inputs, values["pdk"], effective=effective, signed_outputs=signed,
                               legacy=revision == 1, tag_sizes=revision >= 3, miller_value=revision >= 4)
    verify_source(folder/"build.il", script)
    drawing = read(folder/"drawing.json")
    same(drawing, json.loads(json.dumps(expected)), "drawing plan")
    log = (folder/"build.log").read_text(encoding="utf-8", errors="replace")
    if ("STAGE_BUILD_OK" not in log
            or any("CMP_CHECK "+name+" (0 0)" not in log for name in cells(feedback))):
        raise ValueError("Missing clean native Check & Save")
    cdf = read(folder/"effective.json") if effective else None
    if effective and (not isinstance(cdf, dict) or set(cdf) != set(drawing["devices"])):
        raise ValueError("Effective CDF and device list differ")
    result = verify_views(folder, data, inputs, drawing, cdf)
    if "passive_selection" in values:
        from passive_readback import compare_selection
        result["passive_selection"] = compare_selection(data,values["passive_selection"],cdf)
        for name,pair in result["passive_selection"].items():
            print(name, "probe {id} -> stage CDF {probe:g} -> {stage:g} {unit}".format(**pair))
    result["files"] = {n: sha256(folder/n) for n in artifacts(effective, feedback)}
    if replay:
        same(receipt, json.loads(json.dumps(result)), "recomputed review")
    else:
        save_json(folder/"review.json", result)
    info = result["electrical"]
    print("Saved OA views and SI exports checked. Core: {} MOS, {} terminals, sum(W_total*L) = {:g} um^2."
          .format(info["mos_count"], info["terminals"], info["gate_area_um2"]))
    if "pass_width_um" in info:
        print("Regulator pass MOS: total W = {pass_width_um:g} um, gate area = {pass_gate_um2:g} um^2.".format(**info))
        if "compensation_plate_um2" in info:
            print("Compensation: {compensation_plate_um2:g} um^2 total plate, {compensation_cdf_pF:g} pF CDF per unit.".format(**info))
    if "storage_pF" in info:
        role = "Coupling" if drawing["plan"]["topology"] == "dc_restore" else "Storage"
        print(role, "plates (um^2):", info["mim_plate_um2"], "effective pF:", info["storage_pF"])
    elif "mim_each_pF" in info:
        print("Feedback plates (um^2):", info["mim_plate_um2"], "effective pF:", info["mim_each_pF"])
    elif "mim_plate_um2" in info:
        print("Miller MIM plate = {mim_plate_um2:g} um^2, effective CDF = {mim_pF:g} pF.".format(**info))
    print("Visual hints: {}. Read all {} views. No new simulation launched.".format(result["inspect"], len(views(feedback))))
    return drawing["plan"], data["bench"]


def native_site(args):
    site = args.cds_lib.resolve() if args.cds_lib is not None else None
    if site and (not site.is_file() or any(c in str(site) for c in '\n\r"')):
        raise ValueError("Supply an existing site cds.lib")
    if args.virtuoso or args.si:
        if not site:
            raise ValueError("Native executable overrides require --cds-lib")
    return site


def check_messages(folder):
    """Report the SchCheck cause before shutdown dialogs bury the location."""
    path = folder/"build.log"
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8",errors="replace").splitlines()
    messages = [s.strip() for s in lines if any(k in s for k in
                ("Warning:", "CMP_CHECK ", "ERROR (SCH-", "*Error*")) and "hiDisplayForm" not in s]
    return "\n".join(messages[-6:])


def build_views(folder, args, site, library, targets):
    (folder/"cds.lib").write_text("INCLUDE "+q(str(site))+"\n", encoding="utf-8")
    (folder/".cdsinit").write_text("; Local MOS stage work area\n", encoding="utf-8")
    try:
        execute([args.virtuoso or "virtuoso", "-nograph", "-restore", folder/"build.il",
                 "-log", folder/"build.log"], folder, "build.stdout", 240)
    except RuntimeError as exc:
        detail = check_messages(folder)
        if detail:
            raise RuntimeError(str(exc)+"\n"+detail) from exc
        raise
    for cell in targets:
        netlist(folder, {"si": args.si or "si"}, cell, library=library)


def probe(args):
    import passive_probe as probe_view
    from passive_readback import verify as verify_probe
    folder = args.out.resolve()
    site = native_site(args)
    rows, origins = probe_view.candidates(read(args.circuit))
    code, _ = probe_view.sources(rows,args.pdk,origins)
    folder.mkdir(parents=True, exist_ok=False)
    save_json(folder/"probe.json",dict(rows=rows,pdk=args.pdk,origins=origins))
    (folder/"build.il").write_text(code,encoding="utf-8")
    if site:
        build_views(folder,args,site,probe_view.LIBRARY,[probe_view.CELL])
        verify_probe(folder,False)
    else:
        print("Probe draft only. Use --cds-lib in a fresh --out to obtain effective values.")


def create(args):
    folder = args.out.resolve()
    site = native_site(args)
    data = read(args.circuit)
    provenance = {}
    if args.use_probe:
        from passive_readback import from_probe
        data, provenance["passive_selection"] = from_probe(
            data,Path(args.use_probe[0]),args.pdk,args.use_probe[1:])
    code, expected = sources(data, args.inputs, args.pdk)
    folder.mkdir(parents=True, exist_ok=False)
    save_json(folder/"input.json", dict(circuit=data, inputs=args.inputs, pdk=args.pdk, effective_cdf=True,
                                        signed_outputs=True, layout_version=4, **provenance))
    save_json(folder/"drawing.json", expected)
    (folder/"build.il").write_text(code, encoding="utf-8")
    (folder/"open.il").write_text(
        "".join(f'geOpen(?lib "{LIB}" ?cell "{c}" ?view "{v}" ?mode "r")\n'
                for c, v in views(extra_cell(data))), encoding="utf-8")
    layout = expected["plan"]
    if "input_pair" in layout["groups"]:
        script = Path(__file__).with_name("refresh_sizes.il")
        (folder/script.name).write_bytes(script.read_bytes())
    if layout["topology"] == "gilbert":
        print("Gilbert: RF({} - {}) x LO({} - {}) -> IF({} - {})".format(
            *layout["signals"], *layout["nets"]["lo"], *layout["outputs"]))
    else:
        print(layout["topology"], " ".join(layout["signals"]), "->", " ".join(layout["outputs"]))
    if "regulator" in layout:
        block = layout["regulator"]
        print("LDO:", block["reference"], "->", block["output"], "via", block["pass_device"])
    if "noninverting" in layout["nets"]:
        print("Error amplifier non-inverting input:" if "regulator" in layout else "Non-inverting input from the signal path:",
              layout["nets"]["noninverting"])
    if "voltage_reference" in layout:
        ref = layout["voltage_reference"]
        print("Voltage references: V({input_plus}) - V({input_minus}), "
              "V({output_plus}) - V({output_minus})".format(**ref))
    if not site:
        print("Draft only. No OA views or netlists were created. Use a fresh --out with --cds-lib to build.")
        return
    build_views(folder, args, site, LIB, cells(extra_cell(data)))
    verify(folder, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", nargs="?", type=Path, help="MOS table and fixture, including supported passive branches")
    parser.add_argument("--inputs", nargs="+", metavar="NET", help="Bench order. Sampler uses signal then clocks. DC restore uses signal, reset, reference. Mixer uses RF+ RF- LO+ LO-. Omit for a mirror or self-biased loop")
    parser.add_argument("--out", type=Path, help="New directory for draft or native build")
    parser.add_argument("--pdk", help="SMIC18 library with n18/p18 and selected passives (default smic18mmrf)")
    parser.add_argument("--cds-lib", type=Path, help="Enable native build using this site cds.lib")
    parser.add_argument("--virtuoso", help="Path to site Virtuoso")
    parser.add_argument("--si", help="Path to site SI")
    parser.add_argument("--verify", type=Path, help="Recompute a saved native review without launching EDA tools")
    passive = parser.add_mutually_exclusive_group()
    passive.add_argument("--probe-passives", action="store_true", default=None,
                         help="Probe single plates and strips from a stage or candidate list before sizing")
    passive.add_argument("--use-probe", nargs="+", metavar="ITEM",
                         help="Verified probe folder followed by explicit stage assignments such as C1=X2 R1=X3")
    analysis = parser.add_mutually_exclusive_group()
    analysis.add_argument("--decks", "--ldo-decks", type=Path, help="With --verify, prepare bias, LDO, mixer or passive analyses in a new folder. Supply local models.scs there")
    analysis.add_argument("--psf", "--mixer-psf", type=Path, help="With --verify, read bias restart, mixer or passive AC PSF ASCII and print JSON")
    args = parser.parse_args()
    try:
        if args.verify is not None:
            if any(v is not None for k, v in vars(args).items() if k not in ("verify", "decks", "psf")):
                parser.error("--verify accepts the saved directory and optionally --decks or --psf")
            if (args.verify/"probe.json").is_file():
                import passive_readback
                with redirect_stdout(sys.stderr if args.psf else sys.stdout):
                    report = passive_readback.verify(args.verify,True)
                if args.decks:
                    args.decks.mkdir(parents=True,exist_ok=False)
                    (args.decks/"passives.scs").write_bytes(passive_readback.ac_deck(args.verify,report).encode())
                    print("Add local models.scs for the passive sections and run AC with PSF ASCII.")
                if args.psf:
                    print(json.dumps(passive_readback.measure(args.verify,report,args.psf),indent=2,allow_nan=False))
                return 0
            with redirect_stdout(sys.stderr if args.psf else sys.stdout):
                plan, bench = verify(args.verify, True)
            if args.psf:
                if plan["topology"] == "self_bias":
                    from self_bias_views import measure
                else:
                    from mixer_tran import measure
                print(json.dumps(measure(plan, bench, args.psf.read_text(encoding="utf-8")), indent=2, allow_nan=False))
            if args.decks:
                if plan["topology"] == "gilbert":
                    from mixer_tran import analysis_decks
                elif plan["topology"] == "self_bias":
                    from self_bias_views import analysis_decks
                else:
                    from ldo_views import analysis_decks
                native = (args.verify/TB/"netlist").read_text(encoding="utf-8")
                decks = analysis_decks(plan, bench, native)
                args.decks.mkdir(parents=True, exist_ok=False)
                for name, text in decks.items():
                    (args.decks/(name+".scs")).write_bytes(text.encode("utf-8"))
                print("Prepared", ", ".join(decks), "for local models.scs. Check analysis ranges before running.")
        else:
            if args.decks or args.psf:
                parser.error("Use analysis options with --verify on a saved native build")
            if not args.circuit or not args.out:
                parser.error("Supply the circuit and --out, or use --verify")
            args.pdk = args.pdk or "smic18mmrf"
            if args.probe_passives:
                if args.inputs:
                    parser.error("Passive probes use independent AC sources, omit --inputs")
                probe(args)
            else:
                create(args)
    except (OSError, KeyError, IndexError, TypeError, ValueError, OverflowError,
            RuntimeError, subprocess.SubprocessError) as e:
        print("Drawing stopped:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
