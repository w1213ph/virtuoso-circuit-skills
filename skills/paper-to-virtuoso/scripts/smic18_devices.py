"""SMIC18 four-terminal MOS and resistor array geometry for the verified symbols."""
from collections import Counter
import math

from native_drawing import draw_wire, note, place, pt, q
from native_si import cdf_value, spice_number


MOS_MASTERS = {"nominal": {"NMOS": "n18", "PMOS": "p18"},
               "statistical": {"NMOS": "n18_ckt", "PMOS": "p18_ckt"}}


class DeviceSheet:
    def __init__(self, pdk):
        self.pdk = pdk
        self.ops, self.instances = [], {}
        self.wire_label_size = None

    def wire(self, *points, net=None, label=None, justify="lowerLeft"):
        if net is not None and self.wire_label_size:
            self.ops.append(draw_wire(points))
            self.ops.append('schCreateWireLabel(cv nil {} {} {} "R0" "roman" {} nil)'.format(
                pt(*(label or points[0])), q(net), q(justify), self.wire_label_size))
        else:
            self.ops.append(draw_wire(points, net, label, justify))

    def text(self, x, y, text, size=0.14, *, justify="lowerLeft"):
        self.ops.append(note(x, y, text, size, justify=justify))

    def device(self, name, lib, cell, xy, orientation, terms, props=None, cdf=False):
        place(self.ops, self.instances, name, lib, cell, xy, orientation, terms, props or {}, use_cdf=cdf)

    def transistor(self, name, kind, x, y, gate_side, nets, width, length, family="nominal"):
        if gate_side not in (-1, 1) or len(nets) != 4:
            raise ValueError("Expected gate side -1 or 1 and D/G/S/B nets")
        master = MOS_MASTERS[family][{"n":"NMOS","p":"PMOS"}[kind]]
        self.device(name, self.pdk, master, (x + 0.25 * gate_side, y), "R0" if gate_side < 0 else "MY",
                    dict(zip(("D", "G", "S", "B"), nets)),
                    dict(l="{:g}u".format(length), fw="{:g}u".format(width),
                         fingers="1", m="1"), True)
        end = (x - gate_side * 0.75, y)
        self.wire((x, y), end, net=nets[3], label=end, justify="lowerRight" if gate_side > 0 else "lowerLeft")

    def diode_pnp(self, name, x, y, emitter, common, units, *, base_side=-1):
        """Place SMIC18 2x2 substrate PNP units and return both wire anchors.

        (x,y) is the emitter/collector axis at base height. Short B to C on
        the drawing. The SI card uses C B E and the PCell multiplier m.
        """
        if (type(units) is not int or units < 1 or base_side not in (-1, 1)
                or not emitter or not common or emitter == common or name in self.instances):
            raise ValueError("Expected distinct emitter/return, positive unit count and a free instance")
        base = (x + .25*base_side, y)
        corner = x + base_side
        lower = (x, y-.875)
        self.device(name, self.pdk, "pnp18", base, "R0" if base_side < 0 else "MY",
                    dict(E=emitter, B=common, C=common), dict(EmitterSize="2x2", m=str(units)), True)
        self.wire(base, (corner, y), (corner, lower[1]), lower)
        self.wire((x, y-.1875), lower)
        self.text(x-1.125*base_side, y-.625, f"{units} x  2u / 2u", .1375, justify="lowerCenter")
        return (x, y+.1875), lower

    def resistor_between(self, name, start, stop, nets, *, length_um, width_um=2., segments=1, connection="Series"):
        """Wire a straight rhrpo strip between two ordered branch anchors.

        The R0 symbol has MINUS 0.375 below PLUS. R90 moves MINUS
        to the right. Reverse the net assignment when tracing backwards.
        Return the two actual terminal coordinates in traversal order.
        """
        if connection not in ("Series", "Parallel"):
            raise ValueError("Expected a Series or Parallel resistor connection")
        a, b = nets
        x, y = start
        u, v = stop
        horizontal = y == v
        if (not a or not b or a == b or name in self.instances or
                type(segments) is not int or segments < 1 or
                not all(map(math.isfinite, (x, y, u, v, length_um, width_um))) or
                min(length_um, width_um) <= 0 or (x != u and not horizontal) or
                abs(x-u)+abs(y-v) <= .375):
            raise ValueError("Expected distinct nets and two aligned anchors outside the resistor")
        dx, dy = (.1875, 0.) if horizontal else (0., -.1875)
        cx, cy = (x+u)*.5, (y+v)*.5
        plus, minus = (cx-dx, cy-dy), (cx+dx, cy+dy)
        forward = u > x if horizontal else v < y
        first, last = (plus, minus) if forward else (minus, plus)
        self.device(name, self.pdk, "rhrpo", plus, "R90" if horizontal else "R0",
                    dict(PLUS=a if forward else b, MINUS=b if forward else a),
                    dict(segments=segments, connection=connection, calculatedParam="Resistance",
                         m="1", segL="{:g}u".format(length_um), segW="{:g}u".format(width_um)), True)
        self.wire(start, first, net=a, label=((x+first[0])*.5, (y+first[1])*.5))
        self.wire(last, stop, net=b, label=((u+last[0])*.5, (v+last[1])*.5))
        return first, last

    def resistor_note(self, name, x, y, size=.15):
        """Snapshot the effective PCell segment count, connection and total ohms."""
        if self.instances[name]["cell"] != "rhrpo":
            raise ValueError("Expected an SMIC18 high-resistance strip")
        self.ops.append("\n".join([
            "let((cf count mode ohm)",
            f" cf=cdfGetInstCDF(dbFindAnyInstByName(cv {q(name)}))",
            ' count=cdfFindParamByName(cf "segments")~>value',
            ' mode=cdfFindParamByName(cf "connection")~>value',
            ' ohm=cdfFindParamByName(cf "r")~>value',
            " unless(numberp(ohm) ohm=cdfParseFloatString(ohm))",
            " unless(numberp(count) count=cdfParseFloatString(count))",
            ' unless(count>=1 && count==fix(count) && ohm>0 && member(mode list("Parallel" "Series"))',
            f'  error("Unexpected resistor CDF on %s" {q(name)}))',
            f' dbCreateLabel(cv list("text" "drawing") {pt(x,y)}',
            '  sprintf(nil "%d %s   %.5g kOhm" fix(count) mode ohm*0.001)',
            f'  "lowerCenter" "R0" "roman" {size}))',
        ]))

    def series_resistor(self, name, xy, plus, minus, value, width_um):
        segments = math.ceil(value / 45000)
        self.device(name, self.pdk, "rhrpo", xy, "R0", {"PLUS": plus, "MINUS": minus},
                    dict(segments=segments, connection="Series", calculatedParam="Length", m="1",
                         segW="{:g}u".format(width_um), r="{:.7g}".format(value)), True)


