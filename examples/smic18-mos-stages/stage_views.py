"""Map verified four-terminal MOS roles to editable SMIC18 cells and a real parent."""
import math
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1] / "skills/paper-to-virtuoso/scripts"
SHARED = TOOLS.parent / "assets"  # Legacy drawings read SHARED / "native_helpers.il".
sys.path.insert(0, str(TOOLS))
from plan_mos import plan
from native_drawing import runtime, draw_wire, note, pin, place, pt, q, view_procedure
from emit_audit_skill import SKILL, emit
from gate_views import draw_gate, draw_outline, table, column_width


LIB = "STAGE18_DEMO"
CORE = "MOS_STAGE"
TB = "TB_MOS_STAGE"
TAP = "PGA18_TAP"
REG = "LDO18_REG"


def identifier(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", name):
        raise ValueError("Use single scalar identifiers for these SMIC18 views: " + str(name))
    return name


def number(value, field, positive=False):
    if (type(value) not in (float, int) or not math.isfinite(value)
            or (positive and value <= 0)):
        raise ValueError("Check " + field)
    return value


def prepare(data, inputs, *, legacy=False):
    """Derive the interface once for all three views. Never infer an electrical edit."""
    layout = plan(data, inputs, legacy=legacy)
    groups, nets = layout["groups"], layout["nets"]
    kind = layout["topology"]
    logic = "ideal_table" in layout
    mixer = kind == "gilbert"
    if kind == "clocked_latch":
        raise ValueError("Use the dedicated comparator generator for a clocked latch")
    if kind == "schmitt":
        raise ValueError("Schmitt connectivity identified. This SMIC18 generator has no Schmitt renderer.")
    specs = {d["instance"]: d for d in data["devices"]}
    mirror = kind == "current_mirror"
    if kind in ("self_bias", "shunt_tia", "sample_bank", "dc_restore"):
        vdd, vss = nets["vdd"], nets["vss"]
    elif logic:
        vdd, vss = nets["vdd"], nets["vss"]
        n = kind != "nor2"
    else:
        n = specs[groups["reference" if mirror else "tail"][0]]["type"] == "NMOS"
        source = nets["source" if mirror else "supply"]
        other = nets.get("load_supply")
        vdd, vss = (other, source) if n else (source, other)
    for name, row in specs.items():
        identifier(name)
        if row["type"] == "mim2":
            if set(row) != {"instance", "type", "terminals", "width_um", "length_um"}:
                raise ValueError("Specify one MIM plate by width_um and length_um at " + name)
            for net in row["terminals"].values():
                identifier(net)
            for key in ("width_um", "length_um"):
                number(row[key], name+"/"+key, positive=True)
            continue
        fields = {"instance", "type", "terminals", "total_width_um", "length_um", "fingers", "multiplier"}
        if set(row) != fields:
            raise ValueError("Check missing or unsupported device properties on " + name + ": " +
                             ", ".join(sorted(set(row) ^ fields)))
        for net in row["terminals"].values():
            identifier(net)
        rail = vss if row["type"] == "NMOS" else vdd
        if not rail or row["terminals"]["B"] != rail:
            raise ValueError("This drawing requires rail-connected bulks at " + name)
        for key in ("total_width_um", "length_um"):
            number(row[key], name+"/"+key, positive=True)
        for key in ("fingers", "multiplier"):
            if type(row[key]) is not int or row[key] <= 0:
                raise ValueError("Expected a positive integer at " + name+"/"+key)

    if kind in ("sample_bank", "dc_restore"):
        from hold_views import validate
        validate(data, layout)
        return layout
    if kind == "shunt_tia":
        from tia_views import validate
        validate(data, layout)
        return layout
    if kind == "self_bias":
        from self_bias_views import validate
        validate(data, layout)
        return layout
    if logic:
        signals, outputs, controls = list(inputs), nets["outputs"], []
    elif mirror:
        signals, outputs, controls = [nets["gate"]], nets["drains"], []
        if len(set(outputs)) != len(outputs):
            raise ValueError("Expose a distinct drain for each mirror output")
        # Order identical unit cells by count, independent of net and instance spelling.
        names = groups["reference"]+groups["copies"]
        units = [(specs[k]["length_um"], specs[k]["fingers"],
                  specs[k]["total_width_um"]/specs[k]["multiplier"]) for k in names]
        if len(outputs) > 1 and len(set(units)) == 1:
            groups["copies"].sort(key=lambda k: specs[k]["multiplier"])
            outputs[:] = [specs[k]["terminals"]["D"] for k in groups["copies"]]
            layout["unit_counts"] = [specs[k]["multiplier"] for k in groups["reference"]+groups["copies"]]
    else:
        signals = nets["inputs"]
        outputs = nets.get("outputs", nets["internal"])
        controls = [nets["control"]]
        if kind == "folded_cascode":
            controls.extend(nets[k] for k in ("cascode_gate", "fold_gate", "feed_gate") if k in nets)
        if kind == "common_gate_load":
            controls.append(nets["load_gate"])
        if "output_bias" in nets:
            controls.append(nets["output_bias"])
    rails = [x for x in (vdd, vss) if x is not None]
    drives = signals+nets.get("lo", [])
    ports = {k: "input" for k in drives+controls}
    ports.update({k: "output" for k in outputs})
    ports.update({k: "inputOutput" for k in rails})
    if (len(ports) != len(drives+outputs+controls+rails) or data.get("ports") != ports
            or len({name.lower() for name in ports}) != len(ports)):
        raise ValueError("Check distinct port names and directions against " + str(ports))
    nets_used = {k for d in specs.values() for k in d["terminals"].values()}
    lower_nets = {key.lower() for key in nets_used}
    if len(lower_nets) != len(nets_used):
        raise ValueError("Net names may not differ by case alone")
    if len({k.lower() for k in specs}) != len(specs):
        raise ValueError("Instance names may not differ by case alone")
    if any(name.lower() in lower_nets for name in specs):
        raise ValueError("Keep MOS and net names distinct")
    if not vdd and "vtest" in {p.lower() for p in ports}:
        raise ValueError("VTEST is used by the external supply in this bench")
    fixture = data.get("bench")
    if "regulator" in data:
        from ldo_views import regulator_plan
        result = dict(layout, vdd=vdd, vss=vss, signals=signals, outputs=outputs, controls=controls, n_input=n)
        result["regulator"] = regulator_plan(data, result)
        # Feedback enters from below. The pair order in the device plan stays unchanged.
        result["signals"] = [result["regulator"]["reference"], nets["noninverting"]]
        return result
    feedback = kind == "folded_cascode" and isinstance(fixture, dict) and "select" in fixture
    if logic:
        expected = {"supply_V", "drive", "load_pF"}
    else:
        expected = {"supply_V"}
        if feedback:
            expected.update(("input_V", "reference_V", "select", "tap_kohm"))
            if signals[0] != nets["noninverting"]:
                raise ValueError("For the feedback bench, list "+nets["noninverting"]+" first in --inputs")
            if lower_nets.intersection(("ref", "sel")):
                raise ValueError("The feedback bench reserves REF and SEL")
        elif mixer:
            expected.update(("common_mode_V", "rf_peak_mV", "rf_MHz", "lo_common_mode_V",
                             "lo_peak_mV", "lo_MHz"))
        elif not mirror:
            expected.update(("common_mode_V", "differential_mV"))
        expected.add("reference_uA" if "reference" in groups else "bias_V")
        expected.add("force_V" if mirror or not other else "load_pF")
        if len(controls) == 2:
            expected.add("load_bias_V")
            if kind == "common_gate_load" and isinstance(fixture, dict) and "output_order" in fixture:
                expected.add("output_order")
    if not isinstance(fixture, dict) or set(fixture) != expected:
        raise ValueError("Supply exactly the fixture fields " + ", ".join(sorted(expected)))
    for k, v in fixture.items():
        if k == "select":
            if type(v) is not int or v not in (0, 1):
                raise ValueError("select must be 0 (2x) or 1 (4x)")
            continue
        if kind == "folded_cascode" and k == "bias_V":
            if not isinstance(v, dict) or set(v) != set(controls):
                raise ValueError("Supply bias_V by gate net for " + ", ".join(controls))
            for gate in controls:
                number(v[gate], gate)
            continue
        if k == "output_order":
            if not isinstance(v, list) or (v != outputs and v != outputs[::-1]):
                raise ValueError("Specify both drain nets in the order V(plus) - V(minus)")
            continue
        if k == "drive":
            if (not isinstance(v, dict) or set(v) != set(signals)
                    or any(type(x) is not int or x not in (0, 1) for x in v.values())):
                raise ValueError("Specify each logic input as a 0 or 1")
            continue
        number(v, k, positive=k in ("supply_V", "reference_uA", "load_pF", "tap_kohm")
               or k.endswith(("_MHz", "_peak_mV")))
    voltages = [v for k, v in fixture.items() if k.endswith("_V") and not isinstance(v, dict)]
    if kind == "folded_cascode":
        voltages.extend(fixture["bias_V"].values())
    if mixer:
        if fixture["rf_MHz"] == fixture["lo_MHz"]:
            raise ValueError("Use separate RF and LO tones to observe a nonzero IF")
        for key, cm in (("rf", "common_mode_V"), ("lo", "lo_common_mode_V")):
            voltages.extend(fixture[cm]+s*fixture[key+"_peak_mV"]*.0005 for s in (-1, 1))
    elif not mirror and not logic and not feedback:
        for sign in (1, -1):
            voltages.append(fixture["common_mode_V"] + sign*fixture["differential_mV"]*.0005)
    if not all(0 <= v <= fixture["supply_V"] for v in voltages):
        raise ValueError("Fixture voltage outside 0 to supply_V")
    result = dict(layout, vdd=vdd, vss=vss, signals=signals, outputs=outputs, controls=controls)
    if not logic:
        result["n_input"] = n
    return result


def label(x, y, text, align="lowerLeft", size=.1375):
    return 'dbCreateLabel(cv list("text" "drawing") {} {} {} "R0" "roman" {})'.format(
        pt(x, y), q(text), q(align), size)


def pitch(width):
    return math.ceil(8*width)/8


class Stage:
    """Coordinates are channel columns. Gate origins use the PDK's own audited offsets."""
    def __init__(self, data, layout, pdk, *, legacy=False, tag_sizes=True, miller_value=True):
        self.data, self.pdk = data, pdk
        self.ports = data["ports"]
        self.rows = {d["instance"]: d for d in data["devices"]}
        self.roles, self.nets = layout["groups"], layout["nets"]
        self.side = 1 if layout.get("n_input", layout["topology"] != "nor2") else -1
        self.ops, self.items = [], {}
        self.crossings = []
        self.compact = not legacy and "input_pair" in self.roles
        self.tag_sizes = tag_sizes
        self.miller_value = miller_value

    def at(self, x, level):
        # Invert the stack, never the MOS source and drain assignments.
        return x, 4+self.side*level

    def wire(self, *points, net=None, at=None, right=False):
        self.ops.append(draw_wire([self.at(*p) for p in points], net, self.at(*at) if at else None,
                                  "lowerRight" if right else "lowerLeft"))

    def port(self, name, x, y, orient):
        self.ops.append(pin(name, self.at(x, y), orient, self.ports))

    def size(self, name):
        d = self.rows[name]
        return "{:g}/{:g}".format(d["total_width_um"], d["length_um"])

    def margin(self, names):
        if self.compact:
            return max(pitch(.125*(len(name)+2+len(self.size(name)))+.5) for name in names)
        return max(pitch(.15*max(len(name), len(self.size(name)))+.625) for name in names)

    def mos(self, name, x, level, gate, caption=None, *, below=False, above=False, show_fingers=False):
        d = self.rows[name]
        nf, m = d["fingers"], d["multiplier"]
        master = "n18" if d["type"] == "NMOS" else "p18"
        props = dict(l="{:.12g}u".format(d["length_um"]),
                     fw="{:.12g}u".format(d["total_width_um"]/(nf*m)), fingers=str(nf), m=str(m))
        place(self.ops, self.items, name, self.pdk, master, self.at(x+gate*.25, level),
              "R0" if gate < 0 else "MY", d["terminals"], props, use_cdf=True)
        bulk = (x-gate*.75, level)
        self.wire((x, level), bulk, net=d["terminals"]["B"], at=bulk, right=gate > 0)
        side = caption if caption is not None else gate
        ax, y = self.at(x+side*.25, level)
        # A diode strap runs above an NMOS reference and below a PMOS
        # reference. Put its dimensions on the free side of the strap.
        dy = -1.0625 if caption == -1 and self.side > 0 and not above else 0
        if self.compact:
            caption = label(ax, y+(-.625 if below or dy else .375), name+"  "+self.size(name),
                            "lowerRight" if side < 0 else "lowerLeft", .125)
            if self.tag_sizes:
                caption = (f'let((fig) fig={caption}\n'
                           f'  dbReplaceProp(fig "vcsSizeOwner" "string" {q(name)})\n'
                           '  dbReplaceProp(fig "vcsSizeText" "string" fig~>theLabel))')
            self.ops.append(caption)
            return
        size = self.size(name)
        if show_fingers:
            size = f"{d['total_width_um']/(nf*m):g}/{d['length_um']:g}  nf{nf} m{m}"
        for offset, value in ((.59375, name), (.34375, size)):
            self.ops.append(label(ax, y+offset+dy, value, "lowerRight" if side < 0 else "lowerLeft",
                                  .11875 if show_fingers and offset == .34375 else .1375))

    def differential(self, layout):
        roles, nets = self.roles, self.nets
        pair, loads = roles["input_pair"], roles.get("loads", [])
        refs = roles.get("reference", [])
        tail = roles["tail"][0]
        cascaded = "gain_branch" in roles
        shared = cascaded and "output_bias" not in nets
        rail_width = .125*len(nets["supply"])
        half = max(1.875, self.margin(loads or pair), pitch(rail_width+1.125),
                   pitch(.125*len(nets["common"])+.75),
                   pitch(.125*len(nets.get("load_gate", ""))+1))
        lead = max(2.125, self.margin(pair), pitch(.125*max(map(len, layout["signals"]+layout["outputs"]))+1))
        ref_gap = max(3, self.margin([tail])+1.625, pitch(len(nets["control"])*.125+1.875))
        ref_room = ref_gap+max(self.margin(refs), pitch(.125*len(nets["control"])+1), 1.75) if refs and not shared else 0
        center = max(half+lead, ref_room)+.625
        source, supply = nets["supply"], nets.get("load_supply")
        output_y = .75
        # Keep the declaration order stable for SI. Only the physical sign
        # of the column comes from the planner.
        left_input = next(col[0] for col in layout["columns"] if col[0] in pair)
        for i, name in enumerate(pair):
            sign = -1 if name == left_input else 1
            x = center + sign*half
            edge = x + sign*lead
            sense = nets["internal"][i]
            signal = nets["inputs"][i]
            self.mos(pair[i], x, -.375, sign)
            self.port(signal, edge, -.375, "R0" if sign < 0 else "R180")
            self.wire((edge, -.375), (x+sign*.25, -.375), net=signal,
                      at=(edge-sign*.5, -.375), right=sign > 0)
            if loads:
                self.mos(loads[i], x, 1.875, -sign)
                self.wire((x, -.1875), (x, output_y), (x, 1.6875))
                self.wire((x, 2.0625), (x, 2.875))
            else:
                self.wire((x, -.1875), (x, output_y))
            if sense in layout["outputs"]:
                self.port(sense, edge, output_y, "R180" if sign < 0 else "R0")
                self.wire((x, output_y), (edge, output_y), net=sense,
                          at=(edge-sign*.5, output_y), right=sign > 0)
            elif sense != nets.get("interstage"):
                self.wire((x, output_y), (center, output_y), (center, 1.875), net=sense,
                          at=(x-sign*.375, output_y), right=sign > 0)
        left, right = center-half, center+half
        if loads:
            self.wire((left+.25, 1.875), (center, 1.875), (right-.25, 1.875))
            if layout["topology"] == "common_gate_load":
                self.port(nets["load_gate"], center, .875, "R90" if self.side > 0 else "R270")
                self.wire((center, .875), (center, 1.875), net=nets["load_gate"], at=(center, 1.125))
            self.wire((left, 2.875), (center, 2.875), (right, 2.875))
            self.port(supply, center, 3.5, "R90" if self.side > 0 else "R270")
            self.wire((center, 2.875), (center, 3.5), net=supply, at=(center, 3.0625))
        self.wire((left, -.5625), (left, -1.25), (center, -1.25), (right, -1.25), (right, -.5625),
                  net=nets["common"], at=(center+.375, -1.25))
        self.mos(tail, center, -2.25, 1 if shared else -1, caption=-1 if shared else None)
        self.wire((center, -1.25), (center, -2.0625))
        # With branches on both sides, tap the rail between the tail and
        # its reference. A port directly below the tail creates a four-way dot.
        supply_x = center-pitch(ref_gap/2) if refs and cascaded and not shared else center
        self.port(source, supply_x, -3.75, "R270" if self.side > 0 else "R90")
        if supply_x == center:
            self.wire((center, -2.4375), (center, -3.125), (center, -3.75), net=source, at=(center, -3.5))
        else:
            self.wire((center, -2.4375), (center, -3.125))
            self.wire((supply_x, -3.125), (supply_x, -3.75), net=source, at=(supply_x, -3.5))
        control = nets["control"]
        if cascaded:
            self.gain_stage(center, right, lead, output_y, layout)
            if shared:
                return
        if refs:
            x = center-ref_gap
            self.mos(refs[0], x, -2.25, 1, caption=-1)
            self.wire((x, -2.4375), (x, -3.125), (center, -3.125))
            self.wire((x, -2.0625), (x, -1.625))
            self.wire((x+.25, -2.25), (x+1, -2.25), (center-.25, -2.25))
            self.port(control, .625, -1.625, "R0")
            self.wire((.625, -1.625), (x, -1.625), (x+1, -1.625), (x+1, -2.25),
                      net=control, at=(1, -1.625))
        else:
            self.port(control, center-ref_gap, -2.25, "R0")
            self.wire((center-ref_gap, -2.25), (center-.25, -2.25),
                      net=control, at=(center-ref_gap+.375, -2.25))
        if cascaded:
            return
        title = {"mirror_load": "Active load", "common_gate_load": "Shared load bias",
                 "differential_pair": "Input pair"}[layout["topology"]]
        if "regulator" in layout:
            title = "Error amplifier"
        top = 5.375 if not loads and self.side > 0 else 7.375
        caption = center+max(1, pitch(.125*len(layout["vdd"] or "")+.25))
        self.ops += [note(.625, top, title, .1875), note(caption, top, "Total W/L in um", .1375)]

    def folded(self, layout):
        """Put the pair inside the two current paths, with the sense return on the left."""
        nets, groups = self.nets, self.roles
        a, (first,), (tail,), (last,), b = layout["columns"]
        sense = nets["branch"].index(nets["mirror_gate"])
        cas = "return_cascode" in groups
        feed, source = nets["load_supply"], nets["supply"]
        control = nets["control"]
        inputs = [self.rows[k]["terminals"]["G"] for k in (first, last)]
        wings = [nets["fold_gate"], nets["outputs"][0]] + ([nets["cascode_gate"]] if cas else [])
        stub = max(2, self.margin(a+b), pitch(.125*max(map(len, wings))+1))
        inset = max(.5, pitch(.0625*max(map(len, inputs))+.25))
        half = max(2.125, self.margin([first, last]), inset+pitch(.125*max(map(len, inputs))+1),
                   pitch(.125*len(nets["feed_gate"])+.625))
        # Clearance for the two facing bulk labels and the feedback riser.
        tap = max(1.375, pitch(.125*len(source)+1.125) if cas else 0,
                  pitch(.125*len(nets["mirror_gate"])+.75))
        gap = max(tap+.875, pitch(.125*(len(feed)+len(source))+1.875),
                  pitch(.125*max(map(len, nets["internal"]))+1), self.margin(a+b))
        tail_lead = max(2, pitch(.125*len(control)+1))
        span = max(half+gap, tap+tail_lead+1, tap+self.margin([tail])+1)
        left = stub+.75
        center, right = left+span, left+2*span
        top = "R90" if self.side > 0 else "R270"
        bottom = "R270" if self.side > 0 else "R90"
        mirror_y = -3 if cas else -2.375
        sense_y = 0 if cas else mirror_y+1

        for x, sign, stack, name, i in ((left, -1, a, first, sense), (right, 1, b, last, 1-sense)):
            branch = center+sign*half
            node, signal = nets["internal"][i], nets["inputs"][i]
            self.mos(stack[0], x, 3, -sign)
            self.mos(stack[1], x, 1, sign)
            self.mos(stack[-1], x, mirror_y, -sign)
            self.mos(name, branch, 1, -sign)
            self.wire((x, 3.1875), (x, 4))
            self.wire((x, 2.8125), (x, 2), (x, 1.1875))
            self.wire((x, 2), (branch, 2), (branch, 1.1875), net=node,
                      at=(x-sign*.5, 2), right=sign > 0)
            self.wire((branch, .8125), (branch, 0), (center, 0))
            pin_x = center+sign*inset
            self.port(signal, pin_x, 1, "R180" if sign < 0 else "R0")
            self.wire((pin_x, 1), (branch-sign*.25, 1), net=signal,
                      at=(pin_x+sign*.375, 1), right=sign < 0)
            biases = [(1, nets["fold_gate"])]
            if cas:
                self.mos(stack[2], x, -1, sign)
                self.wire((x, -1.1875), (x, -2.8125), net=nets["mirror_drains"][i], at=(x, -2))
                biases.append((-1, nets["cascode_gate"]))
            self.wire((x, .8125), (x, sense_y if sign < 0 else 0), (x, -.8125 if cas else mirror_y+.1875))
            self.wire((x, mirror_y-.1875), (x, mirror_y-1))
            # Common biases use one physical pin and a short named stub on the far leg.
            for level, key in biases:
                edge = x+sign*stub
                if sign < 0:
                    self.port(key, edge, level, "R0")
                self.wire((x+sign*.25, level), (edge, level), net=key,
                          at=(edge-sign*.25, level), right=sign > 0)

        for key, level, orient in ((feed, 4, top), (source, mirror_y-1, bottom)):
            dy = .625 if level > 0 else -.625
            self.wire((left, level), (center, level), (right, level))
            self.port(key, center, level+dy, orient)
            self.wire((center, level), (center, level+dy), net=key, at=(center, level+dy/2))
        self.wire((left+.25, 3), (center, 3), (right-.25, 3))
        feed_gate = nets["feed_gate"]
        if .0625*len(feed_gate)+.375 < 1:
            self.port(feed_gate, center, 2.25, top)
            self.wire((center, 2.25), (center, 3), net=feed_gate, at=(center, 2.5))
        else:
            self.port(feed_gate, center-.5, 2.125, "R0")
            self.wire((center-.5, 2.125), (center, 2.125), (center, 3), net=feed_gate, at=(center, 2.5))
        self.mos(tail, center, -1, -1)
        self.wire((center, 0), (center, -.8125), net=nets["common"], at=(center, -.375))
        self.wire((center, -1.1875), (center, -1.875), net=source, at=(center, -1.875))
        self.port(control, center-tail_lead, -1, "R0")
        self.wire((center-tail_lead, -1), (center-.25, -1), net=control, at=(center-tail_lead+.375, -1))
        self.wire((left, sense_y), (left+tap, sense_y), (left+tap, mirror_y),
                  net=nets["mirror_gate"], at=(left+.375, sense_y))
        self.wire((left+.25, mirror_y), (left+tap, mirror_y), (right-.25, mirror_y))
        out = nets["outputs"][0]
        self.port(out, right+stub, 0, "R0")
        self.wire((right, 0), (right+stub, 0), net=out, at=(right+.5, 0))
        header = max(self.at(center, 4)[1], self.at(center, mirror_y-1)[1])+.5
        self.ops += [label(.75, header, "Folded cascode", size=.1875),
                     label(right+stub, header, "Total W/L in um", "lowerRight", .1375)]

    def gain_stage(self, center, first, input_span, drain_y, layout):
        """Reserve the space between the input stub and output stack for feedback."""
        nets = self.nets
        gain, bias = self.roles["gain_branch"]
        ref = self.roles.get("reference")
        load = nets["load_supply"]
        control = nets.get("output_bias", nets["control"])
        output = nets["outputs"][0]
        node = nets["interstage"]
        cap = self.roles.get("compensation")
        # One step up feeds the next gate. The input pin below it must
        # finish before the vertical MIM branch, even with a long signal name.
        elbow = first+max(1.5, pitch(len(load)*.125+1.125))
        label_span = max(len(node), len(cap[0]) if cap else 0)
        if cap and self.miller_value:
            label_span = max(label_span,10)
        tap = max(first+input_span+.875, elbow+pitch(.125*label_span+.75))
        gap = max(2, self.margin([gain]), self.margin([bias]))
        if "output_bias" in nets:
            gap = max(gap, pitch(.125*len(control)+1.5))
        x = tap+gap
        mid = first
        if "output_bias" not in nets:
            # A shared reference sits between the two gates. Its diode
            # strap passes over the drain and returns to the second gate.
            mid = max(first+.625, center+self.margin([self.roles["tail"][0]])+1)
            if ref:
                mid = max(mid, center+self.margin(ref)+.875)
            elbow_space = pitch(.125*len(nets["supply"])+1.125) if ref else 0
            x = max(x, mid+elbow_space+pitch(.125*len(control)+1.25))
        self.mos(gain, x, 1.875, -1)
        self.mos(bias, x, -2.25, -1, caption=-1 if "output_bias" not in nets else None)
        self.wire((first, drain_y), (elbow, drain_y), (elbow, 1.875),
                  (tap, 1.875), (x-.25, 1.875), net=node, at=(elbow+.25, 1.875))
        self.wire((first, 2.875), (x, 2.875), (x, 2.0625))
        self.wire((center, -3.125), (x, -3.125), (x, -2.4375))
        # Separate the feedback junction from the output tap. Four-way
        # solder dots look like wire crossings in the schematic editor.
        out_y, feedback_y = -.625, 0
        self.wire((x, 1.6875), (x, out_y), (x, -2.0625))
        edge = x+max(2, pitch(.125*max(len(output), len(load), len(nets["supply"]))+1.125))
        self.port(output, edge, out_y, "R0")
        self.wire((x, out_y), (edge, out_y), net=output, at=(x+.5, out_y))
        if cap:
            name, = cap
            d = self.rows[name]
            # Preserve the declared plate order for either stack polarity.
            positive_at_gate = d["terminals"]["PLUS"] == node
            origin = self.at(tap, .875 if positive_at_gate else .5)
            orient = "R0" if positive_at_gate == (self.side > 0) else "MX"
            props = dict(calculatedParam="Capacitance", w="{:.12g}u".format(d["width_um"]),
                         l="{:.12g}u".format(d["length_um"]), m="1")
            place(self.ops, self.items, name, self.pdk, "mim2", origin, orient, d["terminals"], props, use_cdf=True)
            self.wire((tap, 1.875), (tap, .875))
            self.wire((tap, .5), (tap, feedback_y), (x, feedback_y))
            if self.miller_value:
                self.ops.append(label(*self.at(tap-.4375, .875), name, "centerRight", .1375))
                self.ops.append(f'''let((v)
                  v=cdfFindParamByName(cdfGetInstCDF(dbFindAnyInstByName(cv {q(name)})) "c")~>value
                  unless(numberp(v) v=cdfParseFloatString(v))
                  dbCreateLabel(cv list("text" "drawing") {pt(*self.at(tap-.4375,.5))}
                    sprintf(nil "%.5g fF" v*1e15) "centerRight" "R0" "roman" .1375))''')
            else:
                self.ops.append(label(*self.at(tap-.4375, .6875), name, "centerRight", .125))

        if "output_bias" in nets:
            self.port(control, tap, -2.25, "R0")
            self.wire((tap, -2.25), (x-.25, -2.25), net=control, at=(tap+.375, -2.25))
        elif ref:
            self.mos(ref[0], mid, -2.25, -1, caption=-1)
            self.wire((mid, -2.4375), (mid, -3.125))
            a, b = mid-1, mid+elbow_space
            self.wire((center+.25, -2.25), (a, -2.25), (mid-.25, -2.25))
            self.wire((a, -2.25), (a, -1.5), (mid, -1.5), (b, -1.5), (b, -2.25), (x-.25, -2.25),
                      net=control, at=(b+.375, -2.25))
            self.wire((mid, -1.5), (mid, -2.0625))
            # Continue the diode strap to the right. A rotated pin name
            # would grow into the input pair when the reference is renamed.
            self.port(control, b+.75, -1.5, "R180")
            self.wire((b, -1.5), (b+.75, -1.5))
        else:
            self.wire((center+.25, -2.25), (mid, -2.25), (x-.25, -2.25),
                      net=control, at=(mid+.375, -2.25))
            if .0625*len(control)+.375 < 1.125:
                self.port(control, mid, -1.5, "R270" if self.side > 0 else "R90")
                self.wire((mid, -1.5), (mid, -2.25))
            else:
                self.port(control, mid+.75, -1.5, "R180")
                self.wire((mid+.75, -1.5), (mid, -1.5), (mid, -2.25))
        self.ops += [note(.625, 7.375, "Differential pair", .175),
                     note(tap-.5, 7.375, "Common source", .175),
                     note(.625, .3125, "Total W/L in um", .125)]

    def mirror(self, layout):
        if len(layout["outputs"]) > 1:
            return self.mirror_bank(layout)
        ref, copy = self.roles["reference"][0], self.roles["copies"][0]
        gate, output, source = self.nets["gate"], layout["outputs"][0], self.nets["source"]
        half = max(1.75, self.margin([copy, ref]))
        lead = max(1.875, pitch(.125*max(len(gate), len(output))+.75))
        x, y = lead+.5, 0
        for name, column, sign in ((ref, x, -1), (copy, x+2*half, 1)):
            self.mos(name, column, y, -sign)
            self.wire((column, .1875), (column, 1))
            net = gate if sign < 0 else output
            edge = column + sign*lead
            self.port(net, edge, 1, "R0")
            self.wire((edge, 1), (column, 1), net=net, at=(edge-.375*sign, 1), right=sign > 0)
        mid, right = x+half, x+2*half
        self.wire((x, 1), (mid, 1), (mid, 0))
        self.wire((x+.25, 0), (mid, 0), (right-.25, 0))
        self.wire((x, -.1875), (x, -1), (mid, -1), (right, -1), (right, -.1875))
        self.port(source, mid, -1.75, "R270" if self.side > 0 else "R90")
        self.wire((mid, -1), (mid, -1.75), net=source, at=(mid, -1.5))
        self.ops += [note(.5, 6.375, "NMOS mirror" if self.side > 0 else "PMOS mirror", .1875),
                     note(mid+.5, 6.375, "Total W/L in um", .1375)]

    def mirror_bank(self, layout):
        """Keep the common gate beyond the drain stubs, with one tee per output."""
        names = self.roles["reference"] + self.roles["copies"]
        nets = [self.nets["gate"]] + layout["outputs"]
        margin = max(1.75, self.margin(names))
        lead = max(1.75, pitch(.125*max(map(len, nets))+.875))
        x = lead+.5
        columns = [x+i*(max(lead, margin)+margin+1) for i in range(len(names))]
        taps = []
        for i, (name, net, col) in enumerate(zip(names, nets, columns)):
            sign = -1 if i else 1
            self.mos(name, col, 0, sign)
            self.wire((col, -.1875), (col, -1))
            self.wire((col, .1875), (col, 1))
            edge = col-sign*lead
            self.port(net, edge, 1, "R0")
            self.wire((edge, 1), (col, 1), net=net, at=(edge+.375*sign, 1), right=i > 0)
            tap = col+sign*margin
            self.wire((col+sign*.25, 0), (tap, 0), (tap, 1.875))
            taps.append((tap, 1.875))
        self.wire((x, 1), (x, 1.875), *taps)
        # Feed between columns. A centred pin directly below the middle MOS
        # would make an ambiguous four-way solder joint on odd-sized banks.
        index = len(columns)//2
        mid = (columns[index-1]+columns[index])/2
        self.wire(*[(px, -1) for px in sorted(columns+[mid])])
        source = self.nets["source"]
        self.port(source, mid, -1.875, "R270" if self.side > 0 else "R90")
        self.wire((mid, -1), (mid, -1.875), net=source, at=(mid, -1.625))
        count = layout.get("unit_counts")
        title = "Current mirror" if not count else "Matched units    "+" / ".join(map(str, count))
        self.ops += [note(.5, 6.625, title, .1875),
                     note(columns[-1]-1, 6.625, "Total W/L in um", .1375)]


def symbol(ports, layout, bench=None):
    """Choose the symbol and its interface as one object, reused by the parent."""
    signals, outputs, controls = (layout[k] for k in ("signals", "outputs", "controls"))
    mirror = layout["topology"] == "current_mirror"
    logic = "ideal_table" in layout
    left = max(.875, pitch(max(map(len, signals))*.125+.375))
    # Put a sourced reference on the supply side. A sink stays by VSS.
    top_ref = controls[0] if controls and bench and "reference_uA" in bench and layout["n_input"] else None
    folded = layout["topology"] == "folded_cascode"
    bottom = [] if mirror else [n for n in controls+[layout["vss"]] if n and n != top_ref]
    upper = [k for k in (top_ref, layout["vdd"]) if k]
    if folded:
        # Bias pins belong to the edge occupied by the devices they drive.
        # Reserve the same x positions on both edges, including VDD and VSS.
        tail_side, fold_side = controls[:-2], controls[-2:][::-1]
        high, low = (fold_side, tail_side) if layout["n_input"] else (tail_side, fold_side)
        upper, bottom = high+[layout["vdd"]], low+[layout["vss"]]
    # Reserve the printed name plus an aisle for the next vertical lead.
    steps = [max(.875, pitch(len(key)*.125+.25)) for key in bottom]
    if folded:
        steps = [max(1.25, pitch(.125*max(len(k) for k in column)+.625))
                 for column in ((high[0], low[0]), high[1:]+low[1:])]
        steps.append(max(.875, pitch(.125*max(len(upper[-1]), len(bottom[-1]))+.25)))
    elif bench and len(bottom) > 2:
        # Share the pitch with the actual source captions in the bench.
        captions = [bias_caption(bench, i) for i in range(2)]
        steps[0] = max(steps[0], pitch(sum(map(len, captions))*.0625+.25))
    span = max([3, sum(steps[:-1])+.75, sum(steps)-.375,
                pitch(.25*len(layout["vdd"] or "")-.5)])
    if top_ref:
        span = max(span, pitch(.125*(len(top_ref)+len(layout["vdd"]))+.875))
    right = left + (2.75 if mirror else span)
    if logic:
        right = left+{"inverter": 2.125, "nand2": 2.375, "nor2": 2.625}[layout["topology"]]
    width = right + max(.875, pitch(max(map(len, outputs))*.125+.375))
    if logic:
        width = max(width, left+1.25+pitch(.125*max(len(layout["vss"]), len(layout["vdd"]))))
    pins, ops = {}, []

    def line(*pts):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(" ".join(pt(*p) for p in pts)))

    def text(x, y, value, size=.1125, role="pin name", justify="centerCenter", kind="normalLabel"):
        ops.append('schCreateSymbolLabel(cv {} {} {} {} "R0" "roman" {} {})'.format(
            pt(x, y), q(role), q(value), q(justify), size, q(kind)))

    def connect(name, x, y, axis, end):
        pins[name] = dict(xy=[x, y], side=axis)
        line((x, y), end)

    def mark(x, y, plus):
        line((x-.0875, y), (x+.0875, y))
        if plus:
            line((x, y-.0875), (x, y+.0875))

    def circle(x, y, radius):
        ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
            pt(x-radius, y-radius), pt(x+radius, y+radius)))

    if layout["topology"] == "gilbert":
        from mixer_views import multiplier
        width, height = multiplier(layout, pitch, line, circle, text, connect, mark)
        return finish_symbol(ops, pins, ports, width, height=height)
    center = (left+right)/2
    if logic:
        entries, (x, y) = draw_outline(layout["topology"], left, line, circle)
        for key, point in zip(signals, entries):
            connect(key, 0, point[1], "left", point)
            text(left/2, point[1]+.175, key)
        connect(outputs[0], width, 1.5, "right", (right, 1.5))
        text((right+width)/2, 1.675, outputs[0])
        for key, height, edge, side in ((layout["vdd"], 3, y, "up"),
                                        (layout["vss"], 0, 3-y, "down")):
            connect(key, x, height, side, (x, round(edge*160)/160))
            text(x+.125, 2.75 if height else .125, key, justify="lowerLeft")
    elif mirror and len(outputs) > 1:
        height = 1.75*len(outputs)+.75
        mid = height/2
        sign = 1 if layout["n_input"] else -1
        src = layout["nets"]["source"]
        connect(src, center, 0 if sign > 0 else height, "down" if sign > 0 else "up",
                (center, mid-.625*sign))
        text(center-.125, .3125 if sign > 0 else height-.3125, src, justify="lowerRight")
        # Show the diode-connected reference and an independent current arrow at each drain.
        level = mid+.625*sign
        connect(signals[0], 0, level, "left", (left, level))
        text(left/2, level+.1875, signals[0])
        line((left, level), (left, mid+.375*sign), (left+.4375, mid+.375*sign),
             (left+.4375, mid-.375*sign), (left, mid-.375*sign), (left, mid-.625*sign),
             (center, mid-.625*sign))
        line((left+.5625, mid+.375), (left+.5625, mid-.375))
        line((left, level), (left+.875, level), (left+.875, mid), (left+.5625, mid))
        counts = layout.get("unit_counts")
        # The common source feeds the current symbols. The arrows point out
        # of a PMOS source bank and into an NMOS sink bank.
        spine = center+.375
        line((center, mid-.625*sign), (spine, mid-.625*sign))
        line((spine, 1.25), (spine, height-1.25))
        for i, key in enumerate(outputs):
            y = height-1.25-1.75*i
            connect(key, width, y, "right", (right+.375, y))
            text((width+right+.375)/2, y+.1875, key)
            circle(right, y, .375)
            line((spine, y), (right-.375, y))
            line((right+.25*sign, y), (right-.25*sign, y))
            line((right-.0625*sign, y-.125), (right-.25*sign, y), (right-.0625*sign, y+.125))
            if counts:
                text(right, y-.625, f"{counts[i+1]}/{counts[0]}", .125, "logical label")
        return finish_symbol(ops, pins, ports, width, height=height)
    elif mirror:
        # A gate-drain strap on the reference branch is visible even when
        # the pin names are hidden. Use the same drawing for source and sink.
        sign = 1 if layout["n_input"] else -1
        level = 1.5+.625*sign
        src_y = 1.5-.625*sign
        for i, x, side in ((signals[0], left, 1), (outputs[0], right, -1)):
            connect(i, 0 if side > 0 else width, level, "left" if side > 0 else "right", (x, level))
            text((x+(0 if side > 0 else width))/2, level+.175, i)
            line((x, level), (x, 1.5+.375*sign), (x+.4375*side, 1.5+.375*sign),
                 (x+.4375*side, 1.5-.375*sign), (x, 1.5-.375*sign), (x, src_y))
            line((x+.5625*side, 1.875), (x+.5625*side, 1.125))
        line((left, src_y), (right, src_y))
        line((left+.5625, 1.5), (right-.5625, 1.5))
        line((left, level), (center, level), (center, 1.5))
        connect(layout["nets"]["source"], center, 0 if sign > 0 else 3,
                "down" if sign > 0 else "up", (center, src_y))
        text(center+.125, .25 if sign > 0 else 2.75, layout["nets"]["source"], justify="lowerLeft")
        text(center, 2.625 if sign > 0 else .3125, "NMOS" if sign > 0 else "PMOS",
             .1375, "logical label", "centerCenter")
    else:
        radius = .5625 if len(outputs) == 2 else 0
        if "voltage_reference" in layout:
            radius = .6875
        tip = [(right, 1.5+radius), (right, 1.5-radius)] if radius else [(right, 1.5)]
        line((left, .4375), (left, 2.5625), *tip, (left, .4375))
        for i, (key, ordinate) in enumerate(zip(signals, (2, 1))):
            connect(key, 0, ordinate, "left", (left, ordinate))
            text(left/2, ordinate+.175, key)
            if not radius:
                mark(left+.3125, ordinate, key == layout["nets"]["noninverting"])
            elif "voltage_reference" in layout:
                mark(left+.375, ordinate, key == layout["voltage_reference"]["input_plus"])
        for key, ordinate in zip(outputs, (2, 1) if radius else (1.5,)):
            connect(key, width, ordinate, "right", (right, ordinate))
            text((width+right)/2, ordinate+.175, key)
            if "voltage_reference" in layout:
                mark(right-.375, ordinate, key == layout["voltage_reference"]["output_plus"])
        bx = center if "voltage_reference" in layout else left+pitch(span*.375)
        title = "Av" if layout["topology"] == "two_stage" else ("gm" if radius else "OTA")
        if "regulator" in layout:
            title = "EA"
        if folded:
            title = "FC OTA"
        text(bx, 1.5, title, .2, "logical label")
        # The bottom row is ordered by role. Control pins terminate on the
        # taper rather than a detached row of short lines.
        rail = center
        if folded:
            rail = left+.25+sum(steps[:-1])
        elif bench and layout["vss"]:
            rail = max(rail, left+.25+sum(steps[:-1]))
        if top_ref:
            rail = max(rail, left+.625+pitch(.125*len(top_ref)))
        for j, key in enumerate(bottom):
            x = left+.25+sum(steps[:j])
            if bench and key == layout["vss"]:
                x = rail
            edge = .4375+(x-left)*(1.0625-radius)/(right-left)
            connect(key, x, 0, "down", (x, round(edge*160)/160))
            text(x+.1, .125, key, justify="lowerLeft")
        for j, key in enumerate(upper):
            x = rail if key == layout["vdd"] else left+.25+sum(steps[:j])
            edge = 2.5625-(x-left)*(1.0625-radius)/(right-left)
            connect(key, x, 3, "up", (x, round(edge*160)/160))
            text(x+.1, 2.75, key, justify="lowerLeft")

    return finish_symbol(ops, pins, ports, width)


