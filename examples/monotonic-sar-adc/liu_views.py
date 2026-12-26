"""Render the converter hierarchy with native wires, symbols and editable devices."""
from pathlib import Path
import sys

from liu_circuit import LIB, TOP, TB, DATA, BITS, WEIGHTS, POS, NEG, GROUPS, Cell, circuit
from liu_sim import tone_frequency, tone_plan


HERE = Path(__file__).resolve().parent
STAGES = HERE.parent / "smic18-mos-stages"
sys.path.insert(0, str(STAGES))
from stage_views import SHARED, SKILL, emit, finish_symbol
from schematic import q, pt, draw_wire, note, pin, place, view_procedure
from gate_views import draw_outline
from straight_routes import cross_coupled_returns, facing_bank, facing_origin, mirrored_pair, series_order, series_rows


DELTA = dict(left=(-1, 0), right=(1, 0), up=(0, 1), down=(0, -1))
ORIENT = dict(left="R0", right="R0", up="R270", down="R90")


LOGIC_SHAPE = {"INV2": "INV", "INV4": "INV", "START": "INV", "PLATE": "INV", "NAND3X": "NAND", "LAST": "NAND",
               "XHOLD": "STORE", "FINE": "TAP"}


def symbol(key, cell):
    key = LOGIC_SHAPE.get(key, key)
    ops, pins = [], {}

    def line(*points):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(" ".join(pt(*p) for p in points)))

    def circle(x, y, r):
        ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(pt(x-r, y-r), pt(x+r, y+r)))

    def label(x, y, s, role="logical label", size=.15):
        ops.append('schCreateSymbolLabel(cv {} {} {} "centerCenter" "R0" "roman" {} "normalLabel")'.format(
            pt(x, y), q(role), q(s), size))

    def terminal(name, side, pos, edge=None):
        x, y = {"left": (0, pos), "right": (width, pos), "up": (pos, height), "down": (pos, 0)}[side]
        dx, dy = DELTA[side]
        if edge is None:
            edge = (x-.875*dx, y-.625*dy)
        pins[name] = dict(xy=[x, y], side=side)
        line((x, y), edge)
        label(x-dx*.4375 if dx else x-.31, y+.15625 if dx else y-dy*.3125, name, "pin name", .10625)

    if key in ("INV", "NAND", "NOR", "BUF"):
        width = {"INV": 3.875, "BUF": 3.75, "NAND": 4.125, "NOR": 4.375}[key]
        height = 3
        kind = {"INV": "inverter", "BUF": "inverter", "NAND": "nand2", "NOR": "nor2"}[key]
        entries, (x, y) = draw_outline(kind, .875, line, circle if key != "BUF" else lambda *a: None)
        for name, point in zip("AB", entries):
            terminal(name, "left", point[1], point)
        terminal("Y", "right", 1.5, (2.75 if key == "BUF" else width-.875, 1.5))
        terminal("VDD", "up", x, (x, y))
        terminal("VSS", "down", x, (x, 3-y))
    elif key == "TG":
        width, height = 3.5, 3
        line((.875, .8125), (2.625, 2.1875), (2.625, .8125), (.875, 2.1875), (.875, .8125))
        terminal("A", "left", 1.5)
        terminal("Y", "right", 1.5)
        terminal("EN", "up", 1.75, (1.75, 1.5))
        terminal("EB", "down", 1.75, (1.75, 1.25))
        circle(1.75, 1.375, .125)
        terminal("VDD", "up", 2.625, (2.625, 2.1875))
        terminal("VSS", "down", 2.625, (2.625, .8125))
    elif key in ("TAP", "LSB", "STORE"):
        store = key == "STORE"
        width, height = (4.5, 4) if store else (5.5, 5.5)
        left, right = .875, width-.875
        line((left, .625), (right, .625), (right, height-.625), (left, height-.625), (left, .625))
        terminal("VDD", "up", width-1.25)
        terminal("VSS", "down", width-1.25)
        coupled = store and "PEER" in cell.ports
        if coupled:
            # The precharge and opposite-side restore PMOS both turn on low.
            for name, x in (("SB", 1.625), ("PEER", 2.5)):
                terminal(name, "up", x, (x, height-.375))
                circle(x, height-.5, .125)
        else:
            terminal("SB", "up", 1.625)
        if store:
            terminal("EN", "left", 2.625)
            terminal("SET", "left", 1.375)
            terminal("YB", "right", 2, (right+.25, 2))
            circle(right+.125, 2, .125)
            label(2.25, 2.375, "HOLD", size=.2)
            line((1.625, 1.4375), (2, 1.4375), (2, 1.8125), (2.875, 1.8125))
        else:
            for n, x in (("NE", 2.5), ("ADV", 3.375)):
                terminal(n, "up", x)
            terminal("Q", "down", 2.625)
            terminal("PREV", "left", 3.75)
            terminal("STEP", "right", 3.75)
            line((1.375, 3.75), (4.125, 3.75))
            line((3.8125, 4), (4.125, 3.75), (3.8125, 3.5))
            title = "FINE" if cell.name.endswith("_FINE") else ("LSB" if key == "LSB" else "BIT")
            label(2.75, 2.875, title, size=.2125)
            for y, side in ((2.625, "P"), (1.5, "N")):
                terminal("D"+side, "left", y)
                if key == "TAP":
                    terminal(side, "right", y)
            # Separate complementary levels. Joining the two traces suggests a short.
            line((1.5, 2), (2.25, 2), (2.25, 2.4375), (4, 2.4375))
            line((1.5, 1.625), (2.25, 1.625), (2.25, 1.1875), (4, 1.1875))
    elif key == "CMP":
        width, height = 5.5, 5
        line((.875, .5), (.875, 4.5), (4.625, 3.625), (4.625, 1.375), (.875, .5))
        for name, side, y in (("TP", "left", 3.5), ("TN", "left", 1.5),
                              ("OP", "right", 3.5), ("ON", "right", 1.5), ("VALID", "right", 2.5)):
            terminal(name, side, y)
        for x in (1.25, 4.25):
            for y in (3.5, 1.5):
                line((x-.1, y), (x+.1, y))
            line((x, 3.4), (x, 3.6))
        for name, x, side in (("VB", 1.625, "up"), ("VDD", 2.75, "up"),
                              ("VSS", 2.75, "down"), ("CLKC", 3.875, "up")):
            y = .5+(x-.875)*.875/3.75
            y = round((y if side == "down" else height-y)*160)/160
            terminal(name, side, x, (x, y))
        label(2.625, 2.5, "CMP", size=.225)
    else:
        width, height = {"DFF": (4, 3.5), "BIT": (4, 4), "BOOT": (4.5, 3.5), "TRACK": (5.25, 5),
                         "DAC": (10, 3.75), "SAR": (10, 8), "ADC": (6.75, 8)}[key]
        left, right = .875, width-.875
        line((left, .625), (right, .625), (right, height-.625), (left, height-.625), (left, .625))
        def side(which, values):
            for name, y in values:
                terminal(name, which, y)
        if key == "DFF":
            side("left", [("D", 2.25), ("CK", 1.25)])
            side("right", [("Q", 2.25)])
            line((left, 1.0625), (1.125, 1.25), (left, 1.4375))
            label(2, 1.9375, "DFF", size=.2)
            terminal("RST", "down", 1.625)
        elif key == "BIT":
            side("left", [("DATA", 2)])
            side("right", [("P", 2.75), ("N", 1.25)])
            terminal("STEP", "up", 1.625)
            side("down", [("SAMP", 1.375), ("Q", 2.125)])
            label(2, 2.3125, "LAT" if "XIM" in cell.parts else "D", size=.2)
            line((1.5, 1.625), (2.25, 1.625), (2.25, 1.875), (2.625, 1.875))
            line((2.25, 1.625), (2.25, 1.375), (2.625, 1.375))
        elif key in ("BOOT", "TRACK"):
            pairs = [("VIN", "VT", 1.75)] if key == "BOOT" else [("VIP", "TP", 3.5), ("VIN", "TN", 1.5)]
            for a, b, y in pairs:
                terminal(a, "left", y)
                terminal(b, "right", y)
                x = width/2
                line((left+.25, y), (x-.375, y), (x+.3125, y+.3125))
                line((x+.375, y), (right-.25, y))
                circle(x+.375, y, .05625)
            if key == "BOOT":
                terminal("SB", "down", 1.5)
                label(2.25, 1.1875, "BOOT")
            else:
                label(2.625, 2.5, "S / H", size=.2)
            terminal("SAMP", "up", 1.625)
        elif key == "DAC":
            terminal("TP", "left", 1.875)
            straps = [n for n in cell.ports if n.startswith("K")]
            terminal("REF", "up", 3 if straps else 5)
            terminal("VSS", "right", 1.875)
            if "SAMP" in cell.ports:
                terminal("SAMP", "up", 1.5 if straps else 2)
                terminal("VDD", "up", 4.5 if straps else 8)
                if "VCAL" in cell.ports:
                    terminal("VCAL", "up", 5.625)
                for n in straps:
                    bit = int(n[1:-1])
                    terminal(n, "up", 1.5+.875*BITS.index(bit))
                label(5, 2.75, "4 + 3 + 2 MIM    /    0.5 LSB trim" if "CTRIM" in cell.parts else "MIM    /    4 + 3 + 2")
                line((left+.25, 1.875), (1.375, 1.875), (1.375, 2.1875), (4.4375, 2.1875))
                line((4.6875, 2.1875), (7.0625, 2.1875))
                line((7.3125, 2.1875), (8.5, 2.1875))
                for x in (4.4375, 4.6875, 7.0625, 7.3125):
                    line((x, 2), (x, 2.375))
            else:
                label(5, 2.75, "512 Cu    /    256 ... 1 + 1")
                line((left+.25, 1.875), (1.375, 1.875), (1.375, 2.1875), (8.5, 2.1875))
            for i, b in enumerate(BITS[:-1]):
                x = 1.5+.875*i
                terminal("G"+str(b), "down", x)
                line((x, 2.1875), (x, 1.625))
                line((x, 1.375), (x, 1))
                for y in (1.625, 1.375):
                    line((x-.25, y), (x+.25, y))
        elif key == "SAR":
            side("left", [("SAMP", 7), ("CLKC", 6), ("OP", 5), ("VALID", 4), ("ON", 3)])
            side("right", [(n, 6.5-.5*i) for i, n in enumerate([*DATA, "DONE"])])
            for edge, group in (("up", POS), ("down", NEG)):
                side(edge, [(n, 1.5+.875*i) for i, n in enumerate(group)])
            side("left", [("VDD", 2), ("VSS", 1)])
            label(5, 5.5, "Asynchronous SAR", size=.3)
            label(5, 4.8125, "Dual-rail capture" if "XDP" in cell.parts else "VALID advances one bit", size=.1625)
            for i in range(10):
                x = 2.5+i*.5625
                line((x, 3.875), (x+.375, 3.875), (x+.375, 3.375), (x, 3.375), (x, 3.875))
                if i != 9:
                    line((x+.375, 3.625), (x+.5625, 3.625))
            label(5, 2.5, "MSB first    /    10 decisions", size=.15625)
        elif key == "ADC":
            side("left", [("VIP", 5.5), ("VIN", 4.5), ("SAMP", 3), ("VB", 1.75)])
            side("right", [(n, 6.5-.5*i) for i, n in enumerate([*DATA, "DONE"])])
            terminal("REF", "up", 2)
            if "VCAL" in cell.ports:
                terminal("VCAL", "up", 3.625)
            label(3.375, 6.4375, "10-bit SAR", size=.275)
            line((1.875, 4), (1.875, 6), (3.5, 5), (1.875, 4))
            for y in (5.5, 4.5):
                line((1.125, y), (1.875, y))
                line((2.0625, y), (2.25, y))
            line((2.15625, 5.40625), (2.15625, 5.59375))
            line((3.5, 5), (4.0625, 5))
            line((4.0625, 5.625), (5.25, 5.625), (5.25, 4.375), (4.0625, 4.375), (4.0625, 5.625))
            label(4.65625, 5, "SAR")
            line((4.625, 4.375), (4.625, 2.9375), (3.625, 2.9375))
            line((3.625, 2.375), (3.625, 3.5), (2.5, 3.5), (2.5, 2.375), (3.625, 2.375))
            label(3.0625, 2.9375, "DAC")
            line((2.5, 2.9375), (1.5, 2.9375), (1.5, 4.5))
            label(3.375, 1.5, "Monotonic", size=.18)
        if key not in ("SAR", "DAC"):
            terminal("VDD", "up", width-1.25)
            terminal("VSS", "down", width-1.25)
    return finish_symbol(ops, pins, cell.ports, width, cell.name, height, LIB)


