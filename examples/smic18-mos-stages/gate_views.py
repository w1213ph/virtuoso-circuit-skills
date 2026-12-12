"""Gate-specific drafting. Use the actual input nets and stack order found by plan_mos."""
import math


def draw_gate(stage, layout, note):
    """Place parallel devices around the rail and a vertical chain down the middle."""
    s = stage
    roles, nets = s.roles, s.nets
    kind = layout["topology"]
    inputs, output = layout["signals"], layout["outputs"][0]
    power, return_net = ((layout["vdd"], layout["vss"]) if s.side > 0
                         else (layout["vss"], layout["vdd"]))
    rail = max(.125*len(power), .125*len(return_net))
    lead = max(2, math.ceil(max(len(k) for k in inputs+[output])*1.125+8)/8)
    if kind == "inverter":
        center = lead+2
        top = roles["pull_up"][0]
        bottom = roles["pull_down"][0]
        s.mos(top, center, 1.25, -1, caption=1)
        s.mos(bottom, center, -1.25, -1, caption=1)
        s.wire((center, 1.0625), (center, 0), (center, -1.0625))
        x = center-1.25
        s.wire((center-.25, 1.25), (x, 1.25), (x, 0), (x, -1.25), (center-.25, -1.25))
        s.port(inputs[0], .75, 0, "R0")
        s.wire((.75, 0), (x, 0), net=inputs[0], at=(1.125, 0))
        right = center+max(lead, s.margin([top, bottom]))
        hi, lo = 2.5, -2.5
        s.wire((center, 1.4375), (center, hi), net=power, at=(center, 2.0625))
        s.wire((center, -1.4375), (center, lo), net=return_net, at=(center, -2.125))
        title = "Inverter"
    else:
        pair, stack = roles["parallel"], roles["series"]
        gate1, gate2 = [s.rows[name]["terminals"]["G"] for name in stack]
        half = max(1.875, s.margin(pair), math.ceil(8*(rail+1))/8)
        space = max(1.25, s.margin([pair[0]]))
        center = .75+lead+space+half
        left, right_col = center-half, center+half
        bus = left-space
        right = right_col+lead
        hi, lo = 3.5, -4.375
        title = kind.upper()
        # The load pair faces out, with its supply and output joining on the
        # centre line. The output leaves the stack below the three-way join.
        for inst, x, sign in ((pair[0], left, -1), (pair[1], right_col, 1)):
            s.mos(inst, x, 1.75, sign)
            s.wire((x, 1.9375), (x, 2.8125))
            s.wire((x, 1.5625), (x, .625))
        s.wire((left, 2.8125), (center, 2.8125), (right_col, 2.8125))
        s.wire((center, 2.8125), (center, hi), net=power, at=(center, 3.0625))
        s.wire((left, .625), (center, .625), (right_col, .625))
        s.wire((center, .625), (center, 0), (center, -1.0625))
        s.mos(stack[0], center, -1.25, -1)
        s.mos(stack[1], center, -3, -1)
        s.wire((center, -1.4375), (center, -2.8125), net=nets["internal"], at=(center, -2.125))
        s.wire((center, -3.1875), (center, lo), net=return_net, at=(center, -3.875))

        # Keep the output uninterrupted. Repeat only the remote gate name
        # across that branch, with no wire crossing or duplicate port.
        s.wire((left-.25, 1.75), (bus, 1.75), (bus, -1.25))
        for gate, y in ((gate1, -1.25), (gate2, -3)):
            s.port(gate, .75, y, "R0")
            pts = [(.75, y)] + ([(bus, y)] if gate == gate1 else []) + [(center-.25, y)]
            s.wire(*pts, net=gate, at=(1.125, y))
        s.wire((right_col+.25, 1.75), (right, 1.75), net=gate2, at=(right, 1.75), right=True)
    s.port(output, right, 0, "R0")
    s.wire((center, 0), (right, 0), net=output, at=(right-.375, 0), right=True)
    s.port(power, center, hi, "R90" if s.side > 0 else "R270")
    s.port(return_net, center, lo, "R270" if s.side > 0 else "R90")
    top = s.at(center, hi if s.side > 0 else lo)[1]
    s.ops.extend([note(.75, top-.125, title, .1875),
                  note(center+max(.875, rail+.25), top-.125, "Total W/L in um", .1375)])


def draw_outline(kind, left, line, circle):
    """Sample the D or OR contour on the 160 DBU grid, ending exactly at each pin."""
    def grid(x):
        return round(x*160)/160

    def curve(a, b, c):
        def point(t):
            return tuple(grid((1-t)**2*x + 2*(1-t)*t*y + t*t*z) for x, y, z in zip(a, b, c))
        return [point(i/16) for i in range(17)]

    if kind == "inverter":
        tip = left+1.875
        line((left, .5), (left, 2.5), (tip, 1.5), (left, .5))
        entries = [(left, 1.5)]
        contact = (left+.75, 2.1)
    elif kind == "nand2":
        mid = left+1.125
        tip = mid+1
        arc = [(grid(mid+math.cos(math.pi*i/32)), grid(1.5+math.sin(math.pi*i/32)))
               for i in range(-16, 17)]
        line((left, 2.5), (left, .5), *arc, (left, 2.5))
        entries = [(left, 2), (left, 1)]
        contact = (left+.75, 2.5)
    else:
        tip = left+2.375
        back = curve((left, 2.5), (left+.75, 1.5), (left, .5))
        front = curve((left+.625, 2.5), (left+1.75, 2.5), (tip, 1.5))
        base = [(x, grid(3-y)) for x, y in front]
        line(*back, *base, *front[-2::-1], back[0])
        entries = [back[4], back[12]]
        contact = (left+.375, 2.5)
    circle(tip+.125, 1.5, .125)
    return entries, contact


def column_width(name):
    return max(.75, math.ceil(len(name)*1.125+2)/8)


def table(layout, drive, x, y, label):
    """Align each input with its ideal logic column, in the declared signal order."""
    ops = [label(x, y, "Expected logic", size=.1375)]
    values = [drive[key] for key in layout["signals"]]
    active, = [i for i, row in enumerate(layout["ideal_table"]) if row[:-1] == values]
    ops.append(label(x-.1875, y-.375*(active+2), ">", "centerCenter", .15))
    pos = x
    for j, name in enumerate(layout["signals"]+layout["outputs"]):
        width = column_width(name)
        for i, row in enumerate([layout["signals"]+layout["outputs"]]+layout["ideal_table"]):
            ops.append(label(pos+width/2, y-.375*(i+1), str(row[j]), "centerCenter", .125))
        pos += width
    return ops