def finish_symbol(ops, pins, ports, width, cell=CORE, height=3, library=LIB):
    if set(pins) != set(ports):
        raise ValueError("Missing symbol anchors")
    for name in ports:
        x, y = pins[name]["xy"]
        ops.append("cmpSymbolPin({} {} list({} {}))".format(q(name), q(ports[name]),
                   pt(x-.0125, y-.0125), pt(x+.0125, y+.0125)))
    ops.append('schCreateSymbolLabel(cv {} "instance label" "[@instanceName]" "lowerRight" "R0" "roman" 0.1125 "NLPLabel")'.format(
        pt(width-.25, height+.125)))
    order = "list("+" ".join(q(k) for k in ports)+")"
    ops.extend(['dbCreateRect(cv list("instance" "drawing") list(0:0 {:g}:{:g}))'.format(width,height),
                'dbReplaceProp(cv "portOrder" "ILList" {})'.format(order),
                'unless(schSymbolToPinList({} {} "symbol") error("Symbol pin list failed"))'.format(q(library), q(cell)),
                'unless(equal(schGetPinOrder(cv) {}) error("Port order changed"))'.format(order)])
    return ops, pins


def bias_caption(bench, index, gate=None):
    if isinstance(bench.get("bias_V"), dict):
        return "{:g} mV".format(1000*bench["bias_V"][gate])
    if index == 0 and "reference_uA" in bench:
        return "{:g} uA".format(bench["reference_uA"])
    return "{:g} mV".format(1000*bench["load_bias_V" if index else "bias_V"])