def resistor_strip(defs, master, params, spec, props):
    device = spec["cell"]
    order, resistors = defs[master]
    if set(order) != {"PLUS","MINUS"} or spice_number(params["m"]) != 1:
        raise ValueError("Unexpected resistor wrapper")
    length, width = [spice_number(params[k]) * 1e6 for k in ("segL","segW")]
    target_width = spice_number(spec["parameters"]["segW"])*1e6
    if not (math.isclose(length, cdf_value(props,"segL")*1e6)
            and math.isclose(width, target_width)
            and ("segW" not in props or math.isclose(width, cdf_value(props,"segW")*1e6))):
        raise ValueError("Resistor strip geometry differs")
    # Check the exported PCell body independently of its generated name.
    edges = []
    for pair, model, p in resistors.values():
        if model != device or p != {"m":"1","l":"segL","w":"segW"} or len(pair)!=2 or pair[0]==pair[1]:
            raise ValueError("Unexpected process resistor model")
        edges.append(pair)
    count = spec["parameters"]["segments"]
    connection = spec["parameters"].get("connection","Series")
    if props.get("connection",connection) != connection:
        raise ValueError("Saved resistor connection differs")
    if connection == "Parallel":
        if count < 1 or len(edges) != count or any(set(e) != set(order) for e in edges):
            raise ValueError("Expected every resistor across both terminals")
    elif connection == "Series":
        degree = Counter(n for pair in edges for n in pair)
        if (len(edges) != count or degree["PLUS"]!=1 or degree["MINUS"]!=1
                or any(d!=2 for n,d in degree.items() if n not in order)):
            raise ValueError("Unexpected series resistor structure")
        node = "PLUS"
        while True:
            edge = next((e for e in edges if node in e), None)
            if edge is None:
                break
            edges.remove(edge)
            node = edge[1] if edge[0] == node else edge[0]
        if edges or node != "MINUS":
            raise ValueError("Open resistor chain")
    else:
        raise ValueError("Unknown resistor connection")
    resistance = cdf_value(props, "r")
    if not math.isfinite(resistance) or resistance <= 0:
        raise ValueError("Invalid CDF resistance")
    if spec["parameters"].get("calculatedParam") == "Resistance":
        if not math.isclose(length, spice_number(spec["parameters"]["segL"])*1e6):
            raise ValueError("Requested resistor length differs from the effective SI value")
    elif not math.isclose(resistance, float(spec["parameters"]["r"]), rel_tol=.001):
        raise ValueError("CDF resistance differs from the sizing target")
    return order, dict(ohm=resistance, segments=count, segment_length_um=length, segment_width_um=width)
