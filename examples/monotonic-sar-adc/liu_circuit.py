"""One circuit description for the 10-bit Liu reconstruction and its OA cells.

Device dimensions are an independent SMIC18 implementation in micrometres.
Each tuple preserves drain/gate/source/bulk or the declared child pin order.
"""
LIB = "LIU10_DEMO"
TOP = "LIU10_ADC"
TB = "TB_LIU10_ADC"
BITS = tuple(range(9, -1, -1))
WEIGHTS = tuple(2**b for b in range(8, -1, -1))
DATA = ["D"+str(b) for b in BITS]
POS = ["P"+str(b) for b in BITS[:-1]]
NEG = ["N"+str(b) for b in BITS[:-1]]
GROUPS = ((9, 8, 7, 6), (5, 4, 3), (2, 1))


class Cell:
    def __init__(self, name, ports):
        self.name = name
        self.ports = ports
        self.parts = {}

    def add(self, name, kind, nodes, *values):
        if name in self.parts:
            raise ValueError("Duplicate instance "+name)
        self.parts[name] = (kind, tuple(nodes.split()), values)

    def mos(self, name, kind, nodes, width, length=.18, fingers=1):
        self.add(name, kind, nodes, width, length, fingers)

    def pair(self, tag, gate, out, size=1, rail="VDD", fingers=1):
        self.mos("MP"+tag, "p18", f"{out} {gate} {rail} {rail}", 2*size, .18, fingers)
        self.mos("MN"+tag, "n18", f"{out} {gate} VSS VSS", size, .18, fingers)


