"""Locally inverted pass gates with grounded storage or floating input coupling."""
from stage_views import CORE, LIB, finish_symbol, identifier, label, number, pitch
from native_drawing import draw_wire, note, place, pt, q


def validate(data, layout):
    rails = layout["nets"]
    ports = {rails["vdd"]: "inputOutput", rails["vss"]: "inputOutput",
             **dict.fromkeys(layout["signals"],"input"), **dict.fromkeys(layout["outputs"],"output")}
    if set(data) != {"devices","ports","bench"} or data["ports"] != ports:
        raise ValueError("Expose the signal, clocks, sampled outputs and both rails")
    b = data["bench"]
    coupled = layout["topology"] == "dc_restore"
    extra = {"reference_v","step_ns"} if coupled else set()
    if set(b)-{"read_ns"}-extra != {"supply_v","low_v","high_v","source_ohm","load_fF","period_ns","track_ns","edge_ns"}:
        raise ValueError("Supply a two-level drive, source resistance, loads and nonoverlapping clocks")
    for k,v in b.items():
        number(v,k,k not in ("low_v","high_v"))
    e, period = b["edge_ns"], b["period_ns"]
    if coupled:
        if not extra <= b.keys() or not 0 < b["reference_v"] < b["supply_v"]:
            raise ValueError("Specify reference_v inside the rails and step_ns")
        if not (period/20+b["track_ns"]+2*e < b["step_ns"] and
                b["step_ns"]+b.get("read_ns",6) < .875*period-e and b.get("read_ns",6)>e):
            raise ValueError("Step after release and read on the driven plateau")
    levels = b["low_v"], b["high_v"]
    if not (0 <= min(levels) < max(levels) <= b["supply_v"] and (coupled or levels[0]<levels[1]) and
            e < period/20 and b["track_ns"]+2*e < period/2):
        raise ValueError("Check signal range and actual clock edges for overlap")
    if not coupled and not e/2 < b.get("read_ns",3) < period - b["track_ns"] - 1.5*e:
        raise ValueError("Read after the falling ramp and before the next track pulse")


def switch(s, name, x, y, signal, upper, span):
    row = s.rows[name]
    t = row["terminals"]
    # R270 places an NMOS gate above the path. Reflect only the D/S axis
    # when the supplied terminal order is opposite to the signal flow.
    towards_right = t["S"] == signal
    orientation = ("R270" if towards_right else "MYR90") if upper else ("R90" if towards_right else "MXR90")
    sign = 1 if upper else -1
    f, m = row["fingers"], row["multiplier"]
    settings = dict(l=f"{row['length_um']:.12g}u", fw=f"{row['total_width_um']/(f*m):.12g}u",
                    fingers=str(f), m=str(m))
    place(s.ops, s.items, name, s.pdk, "n18" if upper else "p18", s.at(x,y+sign*.25),
          orientation, t, settings, use_cdf=True)
    s.wire((x-span,y),(x-.1875,y))
    s.wire((x+.1875,y),(x+span,y))
    bulk = (x,y-sign*.5625)
    s.wire((x,y),bulk,net=t["B"],at=bulk)
    for dy,txt in [(.625 if upper else .375,name),(.375 if upper else .625,s.size(name))]:
        s.ops.append(label(*s.at(x+.375,y+sign*dy),txt,"centerLeft",.1375))


def place_plate(s, name, cap, origin, orient):
    place(s.ops,s.items,name,s.pdk,"mim2",origin,orient,cap["terminals"],
          dict(calculatedParam="Capacitance",m="1",w=f"{cap['width_um']:g}u",l=f"{cap['length_um']:g}u"),
          use_cdf=True)