def testbench(data, layout, pins, *, compact=False, feedback=None):
    """The loaded parent is drawn from the symbol's actual anchoring contract."""
    ops, items = [], {}
    gnd = "gnd!"
    supply = layout["vdd"] or "VTEST"
    b = data["bench"]
    signals, outputs = layout["signals"], layout["outputs"]
    mirror = layout["topology"] == "current_mirror"
    logic = "ideal_table" in layout
    folded = layout["topology"] == "folded_cascode"
    top_ref = next((n for n in layout["controls"] if pins[n]["side"] == "up"), None)
    supply_y = 8.75 if folded else (8.125 if top_ref else 7.875)
    x0, y0 = max(4.25, pitch(.125*max(map(len, signals))+3.25)), 3.5
    mixer = layout["topology"] == "gilbert"
    if mixer:
        supply_y = y0+pins[supply]["xy"][1]+2.375
        x0 = max(x0, 5.125)
    bank = mirror and len(outputs) > 1
    if bank:
        supply_y = y0+1.75*len(outputs)+2.125

    if logic:
        # Leave room between the truth-table header and the supply return.
        table_end = 1.125+sum(column_width(key) for key in signals+outputs)
        x0 = max(x0, table_end+.5-pins[layout["vss"]]["xy"][0])
    if not mirror and not logic and not feedback and not mixer:
        order = list(signals)
        if layout["nets"].get("noninverting") == signals[1]:
            order.reverse()
        delta = b["differential_mV"] if order[0] == signals[0] else -b["differential_mV"]
        difference = "{} - {} = {:g} mV".format(*order, delta)
        if compact:
            x0 = max(x0, pitch(.15*len(difference)+1.125)-pins[layout["controls"][0]]["xy"][0])

    used = {key.lower() for key in data["ports"]}

    def unique(name):
        while name.lower() in used:
            name += "_TB"
        used.add(name.lower())
        return name

    def anchor(net):
        u, v = pins[net]["xy"]
        return x0+u, y0+v

    def device(name, master, xy, positive, negative, **params):
        place(ops, items, unique(name), "analogLib", master, xy, "R0",
              {"PLUS": positive, "MINUS": negative}, params)

    def ground(name, xy, distance=.3125):
        x, y = xy
        end = (x, y-distance)
        place(ops, items, unique("GND"+name), "analogLib", "gnd", end, "R0", {"gnd!": gnd}, {})
        ops.append(draw_wire([xy, end]))

    def reference(key):
        x, y = anchor(key)
        vertical = pins[key]["side"] == "down"
        amperes = "{:.12g}u".format(b["reference_uA"])
        if compact:
            if key == top_ref:
                # The source hangs from a tee on the actual supply rail.
                pos = (x, y+1.125)
                device("IREF", "idc", pos, supply, key, idc=amperes)
                ops.append(draw_wire([(x, supply_y), pos]))
                ops.append(draw_wire([(x, y+.75), (x, y)], key, (x, y+.3125)))
                ops.append(label(x-.25, y+.9375, bias_caption(b, 0), "centerRight", .125))
            else:
                pos = (x, y-1)
                device("IREF", "idc", pos, key, gnd, idc=amperes)
                ops.append(draw_wire([(x, y), pos], key, (x, y-.5625)))
                ground("I", (x, pos[1]-.375))
                ops.append(label(x, pos[1]-1.125, bias_caption(b, 0), "centerCenter", .125))
            return
        if layout["n_input"]:
            if vertical:
                # A long differential equation and the top of the reference
                # supply stub share a row. Keep both full names in the view.
                gap = max(1.625, pitch(.125*max(len(key), len(supply))+.875))
                dy = 1.5 if 1.25+.15*len(difference) > x-gap else 1
                pos = (x-gap, y-dy)
            else:
                pos = (1.25, y+.375)
            device("IREF", "idc", pos, supply, key, idc=amperes)
            if vertical:
                ops.append(draw_wire([pos, (pos[0], pos[1]+.5)], supply, (pos[0], pos[1]+.25)))
            else:
                # Keep the test supply return off the mirror's reference rail.
                device("VSUP", "vdc", (2.5, supply_y-.5), supply, gnd, vdc="{:.12g}".format(b["supply_V"]))
                ops.append(draw_wire([(2.5, supply_y-.5), (2.5, supply_y), (1.25, supply_y), pos],
                                     supply, (1.5, supply_y)))
                ground("V", (2.5, supply_y-.875))
                ops.append(note(3.125, supply_y-.75, "Supply  {:g} V".format(b["supply_V"]), .15))
            start = (pos[0], pos[1]-.375)
            path = [start, (x, start[1]), (x, y)] if vertical else [start, (x, y)]
            ops.append(draw_wire(path, key, (start[0]+.5625, start[1])))
        else:
            pos = (x, y-1.25) if vertical else (1.25, y)
            device("IREF", "idc", pos, key, gnd, idc=amperes)
            ops.append(draw_wire([pos, (x, y)], key, (x, y-.625) if vertical else (2.25, y)))
            ground("I", (pos[0], pos[1]-.375))
        value = "Reference  {:g} uA".format(b["reference_uA"])
        if vertical and not layout["n_input"]:
            ops.append(label(pos[0]+.25, pos[1]-1.375, value, "lowerRight", .125))
        else:
            ops.append(note(pos[0], pos[1]-1.375, value, .125))

    terms = {net: gnd if net == layout["vss"] else net for net in data["ports"]}
    place(ops, items, unique("XDUT"), LIB, CORE, (x0, y0), "R0", terms, {})
    if layout["vss"]:
        ground("D", anchor(layout["vss"]), .625)
    if layout["vdd"]:
        supply_pos = supply_y-.5 if mixer or bank else 7.375
        device("VSUP", "vdc", (1.25, supply_pos), supply, gnd, vdc="{:.12g}".format(b["supply_V"]))
        path = [(1.25, supply_pos), (1.25, supply_y), (anchor(supply)[0], supply_y), anchor(supply)]
        ops.append(draw_wire(path, supply, (2.625, supply_y)))
        ground("V", (1.25, supply_pos-.375))
        ops.append(note(2.125, supply_pos-.25, "Supply  {:g} V".format(b["supply_V"]), .15))
    if mirror:
        reference(signals[0])
    else:
        if mixer:
            from mixer_views import drive_pair
            for role, nets in (("rf", signals), ("lo", layout["nets"]["lo"])):
                drive_pair(ops, b, role, nets, anchor, device, ground)
        dc_inputs = signals[:1] if feedback else signals
        for i, key in enumerate([] if mixer else dc_inputs):
            gain = 1-2*i
            volts = (b["input_V"] if feedback else b["drive"][key]*b["supply_V"] if logic else
                     b["common_mode_V"]+gain*b["differential_mV"]*.0005)
            y = anchor(key)[1]
            name = "VIN"+str(i+1)
            device(name, "vdc", (1.25, y), key, gnd, vdc="{:.12g}".format(volts))
            ops.append(draw_wire([(1.25, y), anchor(key)], key, (x0-.5, y), "lowerRight"))
            ground(name, (1.25, y-.375), .25)
            caption = ("{}   {:g} V".format("H" if b["drive"][key] else "L", volts)
                       if logic else "{:g} mV".format(volts*1000))
            ops.append(note(1.875, y+.3125, caption, .125))
        for i, key in enumerate(layout["controls"]):
            if i == 0 and "reference" in layout["groups"]:
                reference(key)
                continue
            x, y = anchor(key)
            name = "VBIAS"+str(i+1)
            v = (b["bias_V"][key] if layout["topology"] == "folded_cascode"
                 else b["bias_V" if i == 0 else "load_bias_V"])
            if (folded or mixer) and pins[key]["side"] == "up":
                # Rotate the source only. Its ground still points down and
                # the control wire leaves the actual pin in a straight line.
                pos = (x, y+1.125)
                place(ops, items, unique(name), "analogLib", "vdc", pos, "R90",
                      {"PLUS":key, "MINUS":gnd}, {"vdc":"{:.12g}".format(v)})
                ops.append(draw_wire([(x, y), pos], key, (x, y+.375), "lowerRight"))
                ground(name, (x+.375, pos[1]), .3125)
                ops.append(label(x+.1875, pos[1]+.75, bias_caption(b, i, key), "centerCenter", .125))
                continue
            if compact:
                pos = (x, y-1)
                path = [(x, y), pos]
                at = (x, y-.5625)
            elif i == 0:
                pos = (x-max(1.375, pitch(.125*len(key)+.5)), 2)
                path = [(x, y), (x, 2), pos]
                at = (pos[0]+.25, 2)
            else:
                pos = (x, 1.5)
                path = [(x, y), pos]
                at = (x, 2)
            device(name, "vdc", pos, key, gnd, vdc="{:.12g}".format(v))
            ops.append(draw_wire(path, key, at))
            ground(name, (pos[0], pos[1]-.375))
            value = bias_caption(b, i, key)
            if compact:
                ops.append(label(x, pos[1]-1.125, value, "centerCenter", .125))
            else:
                ops.append(note(pos[0]-.5, pos[1]-1.25, value, .125))

    for i, key in enumerate(outputs):
        x, y = anchor(key)
        pos = (x+max(2.25, pitch((max(map(len, outputs)) if bank else len(key))*.125+1)), y)
        if "load_pF" in b:
            device("CL"+str(i+1), "cap", pos, key, gnd, c="{:.12g}p".format(b["load_pF"]))
            if logic and b["load_pF"] < 1:
                caption = "CL = {:g} fF".format(1000*b["load_pF"])
            else:
                caption = ("{:g} pF each" if len(outputs) == 2 else "CL = {:g} pF").format(b["load_pF"])
        else:
            device("VOUT"+str(i+1), "vdc", pos, key, gnd, vdc="{:.12g}".format(b["force_V"]))
            caption = "Force  {:g} V".format(b["force_V"])
        ops.append(draw_wire([(x, y), pos], key, (x+.625, y)))
        ground("L"+str(i+1), (pos[0], pos[1]-.375), .25)
    out = anchor(outputs[0])[0]
    ops.append(note(out+.5, anchor(outputs[0])[1]+.625, caption, .1375))
    if feedback:
        from pga_views import close_loop
        close_loop(ops, items, feedback, anchor, unique, device, ground, layout, b, x0)
    elif logic:
        ops.extend(table(layout, b["drive"], 1.125, 3.25, label))
    elif mixer:
        from mixer_views import conditions
        conditions(ops, b, outputs, out, anchor(signals[0])[1], anchor(layout["nets"]["lo"][0])[0])
    elif not mirror:
        ops.append(note(1, 3.1875, "VCM = {:g} mV".format(b["common_mode_V"]*1000), .1375))
        ops.append(note(1, 2.8125, difference, .1375))
        if compact and len(outputs) == 1:
            ops.extend([note(out, 3.1875, "DC output", .1375),
                        note(out, 2.8125, "V({})".format(outputs[0]), .1375)])
        if "voltage_reference" in layout:
            ref = layout["voltage_reference"]
            sign = "Inverting" if ref["output_plus"] == outputs[0] else "Non-inverting"
            ops.extend([note(out, 3.1875, sign+" reference", .1375),
                        note(out, 2.8125, "V({}) - V({})".format(ref["output_plus"], ref["output_minus"]), .1375)])
    return ops, items