class Sheet:
    """Route a functional branch by looking up the actual master anchors."""
    def __init__(self, cell, cells, symbols, pdk, statistical=False):
        self.cell, self.cells, self.symbols, self.pdk = cell, cells, symbols, pdk
        self.statistical = statistical
        self.ops, self.parts, self.ends = [], {}, {}
        self.used, self.ports = set(), set()

    def text(self, x, y, value, size=.15625):
        self.ops.append(note(x, y, value, size))

    def put(self, name, x, y, orient="R0"):
        kind, nodes, sizes = self.cell.parts[name]
        params, library, master = {}, "analogLib", kind
        origin = x, y
        if kind in self.cells:
            library, master = LIB, self.cells[kind].name
            spec = self.symbols[kind]
            terms = dict(zip(self.cells[kind].ports, nodes))
            if len(spec) != len(nodes):
                raise ValueError(name+" pin count")
            for n, p in spec.items():
                a, b = p["xy"]
                side = p["side"]
                if orient == "MX":
                    b = -b
                    side = {"up": "down", "down": "up"}.get(side, side)
                if orient == "MY":
                    a = -a
                    side = {"left": "right", "right": "left"}.get(side, side)
                self.ends[name+"."+n] = ((x+a, y+b), side, terms[n])
        elif kind in ("p18", "n18"):
            w, length, nf = sizes
            params = dict(l=f"{length:g}u", fw=f"{w/nf:g}u", fingers=str(nf), m="1")
            library = self.pdk
            terms = dict(zip("DGSB", nodes))
            left = orient == "R0"
            origin = (x-.25 if left else x+.25, y)
            for k, u, v, side in (("G", *origin, "left" if left else "right"),
                                  ("B", x, y, "right" if left else "left"),
                                  ("D" if kind == "p18" else "S", x, y-.1875, "down"),
                                  ("S" if kind == "p18" else "D", x, y+.1875, "up")):
                self.ends[name+"."+k] = ((u, v), side, terms[k])
        elif kind == "gnd":
            terms = {"gnd!": "gnd!"}
            self.ends[name+".gnd!"] = ((x, y), "up", "gnd!")
        else:
            terms = dict(zip(("PLUS", "MINUS"), nodes))
            if kind == "cap":
                params = dict(c=f"{sizes[0]:g}f")
            elif kind == "mim2":
                library = self.pdk
                params = dict(calculatedParam="Capacitance", w=f"{sizes[0]}u", l=f"{sizes[1]}u", m=str(sizes[2]))
            else:
                params = sizes[0]
            for i, k in enumerate(terms):
                pos = (x+.375*i, y) if orient == "R90" else (x, y-.375*i)
                side = (("left", "right") if orient == "R90" else ("up", "down"))[i]
                self.ends[name+"."+k] = (pos, side, terms[k])
        if library == self.pdk and self.statistical:
            master += "_ckt"
        place(self.ops, self.parts, name, library, master, list(origin), orient, terms, params, library == self.pdk)
        return self

    def port(self, name, xy, side):
        if name in self.ports:
            raise ValueError("Duplicate pin "+name)
        self.ports.add(name)
        orient = ORIENT[side]
        if side == "left" and self.cell.ports[name] == "output":
            orient = "R180"
        self.ops.append(pin(name, xy, orient, self.cell.ports))

    def follow(self, end, inst, pin_name, gap, *, mirror=False):
        anchor, side, net = self.ends[end]
        kind, nodes, _ = self.cell.parts[inst]
        if dict(zip(self.cells[kind].ports, nodes))[pin_name] != net:
            raise ValueError("Not on the same signal path")
        pin = self.symbols[kind][pin_name]
        if mirror:
            x, y = pin["xy"]
            pin = dict(xy=(-x, y), side={"left": "right", "right": "left"}[pin["side"]])
        point = facing_origin(anchor, side, pin, gap)
        return self.put(inst, *point, "MY" if mirror else "R0")

    def path(self, *points, label=None, at=None, align="lowerLeft"):
        pts, nets = [], set()
        for p in points:
            if isinstance(p, str):
                self.used.add(p)
                p, _, n = self.ends[p]
                nets.add(n)
            if not pts or p != pts[-1]:
                pts.append(p)
        if len(nets) > 1 or not nets or len(pts) < 2:
            raise ValueError((self.cell.name, points, nets))
        if any(a != u and b != v for (a, b), (u, v) in zip(pts, pts[1:])):
            raise ValueError((self.cell.name, points, pts))
        # A label anchored at the drain can hide the PDK's W/L and finger count.
        if label and at is None and len(pts) == 2 and pts[0][0] == pts[1][0]:
            at = pts[0][0], (pts[0][1]+pts[1][1])/2
        self.ops.append(draw_wire(pts, next(iter(nets)) if label else None, at, align))

    def stub(self, end, length=.75, port=False):
        (x, y), side, n = self.ends[end]
        dx, dy = DELTA[side]
        target = x+length*dx, y+length*dy
        if port:
            self.port(n, target, side)
        # Native ports already print their names at the end of the stub.
        self.path(end, target, label=not port, at=target,
                  align="lowerRight" if dx == -1 else "lowerLeft")

    def complete(self):
        if set(self.cell.parts) != set(self.parts):
            raise ValueError((self.cell.name, set(self.cell.parts)^set(self.parts)))
        for end, (_, side, n) in self.ends.items():
            if end in self.used:
                continue
            external = n in self.cell.ports and n not in self.ports
            self.stub(end, 1 if external else (.75 if side in ("left", "right") else .4375), external)
        if self.ports != set(self.cell.ports):
            raise ValueError((self.cell.name, set(self.cell.ports)-self.ports))
        return self.ops


