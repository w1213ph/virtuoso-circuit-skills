"""Characterize SI-exported devices and measure native Spectre DC and turn-on traces."""

import csv
import math
from pathlib import Path

from measure import observation_ns, sample_metrics
import sys

_SHARED = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from spectre_psf import scalar_sweep, read_psf
from spectre_backend import analysis
from smic18_conditions import STATES, model_header


LENGTHS = (0.5, 1.0)
OP_FIELDS = ("gm", "gds", "vdsat", "cgg", "cgd")
NODES = ("IOUT", "IREF", "VFORCE:p", "VSUP:p", "VDD")
BRANCH_OP = tuple(
    "XDUT.{}:{}".format(name, field) for name in ("MREF", "MOUT") for field in ("gm", "gds", "vdsat")
)


def lookup_deck(site, state, cards):
    lines = model_header(site, state) + ["parameters VGMAG=0", "VG (G 0) vsource dc=VGMAG"]
    curves, saves = [], []
    for i, length in enumerate(LENGTHS):
        for j, drain in enumerate((0.40, 0.65, 1.20)):
            for k, body in enumerate((0.0, -0.15)):
                tag = "N{}{}{}".format(i, j, k)
                lines += [
                    "VD{0} (D{0} 0) vsource dc={1:g}".format(tag, drain),
                    "VB{0} (B{0} 0) vsource dc={1:g}".format(tag, body),
                    "M{0} (D{0} G 0 B{0}) {1}".format(tag, cards[length]),
                ]
                fields = ["VD" + tag + ":p"] + ["M" + tag + ":" + x for x in OP_FIELDS]
                saves.extend(fields)
                curves.append((length, drain, body, fields))
    lines += [
        "saveOptions options save=selected",
        "save " + " ".join(saves),
        "gate_sweep dc param=VGMAG start=0 stop={:g} step={:.12g}".format(state[2], state[2] / 180),
    ]
    return "\n".join(lines) + "\n", curves


def lookup(folder, site, state, cards, tool=None):
    deck, curves = lookup_deck(site, state, cards)
    raw = analysis(folder, deck, "gate_sweep.dc", site, tool)
    cols = scalar_sweep(
        raw.read_text(encoding="utf-8"), "VGMAG", [name for *_, fields in curves for name in fields]
    )
    axis = cols["VGMAG"]
    if len(axis) != 181 or any(abs(x - i * state[2] / 180) > 1e-7 for i, x in enumerate(axis)):
        raise ValueError("Incomplete native gate sweep")
    rows = []
    for length, drain, body, fields in curves:
        for gate, measured, gm, gds, vdsat, cgg, cgd in zip(axis, *(cols[n] for n in fields)):
            current = abs(measured)
            rows.append(
                dict(
                    polarity="N",
                    length_um=length,
                    width_um=2.0,
                    vds_V=drain,
                    vbs_V=body,
                    abs_vgs_V=gate,
                    abs_id_uA=current * 1e6,
                    id_per_width_uA_um=current * 1e6 / 2,
                    gm_id_per_V=gm / current if current >= 1e-10 else None,
                    gm_uS=gm * 1e6,
                    gds_uS=gds * 1e6,
                    gm_gds=gm / gds if gds > 0 else None,
                    vdsat_V=abs(vdsat),
                    cgg_fF=cgg * 1e15,
                    cgd_signed_fF=cgd * 1e15,
                )
            )
    table = folder / "table.csv"
    if tool:
        with table.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with table.open(encoding="utf-8", newline="") as stream:
        table_rows = csv.DictReader(stream)
        if table_rows.fieldnames != list(rows[0]):
            raise ValueError("Unexpected native lookup columns")
        for row in rows:
            saved = next(table_rows, None)
            if saved != {k: "" if v is None else str(v) for k, v in row.items()}:
                raise ValueError("Lookup table differs from the native device curves")
        if next(table_rows, None) is not None:
            raise ValueError("Unexpected trailing device rows")
    return rows


def hold_ns(req):
    return max(1000.0, observation_ns(req["max_settling_ns"]) + 20.0)


def circuit_deck(site, state, native, req, mode):
    current = req["reference_uA"]
    start = current if mode == "dc" else 0
    hold = hold_ns(req)
    lines = model_header(site, state) + [
        "parameters VDDVAL={:g} VOUT=0.8 ISET={:.12g}u ISTART={:.12g}u THOLD={:.12g}n TPER={:.12g}n".format(
            state[2], current, start, hold, 2 * hold
        ),
        native,
        "saveOptions options save=selected",
        "save " + " ".join(NODES + (BRANCH_OP if mode == "dc" else ())),
    ]
    if mode == "dc":
        lines.append("dc dc param=VOUT start=0 stop=1.50 step=0.01")
    else:
        lines.append(
            "tran tran stop={:.12g}n maxstep=200p strobeperiod=200p strobeoutput=strobeonly errpreset=conservative".format(
                observation_ns(req["max_settling_ns"])
            )
        )
    return "\n".join(lines) + "\n"


def waveform(path, axis, names):
    columns = read_psf(path, axis, names)
    return list(zip(columns[axis], *(columns[n] for n in NODES))), columns


def performance(dc_path, tran_path, state, req):
    dc, columns = waveform(dc_path, "VOUT", NODES + BRANCH_OP)
    transient, _ = waveform(tran_path, "time", NODES)
    m = sample_metrics(
        dc,
        transient,
        state[2],
        req["reference_uA"],
        req["max_error_pct"],
        req["max_settling_ns"],
        allow_unsettled=True,
    )
    op = {}
    gate = dc[80][2]
    for device, current, vds in (("MREF", -dc[80][4], gate), ("MOUT", -dc[80][3], dc[80][1])):
        gm, gds, sat = (columns["XDUT." + device + ":" + field][80] for field in ("gm", "gds", "vdsat"))
        if min(current, gm, gds, sat) <= 0:
            raise ValueError("Invalid native mirror operating point: " + device)
        op[device] = dict(
            current_uA=current * 1e6,
            vgs_V=gate,
            vds_V=vds,
            vbs_V=0.0,
            gm_id_per_V=gm / current,
            gm_uS=gm * 1e6,
            gds_uS=gds * 1e6,
            vdsat_V=sat,
            saturation_margin_V=vds - sat,
        )
    passed = (
        m["worst_error_pct"] <= req["max_error_pct"]
        and m["settling_ns"] is not None
        and m["settling_ns"] <= req["max_settling_ns"]
    )
    return dict(metrics=m, operating_point=op, passed=passed)


def measure_cases(folder, site, native, req, tool=None):
    result = {}
    for state in STATES:
        case = folder / state[0]
        if tool:
            case.mkdir()
        traces = []
        for mode, name in (("dc", "dc.dc"), ("tran", "tran.tran")):
            traces.append(
                analysis(case / mode, circuit_deck(site, state, native, req, mode), name, site, tool)
            )
        result[state[0]] = performance(traces[0], traces[1], state, req)
    return result
