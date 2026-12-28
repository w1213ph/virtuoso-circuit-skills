"""One or two self-biased shunt-feedback channels, ordered by sensor drive."""
from stage_views import CORE, LIB, finish_symbol, identifier, label, number, pitch
from native_drawing import draw_wire, note, place, pt, q


def validate(data, layout):
    rails = layout["nets"]
    ports = {rails["vdd"]: "inputOutput", rails["vss"]: "inputOutput",
             **dict.fromkeys(layout["signals"], "input"), **dict.fromkeys(layout["outputs"], "output")}
    if data["ports"] != ports or set(data) != {"ports", "resistors", "devices", "bench"}:
        raise ValueError("Expose each sensed input, output and both rails")
    for name in ports:
        identifier(name)
    for r in data["resistors"]:
        if set(r) != {"type", "instance", "width_um", "length_um", "terminals"} or r["type"] != "rhrpo":
            raise ValueError("Specify the physical SMIC18 feedback resistor strip")
        identifier(r["instance"])
        for k in ("width_um", "length_um"):
            number(r[k], k, True)
    b = data["bench"]
    if set(b) - {"sense_current","return_v","shunt_kohm","reference"} != {
            "supply_v", "dark_uA", "step_uA", "ac_uA", "junction_pF", "load_pF"}:
        raise ValueError("Supply the bias, sensor drive and both loads")
    sense = b.get("sense_current", False)
    if type(sense) is not bool or ({"return_v","shunt_kohm"} & b.keys()
            and not (sense and {"return_v","shunt_kohm"} <= b.keys())):
        raise ValueError("A finite sensor shunt requires its DC return and sense_current=true")
    for name, value in b.items():
        if name == "reference":
            if (len(layout["signals"]) != 2 or not isinstance(value,dict) or
                    set(value) != {"ac_uA","step_uA","load_pF","junction_pF"}):
                raise ValueError("Give the second channel's AC, step and two capacitances together")
            for key, x in value.items():
                if number(x, key, key.endswith("_pF")) < 0:
                    raise ValueError("Use nonnegative source amplitudes")
        elif name != "sense_current":
            number(value, name, name != "return_v")


def feedback(stage, row, x, y, gate, span, resistor):
    # Keep both plate and strip terminal orders, even for a reversed table.
    w, l = row["width_um"], row["length_um"]
    name, terms = row["instance"], row["terminals"]
    right = terms["PLUS"] == gate
    settings = (dict(calculatedParam="Resistance", m="1", segments=1, segW=f"{w:g}u", segL=f"{l:g}u")
                if resistor else dict(calculatedParam="Capacitance", m="1", w=f"{w:g}u", l=f"{l:g}u"))
    place(stage.ops, stage.items, name, stage.pdk, row["type"], stage.at(x+(-.1875 if right else .1875), y),
          "R90" if right else "R270", terms, settings, use_cdf=True)
    stage.wire((x-span,y), (x-.1875,y))
    stage.wire((x+.1875,y), (x+span,y))
    field, scale, unit = ("r", ".001", "kOhm") if resistor else ("c", "1e15", "fF")
    stage.ops.append(f'''let((param v)
      param=cdfFindParamByName(cdfGetInstCDF(dbFindAnyInstByName(cv {q(name)})) "{field}")
      unless(param error("Missing feedback parameter"))
      v=param~>value
      unless(numberp(v) v=cdfParseFloatString(v))
      dbCreateLabel(cv list("text" "drawing") {pt(*stage.at(x,y+.4375))}
        sprintf(nil "{name}   %.5g {unit}" v*{scale}) "lowerCenter" "R0" "roman" .1375))''')