def sources(data, inputs, pdk, *, effective=True, signed_outputs=True, legacy=False, tag_sizes=True,
            miller_value=True):
    """Return the exact build and its expected terminal/parameter map."""
    identifier(pdk)
    layout = prepare(data, inputs, legacy=legacy)
    # In the loaded differential pair, a rising gate pulls its own drain
    # voltage down, for either MOS polarity. Default to the other drain as Vout+.
    # The three-device fixture forces both drain voltages. Leave it unsigned.
    if signed_outputs and layout["topology"] == "common_gate_load":
        plus, minus = data["bench"].get("output_order", layout["outputs"][::-1])
        layout["voltage_reference"] = dict(input_plus=layout["signals"][0], input_minus=layout["signals"][1],
                                           output_plus=plus, output_minus=minus)
    if legacy and layout["topology"] in ("two_stage", "folded_cascode"):
        raise ValueError("No such drawing in the previous format")
    stage = Stage(data, layout, pdk, legacy=legacy, tag_sizes=tag_sizes, miller_value=miller_value)
    if layout["topology"] in ("sample_bank", "dc_restore"):
        from hold_views import sample_views
        artwork, pins, bench, items = sample_views(stage, layout)
    elif layout["topology"] == "shunt_tia":
        from tia_views import transimpedance_views
        artwork, pins, bench, items = transimpedance_views(stage, layout)
    elif layout["topology"] == "self_bias":
        from self_bias_views import bias_views
        artwork, pins, bench, items = bias_views(stage, layout)
    elif "ideal_table" in layout:
        draw_gate(stage, layout, note)
    elif layout["topology"] == "current_mirror":
        stage.mirror(layout)
    elif layout["topology"] == "folded_cascode":
        stage.folded(layout)
    elif layout["topology"] == "gilbert":
        from mixer_views import switching_quad
        switching_quad(stage, pitch, label)
    else:
        stage.differential(layout)
    if layout["topology"] not in ("self_bias", "shunt_tia", "sample_bank", "dc_restore"):
        artwork, pins = symbol(data["ports"], layout, data["bench"] if stage.compact else None)
    tap, auxiliary, calls = {}, [], ""
    if "select" in data["bench"]:
        from pga_views import divider
        tap, auxiliary = divider(pdk, data["bench"]["tap_kohm"]*1000)
        calls = "tapCore() tapSymbol() "
    if "regulator" in layout:
        from ldo_views import regulator
        reg, auxiliary, bench, items = regulator(data, layout, pins, pdk)
        calls = "regCore() regSymbol() "
    elif layout["topology"] not in ("self_bias", "shunt_tia", "sample_bank", "dc_restore"):
        bench, items = testbench(data, layout, pins, compact=stage.compact, feedback=tap)
    views = ((CORE, "schematic"), (CORE, "symbol"), (TB, "schematic"))
    if tap:
        views += ((TAP, "schematic"), (TAP, "symbol"))
    if "regulator" in layout:
        views += ((REG, "schematic"), (REG, "symbol"))
    readback = "".join(emit(LIB, c, v, c+"-"+v+"-geometry.json", True)[len(SKILL):] for c, v in views)
    readback += emit("analogLib", "gnd", "symbol", "gnd-symbol-geometry.json", True)[len(SKILL):]
    # Old evidence directories predate effective.json. Their exact script
    # is retained for replay only. Every new build reads the instance CDF.
    extra = []
    if "regulator" in layout:
        extra.append((HERE/"refresh_sizes.il").read_text(encoding="utf-8"))
    if effective:
        keys = '\'("fw" "w" "l" "fingers" "m")'
        if layout["topology"] in ("self_bias", "shunt_tia"):
            keys = 'if(member(ii~>cellName \'("n18" "p18")) '+keys+' \'("r" "segW" "segL" "m" "segments"))'
        if any(d["type"] == "mim2" for d in data["devices"]) or "regulator" in layout:
            keys = 'if(equal(ii~>cellName "mim2") \'("w" "l" "m" "c") '+keys+')'
        reader = (HERE/"effective.il").read_text(encoding="utf-8")
        if tap or "regulator" in layout:
            cell, result_file = (TAP, "feedback.json") if tap else (REG, "regulator.json")
            keys = 'if(equal(ii~>cellName "rhrpo") \'("r" "segW" "segL" "m" "segments") '+keys+')'
            reader = reader.replace('outfile("effective.json")',
                                    'outfile(if(equal(cellName "'+cell+'") "'+result_file+'" "effective.json"))')
            readback += 'stageReadEffective({} {} {})\n'.format(q(LIB), q(cell), q(pdk))
        extra.append(reader.replace("@CDF_KEYS@", keys))
        readback += 'stageReadEffective({} {} {})'.format(q(LIB), q(CORE), q(pdk))
    code = "\n".join([
        runtime(), SKILL, *extra,
        view_procedure("stageCore", CORE, "schematic", stage.ops, LIB),
        view_procedure("stageSymbol", CORE, "symbol", artwork, LIB),
        *auxiliary, view_procedure("stageBench", TB, "schematic", bench, LIB),
        f"""procedure(stageBuild() let((lib dest)
          cmpCheckPDK({q(pdk)})
          dest=strcat(getWorkingDir() "/{LIB}")
          when(ddGetObj("{LIB}") || isDir(dest) error("Use a new project without {LIB}"))
          lib=ddCreateLib("{LIB}" dest)
          unless(lib && equal(lib~>readPath dest) error("Could not create the local library"))
          techBindTechFile(lib {q(pdk)})
          stageCore() stageSymbol() {calls}stageBench()
          {readback}
          printf("STAGE_BUILD_OK\\n")
          t))
        unless(errset(stageBuild() t) exit(3))
        exit(0)"""])
    expected = dict(plan=layout, pins=pins, ports=data["ports"], devices=stage.items, bench=items)
    if stage.crossings:
        expected["crossings"] = stage.crossings
    if tap:
        expected["feedback"] = tap
    if "regulator" in layout:
        expected["regulator"] = reg
    return code+"\n", expected