def core(s, layout):
    groups, nets = layout["groups"], layout["nets"]
    signal, *clocks = layout["signals"]
    coupled = layout["topology"] == "dc_restore"
    if coupled:
        drive, clk, signal = layout["signals"]
        clocks = [clk]
    space = max(0, pitch(.15*(max(map(len,[*s.rows,*s.ports,*nets["complements"]]))-7)))
    inv = 4+space
    span = 2+space
    x = inv+4.375+2*space
    plate = x+span+1.625
    left = 1.375 if coupled else -.75
    bus = 2.25 if coupled else .5
    s.port(signal,left,0,"R0")
    s.wire((left,0),(bus,0),net=signal,at=(left+.25,0))
    for i,(clk,out) in enumerate(zip(clocks,layout["outputs"])):
        y = -8*i
        if i:
            s.wire((.5,y+8),(.5,y))
        s.wire((bus,y),(x-span,y))
        for side in (-1,1):
            xx = x+side*span
            s.wire((xx,y-1.25),(xx,y),(xx,y+1.25))
        switch(s,groups["pass_n"][i],x,y+1.25,signal,True,span)
        switch(s,groups["pass_p"][i],x,y-1.25,signal,False,span)
        s.wire((x,y+1.5),(x,y+2.25),net=clk,at=(x,y+2.25))
        z = y-3.25
        s.port(clk,1.375,z,"R0")
        s.wire((1.375,z),(2.25,z),net=clk,at=(1.75,z))
        s.wire((inv,z),(x,z),(x,y-1.5),net=nets["complements"][i],at=(inv+1.25,z))
        for sign,role,key in ((1,"inv_p","vdd"),(-1,"inv_n","vss")):
            h = z+sign*.875
            s.mos(groups[role][i],inv,h,-1)
            s.wire((2.25,z),(2.25,h),(inv-.25,h))
            s.wire((inv,h-sign*.1875),(inv,z))
            end = (inv,h+sign*.75)
            s.wire((inv,h+sign*.1875),end,net=nets[key],at=end)
            if not i:
                s.port(nets[key],inv,end[1]+sign*.5625,"R90" if sign>0 else "R270")
                s.wire(end,(inv,end[1]+sign*.5625))
        name = groups["hold"][i]
        cap = s.rows[name]
        plus_out = cap["terminals"]["PLUS"] == out
        tip = plate+space+(.75 if coupled else 2.25)
        if coupled:
            # Show the floating plate on the signal path, above the reset switch.
            top = y+3.75
            origin = s.at(x+.375 if plus_out else x,top)
            orient = "R270" if plus_out else "R90"
            s.port(drive,left,top,"R0")
            s.wire((left,top),(x,top),net=drive,at=(left+.25,top))
            s.wire((x+.375,top),(x+span,top),(tip,top),net=out,at=(x+span+.5,top))
            s.wire((x+span,y+1.25),(x+span,top))
            s.port(out,tip,top,"R0")
            place_plate(s,name,cap,origin,orient)
            tx,ty = x+.625,top+.75
        else:
            top = y-1.125
            origin = s.at(plate,top if plus_out else top-.375)
            orient = "R0" if plus_out else "R180"
            place_plate(s,name,cap,origin,orient)
            s.wire((x+span,y),(plate,y),(tip,y),net=out,at=(plate+.5,y))
            s.port(out,tip,y,"R0")
            s.wire((plate,y),(plate,top))
            s.wire((plate,top-.375),(plate,y-2.375),net=nets["vss"],at=(plate,y-2.375))
            s.ops.append(label(*s.at(1.25,y+1.375),clk+"   /   "+out,size=.2))
            tx,ty = plate+.5,top
        s.ops.append(label(*s.at(tx,ty),name,size=.15))
        s.ops.append(f'''let((v)
          v=cdfFindParamByName(cdfGetInstCDF(dbFindAnyInstByName(cv {q(name)})) "c")~>value
          unless(numberp(v) v=cdfParseFloatString(v))
          dbCreateLabel(cv list("text" "drawing") {pt(*s.at(tx,ty-.375))}
            sprintf(nil "%.5g pF" v*1e12) "lowerLeft" "R0" "roman" .15))''')