def core(stage, layout):
    groups, rails = layout["groups"], layout["nets"]
    strips = {r["instance"]: r for r in stage.data["resistors"]}
    max_name = max(map(len, list(stage.rows)+list(strips)+list(stage.ports)))
    inner = max(1.75, pitch(.15*(max_name+3)))
    span = max(inner+1.125, pitch(.09*(max_name+17)))
    lead = max(1., pitch(.13*max_name+.5))
    width = 2*(span+lead)+1.625
    for i,(gate,out) in enumerate(zip(layout["signals"],layout["outputs"])):
        x = span+lead+width*i
        left, right = x-span, x+span
        stage.port(gate, left-lead, 0, "R0")
        stage.port(out, right+lead, 0, "R0")
        stage.wire((left-lead,0), (left,0), (x-inner,0))
        stage.wire((x,0), (right,0), (right+lead,0))
        for side in (left,right):
            stage.wire((side,0), (side,3.375), (side,4.875))
        feedback(stage, strips[groups["feedback"][i]], x, 3.375, gate, span, True)
        feedback(stage, stage.rows[groups["compensation"][i]], x, 4.875, gate, span, False)
        for sign,role,rail in [(1,"pullup","vdd"),(-1,"pulldown","vss")]:
            y, supply = sign*1.25, sign*2.25
            stage.mos(groups[role][i], x, y, -1)
            stage.wire((x-.25,y), (x-inner,y), (x-inner,0))
            stage.wire((x,y-sign*.1875), (x,0))
            net = rails[rail]
            stage.wire((x,y+sign*.1875), (x,supply), net=net, at=(x,supply))
            if i == 0:
                stage.port(net, x, supply+sign*.5, "R90" if sign == 1 else "R270")
                stage.wire((x,supply), (x,supply+sign*.5))
        role = "Sensor" if i == 0 else "Dark reference"
        if "reference" in stage.data["bench"]:
            role = "Channel B" if i else "Channel A"
        stage.ops.append(label(*stage.at(x,5.9375), role+"    "+gate+" to "+out, "centerCenter", .175))


def interface(ports, layout, paired=False):
    """Each transimpedance path has a separate current input and voltage output."""
    ops, pins = [], {}
    count = len(layout["signals"])
    height = 2.5*count+1.25
    lead = max(.75, pitch(.125*max(map(len, ports))+.375))
    w = 2*lead+2.375
    mid = w/2
    def line(*ps):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(" ".join(pt(*p) for p in ps)))
    def text(x,y,t,kind="pin name",size=.1125):
        ops.append(f'schCreateSymbolLabel(cv {pt(x,y)} "{kind}" {q(t)} "centerCenter" "R0" "roman" {size} "normalLabel")')
    line((.25,.25),(w-.25,.25),(w-.25,height-.25),(.25,height-.25),(.25,.25))
    for i,(src,dst) in enumerate(zip(layout["signals"],layout["outputs"])):
        y = height-2-2.5*i
        pins[src], pins[dst] = dict(xy=[0,y],side="left"), dict(xy=[w,y],side="right")
        # Keep the two independent feedback loops visible at parent scale.
        line((0,y),(mid-.5,y))
        line((mid+.5,y),(w,y))
        line((mid-.5,y-.4375),(mid-.5,y+.4375),(mid+.25,y),(mid-.5,y-.4375))
        ops.append(f'dbCreateEllipse(cv list("device" "drawing") list({pt(mid+.25,y-.125)} {pt(mid+.5,y+.125)}))')
        for s in (-1,1):
            x, plate = mid+s*.875, mid+s*.0625
            line((x,y),(x,y+1.0625),(plate,y+1.0625))
            line((plate,y+.9375),(plate,y+1.1875))
        line(*[(mid+dx,y+.6875+dy) for dx,dy in
               [(-.875,0),(-.375,0),(-.25,.125),(0,-.125),(.25,.125),(.375,0),(.875,0)]])
        text((lead+.5)/2,y+.2,src)
        text(w-(lead+.5)/2,y+.2,dst)
        role = ("TIA B" if i else "TIA A") if paired else ("DARK" if i else "PHOTO")
        text(mid,y-.6875,role,"logical label",.1375)
    for key,y,dy,direction in [("vdd",height,-1,"up"),("vss",0,1,"down")]:
        name = layout["nets"][key]
        pins[name] = dict(xy=[mid,y],side=direction)
        line((mid,y),(mid,y+dy*.25))
        text(mid,y+dy*.5,name)
    return finish_symbol(ops,pins,ports,w,height=height)


