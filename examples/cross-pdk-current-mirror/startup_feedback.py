"""Taper the physical SKY130 startup current as the reference node charges."""

import random

import startup_shaping as shaping
from mos_model import SKY130


CONTROL = "vref-feedback"
PULSE_NS = 6.5
CHARGE_UM = 40
PULL_UM = 25
PASS_WL_UM = (0.84, 0.18)
SENSE_WL_UM = (1.26, 0.18)
LOCAL_SEED = 20261213
_rng = random.Random(LOCAL_SEED)
LOCAL_DRAWS = {label: tuple(_rng.gauss(0, 1) for _ in range(8)) for label in shaping.assist.SAMPLE_IDS}


def recipe():
    return dict(control=CONTROL, pulse_ns=PULSE_NS, enable_edge_ns=0.2,
                charge_resistor_um=CHARGE_UM, pull_resistor_um=PULL_UM, poly_width_um=shaping.POLY_WIDTH_UM,
                pass_wl_um=list(PASS_WL_UM), sense_wl_um=list(SENSE_WL_UM), limiter_local_seed=LOCAL_SEED)


def nmos(name, drain, gate, source, wl, draw):
    width, length = wl
    device = SKY130.nmos
    connection = "X{} {} {} {} 0 ".format(name, drain, gate, source)
    dims = " w={:g} l={:g} nf=1 ad={:g} as={:g} pd={:g} ps={:g}".format(
        width, length, 0.30*width, 0.30*width, 2*(width+0.30), 2*(width+0.30))
    if draw is None:
        return [connection + device + dims]
    wrapper = "limit_local_" + name
    params = [".param {}__{}_slope_spectre={:.12g}".format(device, key, value)
              for key, value in zip(shaping.matching.PARAMETERS, draw)]
    return [connection + wrapper, ".subckt " + wrapper + " d g s b", *params,
            "Xdevice d g s b " + device + dims + " mult=1", ".ends " + wrapper]


def pull_resistor(label, source, gate, draw):
    model = shaping.POLY_NAME
    connection = "Xpull{} {} {} 0 ".format(label, source, gate)
    dims = " w={:g} l={:g} mult=1".format(shaping.POLY_WIDTH_UM, PULL_UM)
    if draw is None:
        return [connection + model + dims]
    wrapper = "pull_local_" + label
    return [connection + wrapper, ".subckt " + wrapper + " p n b",
            ".param sky130_fd_pr__res_high_po__slope_spectre={:.12g}".format(draw[0]),
            ".param sky130_fd_pr__res_high_po__con_slope_spectre={:.12g}".format(draw[1]),
            "Xpoly p n b " + model + dims, ".ends " + wrapper]


def feedback_deck(content, state, samples, *, config, pulse, standalone=False,
                  charge_um=CHARGE_UM, hold_ns=PULSE_NS):
    if pulse != config.pulse_ns:
        raise ValueError("Feedback must start from the frozen assist branch")
    branch = config._replace(pulse_ns=hold_ns, poly_length_um=charge_um)
    deck = shaping.shaped_deck(content, state, samples, config=branch, pulse=hold_ns, standalone=standalone)
    lines = []
    for label, values in samples:
        ref = "iref" if standalone else "g" + label
        after_resistor, charged = "aux_r" + label, ref + "_charged"
        switched_rail, sense_gate = "aux_d" + label, "lim_g" + label
        old = "VAM{} {} {} 0".format(label, after_resistor, ref)
        deck = shaping.replace_once(deck, old, "VAM{} {} {} 0".format(label, charged, ref))
        draw = LOCAL_DRAWS.get(label, (0,)*8)
        # The switched rail powers the pull-up only during the enable pulse.
        lines.extend(pull_resistor(label, switched_rail, sense_gate, None if values is None else draw[6:]))
        lines.extend(nmos("LIM"+label, after_resistor, sense_gate, charged, PASS_WL_UM, None if values is None else draw[:3]))
        lines.extend(nmos("SNS"+label, sense_gate, ref, "0", SENSE_WL_UM, None if values is None else draw[3:6]))
    deck = shaping.replace_once(deck, ".control\n", "\n".join(lines) + "\n.control\n")
    if standalone:
        vectors = "v(lim_gnominal) v(aux_dnominal) i(vaux)"
        saved = " i(vamnominal)\n"
        deck = shaping.replace_once(deck, " v(vdd)" + saved, " v(vdd)" + saved.rstrip() + " " + vectors + "\n")
        marker = "\nwrdata nominal-assist.dat i(vamnominal)\n"
        deck = shaping.replace_once(deck, marker, marker + "wrdata feedback-branch.dat " + vectors + "\n")
    return deck