def pair(s, tag, x, mid, flip=False, dy=1):
    """Place an aligned inverting leg. Return the input strap and the drain tap."""
    p, n = "MP"+tag, "MN"+tag
    orient = "MY" if flip else "R0"
    s.put(p, x, mid+dy, orient).put(n, x, mid-dy, orient)
    a = x+(.875 if flip else -.875)
    s.path(p+".G", (a, mid+dy), (a, mid-dy), n+".G")
    s.path(p+".D", n+".D")
    return (a, mid), (x, mid)


def tap(s, end, point, target, side=None, label=True):
    """Connect an already drawn branch to a terminal without retracing its wire."""
    n = s.ends[end][2]
    if side:
        s.port(n, target, side)
    right = target[0] < point[0]
    at = (point[0]+target[0])/2, (point[1]+target[1])/2
    s.ops.append(draw_wire([point, target], n if label else None, at, "lowerRight" if right else "lowerLeft"))


def latch_bit(s):
    # Keep Q and QB on opposite sides of the latch. Loop back above the data path.
    s.put("XIM", 1, 8.5).follow("XIM.Y", "XNM", "A", 2).follow("XNM.Y", "XRM", "A", 2.125)
    s.put("XFM", 10.25, 13.5, "MY")
    s.put("XCK", 1, 2)
    s.path("XIM.Y", "XNM.A", label=True, at=(5.75, 10))
    s.path("XFM.Y", (5.375, 15), (5.375, 10))
    s.path("XNM.Y", "XRM.A", label=True, at=(11.75, 10))
    s.follow("XRM.Y", "XAP", "A", 3.875)
    s.path("XRM.Y", "XAP.A", label=True, at=(19.125, 9.5))
    s.path("XFM.A", (17.875, 15), (17.875, 9.5))
    tap(s, "XRM.Y", (19, 9.5), (19, 12), "up")
    s.put("XAN", s.ends["XAP.A"][0][0], 2)
    s.path("XAN.A", (11.25, 4), (11.25, 10))
    for k in ("P", "N"):
        driver = "XA"+k+".Y"
        (x, y), _, _ = s.ends[driver]
        gate, out = pair(s, k, x+3.5, y)
        s.path(driver, gate, label=True, at=(x+.875, y))
        tap(s, "MN"+k+".D", out, (out[0]+2, y), "right")
    s.text(.5, 17.875, "STEP low    /    track decision", .2625)
    s.text(15, 17.875, "STEP high    /    hold and switch one side", .2625)
    s.text(.5, 6.625, "SB = inverse STEP", .175)
    s.text(12.5, 1, "P discharges for Q = 1    /    N for Q = 0", .1875)


def logic(key, s):
    key = LOGIC_SHAPE.get(key, key)
    if key in ("INV", "BUF"):
        tag = "" if key == "INV" else "I"
        left, out = pair(s, tag, 3, 3)
        tap(s, "MP"+tag+".G", left, (.5, 3), "left")
        if key == "BUF":
            other, _ = pair(s, "O", 7, 3)
            tap(s, "MPI.D", out, other)
            out = (7, 3)
        tap(s, "MN"+("O" if tag else "")+".D", out, (out[0]+2, 3), "right")
    elif key == "TG":
        s.put("MP", 3, 4).put("MN", 3, 1.75)
        s.path("MP.D", "MN.D")
        tap(s, "MP.D", (3, 3), (5, 3), "right")
        s.text(1.25, 6, "EN high    A to Y")
    elif key in ("NAND", "NOR"):
        par, stack, y1, y2, y3 = (("MP", "MN", 6, 3.25, 1.25) if key == "NAND"
                                  else ("MN", "MP", 1.25, 6, 4))
        s.put(par+"A", 2, y1).put(par+"B", 5, y1, "MY")
        s.put(stack+"A", 3.5, y2).put(stack+"B", 3.5, y3, "MY")
        s.path(stack+"A."+("S" if par == "MP" else "D"), stack+"B."+("D" if par == "MP" else "S"),
               label=True, at=(3.5, (y2+y3)/2))
        mid = 4.625 if par == "MP" else 2.625
        s.path(par+"A.D", (2, mid), (5, mid), par+"B.D")
        s.path(stack+("A.D" if par == "MP" else "B.D"), (3.5, mid))
        tap(s, par+"A.D", (5, mid), (7, mid), "right")
    elif key == "DFF":
        for j, tag in enumerate("MS"):
            x = 1+18*j
            s.put("XI"+tag, x, 6).put("XN"+tag, x+5.25, 6).put("XR"+tag, x+11, 6)
            s.put("XF"+tag, x+8.75, .75, "MY")
            s.path("XI"+tag+".Y", "XN"+tag+".A", label=True)
            s.path("XN"+tag+".Y", (x+10, 7.5), (x+10, 8), "XR"+tag+".A", label=True, at=(x+9.25, 7.5))
            s.path("XF"+tag+".Y", (x+4.25, 2.25), (x+4.25, 7.5))
            s.path("XF"+tag+".A", (x+16.25, 2.25), (x+16.25, 7.5))
            if tag == "S":
                s.path("XRM.Y", "XIS.A", label=True)
                s.path("XRS.Y", (x+17.75, 7.5), label=True)
                s.port("Q", (x+17.75, 7.5), "right")
            s.text(x, 11, "Master   /   CK low" if j == 0 else "Slave   /   CK high", .25)
        s.put("XCK", 15.875, -.875)
    elif key == "BIT" and "XIM" in s.cell.parts:
        latch_bit(s)
    elif key == "BIT":
        s.put("XFF", 2, 7.25).put("XBAR", 9, 3.5).put("XWAIT", 2, 1)
        s.path("XFF.Q", (7.5, 9.5), (7.5, 5), "XBAR.A")
        s.put("CWAIT", 7, 2.25)
        s.path("XWAIT.Y", (7, 2.5), "CWAIT.PLUS", label=True)
        s.text(7.75, 2.125, f"{s.cell.parts['CWAIT'][2][0]} fF", .125)
        for tag, y in (("P", 9.5), ("N", 5)):
            s.put("XA"+tag, 15, y-2)
            a, out = pair(s, tag, 22.5, y-.5)
            tap(s, "MP"+tag+".G", (19.125, y-.5), a)
            s.used.add("XA"+tag+".Y")
            tap(s, "MN"+tag+".D", out, (24.5, y-.5), "right")
        s.path("XBAR.Y", "XAN.A", label=True)
        s.path("XAP.A", (7.5, 9.5), label=True, at=(10, 9.5))
        tap(s, "XFF.Q", (9, 9.5), (9, 11.25), "up")
        s.text(1, 12.625, "Capture decision", .21875)
        s.text(15, 12.625, "Enable one discharge path", .21875)