def fixture(b, layout, pins):
    ops, items = [], {}
    rails = layout["nets"]
    extra = pitch(max(0,max(map(len,pins)) - 5)*.125)
    sense, finite = b.get("sense_current", False), "shunt_kohm" in b
    origin = (10 if finite else 8 if sense else 6) + extra
    occupied = set(pins)
    def internal(net):
        while net in occupied:
            net += "_"
        occupied.add(net)
        return net
    def at(name):
        x,y = pins[name]["xy"]
        return origin+x, 2+y
    def ground(key,x,y,lead=.625):
        place(ops,items,"G"+key,"analogLib","gnd",(x,y-lead),"R0",{"gnd!":"gnd!"},{})
        ops.append(draw_wire([(x,y),(x,y-lead)]))
    def part(name,cell,x,y,net,lead=.625,**props):
        place(ops,items,name,"analogLib",cell,(x,y),"R0",{"PLUS":net,"MINUS":"gnd!"},props)
        ground(name,x,y-.375,lead)
    dc = b["dark_uA"]
    paired = "reference" in b
    place(ops,items,"XDUT",LIB,CORE,(origin,2),"R0",
          {n:"gnd!" if n==rails["vss"] else n for n in pins},{})
    x,y = at(rails["vdd"])
    part("VS","vdc",1,y+.375,rails["vdd"],vdc=f"{b['supply_v']:g}")
    ops.append(draw_wire([(1,y+.375),(1,y+.875),(x,y+.875),(x,y)],rails["vdd"],(x,y+.875)))
    bias = "DC" if paired else "Dark"
    ops.append(note(1.75,y+.3125,f"{b['supply_v']:g} V    {bias} {dc:g} uA per input"))
    ops.append(note(1.75,y-.125,"Delay 50 ns    Width 200 ns"))
    ops.append(note(1.75,y-.5625,"Edges 1 ns    Period 600 ns"))
    if finite:
        ops.append(note(6,y+.3125,f"Return  {b['return_v']:.8g} V",.125))
    ground("D",*at(rails["vss"]))
    for i,(src,dst) in enumerate(zip(layout["signals"],layout["outputs"])):
        x,y = at(src)
        last = at(dst)[0]
        side = "N" if i else "P"
        bus = internal("PD"+side) if sense else src
        channel = b["reference"] if i and paired else b
        step, ac = (0,0) if i and not paired else (channel["step_uA"],channel["ac_uA"])
        part("J"+side, "ipulse",1,y,bus,idc=f"{dc:g}u",i1=f"{dc:g}u",i2=f"{dc+step:g}u",
             acm=f"{ac:g}u" if ac else "0",td="50n",tr="1n",tf="1n",pw="200n",per="600n")
        part("CD"+side,"cap",3.5,y,bus,c=f"{channel['junction_pF']:g}p")
        end = last+2.5+extra
        part("CL"+side,"cap",end,y,dst,c=f"{channel['load_pF']:g}p")
        line = [(1,y),(3.5,y)]
        if finite:
            ret = internal("REF"+side)
            line.append((5.5,y))
            place(ops,items,"RS"+side,"analogLib","res",(5.5,y),"R0",
                  {"PLUS":bus,"MINUS":ret},{"r":f"{b['shunt_kohm']:g}k"})
            ops.append(draw_wire([(5.5,y-.375),(5.5,y-.75)],ret,(5.5,y-.5625)))
            part("VR"+side,"vdc",5.5,y-.75,ret,lead=.25,vdc=f"{b['return_v']:.12g}")
            ops.append(note(5.125,y+.5,f"{b['shunt_kohm']:g} kOhm",.125))
        if sense:
            # Positive current leaves the receiver pin. The junction C and
            # source resistance both sit on the sensor side of this cut.
            mid = origin-2.5
            place(ops,items,"P"+side,"analogLib","iprobe",(mid,y+.3125),"MY",
                  {"PLUS":src,"MINUS":bus},{})
            ops.append(draw_wire(line+[(mid-.0625,y)],bus,(3.875,y)))
            ops.append(draw_wire([(mid+.0625,y),(x,y)],src,(x-1.375,y)))
            ops.append(note(mid-.5,y+.5,"P"+side+"  <---",.125))
        else:
            ops.append(draw_wire(line+[(x,y)],src,(4,y)))
        ops.append(draw_wire([(last,y),(end,y)],dst,(last+.625,y)))
        ops.append(note(1,y+.5,"Dark    AC 0" if not (ac or step) else f"+{step:g} uA   AC {ac:g} uA",.125))
        ops.append(note(3.75,y+.5,f"{channel['junction_pF']:g} pF"))
        ops.append(note(end-.875,y+.5,f"{channel['load_pF']:g} pF"))
    readout = " - ".join(f"V({p})" for p in layout["outputs"])
    if paired:
        inputs = "PP - PN" if sense else "JP - JN"
        ops.append(note(1,.75,f"Inputs   {inputs}       Outputs   {readout}",.15))
    elif sense:
        ops.append(note(1,.875,f"Output   {readout}      Source   JP      Pin   PP",.15))
    else:
        ops.append(note(1,.75,f"Current from {layout['signals'][0]} to ground raises {readout}",.15))
    return ops, items


def transimpedance_views(stage, layout):
    core(stage, layout)
    artwork, pins = interface(stage.ports, layout, "reference" in stage.data["bench"])
    bench, items = fixture(stage.data["bench"], layout, pins)
    return artwork, pins, bench, items
