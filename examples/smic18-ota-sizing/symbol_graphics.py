"""Native presentation for the FDOTA cells, on the existing terminal anchors."""

from schematic import pt, q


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

    kind = cell.removeprefix("FDOTA18_")
    if kind in {"OTA", "OTA_STB", "INPUT"}:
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
        label(1.88, 1.50, "Av")
    elif kind == "CMFB":
        # Both output-sense inputs lower PG, while the VCM input raises it.
        edge = taper(.80, 3.30, .975, 0)
        stems({"OUTP": (.80, 2), "OUTN": (.80, 1), "PG": (3.30, 1.5),
               "VDD": (2, edge(2, 1)), "VCM": (.875, edge(.875, -1)),
               "BN": (1.875, edge(1.875, -1)), "VSS": (3, edge(3, -1))})
        mark(1.045, 2)
        mark(1.045, 1)
        mark(1.06, .75, True)
        label(1.85, 1.50, "CMFB")
    elif kind == "BIAS":
        # Mark the DC bias voltage. The transistor-level circuit lives in the schematic view.
        ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
            pt(1.875, .875), pt(3.125, 2.125)))
        stems({"VDD": (2, 1.875), "VSS": (3, 1.125), "BN": (3.125, 1.5)})
        label(2.5, 1.78, "Vbias", .1625)
        line((2.175, 1.525), (2.825, 1.525))
        for start in (2.175, 2.4125, 2.65):
            line((start, 1.375), (start+.175, 1.375))
    else:
        raise ValueError(f"Unknown FDOTA symbol {cell}")

    for name, (_, (x, y), axis) in interface.items():
        if axis[0]:
            offset = .15 if axis[0] < 0 else -.15
            justify = "lowerLeft" if axis[0] < 0 else "lowerRight"
            label(x+offset, y+.08, name, .1125, "pin name", justify)
        elif name.startswith("T"):
            line((x, y), (x, .17))
            label(x+.04, .04, name, .0875, "pin name", "lowerLeft")
        else:
            level = 2.78 if axis[1] > 0 else (.22 if "T0" in interface else .10)
            label(x+.088, level, name, .1125, "pin name", "lowerLeft")
    label(3.62, 3.125, "[@instanceName]", .1125, "instance label", "lowerRight", "NLPLabel")
    return ops