def comparator(s, legacy=False):
    s.text(-1, 14.25, "PMOS input comparator", .225)
    s.text(12.25, 14.25, "CLKC high   /   reset")
    s.put("MB", 9, 13).put("M7", 9, 11)
    if not legacy:
        s.stub("MB.S", .875, True)
        s.text(1, 10.75, "TP > TN", .1875)
        s.text(1, 10.25, "OP high   ON low")
        s.text(15, 10.75, "TN > TP", .1875)
        s.text(15, 10.25, "ON high   OP low")
    s.path("MB.D", "M7.S", label=True, at=(9, 12))
    s.path("M7.D", (9, 9.75), label=True, at=(9, 10.125))
    s.put("M1", 6, 8.75).put("M2", 12, 8.75, "MY")
    s.path("M1.S", (6, 9.75), (12, 9.75), "M2.S")
    for i, tag in enumerate("PN"):
        a = 1 if not i else -1
        x, r, col = 9-3*a, 9-6*a, 9-9*a
        inp, cross, reset = ("M"+str(n+i) for n in (1, 3, 5))
        s.put(cross, x, 4, "MY" if not i else "R0")
        if not legacy and not i:
            s.stub(cross+".S", .875, True)
        s.put(reset, r, 4, "R0" if not i else "MY")
        s.path(inp+".D", cross+".D", label=True, at=(x, 7.5))
        gate, out = pair(s, tag, col, 6.5, not i)
        s.path(reset+".D", (r, 6.5), gate)
        tap(s, inp+".D", (r, 6.5), (x, 6.5), label=False)
        # At fit-to-window the inverter's short gap can make the input strap
        # look continuous with the output. Take the output from a separate tee.
        level = out[1] if legacy else out[1]-.4375
        tap(s, "MP"+tag+".D", (col, level), (col-a*1.75, level), "left" if not i else "right")
        dx = x+1.25*a
        y = 5.75-.875*i
        s.path(cross+".G", (dx, 4), (dx, y), (18-x, y))
    s.put("XVAL", 7, -.625)
    s.text(12.875, .75, "VALID starts the next bit" if legacy else "Either output low sets VALID")


def boot(s):
    s.text(.5, 12.25, "Precharge", .225)
    s.text(8, 12.25, "Boost and isolate", .225)
    s.text(14.75, 12.25, "Gate reset", .225)
    s.put("MPC", 2.75, 8.75).put("MNC", 2.75, 5.25)
    s.path("MPC.D", "MNC.D", label=True, at=(2.75, 7.5))
    s.path("MPC.G", (1.5, 8.75), (1.5, 5.25), "MNC.G")
    tap(s, "MPC.G", (1.5, 7), (0, 7), "left")
    s.put("MPRE", 6.25, 10.5, "MY").put("CS", 6.25, 6.5)
    s.text(7.25, 6.25, "20 x 20 um", .125)
    s.path("MPRE.D", "CS.PLUS", label=True, at=(6.25, 8.25))
    s.put("MLINK", 10.5, 8.125).put("MHOLD", 10.5, 5.25, "MY")
    s.path("MLINK.S", (10.5, 9.25), (6.25, 9.25))
    s.put("MZERO", 6.25, 1.5)
    s.path("CS.MINUS", "MZERO.D", label=True, at=(6.25, 4.25))
    s.path("MNC.S", (2.75, 3.125), (6.25, 3.125))
    s.path("MHOLD.S", (10.5, 3.75), (6.25, 3.75))
    s.put("MCLAMP", 16.5, 10.5).put("MOFF", 19, 8.75)
    s.path("MCLAMP.S", (16.5, 9.75), (19, 9.75), "MOFF.D", label=True, at=(17.5, 9.75))
    s.path("MLINK.D", (10.5, 7), (14.5, 7), (14.5, 11.375), (16.5, 11.375), "MCLAMP.D",
           label=True, at=(12.5, 7))
    s.put("MFOLLOW", 14.75, 3.75, "MY").put("MS", 19, 3.75)
    s.path("MFOLLOW.G", "MS.G", label=True, at=(16.75, 3.75))
    s.path("MFOLLOW.D", (14.75, 4.5), (12.875, 4.5), (12.875, 3.75), (10.5, 3.75))
    s.path("MFOLLOW.S", (14.75, 2.125), (19, 2.125), "MS.S")
    tap(s, "MS.S", (16.75, 2.125), (16.75, .625), "down")
    s.text(17.875, 1.25, "Sample path", .15625)


def switch_pair(s):
    # Derive the mirror axis from the clock output and actual child anchors.
    clock, = (k for k, (kind, _, _) in s.cell.parts.items() if kind == "INV")
    s.put(clock, 0, 4)
    out = clock+".Y"
    (x, y), _, phase = s.ends[out]
    center = (x+4, y)
    paths = {}
    for name, (kind, nets, _) in s.cell.parts.items():
        if name == clock:
            continue
        pins = s.symbols[kind]
        by_pin = dict(zip(s.cells[kind].ports, nets))
        paths[name] = [(pins[k]["xy"], pins[k]["side"], by_pin[k]) for k in ("VIN", "VT", "SB")]
    if any(p[-1][-1] != phase for p in paths.values()):
        raise ValueError("The clock inverter must drive both switches")
    for inst, placement in mirrored_pair(paths, "VIP", center, 3).items():
        s.put(inst, *placement)
        for pin, dx in ((".VIN", -1), (".VT", 1)):
            (u, v), side, signal = s.ends[inst+pin]
            target = (u+2*dx, v)
            s.path(inst+pin, target, label=True, at=(u+dx-.25, v))
            s.port(signal, target, side)
        s.path(inst+".SB", center)
    s.path(out, center, label=True, at=(x+1, y))
    s.text(0, 11.875, "Differential sampler    /    bootstrapped switches", .21875)


def sampler(s):
    if "CFP" not in s.cell.parts:
        return switch_pair(s)
    s.put("XCK", -2.75, 5.5)
    for tag, y in (("P", 11), ("N", 3)):
        s.put("XSW"+tag, 6, y-1.75)
        for prefix, yy in (("CF", y+2.875), ("CX", y-2.875)):
            s.put(prefix+tag, 8, yy, "R90")
            s.text(8.75, yy+.25, "5 fF", .125)
            fork = 3.5 if prefix == "CF" else 4.25
            s.path(prefix+tag+".PLUS", (fork, yy), (fork, y))
            if prefix == "CF":
                s.path(prefix+tag+".MINUS", (13, yy), (13, y))
        s.path("XSW"+tag+".VIN", (1.5, y), label=True, at=(2.25, y))
        s.port("VI"+tag, (1.5, y), "left")
        s.path("XSW"+tag+".VT", (16, y), label=True, at=(14, y))
        s.port("T"+tag, (16, y), "right")
    s.path("CXP.MINUS", (14.5, 8.125), (14.5, 3))
    s.path("CXN.MINUS", (17.5, .125), (17.5, 12.375), (14.5, 12.375), (14.5, 11))
    s.text(1, 15.25, "Differential sampling    /    direct and cross coupling", .225)


def array(s):
    if "SAMP" in s.cell.ports:
        return split_array(s)
    for i, (b, weight) in enumerate(zip(BITS, WEIGHTS)):
        x, tag = 2.5+3.875*i, str(b)
        a, out = pair(s, tag, x, 3.25)
        tap(s, "MP"+tag+".G", a, (x-2.25, 3.25), "left")
        s.put("C"+tag, x, 7.25)
        s.path("C"+tag+".MINUS", (x, 5.875), (x+1.375, 5.875), (x+1.375, 3.25), out,
               label=True, at=(x+1.375, 4.75))
        s.path("C"+tag+".PLUS", (x, 8.375))
        s.text(x-.5, 9, f"{weight} Cu", .18125)
    s.put("CFIX", 37.375, 7.25)
    s.path("CFIX.PLUS", (37.375, 8.375), (.25, 8.375), label=True, at=(.875, 8.375))
    s.port("TP", (.25, 8.375), "left")
    s.text(36.875, 9, "1 Cu")
    s.text(36.625, 5.75, "Fixed")
    s.text(1.25, 10.25, "Monotonic CDAC    /    512 Cu", .25)
    s.text(15, 10.25, "Cu = 4.8 fF    /    G9 high discharges 256 Cu", .1875)