def circuit(baseline=False, staged=False, latch=False, mim=False, tuned=False, dual=False,
            compact=False, preset=None):
    if preset is not None and (type(preset) is not int or abs(preset) > 7):
        raise ValueError("Three physical weights require a signed preset from -7 through 7")
    if sum((baseline, staged, latch, mim, tuned, dual, compact, preset is not None)) > 1:
        raise ValueError("Select a single control timing variant")
    compact = compact or preset is not None
    dual = dual or compact
    tuned = tuned or dual
    mim = mim or tuned
    latch = latch or mim
    cells = {}

    def cell(key, inputs, outputs, rails="VDD VSS"):
        ports = {}
        for names, direction in ((inputs, "input"), (outputs, "output"), (rails, "inputOutput")):
            for name in names.split():
                if name in ports:
                    raise ValueError("Ambiguous port "+name)
                ports[name] = direction
        cells[key] = Cell("LIU10_"+key, ports)
        return cells[key]

    inv = cell("INV", "A", "Y")
    inv.pair("", "A", "Y")
    nand = cell("NAND", "A B", "Y")
    nand.mos("MPA", "p18", "Y A VDD VDD", 2)
    nand.mos("MPB", "p18", "Y B VDD VDD", 2)
    nand.mos("MNA", "n18", "Y A MID VSS", 2)
    nand.mos("MNB", "n18", "MID B VSS VSS", 2)
    nor = cell("NOR", "A B", "Y")
    nor.mos("MPA", "p18", "MID A VDD VDD", 4)
    nor.mos("MPB", "p18", "Y B MID VDD", 4)
    nor.mos("MNA", "n18", "Y A VSS VSS", 1)
    nor.mos("MNB", "n18", "Y B VSS VSS", 1)
    buf = cell("BUF", "A", "Y")
    buf.pair("I", "A", "AB", 2)
    buf.pair("O", "AB", "Y", 8, fingers=4)
    tg = cell("TG", "EN EB", "", "A Y VDD VSS")
    tg.mos("MP", "p18", "Y EB A VDD", 1. if tuned else 1.6)
    tg.mos("MN", "n18", "Y EN A VSS", .5 if tuned else .8)

    if dual:
        _dual_control(cell, compact, preset is not None)
        if compact:
            del cells["BUF"]
    else:
        _clocked_control(cell, baseline, staged, latch, mim)

    # Fig. 8. PMOS input pair, current limiter, regenerative nodes and VALID.
    cmp = cell("CMP", "TP TN CLKC VB", "OP ON VALID")
    cmp.mos("MB", "p18", "BIAS VB VDD VDD", 16, .36, 4)
    cmp.mos("M7", "p18", "TAIL CLKC BIAS VDD", 16, .18, 4)
    for side, other, num in (("P", "N", 1), ("N", "P", 2)):
        cmp.mos("M"+str(num), "p18", f"R{side} T{side} TAIL VDD", 6, .18, 2)
        cmp.mos("M"+str(num+2), "n18", f"R{side} R{other} VSS VSS", 3. if tuned else 2)
        cmp.mos("M"+str(num+4), "n18", f"R{side} CLKC VSS VSS", 2)
        cmp.pair(side, "R"+side, "O"+side, 1.5)
    cmp.add("XVAL", "NAND", "OP ON VALID VDD VSS")

    # Fig. 7. The boosted node is the local well of the high-side PMOS devices.
    bst = cell("BOOT", "VIN SAMP SB", "VT")
    for name, kind, nodes, width in (
        ("MPRE", "p18", "UP GATE VDD UP", 12),
        ("MLINK", "p18", "GATE CTRL UP UP", 8),
        ("MPC", "p18", "CTRL SAMP VDD VDD", 4),
        ("MNC", "n18", "CTRL SAMP LO VSS", 4),
        ("MHOLD", "n18", "CTRL GATE LO VSS", 2),
        ("MZERO", "n18", "LO SB VSS VSS", 8),
        ("MFOLLOW", "n18", "LO GATE VIN VSS", 8),
        ("MCLAMP", "n18", "GATE VDD STACK VSS", 8),
        ("MOFF", "n18", "STACK SB VSS VSS", 8),
        ("MS", "n18", "VT GATE VIN VSS", 24)):
        bst.mos(name, kind, nodes, width, .18, max(1, width//4))
    bst.add("CS", "mim2", "UP LO", 20, 20, 1)

    # Fig. 2 and Fig. 10. Only nine transitions for ten comparisons.
    gates = " ".join("G"+str(b) for b in BITS[:-1])
    if mim:
        # Process adaptation. Four coarse weights, then three and two behind bridges.
        straps = " K1B K2B K3B" if preset is not None else ""
        dac = cell("DAC", gates+" SAMP"+straps, "", "TP REF VDD VSS")
        nodes = ("TP", "TM", "TL")
        for i, group in enumerate(GROUPS):
            for j, b in enumerate(group):
                m = 1 << (len(group)-1-j)
                if preset is not None and b <= 3:
                    # During track a low strap forces this bottom plate to ground.
                    # After RB rises the ordinary G decision drives the very same plate.
                    dac.add(f"XTR{b}", "NOR", f"RB K{b}B T{b} VDD VSS")
                    p = 2 if b == 3 else m  # first weight on the middle segment
                    nf = max(1, 3*p//2)
                    dac.mos(f"MIP{b}", "p18", f"U{b} T{b} REF REF", 6*p, fingers=nf)
                    dac.mos(f"MP{b}", "p18", f"B{b} G{b} U{b} REF", 6*p, fingers=nf)
                    for prefix, gate in (("MN", "G"), ("MIN", "T")):
                        dac.mos(prefix+str(b), "n18", f"B{b} {gate}{b} VSS VSS", 3*m,
                                fingers=max(1, 3*m//2))
                else:
                    dac.pair(str(b), "G"+str(b), "B"+str(b), 3*m, "REF", max(1, 3*m//2))
                dac.add("C"+str(b), "mim2", f"{nodes[i]} B{b}", 8, 8, m)
            if i:
                ratio = 1+1/(2**len(group)-1)
                dac.add("CB"+str(i), "mim2", f"{nodes[i-1]} {nodes[i]}", 8, round(8*ratio, 2), 1)
                dac.mos("MR"+str(i), "p18", f"{nodes[i]} RB REF REF", 1)
        dac.add("CFIX", "mim2", "TL REF", 8, 8, 1)
        dac.add("XRB", "INV", "SAMP RB VDD VSS")
    else:
        dac = cell("DAC", gates, "", "TP REF VSS")
        for b, weight in zip(BITS, WEIGHTS):
            scale = max(1, weight*24//256)
            dac.pair(str(b), "G"+str(b), "B"+str(b), scale, "REF", max(1, scale//2))
            dac.add("C"+str(b), "cap", f"TP B{b}", 4.8*weight)
        dac.add("CFIX", "cap", "TP REF", 4.8)
    track = cell("TRACK", "VIP VIN SAMP", "TP TN")
    track.add("XCK", "INV", "SAMP SB VDD VSS")
    for side, other in (("P", "N"), ("N", "P")):
        track.add("XSW"+side, "BOOT", f"VI{side} SAMP SB T{side} VDD VSS")
        track.add("CF"+side, "cap", f"VI{side} T{side}", 5)
        track.add("CX"+side, "cap", f"VI{side} T{other}", 5)
    top = cell("ADC", "VIP VIN SAMP VB", " ".join([*DATA, "DONE"]), "VDD REF VSS")
    top.add("XIN", "TRACK", "VIP VIN SAMP TP TN VDD VSS")
    for side, controls in (("P", POS), ("N", NEG)):
        rails = ["SAMP", f"T{side}", "REF", "VDD", "VSS"] if mim else [f"T{side}", "REF", "VSS"]
        if preset is not None:
            enabled = preset if side == "P" else -preset
            rails[1:1] = ["VSS" if enabled > 0 and enabled & weight else "VDD" for weight in (1, 2, 4)]
        top.add("XCD"+side, "DAC", " ".join(controls+rails))
    top.add("XCMP", "CMP", "TP TN CLKC VB OP ON VALID VDD VSS")
    top.add("XSAR", "SAR", " ".join(["SAMP", "VALID", "OP", "ON", "CLKC", "DONE", *DATA, *POS, *NEG, "VDD", "VSS"]))
    return cells


def _clocked_control(cell, baseline, staged, latch, mim):
    # Static master and slave, transparent on opposite clock phases.
    ff = cell("DFF", "D CK RST", "Q")
    ff.add("XCK", "INV", "CK CB VDD VSS")
    for tag, source, en, eb, result in [("M", "D", "CB", "CK", "MQ"), ("S", "MQ", "CK", "CB", "Q")]:
        ff.add("XI"+tag, "TG", f"{en} {eb} {source} A{tag} VDD VSS")
        ff.add("XN"+tag, "INV", f"A{tag} B{tag} VDD VSS")
        ff.add("XR"+tag, "NOR", f"B{tag} RST {result} VDD VSS")
        ff.add("XF"+tag, "TG", f"{eb} {en} {result} A{tag} VDD VSS")

    # Fig. 10. Update the data before allowing either side to discharge.
    bit = cell("BIT", "DATA STEP SAMP", "Q P N")
    if latch:
        # Track the held comparator decision until this thermometer tap rises.
        # The same tap closes the latch and enables the selected plate driver.
        bit.add("XIM", "TG", "SB STEP DATA AM VDD VSS")
        bit.add("XFM", "TG", "STEP SB Q AM VDD VSS")
        bit.add("XCK", "INV", "STEP SB VDD VSS")
        bit.add("XNM", "INV", "AM QB VDD VSS")
        bit.add("XRM", "NOR", "QB SAMP Q VDD VSS")
    else:
        bit.add("XFF", "DFF", "DATA STEP SAMP Q VDD VSS")
        bit.add("XBAR", "INV", "Q QB VDD VSS")
        bit.add("XWAIT", "BUF", "STEP FIRE VDD VSS")
        bit.add("CWAIT", "cap", "FIRE VSS", 200 if baseline else 240)
    enable = "STEP" if latch else "FIRE"
    for side, data in (("P", "Q"), ("N", "QB")):
        bit.add("XA"+side, "NAND", f"{data} {enable} {side}B VDD VSS")
        bit.pair(side, side+"B", side, 4, fingers=2)

    # Fig. 9. A valid event clocks a single new bit. DONE holds reset after bit 0.
    ctrl = cell("SAR", "SAMP VALID OP ON", " ".join(["CLKC", "DONE", *DATA, *POS, *NEG]))
    ctrl.add("XLP", "NAND", "ON HOLDN HOLD VDD VSS")
    ctrl.add("XLN", "NAND", "OP HOLD HOLDN VDD VSS")
    ctrl.add("XDATA", "BUF", "HOLD BITIN VDD VSS")
    ctrl.add("XVALID", "BUF", "VALID ADV VDD VSS")
    ctrl.add("XSTOP", "NOR", "SAMP DONE RUN VDD VSS")
    ctrl.add("XACK", "INV", "VALID WAITB VDD VSS")
    ack = 39 if latch else 37 if staged else 100 if baseline else 48
    if mim:
        ctrl.mos("MACK", "n18", "VSS WAITB VSS VSS", 8, .7, 2)
    else:
        ctrl.add("CACK", "cap", "WAITB VSS", ack)
    if staged or latch:
        # Experimental migration variant. Add reset load until S7 goes high.
        ctrl.add("XEARLY", "INV", "S7 EARLY VDD VSS")
        ctrl.add("XLOAD", "TG", "EARLY S7 WAITB PLATE VDD VSS")
        if mim:
            ctrl.mos("MEARLY", "n18", "VSS PLATE VSS VSS", 8, .8, 2)
        else:
            ctrl.add("CEARLY", "cap", "PLATE VSS", 42 if latch else 52)
    ctrl.add("XRESET", "NAND", "RUN WAITB RESET VDD VSS")
    ctrl.add("XCLK", "BUF", "RESET CLKC VDD VSS")
    last = "VDD"
    for b in BITS:
        done = "S"+str(b) if b else "DONE"
        ctrl.add("XS"+str(b), "DFF", f"{last} ADV SAMP {done} VDD VSS")
        if b:
            ctrl.add("XB"+str(b), "BIT", f"BITIN {done} SAMP D{b} P{b} N{b} VDD VSS")
        else:
            ctrl.add("XB0", "DFF", "BITIN DONE SAMP D0 VDD VSS")
        last = done


def _dual_control(cell, compact, delayed):
    """Local event storage. A single armed pair can respond to the comparator."""
    for kind, size in (("INV2", 2), ("INV4", 4)):
        cell(kind, "A", "Y").pair("", "A", "Y", size, fingers=size//2)

    clk = cell("NAND3X", "A B", "Y")
    for suffix, mos, nets in (("PA", "p18", "Y A VDD VDD"), ("PB", "p18", "Y B VDD VDD"),
                              ("NA", "n18", "Y A MID VSS"), ("NB", "n18", "MID B VSS VSS")):
        clk.mos("M"+suffix, mos, nets, 6, fingers=3)

    # Precharge YB at sample time. The selected series leg overwrites a weak keeper.
    store = cell("STORE", "EN SET SB", "YB")
    store.mos("MPRE", "p18", "YB SB VDD VDD", 2)
    store.mos("MSET", "n18", "YB SET MID VSS", 2)
    store.mos("MASK", "n18", "MID EN VSS VSS", 2)
    store.add("XK", "INV", "YB KEEP VDD VSS")
    store.mos("MKP", "p18", "YB KEEP VDD VDD", .5, .36)
    store.mos("MKN", "n18", "YB KEEP VSS VSS", .4, .36)

    for kind, plates in (("TAP", True), ("LSB", False)):
        bit = cell(kind, "PREV DP DN ADV NE SB", "STEP Q"+(" P N" if plates else ""))
        bit.add("XF", "INV", "PREV FB VDD VSS")
        bit.add("XA", "NOR", "FB STEP ARM VDD VSS")
        bit.add("XT", "TG", "NE ADV ARM READY VDD VSS")
        for side in "PN":
            bit.add("X"+side, "STORE", f"READY D{side} SB {side}B VDD VSS")
            if plates:
                bit.add("XG"+side, "INV4", f"{side}B {side} VDD VSS")
        bit.add("XOUT", "INV", "PB Q VDD VSS")
        bit.add("XMON", "NAND", "PB NB STEP VDD VSS")

    ctrl = cell("SAR", "SAMP VALID OP ON", " ".join(["CLKC", "DONE", *DATA, *POS, *NEG]))
    ctrl.add("XDP", "INV2", "ON BITIN VDD VSS")
    ctrl.add("XDN", "INV2", "OP DINN VDD VSS")
    if compact:
        ctrl.add("XVAL", "INV4", "NE ADV VDD VSS")
    else:
        ctrl.add("XVAL", "BUF", "VALID ADV VDD VSS")
    ctrl.add("XNE", "INV", "VALID NE VDD VSS")
    ctrl.add("XSB", "INV", "SAMP SB VDD VSS")
    start = "SAMP"
    if delayed:
        # Allow the preset plates to recover once. Keep the inter-bit reset path short.
        for j in range(2):
            ctrl.add(f"XST{j}", "INV", f"{start} START{j} VDD VSS")
            start = f"START{j}"
    ctrl.add("XSTOP", "NOR", f"{start} DONE RUN VDD VSS")
    ctrl.add("XACK", "INV2", "VALID WAITB VDD VSS")
    ctrl.add("XRESET", "NAND3X", "RUN WAITB CLKC VDD VSS")
    if compact:
        # S8 low increases the gate load during the two coarse decisions.
        # Keep the well on VSS, even though the source and drain follow S8.
        ctrl.mos("MEARLY", "n18", "S8 WAITB S8 VSS", 12, fingers=6)
    prev = "VDD"
    for b in BITS:
        step = "S"+str(b) if b else "DONE"
        nets = f"{prev} BITIN DINN ADV NE SB {step} D{b}"
        if b:
            nets += f" P{b} N{b}"
        ctrl.add("XB"+str(b), "TAP" if b else "LSB", nets+" VDD VSS")
        prev = step
