"""Double-balanced current steering. The same role order drives all three views."""
import math

from stage_views import draw_wire, note


def switching_quad(stage, pitch, label):
    """Two RF branches feed two source pairs. Cross the inner drains once."""
    s = stage
    g, n = s.roles, s.nets
    rf, lo = n["inputs"], n["lo"]
    bottom, top = n["supply"], n["load_supply"]
    tail, = g["tail"]
    plus, minus = n["outputs"]
    path = "{} high    {} to {}    {} to {}".format(lo[0], rf[0], minus, rf[1], plus)
    # Facing bodies and facing gates need different clearances. Keep both
    # branch pitches equal when just one name or device annotation grows.
    space = max(3, pitch(1.875+.25*len(bottom)), pitch(1+.25*max(map(len, n["internal"]))))
    inside = max(1.875, s.margin(g["inner"])+.25, pitch(.125*len(lo[1])+.625),
                 pitch(.125*len(n["common"])+.75), pitch(.0625*len(path)+1.25-space))
    lead = max(2, s.margin(g["outer"]+g["loads"]), pitch(.125*max(map(len, rf+lo+n["drains"]))+1))
    outer = inside+space
    mid = outer+lead+.625
    for i, sign in enumerate((-1, 1)):
        out, inn = mid+sign*outer, mid+sign*inside
        branch = (out+inn)/2
        edge = out+sign*lead
        s.mos(g["input_pair"][i], branch, -1.5, sign)
        s.mos(g["outer"][i], out, .5, sign)
        s.mos(g["inner"][i], inn, .5, -sign)
        s.mos(g["loads"][i], out, 3.5, -sign, below=s.side < 0)
        # RF devices sit directly below the centres of their own switch pairs.
        s.wire((out, .3125), (out, -.5), (branch, -.5), (inn, -.5), (inn, .3125),
               net=n["internal"][i], at=(branch-sign*.25, -.5), right=sign>0)
        s.wire((branch, -.5), (branch, -1.3125))
        for x, y, gate in ((branch, -1.5, rf[i]), (out, .5, lo[0])):
            if i == 0 or gate != lo[0]:
                s.port(gate, edge, y, "R0" if sign < 0 else "R180")
            s.wire((edge, y), (x+sign*.25, y), net=gate, at=(edge-sign*.5, y), right=sign>0)
        # The two drain buses occupy separate rows. Neither conductor
        # has an endpoint at their intersection.
        row = 1.5+i*.625
        # Separate the outgoing port tee from the diode strap. Their
        # coincidence would put a four-way dot next to the true crossover.
        s.wire((out, .6875), (out, row), (out, 2.5625), (out, 2.9375), (out, 3.3125))
        drain = n["drains"][i]
        s.wire((mid-sign*inside, .6875), (mid-sign*inside, row), (out, row),
               net=drain, at=(mid-.0625*(len(drain)-1), row))
        s.wire((out-sign*.25, 3.5), (out-sign*.875, 3.5), (out-sign*.875, 2.9375), (out, 2.9375))
        s.port(n["drains"][i], edge, 2.5625, "R180" if sign < 0 else "R0")
        s.wire((out, 2.5625), (edge, 2.5625), net=n["drains"][i], at=(edge-sign*.5, 2.5625), right=sign>0)
        s.wire((out, 3.6875), (out, 4.375))
    s.crossings.append(dict(nets=n["drains"], at=list(s.at(mid-inside, 1.5))))
    s.wire((mid-inside+.25, .5), (mid, .5), (mid+inside-.25, .5))
    s.port(lo[1], mid, -.875, "R90" if s.side > 0 else "R270")
    s.wire((mid, -.875), (mid, .5), net=lo[1], at=(mid, -.625))
    half = inside+space/2
    s.wire((mid-half, -1.6875), (mid-half, -2.5), (mid, -2.5), (mid+half, -2.5),
           (mid+half, -1.6875), net=n["common"], at=(mid+.375, -2.5))
    s.mos(tail, mid, -3.5, -1)
    s.wire((mid, -2.5), (mid, -3.3125))
    bias_x = mid-max(half, s.margin([tail]), pitch(.125*len(n["control"])+1))
    s.port(n["control"], bias_x, -3.5, "R0")
    s.wire((bias_x, -3.5), (mid-.25, -3.5), net=n["control"], at=(bias_x+.5, -3.5))
    s.wire((mid-outer, 4.375), (mid, 4.375), (mid+outer, 4.375))
    for net, y, end, sign in ((top, 4.375, 5.125, 1), (bottom, -3.6875, -4.625, -1)):
        s.port(net, mid, end, "R90" if sign*s.side>0 else "R270")
        s.wire((mid, y), (mid, end), net=net, at=(mid, y+sign*.375))
    s.ops.extend([label(.625, 8.875, "Double-balanced mixer", size=.1875),
                  label(mid, s.at(0, 3.25)[1], path, "centerCenter"),
                  label(mid+outer+lead, 8.875, "Total W/L in um", "lowerRight")])