def preset_switch(s, tag, x):
    """Draw the series precharge switches and the two parallel pull-downs."""
    p, n, hold, sink = (prefix+tag for prefix in ("MP", "MN", "MIP", "MIN"))
    s.put(hold, x, 5.75).put(p, x, 4.125).put(n, x, 2.25).put(sink, x+2.625, 2.25)
    s.path(hold+".D", p+".S", label=True)
    s.path(p+".D", n+".D")
    s.path(p+".G", (x-.875, 4.125), (x-.875, 2.25), n+".G")
    tap(s, p+".G", (x-.875, 3.25), (x-2.25, 3.25), "left")
    s.path(sink+".D", (x+2.625, 3.25), (x, 3.25))
    s.put("C"+tag, x, 7.25)
    s.path("C"+tag+".MINUS", (x+1.375, 6.875), (x+1.375, 3.25), label=True, at=(x+1.375, 4.875))
    gate = "XTR"+tag
    s.put(gate, x-3.125, -4.375)
    s.path(gate+".Y", (x+1.625, -2.875), (x+1.625, 2.25), sink+".G",
           label=True, at=(x+1.625, .125))
    s.stub(hold+".G", 1.25)


def trim_caption(s, tag, plate, x):
    """Read the actual control strap and precharge legs, including their finger counts."""
    select = s.cell.parts["XTR"+tag][1][1]
    s.text(x-1.5, .6875, f"{select} / {plate}", .2)
    for kind, y in (("P", .0625), ("N", -.4375)):
        width, _, nf = s.cell.parts["MI"+kind+tag][2]
        s.text(x-1.5, y, f"{kind}  {nf} x {width/nf:g} um", .16875)


def split_array(s):
    """One continuous signal path through two series capacitors. Precharge from above."""
    x, y, pitch = 2.5, 8.375, 3.875
    recovery = s.cell.parts["MP8"][2][0] == s.cell.parts["MP9"][2][0]
    trim = "CTRIM" in s.cell.parts
    start = (.25, y)
    s.port("TP", start, "left")
    s.put("XRB", 5, 11)
    s.text(1, 16.25, "Track   /   SAMP high precharges both inner nodes", .2625)
    s.text(19.5, 16.25, "Convert   /   G high discharges one bottom plate", .2625)
    s.text(34.5, 16.25, "1 U = 127.36 fF    /    8 x 8 um", .225)
    for i, group in enumerate(GROUPS):
        if i:
            bridge, switch = "CB"+str(i), "MR"+str(i)
            s.put(bridge, x-.5, y, "R90")
            s.path(bridge+".PLUS", start, label=True, at=(x-2, y))
            units = 8 if trim and bridge == "CB2" else 2**len(group)
            s.text(x-1.5, y+1.375, "Bridge  %d / %d" % (units, units-1))
            start = bridge+".MINUS"
            x += 3
            # Give the precharge tap its own T. Two opposite stubs can merge
            # before the rail is drawn and become a non-connecting crossing.
            s.put(switch, x+1.625, 12.5)
            s.path(switch+".D", (x+1.625, y))
            if i == 1:
                s.path("XRB.Y", switch+".G", label=True, at=(11, 12.5))
                fork = x-2
            else:
                s.path(switch+".G", (x, 12.5), (x, 14.5), (fork, 14.5), (fork, 12.5))
        s.text(x+(2.5 if i else 6), 10.625, "Bits %d ... %d" % (group[0], group[-1]), .225)
        for b in group:
            tag = str(b)
            preset = "XTR"+tag in s.cell.parts and not (trim and b == 3)
            if preset:
                preset_switch(s, tag, x)
                if trim:
                    trim_caption(s, tag, "B"+tag, x)
            else:
                a, out = pair(s, tag, x, 3.25)
                tap(s, "MP"+tag+".G", a, (x-(1.875 if recovery else 2.25), 3.25), "left")
                s.put("C"+tag, x, 7.25)
                # A collinear output and the next gate can look shorted at fit-to-window.
                if recovery:
                    out = (x, 3.6875)
                    s.text(x-1.125, .6875, "G"+tag+"    /    B"+tag, .21875)
                    for part, level in (("P", .0625), ("N", -.4375)):
                        width, _, nf = s.cell.parts["M"+part+tag][2]
                        s.text(x-1.125, level, f"{part}   {nf} x {width/nf:g} um", .1875)
                s.path("C"+tag+".MINUS", (x, 5.875), (x+1.375, 5.875), (x+1.375, out[1]), out,
                       label=True, at=(x+1.375, 4.75))
            s.path("C"+tag+".PLUS", (x, y))
            s.text(x+.375, 8.875, "%d U" % s.cell.parts["C"+tag][2][-1], .18125)
            x += 6.75 if preset else pitch
    if trim:
        s.put("CTRIM", x, 7.25)
        s.path("CTRIM.PLUS", (x, y))
        s.text(x-.625, 9, "1 U   trim")
        s.put("MIP3", x, 4.25, "MY").put("MIN3", x, 2.25, "MY")
        s.path("MIP3.D", "MIN3.D")
        s.path("CTRIM.MINUS", (x-1.375, 6.875), (x-1.375, 3.25), (x, 3.25),
               label=True, at=(x-1.375, 5))
        s.put("XTR3", x-3.625, -4.375)
        s.path("XTR3.Y", (x+1.25, s.ends["XTR3.Y"][0][1]), (x+1.25, 4.25), "MIP3.G",
               label=True, at=(x+1.25, .25))
        s.path("MIN3.G", (x+1.25, 2.25))
        trim_caption(s, "3", "BT", x)
        x += pitch
    s.put("CFIX", x, 7.25)
    s.path("CFIX.PLUS", (x, y), start, label=True, at=(x-1.75, y))
    s.text(x-.625, 9, "1 U   fixed")
    if "K1B" in s.cell.ports:
        s.text(2, -1.875, "Offset preset during track", .25)
        if trim:
            s.text(2, -2.875, "K3B / K2B / K1B low    /    B2, B1, BT    /    2, 1, 0.5 LSB", .2)
        elif "VCAL" in s.cell.ports:
            s.text(2, -2.875, "K3B / K2B / K1B low    /    2, 1, 0.5 LSB nominal at VCAL = REF/2", .2)
        else:
            s.text(2, -2.875, "K3B / K2B / K1B low selects 4 / 2 / 1 LSB", .2)
        s.text(2, -3.875, "RB high restores the selected plates before the first comparison", .2)


def decision_columns(cell, cells, valid="VALID", seed="VDD"):
    """Follow the token from the seed. Each Q drives one bit's STEP or final CK."""
    parts = {name: (kind, dict(zip(cells[kind].ports, nodes)))
             for name, (kind, nodes, _) in cell.parts.items() if kind in cells}
    clocks = [pins["Y"] for kind, pins in parts.values() if kind == "BUF" and pins["A"] == valid]
    if len(clocks) != 1:
        raise ValueError("Expected one buffered advance clock")
    advance = clocks[0]
    stages, mates = {}, {}
    for name, (kind, pins) in parts.items():
        if kind == "DFF" and pins["CK"] == advance:
            stages[name] = pins["D"], pins["Q"]
        elif kind in ("BIT", "DFF"):
            net = pins["STEP" if kind == "BIT" else "CK"]
            if net in mates:
                raise ValueError("More than one decision cell on "+net)
            mates[net] = name
    order = series_order(stages, seed)
    if {stages[n][1] for n in order} != set(mates):
        raise ValueError("Missing or unpaired decision cell")
    columns = [(n, mates[stages[n][1]]) for n in order]
    if any(parts[d][0] != ("DFF" if i == len(order)-1 else "BIT")
           for i, (_, d) in enumerate(columns)):
        raise ValueError("Only the last decision goes directly to a flip-flop")
    return columns


def delay_gate(s, name, x, y):
    drain, _, source, body = s.cell.parts[name][1]
    if drain != source:
        raise ValueError("Expected a MOS capacitor with a common source and drain")
    s.put(name, x+1.5, y-1.75)
    s.path(name+".G", (x, y-1.75), (x, y))
    turn = x+3 if body == source else x+3.75
    s.path(name+".D", (x+1.5, y-1), (turn, y-1), (turn, y-2.5),
           (x+1.5, y-2.5), name+".S")
    if body == source:
        s.path(name+".B", (turn, y-1.75))
    else:
        s.stub(name+".B", .875)
    tap(s, name+".S", (x+1.5, y-2.5), (x+1.5, y-3.125))