def symbol(ports, layout):
    ops, pins = [], {}
    signal, *clocks = layout["signals"]
    nets = layout["nets"]
    margin = max(1.125,pitch(.125*max(map(len,ports))+.5))
    coupled = layout["topology"] == "dc_restore"
    width, height = 2*margin+2, 5.25 if coupled else 2.25*len(clocks)+2
    mid = width/2
    def line(*ps):
        ops.append('dbCreateLine(cv list("device" "drawing") list({}))'.format(" ".join(pt(*p) for p in ps)))
    def terminal(net,x,y,side,dx,dy):
        pins[net] = dict(xy=[x,y],side=side)
        ops.append(f'schCreateSymbolLabel(cv {pt(x+dx,y+dy)} "pin name" {q(net)} "centerCenter" "R0" "roman" .125 "normalLabel")')
    line((.25,.25),(width-.25,.25),(width-.25,height-.25),(.25,height-.25),(.25,.25))
    for key,y,sign,side in (("vdd",height,-1,"up"),("vss",0,1,"down")):
        terminal(nets[key],mid,y,side,0,sign*.5)
        line((mid,y),(mid,y+.25*sign))
    if coupled:
        reset, ref = clocks
        bus = 3.875
        for name,y in ((signal,bus),(ref,2.5),(reset,1.125)):
            terminal(name,0,y,"left",margin/2+.125,.25)
        terminal(layout["outputs"][0],width,bus,"right",-margin/2-.125,.25)
        line((0,bus),(mid-.0625,bus))
        for x in (mid-.0625,mid+.0625):
            line((x,bus-.375),(x,bus+.375))
        line((mid+.0625,bus),(width,bus))
        line((0,2.5),(mid-.375,2.5),(mid+.3125,2.875))
        line((mid+.375,2.5),(mid+.75,2.5),(mid+.75,bus))
        line((0,1.125),(mid,1.125),(mid,2.3125))
        line((mid-.125,2.1875),(mid,2.3125),(mid+.125,2.1875))
        return finish_symbol(ops,pins,ports,width,height=height)
    first = height-2.125 if len(clocks)==2 else height-1.375
    bus = first-1.125 if len(clocks)==2 else first
    terminal(signal,0,bus,"left",margin/2+.125,.25)
    line((0,bus),(margin,bus))
    for i,(clk,out) in enumerate(zip(clocks,layout["outputs"])):
        y = first-2.25*i
        sign = 1 if len(clocks)==2 and i==0 else -1
        if y != bus:
            line((margin,bus),(margin,y))
        line((margin,y),(mid-.375,y),(mid+.3125,y-sign*.375))
        line((mid+.375,y),(mid+.75,y))
        line((mid+.75,y),(width,y))
        line((mid+.75,y),(mid+.75,y-.5))
        for j in (.5,.625):
            line((mid+.5,y-j),(mid+1,y-j))
        line((mid+.75,y-.625),(mid+.75,y-1))
        line((mid+.5625,y-1),(mid+.9375,y-1))
        terminal(out,width,y,"right",-margin/2-.125,.25)
        low = y+sign*1.125
        terminal(clk,0,low,"left",margin/2+.125,.25)
        line((0,low),(mid,low),(mid,y+sign*.1875))
        line((mid-.125,y+sign*.3125),(mid,y+sign*.1875),(mid+.125,y+sign*.3125))
    return finish_symbol(ops,pins,ports,width,height=height)