def multiplier(layout, pitch, line, circle, text, connect, mark):
    """A multiplication cross, RF and IF pairs on the sides, LO below."""
    rf, lo, outputs = layout["signals"], layout["nets"]["lo"], layout["outputs"]
    vdd, vss, bias = layout["vdd"], layout["vss"], layout["controls"][0]
    gap = max(1.375, pitch(.125*max(map(len, [*lo, bias, vss, vdd]))+.5))
    radius = gap+.375
    cx = radius+max(.875, pitch(.125*max(map(len, rf))+.375))
    cy = radius+.75
    width = cx+radius+max(.875, pitch(.125*max(map(len, outputs))+.375))
    height = 2*cy
    # Land each lead on the circle, not its bounding box.
    def chord(offset):
        return round(160*math.sqrt(radius**2-offset**2))/160
    circle(cx, cy, radius)
    arm = round(.4*radius*160)/160
    for sign in (-1, 1):
        line((cx-arm, cy-sign*arm), (cx+arm, cy+sign*arm))
    for nets, x, side, sign in ((rf, 0, "left", -1), (outputs, width, "right", 1)):
        for i, name in enumerate(nets):
            y = cy+.75-1.5*i
            end = cx+sign*chord(.75)
            connect(name, x, y, side, (end, y))
            text((x+end)/2, y+.175, name)
            mark(end-sign*.375, y, i == 0)
    for name, dx in ((bias, -gap/2), (vdd, gap/2)):
        connect(name, cx+dx, height, "up", (cx+dx, cy+chord(dx)))
        text(cx+dx+.125, height-.375, name, justify="lowerLeft")
    for name, dx in zip([*lo, vss], (-gap, 0, gap)):
        connect(name, cx+dx, 0, "down", (cx+dx, cy-chord(dx)))
        text(cx+dx+.125, .1875, name, justify="lowerLeft")
        if name in lo:
            mark(cx+dx+.2125, .5, name == lo[0])
    return width, height


def drive_pair(ops, b, role, names, anchor, device, ground):
    """Use opposite transient amplitudes. LO and RF are separate pairs in the OA bench."""
    freq = b[role+"_MHz"]*1e6
    dc = b["lo_common_mode_V" if role == "lo" else "common_mode_V"]
    for i, net in enumerate(names):
        x, y = anchor(net)
        name = "V"+role.upper()+str(i+1)
        amp = (1-2*i)*.0005*b[role+"_peak_mV"]
        horizontal = role == "rf"
        pos = (1.25, y) if horizontal else (x, y-1)
        device(name, "vsin", pos, net, "gnd!", vdc=f"{dc:.12g}", vo=f"{dc:.12g}",
               va=f"{amp:.12g}", freq=f"{freq:.12g}")
        at = (x-.5, y) if horizontal else (x, y-.625)
        ops.append(draw_wire([pos, (x, y)], net, at, "lowerRight"))
        ground(name, (pos[0], pos[1]-.375), .375)


def conditions(ops, b, outputs, right, rf_y, lo_x):
    for role, x, y in (("rf", 1, rf_y+.875), ("lo", lo_x, 1.0625)):
        cm = b["lo_common_mode_V" if role == "lo" else "common_mode_V"]
        ops.append(note(x, y, "{}   {:g} MHz".format(role.upper(), b[role+"_MHz"]), .1625))
        ops.append(note(x, y-.375, "{:g} mVpk diff    CM {:g} V".format(b[role+"_peak_mV"], cm), .125))
    ops.append(note(right, 3.25, "IF   {:g} MHz".format(abs(b["rf_MHz"]-b["lo_MHz"])), .1625))
    ops.append(note(right, 2.875, "V({}) - V({})".format(*outputs), .125))
