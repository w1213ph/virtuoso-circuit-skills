"""Follow a two-stage unity buffer from its input pair to its capacitive feedback path."""
from stage_views import Stage, finish_symbol, label
from native_drawing import pin, place, pt, q, view_procedure


def branches(rows, signal, output, high, low):
    """Recover the two NMOS branches, active mirror, diode bias and output bank from D/G/S/B."""
    devices = {m["instance"]: (m["type"], tuple(m["terminals"][t] for t in "DGSB")) for m in rows}
    if len(devices) != len(rows):
        raise ValueError("Duplicate device")
    def get(kind, *wanted, bank=False):
        matches = sorted(name for name, (model, nets) in devices.items() if model == kind
                         and all(a is None or a == b for a, b in zip(wanted, nets)))
        if not matches or not bank and len(matches) != 1:
            raise ValueError(f"Ambiguous {kind} branch {wanted}")
        for name in matches:
            del devices[name]
        return matches if bank else matches[0]
    n, p = "NMOS", "PMOS"
    nets = {name: t for name, (_, t) in devices.items()}
    a = get(n, None, signal, None, low)
    drive, _, tail, _ = nets[a]
    b = get(n, None, output, tail, low)
    diode = nets[b][0]
    mirror = get(p, drive, diode, high, high)
    load = get(p, diode, diode, high, high)
    source = get(n, tail, None, low, low)
    bias = nets[source][1]
    if len({high, low, signal, output, tail, drive, bias, diode}) != 8:
        raise ValueError("Shorted branch")
    ref = get(n, bias, bias, low, low)
    feed = get(p, bias, bias, high, high)
    sinks = get(n, output, bias, low, low, bank=True)
    drivers = get(p, output, drive, high, high, bank=True)
    if devices:
        raise ValueError("Unplaced devices")
    return dict(input_pair=(a, b), mirror=(mirror, load), tail=source, bias=(feed, ref),
                sinks=sinks, drivers=drivers), dict(drive=drive, bias=bias, tail=tail, diode=diode)


class Buffer(Stage):
    def size(self, name):
        row = self.rows[name]
        nf, m = row["fingers"], row["multiplier"]
        fw = row["total_width_um"]/(nf*m)
        return f"{fw:g}/{row['length_um']:g}  nf={nf}  m={m}"