def bench(b, layout, pins):
    ops, items = [], {}
    rails = layout["nets"]
    signal, *clocks = layout["signals"]
    v, e, T = b["supply_v"], b["edge_ns"], b["period_ns"]
    def at(name):
        x,y = pins[name]["xy"]
        return 7+x,2+y
    def part(name,kind,x,y,net,**props):
        place(ops,items,name,"analogLib",kind,(x,y),"R0",{"PLUS":net,"MINUS":"gnd!"},props)
        ground(name,x,y-.375)
    def ground(name,x,y):
        place(ops,items,"G"+name,"analogLib","gnd",(x,y-.5),"R0",{"gnd!":"gnd!"},{})
        ops.append(draw_wire([(x,y),(x,y-.5)]))
    def pulse(name,x,y,net,lo,hi,delay,width,period):
        part(name,"vpulse",x,y,net,v1=f"{lo:g}",v2=f"{hi:g}",td=f"{delay:g}n",tr=f"{e:g}n",
             tf=f"{e:g}n",pw=f"{width:g}n",per=f"{period:g}n")
    place(ops,items,"XDUT",LIB,CORE,(7,2),"R0",
          {n:"gnd!" if n==rails["vss"] else n for n in pins},{})
    x,y = at(rails["vdd"])
    part("VS","vdc",1,y+.75,rails["vdd"],vdc=f"{v:g}")
    ops.append(draw_wire([(1,y+.75),(1,y+1.25),(x,y+1.25),(x,y)],rails["vdd"],(x,y+1.25)))
    ops.append(note(1.75,y+.625,f"{v:g} V    Clock period {T:g} ns    Edge {e:g} ns"))
    ground("D",*at(rails["vss"]))
    x,y = at(signal)
    raw = "DRIVE"
    while raw in pins:
        raw += "_"
    coupled = layout["topology"] == "dc_restore"
    delay = b["step_ns"] if coupled else T/80
    pulse("VINP",1,y,raw,b["low_v"],b["high_v"],delay,
          .875*T-delay-e if coupled else T-e,T if coupled else 2*T)
    place(ops,items,"RS","analogLib","res",(3.5,y),"R90",{"PLUS":raw,"MINUS":signal},
          {"r":f"{b['source_ohm']:g}"})
    ops.append(draw_wire([(1,y),(3.5,y)],raw,(2,y)))
    ops.append(draw_wire([(3.875,y),(x,y)],signal,(5,y)))
    ops.append(note(1,y+.5,f"{b['low_v']:g} to {b['high_v']:g} V    Rs {b['source_ohm']:g} Ohm"))
    for i,(clk,out) in enumerate(zip(clocks,layout["outputs"])):
        x,y = at(clk)
        delay = T/20+i*T/2
        pulse("VC"+str(i),2.625,y,clk,0,v,delay,b["track_ns"],T)
        ops.append(draw_wire([(2.625,y),(x,y)],clk,(5.75,y)))
        ops.append(note(3.25,y-.5,f"Start {delay:g} ns   PW {b['track_ns']:g} ns",.125))
        x,y = at(out)
        part("CL"+str(i),"cap",x+2.75,y,out,c=f"{b['load_fF']:g}f")
        ops.append(draw_wire([(x,y),(x+2.75,y)],out,(x+.625,y)))
        ops.append(note(x+1.875,y+.5,f"{b['load_fF']:g} fF"))
    if coupled:
        ref = clocks[1]
        x,y = at(ref)
        part("VREF","vdc",1,y,ref,vdc=f"{b['reference_v']:g}")
        ops.append(draw_wire([(1,y),(x,y)],ref,(5,y)))
        ops.append(note(1.75,y-.5,f"Reference {b['reference_v']:g} V",.125))
        ops.append(note(1,1,f"Reset high    Step at {b['step_ns']:g} ns    Read +{b.get('read_ns',6):g} ns",.15))
    else:
        ops.append(note(1,1,f"Track high    Read {b.get('read_ns',3):g} ns after falling midpoint",.15))
    return ops, items


def sample_views(stage, layout):
    core(stage,layout)
    artwork, pins = symbol(stage.ports,layout)
    fixture, items = bench(stage.data["bench"],layout,pins)
    return artwork,pins,fixture,items
