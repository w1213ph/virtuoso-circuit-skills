"""Native presentation for the FDOTA cells, on the existing terminal anchors."""

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2] / "skills/paper-to-virtuoso/scripts"
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
from native_drawing import pt, q


def symbol_graphics(cell, interface):
    """Draw device-layer artwork and labels aligned to the supplied OA terminals."""
    ops = []

    def line(*points):
        path = " ".join(pt(*point) for point in points)
        ops.append(f'dbCreateLine(cv list("device" "drawing") list({path}))')

    def label(x, y, text, size=.1875, role="logical label", justify="centerCenter", kind="normalLabel"):
        ops.append('schCreateSymbolLabel(cv {} {} {} {} "R0" "roman" {} {})'.format(
            pt(x, y), q(role), q(text), q(justify), size, q(kind)))

    def mark(x, y, positive=False):
        line((x-.06875, y), (x+.06875, y))
        if positive:
            line((x, y-.06875), (x, y+.06875))

    def taper(left, right, left_radius, right_radius):
        center = 1.5
        front = ((right, center+right_radius), (right, center-right_radius)) if right_radius else ((right, center),)
        line((left, center-left_radius), (left, center+left_radius), *front, (left, center-left_radius))

        def edge(x, direction):
            radius = left_radius + (right_radius-left_radius) * (x-left) / (right-left)
            return center + direction * round(radius*160) / 160

        return edge

    def stems(ends):
        for name, end in ends.items():
            line(interface[name][1], end)

    kind = cell[len("FDOTA18_"):] if cell.startswith("FDOTA18_") else cell
    wide = "T0" in interface and max(row[1][0] for row in interface.values()) > 4
    if wide:
        core = kind != "INPUT"
        outputs = ("OUTP", "OUTN") if core else ("XP", "XN")
        left, right = .75, 4.8125
        edge = taper(left, right, 1, .5625)
        stems({"INP": (left, 2), "INN": (left, 1), outputs[0]: (right, 2), outputs[1]: (right, 1)})
        for name, (_, (x, y), axis) in interface.items():
            if axis[1]:
                line((x, y), (x, edge(x, axis[1])))
        mark(1.0625, 2, True)
        mark(1.0625, 1)
        # A rising INP sinks more current at XP. Only the complete OTA is noninverting.
        mark(4.5, 2, core)
        mark(4.5, 1, not core)
        label(2.75, 1.5625, "OTA" if core else "gm", .2125)
        label(2.75, 1.125, "4-bit trim", .125)
    elif kind in {"OTA", "OTA_STB", "INPUT"}:
        # A clipped amplifier keeps both output branches level and independent.
        core = kind != "INPUT"
        left, right = (.80, 3.20 if core else 3.075)
        edge = taper(left, right, .975, .5 if core else .5625)
        outputs = ("OUTP", "OUTN") if core else ("XP", "XN")
        stems({"INP": (left, 2), "INN": (left, 1), outputs[0]: (right, 2), outputs[1]: (right, 1),
               "VDD": (2, edge(2, 1)), "VSS": (3, edge(3, -1))})
        if core:
            stems({"VCM": (1, edge(1, -1))})
            mark(2.625, 2, True)
            mark(2.625, 1)
        else:
            stems({"BN": (1.875, edge(1.875, -1)), "PG": (.875, edge(.875, -1))})
            mark(2.625, 2)
            mark(2.625, 1, True)
        mark(left+.225, 2, True)
        mark(left+.225, 1)
        label(1.91, 1.50, "OTA" if core else "gm")
    elif kind == "OUTPUT":
        vss_x = interface["VSS"][1][0]
        if vss_x == 3:
            # Archived parents use the right-hand VSS placement.
            left, output_x = .85, 3.2125
            edge = taper(left, output_x, 1.10, .5)
        else:
            # Take each output off its sloping edge, clear of the supply stems.
            left, tip, radius = .875, 3.375, 1.25
            edge = taper(left, tip, radius, 0)
            output_x = tip - .5 * (tip-left) / radius
        stems({"XP": (left, 2), "XN": (left, 1), "OUTP": (output_x, 2), "OUTN": (output_x, 1),
               "VDD": (2, edge(2, 1)), "BN": (1, edge(1, -1)), "VSS": (vss_x, edge(vss_x, -1))})
        label(1.88, 1.50, "-Av")
    elif kind == "CMFB":
        # Follow the parent return direction. The two outputs lower PG together.
        # Keep the opposite sign near VCM inside the sloping outline.
        direction = interface["PG"][2][0]
        reference_x = interface["VCM"][1][0]
        face = reference_x - direction * .075
        tip = 2 + direction * 1.30
        edge = taper(face, tip, 1.125, 0)
        for name in ("OUTN", "OUTP"):
            _, y = interface[name][1]
            stems({name: (face, y)})
            mark(face + direction * .375, y)
        stems({"PG": (tip, 1.5)})
        for name in ("VDD", "VCM", "BN", "VSS"):
            _, (x, _), axis = interface[name]
            stems({name: (x, edge(x, axis[1]))})
        mark(reference_x + direction * .10, .6875, True)
        label(2 - direction * .125, 1.50, "CMFB")
    elif kind == "BIAS":
        # Supply-fed resistor and diode-connected NMOS, drawn as functional
        # artwork. Only VDD, BN and VSS are real external pins.
        stems({"VDD": (2, 2.5625), "BN": (3, 1.5), "VSS": (3, .4375)})
        line((2, 2.5625), (2.15625, 2.5), (1.84375, 2.375), (2.15625, 2.25),
             (1.84375, 2.125), (2.15625, 2), (2, 1.9375), (2, 1.5), (3, 1.5))
        line((3, 1.5), (3, 1.25), (2.5625, 1.25), (2.5625, .4375), (3, .4375))
        line((2.4375, 1.1875), (2.4375, .5))
        line((2.4375, .84375), (2, .84375), (2, 1.5))
        line((2.75, .5375), (2.9375, .4375), (2.75, .3375))
        for x in (2, 3):
            ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
                pt(x-.04375, 1.45625), pt(x+.04375, 1.54375)))
    else:
        raise ValueError(f"Unknown FDOTA symbol {cell}")

    for name, (_, (x, y), axis) in interface.items():
        if axis[0]:
            offset = .15 if axis[0] < 0 else -.15
            justify = "lowerLeft" if axis[0] < 0 else "lowerRight"
            label(x+offset, y+.08, name, .1125, "pin name", justify)
        elif wide:
            level = 2.78 if axis[1] > 0 else .125
            label(x+.10, level, name, .1125, "pin name", "lowerLeft")
        elif name.startswith("T"):
            line((x, y), (x, .17))
            label(x+.04, .04, name, .0875, "pin name", "lowerLeft")
        else:
            level = 2.78 if axis[1] > 0 else (.22 if "T0" in interface else .10)
            label(x+.088, level, name, .1125, "pin name", "lowerLeft")
    label(5 if wide else 3.62, 3.125, "[@instanceName]", .1125, "instance label", "lowerRight", "NLPLabel")
    return ops