def follower(data, pdk, library, cell):
    signal, out, high, low = data["pins"]
    ports = {signal: "input", out: "output", high: "inputOutput", low: "inputOutput"}
    g, nets = branches(data["devices"], signal, out, high, low)
    sheet = Buffer(dict(data, ports=ports), dict(groups=g, nets=nets, topology="buffer"), pdk)
    wire, mos, ops = sheet.wire, sheet.mos, sheet.ops
    pitch = max(4.25, .14*max(len(i+"  "+sheet.size(i)) for i in sheet.rows)+1.25)
    pitch = int(pitch*8+1)/8
    bias, left, mid, right = (1, 1+pitch, 1+1.5*pitch, 1+2*pitch)
    stem = right+pitch
    main = stem+pitch
    top, bot, py, ny, base = 5.5, -4, 3.5, .375, -2.125
    def port(n, x, y, turn):
        ops.append(pin(n, sheet.at(x, y), turn, ports))
    def mark(x, y, s, size=.14, align="lowerLeft"):
        ops.append(label(*sheet.at(x, y), s, align, size))
    def tee(x, y1, y2):
        wire((x, y1), (x, y2))
    # The sense device sits beside the output. Only the internal gain node crosses the mirror leg.
    mos(g["bias"][0], bias, py, 1, caption=-1, above=True)
    mos(g["bias"][1], bias, base, 1, below=True)
    tie = bias+1.125
    wire((bias+.25, py), (tie, py), (tie, py-.875), (bias, py-.875))
    tee(bias, py-.1875, base+.1875)
    wire((bias+.25, base), (tie, base), (tie, base+1), (bias, base+1))
    wire((tie, base), (mid-.25, base), net=nets["bias"], at=(tie+.5, base))
    mos(g["tail"], mid, base, -1, below=True)
    for i, (x, side) in enumerate(((left, -1), (right, 1))):
        mos(g["input_pair"][i], x, ny, side, below=True)
        mos(g["mirror"][i], x, py, -side, caption=side, above=True)
        tee(x, py-.1875, ny+.1875)
        tee(x, py+.1875, top)
        tee(x, ny-.1875, ny-1.125)
    wire((left, ny-1.125), (right, ny-1.125), net=nets["tail"], at=(mid+.5, ny-1.125))
    tee(mid, ny-1.125, base+.1875)
    wire((left+.25, py), (right-.25, py), net=nets["diode"], at=(mid-.375, py))
    wire((right-1, py), (right-1, py-.875), (right, py-.875))
    port(signal, left-1.625, ny, "R0")
    wire((left-1.625, ny), (left-.25, ny))
    for x in (bias, mid):
        tee(x, base-.1875, bot)
    tee(bias, py+.1875, top)
    y = 1.625
    wire((left, y), (stem, y), (stem, py), (main-.25, py),
         net=nets["drive"], at=(right+1.125, y))
    # Horizontal MIM. Keep it directly across the drive and output nodes.
    cap = data["compensation"]
    cx = stem+(main-stem)/2
    props = dict(calculatedParam="Capacitance", w=f"{cap['width_um']:g}u",
                 l=f"{cap['length_um']:g}u", m=str(cap["multiplier"]))
    place(ops, sheet.items, cap["instance"], pdk, "mim2", sheet.at(cx, y), "R270",
          dict(PLUS=out, MINUS=nets["drive"]), props, True)
    wire((stem, y), (cx-.375, y))
    wire((cx, y), (main, y))
    mark(cx-.1875, y+.375, f"{cap['instance']}  {cap['width_um']:g} x {cap['length_um']:g}  m={cap['multiplier']}", .125, "lowerCenter")
    wire((right+.25, ny), (main, ny))
    mark(right+1.25, ny+.125, "Unity feedback", .125)
    ends = []
    for bank, row, rail, sign in [(g["drivers"], py, top, 1), (g["sinks"], base, bot, -1)]:
        bus = row-sign*.9375
        if len(bank) > 1:
            wire((main-1, row), (main-1, bus), (main+(len(bank)-1)*pitch-1, bus))
        for i, name in enumerate(bank):
            x = main+i*pitch+(.75 if i and sign < 0 and len(g["drivers"]) > 1 else 0)
            mos(name, x, row, -1)
            tee(x, row+sign*.1875, rail)
            if i:
                tap = main+i*pitch-1
                wire((x-.25, row), (tap, row), (tap, bus))
                tee(x, row-sign*.1875, ny)
        ends.append(x)
    tee(main, py-.1875, base+.1875)
    wire((main-1.375, base), (main-.25, base), net=nets["bias"], at=(main-1.375, base))
    wire((bias, top), (ends[0], top))
    wire((bias, bot), (ends[1], bot))
    for n, row, turn, delta in ((high, top, "R270", .75), (low, bot, "R90", -.75)):
        px = mid if n == high else mid+1.5
        port(n, px, row+delta, turn)
        tee(px, row, row+delta)
    far = max(ends)
    lead = ny+.6875
    if far > main:
        wire((main, lead), (main+.5, lead), (main+.5, ny), (far+1.625, ny))
        lead = ny
    else:
        wire((far, lead), (far+1.625, lead))
    port(out, far+1.625, lead, "R0")
    mark(bias-.375, top+.375, "Bias", .1875)
    mark(left-.5, top+.375, "Error pair", .1875)
    mark(main-1, top+.375, "Source / sink", .1875)
    mark(bias-.375, bot-.75, "Finger W / L in um", .1375)
    pins = {signal: dict(xy=[0, 1.5], side="left"), out: dict(xy=[4, 1.5], side="right"),
            high: dict(xy=[1.5, 3], side="up"), low: dict(xy=[1.5, 0], side="down")}
    art = []
    def line(*points):
        art.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(
            " ".join(pt(*point) for point in points)))
    line((.5, .125), (.5, 2.875), (3.5, 1.5), (.5, .125))
    line((0, 1.5), (.5, 1.5))
    line((3.5, 1.5), (4, 1.5))
    line((1.5, 3), (1.5, 2.4166667))
    line((1.5, 0), (1.5, .5833333))
    for x, y0, name, side in ((.6875, 1.5, signal, "centerLeft"), (2.9375, 1.5, out, "centerRight"),
                               (1.6875, 2.75, high, "centerLeft"), (1.6875, .25, low, "centerLeft")):
        art.append('schCreateSymbolLabel(cv {} "pin name" {} {} "R0" "roman" 0.1125 "normalLabel")'.format(
            pt(x, y0), q(name), q(side)))
    art.append(label(1.625, 1.5, "1", "centerCenter", .25))
    art, pins = finish_symbol(art, pins, ports, 4, cell, 3, library)
    return dict(devices=sheet.items, ports=ports, pins=pins), [
        view_procedure("bufferCore", cell, "schematic", ops, library),
        view_procedure("bufferSymbol", cell, "symbol", art, library)]