def sar_logic(s):
    # Upper section is the completion loop. Lower columns are in conversion order.
    s.put("XDATA", 8, 22).put("XLP", 1, 22).put("XLN", 1, 17)
    s.path("XLP.Y", "XDATA.A", label=True, at=(5.5, 23.5))
    s.path("XLN.Y", (5.875, 18.5), (5.875, 21.25), (-.125, 21.25),
           (-.125, 23), "XLP.B", label=True, at=(4.25, 21.25))
    s.path("XLN.B", (-.875, 18), (-.875, 20.625), (6.875, 20.625), (6.875, 23.5))
    s.put("XVALID", 18, 20)
    s.put("XACK", 28, 17)
    if "CACK" in s.cell.parts:
        s.put("CACK", 33.5, 18)
    s.put("XSTOP", 28, 22).put("XRESET", 36, 20).put("XCLK", 43, 20)
    s.path("XACK.Y", (34.5, 18.5), (34.5, 21), "XRESET.B", label=True, at=(32.25, 18.5))
    if "MACK" in s.cell.parts:
        delay_gate(s, "MACK", 33.5, 18.5)
    else:
        s.path("CACK.PLUS", (33.5, 18.5))
        s.text(34.125, 17.875, f"{s.cell.parts['CACK'][2][0]} fF", .15625)
    s.path("XSTOP.Y", (34.5, 23.5), (34.5, 22), "XRESET.A", label=True, at=(33, 23.5))
    s.path("XRESET.Y", "XCLK.A", label=True, at=(41, 21.5))
    s.text(1, 26.75, "Hold decision", .25)
    s.text(18, 26.75, "Advance", .25)
    s.text(28, 26.75, "Comparator reset and settling delay", .25)
    if "XEARLY" in s.cell.parts:
        s.text(51, 26.75, "Extra reset load until S7", .25)
        s.put("XEARLY", 51, 23).put("XLOAD", 57, 18.5)
        if "CEARLY" in s.cell.parts:
            s.put("CEARLY", 62.25, 19.5)
        s.path("XEARLY.Y", (58.75, 24.5), "XLOAD.EN", label=True, at=(56, 24.5))
        if "MEARLY" in s.cell.parts:
            s.path("XLOAD.Y", (62.25, 20), label=True, at=(61, 20))
            delay_gate(s, "MEARLY", 62.25, 20)
        else:
            s.path("XLOAD.Y", (62.25, 20), "CEARLY.PLUS", label=True, at=(61, 20))
            s.text(63, 19.5, f"{s.cell.parts['CEARLY'][2][0]} fF", .1875)
        s.text(61, 24.5, "D9 = MSB", .225)
        s.text(61, 23.5, "D0 = LSB", .225)
    else:
        s.text(52, 23.5, "SAMP clears all stages", .25)
        s.text(52, 22.25, "VALID advances one stage", .25)
        s.text(52, 21, "DONE holds CLKC high", .25)
        s.text(52, 19, "D9 = MSB    D0 = LSB", .25)
    columns = decision_columns(s.cell, s.cells)
    for i, (a, d) in enumerate(columns):
        b = len(columns)-1-i
        if i:
            prev = columns[i-1][0]+".Q"
            s.follow(prev, a, "D", 2.75)
        else:
            s.put(a, 1.75, 9)
        (x, y), _, _ = s.ends[a+".D"]
        tap_x = s.ends[a+".Q"][0][0]+1.25
        s.put(d, tap_x-s.symbols["BIT"]["STEP"]["xy"][0] if b else tap_x-.625, 1)
        if i:
            s.path(prev, a+".D", label=True, at=(x-1.875, y))
        if b:
            s.path(d+".STEP", (tap_x, y))
        else:
            s.path(a+".Q", (tap_x, y), (tap_x, 6.125), (x+3, 6.125),
                   (x+3, 2.25), d+".CK", label=True, at=(tap_x, 8))
            tap(s, a+".Q", (tap_x, y), (tap_x+2.25, y), "right")
        s.text(x+1.25, 14, f"Bit {b}", .25)


def event_store(s):
    coupled = "PEER" in s.cell.ports
    s.text(1, 9.5, "SB low presets YB", .225)
    s.text(8.25, 9.5, "PEER low restores YB" if coupled else "Weak keeper", .225)
    s.put("MPRE", 3, 7).put("MSET", 3, 4).put("MASK", 3, 2)
    s.put("MKP", 10, 7, "MY").put("MKN", 10, 4, "MY")
    # Leave the inverter's instance name clear of the NMOS width and fingers.
    inv_x = 5.375 if coupled else 6
    s.put("XK", inv_x, .5)
    s.stub("MPRE.S", .875, True)
    s.stub("MASK.S", .875, True)
    s.path("MSET.S", "MASK.D", label=True)
    s.path("MPRE.D", (3, 5.5), (10, 5.5), "MKP.D")
    s.path("MSET.D", (3, 5.5))
    s.path("MKN.D", (10, 5.5))
    s.path("XK.A", (inv_x-.875, 2), (inv_x-.875, 5.5))
    tap(s, "MPRE.D", (7.25, 5.5), (7.25, 8.5), "up")
    if coupled:
        s.stub("MKP.G", 1.375, True)
        s.path("MKN.G", (11.625, 4), (11.625, 2), "XK.Y", label=True, at=(11.625, 3))
    else:
        s.path("MKP.G", (11.625, 7), (11.625, 2), "XK.Y", label=True, at=(11.625, 5.5))
        s.path("MKN.G", (11.625, 4))
    s.text(1, -.5, "Only EN and SET together can discharge YB")


def decision_tap(s):
    holders = [n for n, (k, _, _) in s.cell.parts.items() if k in s.cells and "PEER" in s.cells[k].ports]
    coupled = bool(holders)
    s.text(1, 15.875, "Arm one position", .25)
    s.text(19.5, 15.875, "Cross-coupled hold" if coupled else "Store polarity", .25)
    s.put("XF", 1, 6.5).put("XA", 7, 6).put("XT", 13.25, 6)
    s.path("XF.Y", "XA.A", label=True)
    s.path("XA.Y", "XT.A", label=True)
    s.put("XP", 19.5, 14, "MX").put("XN", 19.5, 1)
    s.path("XP.EN", (17.75, 11.375), (17.75, 3.625), "XN.EN", label=True, at=(17.75, 8.5))
    s.path("XT.Y", (17.75, 7.5))
    if coupled:
        routes = cross_coupled_returns([(s.ends[n+".YB"], s.ends[n+".PEER"]) for n in holders], .875)
        for n in holders:
            end = n+".PEER"
            route = routes[s.ends[end][2]]
            s.path(end, *route[-2::-1], label=True, at=(route[2][0]+.5, route[2][1]))
    s.put("XMON", 29, 6)
    for side, pin_name, y, dy in (("P", "A", 12, 8), ("N", "B", 3, 7)):
        root = "X"+side+".YB"
        gate = "XG"+side
        s.path(root, (26.5, y), (26.5, dy), "XMON."+pin_name, label=not coupled, at=(24.875, y))
        if gate in s.cell.parts:
            s.put(gate, 29, y-1.5)
            s.path(gate+".A", (26.5, y))
    if "XGP" in s.cell.parts:
        s.put("XOUT", 29, 15.5)
        tee = 27.5 if coupled else 25.75
        s.path("XOUT.A", (tee, 17), (tee, 12))
    else:
        s.put("XOUT", 29, 10.5)
        s.path("XOUT.A", (26.5, 12))
    s.path("XMON.Y", (34.25, 7.5), (34.25, -.75), (5.875, -.75), (5.875, 7),
           "XA.B", label=True, at=(9, -.75))
    tap(s, "XMON.Y", (34.25, 7.5), (36, 7.5), "right")
    s.text(7, 3.25, "VALID low    update READY")
    s.text(7, 2.375, "VALID high   hold selection")
    s.text(7, 1.5, "STEP high    disarm on reset")


