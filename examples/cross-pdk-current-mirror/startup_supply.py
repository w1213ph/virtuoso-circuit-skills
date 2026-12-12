"""Limit and measure the supply transient of the SKY130 feedback startup branch."""

import csv
import io
import random
import re

import startup_feedback as feedback
import startup_shaping as shaping


CONTROL = "vref-feedback-source-limit"
SOURCE_UM = 8
CHARGE_UM = 22
HOLD_NS = 11.75
SWITCH_WL_UM = (0.84, 0.18)
SOURCE_SEED = 20261214
STEP_NS = 0.1
_rng = random.Random(SOURCE_SEED)
SOURCE_DRAWS = {label: (_rng.gauss(0, 1), _rng.gauss(0, 1)) for label in shaping.assist.SAMPLE_IDS}


def recipe():
    return dict(feedback.recipe(), control=CONTROL, pulse_ns=HOLD_NS, charge_resistor_um=CHARGE_UM,
                switch_wl_um=list(SWITCH_WL_UM), source_resistor_um=SOURCE_UM, source_resistor_seed=SOURCE_SEED,
                switch_bulk="auxiliary_vdd", max_step_ns=STEP_NS, integration="gear2")


def source_resistor(label, upstream, source, length, local):
    connection = "XRS{} {} {} 0 ".format(label, upstream, source)
    dims = " w={:g} l={:g} mult=1".format(shaping.POLY_WIDTH_UM, length)
    model = shaping.POLY_NAME
    if not local:
        return [connection + model + dims]
    body, contact = SOURCE_DRAWS.get(label, (0, 0))
    wrapper = "source_local_" + label
    return [connection + wrapper, ".subckt " + wrapper + " p n b",
            ".param sky130_fd_pr__res_high_po__slope_spectre={:.12g}".format(body),
            ".param sky130_fd_pr__res_high_po__con_slope_spectre={:.12g}".format(contact),
            "Xpoly p n b " + model + dims, ".ends " + wrapper]


def rail_sense(deck, samples, *, standalone=False, source_um=0):
    lines = []
    vectors = []
    for label, values in samples:
        upstream = "aux_vdd"
        if not standalone:
            upstream = "aux_feed" + label
            lines.append("VAPI{} aux_vdd {} 0".format(label, upstream))
            vectors.append("i(vapi{})".format(label))
        source = upstream
        if source_um:
            source = "aux_src" + label
            lines.extend(source_resistor(label, upstream, source, source_um, values is not None))
        old = "XAS{0} aux_d{0} assist_n aux_vdd aux_vdd ".format(label)
        deck = shaping.replace_once(deck, old, "XAS{0} aux_d{0} assist_n {1} {2} ".format(label, source, upstream))
    deck = shaping.replace_once(deck, ".control\n", "\n".join(lines + [".control", ""]))
    if vectors:
        end = "\necho analysis_complete\n"
        deck = shaping.replace_once(deck, end, "\nwrdata supply.dat " + " ".join(vectors) + end)
    return deck


def limited_deck(content, state, samples, *, config, pulse, standalone=False):
    config = config._replace(pmos_wl=SWITCH_WL_UM)
    deck = feedback.feedback_deck(content, state, samples, config=config, pulse=pulse, standalone=standalone,
                                 charge_um=CHARGE_UM, hold_ns=HOLD_NS)
    deck = rail_sense(deck, samples, standalone=standalone, source_um=SOURCE_UM)
    deck = shaping.replace_once(deck, ".control\n", ".options method=gear maxord=2\n.control\n")
    deck, count = re.subn(r"(?m)^tran 0\.2n (\S+) 0 0\.2n$", r"tran {0:g}n \g<1> 0 {0:g}n".format(STEP_NS), deck)
    if count != 1:
        raise ValueError("Missing startup transient command")
    return deck


def nominal_peak(folder, transient):
    vectors = ["v(lim_gnominal)", "v(aux_dnominal)", "i(vaux)"]
    rows = shaping.mos_table.table(folder / "feedback-branch.dat", vectors)
    if [row[0] for row in rows] != [row[0] for row in transient]:
        raise ValueError("Supply and output data use different time axes")
    peak = min(rows, key=lambda row: row[3])
    return dict(current_uA=-peak[3]*1e6, time_ns=peak[0]*1e9)


def paired_peaks(stage, sample_rows, write=False):
    groups = {}
    for row in sample_rows:
        groups.setdefault(row["raw_directory"], []).append(row["draw_id"])
    controls = [label for label, _ in shaping.matching.draws()[:4]]
    peaks = []
    for raw_path, group in groups.items():
        folder = stage / raw_path
        vectors = ["i(vapi{})".format(label) for label in controls + group]
        rows = shaping.mos_table.table(folder / "supply.dat", vectors)
        with (folder / "startup.dat").open(encoding="ascii") as waveform:
            waveform.readline()
            time_axis = [float(line.split()[0]) for line in waveform if line.strip()]
        if [row[0] for row in rows] != time_axis:
            raise ValueError("Supply and paired startup data use different time axes")
        for index, label in enumerate(group, start=1+len(controls)):
            peak = max(rows, key=lambda row: row[index])
            peaks.append(dict(draw_id=label, current_uA=peak[index]*1e6, time_ns=peak[0]*1e9,
                              raw_directory=raw_path))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=("draw_id", "current_uA", "time_ns", "raw_directory"), lineterminator="\n")
    writer.writeheader()
    writer.writerows(peaks)
    path = stage / "supply-peaks.csv"
    rendered = stream.getvalue().encode("utf-8")
    if write:
        path.write_bytes(rendered)
    elif path.read_bytes() != rendered:
        raise ValueError("Paired supply peaks differ from the waveform replay")
    return max(peaks, key=lambda row: row["current_uA"])