def event_chain(s, legacy=False):
    # The PREV and STEP nets identify the bit order even after instance renaming.
    stages = {}
    for name, (kind, nodes, _) in s.cell.parts.items():
        if kind not in s.cells:
            continue
        pins = dict(zip(s.cells[kind].ports, nodes))
        if {"PREV", "STEP"} <= pins.keys():
            stages[name] = pins["PREV"], pins["STEP"]
    spans = {}
    for name in stages:
        pins = s.symbols[s.cell.parts[name][0]]
        spans[name] = pins["STEP"]["xy"][0]-pins["PREV"]["xy"][0]
    gap = 3.5
    rows = series_rows(stages, "VDD", spans, gap, 42)
    end, number = None, len(stages)-1
    for row, names in enumerate(rows):
        level = 2.25+11.5*(len(rows)-row-1)
        mirror = bool(row % 2) and not legacy
        for i, inst in enumerate(names):
            start = inst+".PREV"
            if i:
                s.follow(end, inst, "PREV", gap, mirror=mirror)
                s.path(end, start, label=True, align="lowerRight" if mirror else "lowerLeft")
            elif end and not legacy:
                # Fold at the last output pin. Keep the row turn outside the
                # P/N stubs and take the return path in signal order.
                x, y = s.ends[end][0]
                pin = s.symbols[s.cell.parts[inst][0]]["PREV"]
                s.put(inst, x+(1 if mirror else -1)*pin["xy"][0], level, "MY" if mirror else "R0")
                lane = x+(1.875 if mirror else -1.875)
                height = s.ends[start][0][1]
                s.path(end, (lane, y), (lane, height), start, label=True,
                       at=(lane, (y+height)/2), align="lowerLeft" if mirror else "lowerRight")
            else:
                s.put(inst, 2, level)
                if end:
                    x, y = s.ends[end][0]
                    lead, height = s.ends[start][0]
                    channel = level+9.125
                    s.path(end, (x+1.875, y), (x+1.875, channel), (lead-1.875, channel),
                           (lead-1.875, height), start, label=True, at=(x, channel))
            x, y = s.ends[start][0]
            s.text(x+1.875-(spans[inst] if mirror else 0), y+3.625, "Bit "+str(number), .25)
            end, number = inst+".STEP", number-1
    y = level+11.5*len(rows)-2
    s.text(2, y+9.625, "Comparator pulses", .25)
    s.put("XDP", 2, y+4.625).put("XDN", 2, y)
    s.stub("XDP.VDD", .875, True)
    s.stub("XDN.VSS", .875, True)
    s.text(13, y+9.625, "Freeze selection", .25)
    compact = s.cell.parts["XVAL"][1][0] == s.cell.parts["XNE"][1][1]
    if compact:
        s.put("XNE", 10, y+4.625).follow("XNE.Y", "XVAL", "A", 2)
        s.path("XNE.Y", "XVAL.A", label=True)
        s.text(10.125, y+2.75, "NE falls first")
        s.text(10.125, y+1.875, "ADV then closes the transmission gates")
    else:
        s.put("XVAL", 13, y+4.625).put("XNE", 13, y)
        s.path("XVAL.A", (11.75, y+6.125), (11.75, y+1.5), "XNE.A")
        tap(s, "XVAL.A", (11.75, y+3.875), (10, y+3.875), "left", False)
    reset_x = 23.25 if compact else 22
    s.text(reset_x, y+9.625, "Precharge", .25)
    s.put("XSB", reset_x, y+4.625)
    s.text(reset_x, y+2.5, "SAMP high clears")
    s.text(reset_x, y+1.625, "all ten positions")
    s.text(30, y+9.625, "DONE holds CLKC high", .25)
    s.put("XSTOP", 30, y+4.625).put("XACK", 30, y).put("XRESET", 39, y+2.375)
    start = s.ends["XSTOP.A"][2]
    if start != "SAMP":
        links = {n: (w[0], w[1]) for n, (k, w, _) in s.cell.parts.items() if k in ("INV", "START")}
        chain = series_order(links, "SAMP", start)
        gap = 1.625
        right = s.ends["XSTOP.A"][0][0]-1.5
        length = sum(s.symbols[s.cell.parts[n][0]]["Y"]["xy"][0] for n in chain)
        left = right-length-gap*len(chain)
        s.text(left-7.5, y+13.25, "First comparison", .25)
        s.text(left-7.5, y+12.25, "Wait for preset release")
        for i, name in enumerate(chain):
            if i:
                s.follow(last, name, "A", gap)
                s.path(last, name+".A", label=True)
            else:
                s.put(name, left, y+11.5)
            last = name+".Y"
        u = s.ends[last][0][1]
        v = s.ends["XSTOP.A"][0][1]
        s.path(last, (right, u), (right, v), "XSTOP.A", label=True, at=(right, y+8.25))
    s.path("XSTOP.Y", (36.5, y+6.125), (36.5, y+4.375), "XRESET.A", label=True, at=(35, y+6.125))
    s.path("XACK.Y", (36.5, y+1.5), (36.5, y+3.375), "XRESET.B", label=True, at=(34.375, y+1.5))
    if "MEARLY" in s.cell.parts:
        delay_gate(s, "MEARLY", 35.5, y+1.5)
        s.text(39.875, y+.25, s.cell.parts["MEARLY"][1][0]+" low adds delay")
        s.text(39.875, y-.5, "for coarse decisions")


def preset_label(cells):
    """Decode what the two real DAC instances have strapped to ground."""
    if "K1B" not in cells["DAC"].ports:
        return None
    code = 0
    for kind, nodes, _ in cells["ADC"].parts.values():
        if kind != "DAC":
            continue
        nets = dict(zip(cells[kind].ports, nodes))
        sign = {"TP": 1, "TN": -1}[nets["TP"]]
        code += sign*sum(1 << (int(pin[1:-1])-1) for pin in nets
                         if pin.startswith("K") and nets[pin] == "VSS")
    if "VCAL" in cells["ADC"].ports:
        return f"K = {code:+d}     /    {code/2:+g} LSB nominal"
    if "CTRIM" in cells["DAC"].parts:
        return f"Unit preset  K = {code:+d}    /    {code/2:+g} LSB nominal"
    return f"Plate preset  {code:+d} LSB"


def converter(s):
    s.put("XIN", 1.875, 5.5).put("XCMP", 10.375, 5.5)
    s.put("XSAR", 19.5, 4)
    s.put("XCDP", 19.5, 14)
    s.put("XCDN", 19.5, 2, "MX")
    for side, y, row, signals in (("P", 9, 15.875, POS), ("N", 7, .125, NEG)):
        s.path("XIN.T"+side, "XCMP.T"+side, label=True, at=(7.5, y))
        s.path("XCD"+side+".TP", (8.625, row), (8.625, y), label=True, at=(11, row))
        array_pins = {k: v for k, v in s.ends.items() if k.startswith("XCD"+side+".G")}
        control_pins = {"XSAR."+n: s.ends["XSAR."+n] for n in signals}
        for a, b, mid in facing_bank(array_pins, control_pins, "down" if side == "P" else "up"):
            s.path(a, b, label=True, at=mid)
    for k in ("OP", "ON", "VALID"):
        s.path("XCMP."+k, "XSAR."+k, label=True, at=(16.625, s.ends["XCMP."+k][0][1]))
    s.path("XCMP.CLKC", (14.25, 11.5), (17, 11.5), (17, 10), "XSAR.CLKC",
           label=True, at=(15, 11.5))
    s.text(1, 17, "10-bit monotonic SAR", .3)
    s.text(1, 15.875, "Sample the top plates", .1875)
    setting = preset_label(s.cells)
    if setting:
        s.text(10.25, 18, setting, .225)
        s.text(10.25, 17.25, "K3B ... K1B active low", .175)
    s.text(10.25, 13.25, "PMOS input", .1875)
    s.text(10.25, 12.625, "CLKC low compares", .15625)
    s.text(1, 3.375, "SAMP high tracks", .1875)
    s.text(1, 2.6875, "SAMP low converts", .1875)
    s.text(10.25, 2, "One side discharges per step", .1875)
    s.text(10.25, 1.375, "No switch after D0", .15625)


def bench(cells, sine_bench=None):
    tb = Cell(TB, {})
    tb.add("XADC", "ADC", " ".join(n if n != "VSS" else "gnd!" for n in cells["ADC"].ports))
    for inst, n, v in (("VS", "VDD", "1.2"), ("VR", "REF", "1"), ("VB0", "VB", "60m"),
                       ("VP", "VIP", "0.80849609375"), ("VN", "VIN", "0.39150390625")):
        if sine_bench and n in ("VIP", "VIN"):
            amplitude = "475m" if n == "VIP" else "-475m"
            tb.add(inst, "vsin", n+" gnd!", dict(vdc="0.6", vo="0.6", va=amplitude,
                                                  freq=tone_frequency(sine_bench["sine"])))
        else:
            if sine_bench and n == "REF":
                v = str(sine_bench.get("ref", 1.))
            tb.add(inst, "vdc", n+" gnd!", dict(vdc=v))
    tb.add("VCLK", "vpulse", "SAMP gnd!", dict(vdc="0", v1="0", v2="1.2", td="2n",
                                                tr="50p", tf="50p", pw="3.95n", per="20n"))
    for n in [*DATA, "DONE"]:
        tb.add("C"+n, "cap", n+" gnd!", 5)
    if "VCAL" in cells["ADC"].ports:
        value = (sine_bench or {}).get("ref", 1.)/2
        tb.add("VC", "vdc", "VCAL gnd!", dict(vdc=str(value)))
        tb.add("GVCAL", "gnd", "gnd!")
    for k in ("VDD", "REF", "VB", "VIP", "VIN", "SAMP", "ADC", "OUT"):
        tb.add("G"+k, "gnd", "gnd!")
    return tb


def fixture(s, sine_bench=None):
    s.put("XADC", 7.5, 4.5)
    if "VC" in s.cell.parts:
        s.put("VC", 11.875, 15.25).put("GVCAL", 11.875, 14.25)
        s.path("VC.MINUS", "GVCAL.gnd!")
        s.path("VC.PLUS", (11.875, 16), (11.125, 16), "XADC.VCAL", label=True, at=(11.125, 13.375))
        s.text(11.25, 16.625, "VCAL = REF/2", .1625)
    for inst, x, y, text in (("VP", 1.5, 10, "0.808496 V"), ("VN", 4, 9, "0.391504 V"),
                             ("VCLK", 1.5, 7.5, "SAMP"), ("VB0", 4, 6.25, "60 mV"),
                             ("VS", 15, 15.25, "1.2 V"), ("VR", 7.5, 15.25, "1.0 V")):
        s.put(inst, x, y)
        n = s.ends[inst+".PLUS"][2]
        s.put("G"+n, x, y-1)
        s.path(inst+".MINUS", "G"+n+".gnd!")
        if n in ("VDD", "REF"):
            u = s.ends["XADC."+n][0][0]
            s.path(inst+".PLUS", (x, 16), (u, 16), "XADC."+n, label=True, at=(u, 14))
        else:
            s.path(inst+".PLUS", "XADC."+n, label=True, at=(5.875, y))
        if sine_bench:
            text = {"VP": "+475 mV", "VN": "-475 mV",
                    "VR": f'{sine_bench.get("ref", 1.):g} V'}.get(inst, text)
        # The frequency string on a sine source expands to the right below PLUS.
        if s.cell.parts[inst][0] == "vsin":
            s.text(x+.25, y+.3125, text, .15625)
        else:
            s.text(x+.625, y-.4375, text, .1375)
    s.put("GADC", 13, 3.625)
    s.path("XADC.VSS", "GADC.gnd!")
    for i, n in enumerate([*DATA, "DONE"]):
        x, y = 26-.875*i, 11-.5*i
        s.put("C"+n, x, 4.625)
        s.path("XADC."+n, (x, y), "C"+n+".PLUS", label=True, at=(14.875, y))
        s.path("C"+n+".MINUS", (x, 3.5))
    s.put("GOUT", 22.0625, 2.625)
    s.path("GOUT.gnd!", (22.0625, 3.5))
    s.ops.append(draw_wire([(17.25, 3.5), (26, 3.5)]))
    s.text(.5, 16, "Differential input", .25)
    setting = preset_label(s.cells)
    if sine_bench:
        points, cycles = tone_plan(sine_bench["sine"])
        s.text(.5, 14.75, "VCM  0.6 V     1.9 Vpp diff")
        s.text(.5, 13.875, f"{50*cycles/points:.7g} MHz    /    bin {cycles}")
    else:
        s.text(.5, 14.75, "VCM  0.6 V     Span  2 Vpp")
        s.text(.5, 13.875, "Input code   725 / 1023" if setting else "Target code   725 / 1023")
    if setting:
        s.text(.5, 13, setting, .175)
    s.text(.5, 3.625, "50 MS/s     20 ns frame", .21875)
    s.text(.5, 2.75, "4 ns track     16 ns search")
    s.text(18, 16, "10-bit output    /    5 fF each", .25)
    s.text(18, 14.875, "Check DONE and all ten comparisons")
    s.text(18, 14.125, "Read D9 ... D0 before the next sample")
    if sine_bench:
        s.text(8.875, 1.625, f"Check first frame    /    FFT next {points}", .1875)
        s.text(18, 1.625, "Read 0.25 ns before each rising edge", .1875)
    elif "SAMP" in s.cells["DAC"].ports:
        s.text(8.875, 1.625, "4 + 3 + 2 MIM    /    single conversion", .1875)
        s.text(18, 1.625, "Read at 21.75 ns    /    D9 is the MSB", .1875)


def sources(pdk, baseline=False, staged=False, latch=False, mim=False, tuned=False, dual=False,
              statistical=False, compact=False, preset=None, sine_bench=None, legacy_drawing=False,
              cross_keep=False, front_end="coupled", half_preset=False, unit_preset=False,
              extended_wait=False, preset_settle=False):
    cells = circuit(baseline, staged, latch, mim, tuned, dual, compact, preset, cross_keep, front_end,
                    half_preset, unit_preset, extended_wait, preset_settle)
    cells["TB"] = bench(cells, sine_bench)
    pins, expected, runs, reads = {}, {}, [], []
    cdf = (STAGES/"effective.il").read_text(encoding="utf-8")
    cdf = cdf.replace('outfile("effective.json")', 'outfile(strcat(cellName "-cdf.json"))')
    mim_master = "mim2_ckt" if statistical else "mim2"
    switch = ' "mismod"' if statistical else ""
    cdf = cdf.replace("@CDF_KEYS@", f'if(equal(ii~>cellName "{mim_master}") \'("w" "l" "m" "c") '
                                    f'\'("fw" "w" "l" "fingers" "m"{switch}))')
    helpers = (SHARED/"native_helpers.il").read_text(encoding="utf-8")
    if statistical:
        for name in ("p18", "n18"):
            helpers = helpers.replace(q(name), q(name+"_ckt"))
    code = [helpers, SKILL, cdf]
    for i, (k, c) in enumerate(cells.items()):
        page = Sheet(c, cells, pins, pdk, statistical)
        draw = dict(ADC=converter, TB=fixture, DAC=array, TRACK=sampler, BOOT=boot, CMP=comparator,
                    STORE=event_store, XHOLD=event_store, TAP=decision_tap, FINE=decision_tap, LSB=decision_tap,
                    SAR=event_chain if "XDP" in c.parts else sar_logic).get(k)
        if draw:
            if k == "TB":
                draw(page, sine_bench)
            elif draw in (comparator, event_chain):
                draw(page, legacy_drawing)
            else:
                draw(page)
        else:
            logic(k, page)
        views = {"schematic": page.complete()}
        if k != "TB":
            views["symbol"], pins[k] = symbol(k, c)
        expected[c.name] = dict(ports=c.ports, pins=pins.get(k, {}), devices=page.parts)
        for v, ops in views.items():
            proc = f"liu{i}{v}"
            code.append(view_procedure(proc, c.name, v, ops, LIB))
            runs.append(proc+"()")
            reads.append(emit(LIB, c.name, v, c.name+"-"+v+"-geometry.json", True)[len(SKILL):])
        reads.append(f'stageReadEffective("{LIB}" "{c.name}" {q(pdk)})')
    code.append(f'''procedure(liuBuild() let((lib dest)
        cmpCheckPDK({q(pdk)})
        dest=strcat(getWorkingDir() "/{LIB}")
        when(ddGetObj("{LIB}") || isDir(dest) error("Use an empty area without {LIB}"))
        lib=ddCreateLib("{LIB}" dest)
        unless(lib && equal(lib~>readPath dest) error("Cannot create local library"))
        techBindTechFile(lib {q(pdk)})
        {" ".join(runs)}
        {" ".join(reads)}
        printf("LIU_BUILD_OK\\n") t))
      unless(errset(liuBuild() t) exit(3))
      exit(0)''')
    return "\n".join(code)+"\n", expected
