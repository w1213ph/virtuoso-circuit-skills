"""Editable Xschem views from connected PMOS/NMOS stacks, independent of row order."""
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
MIRROR = HERE.parent/"sky130-current-mirror"
sys.path[:0] = [str(HERE.parents[1]/"skills/paper-to-virtuoso/scripts"),str(MIRROR)]
from plan_mos import plan
from mos_model import SKY130, GF180

HEADER = "v {xschem version=3.4.4 file_version=1.2}\nG {}\nK {}\nV {}\nS {}\nE {}"
CELL = "SC10_TRIGGER"
TB = "TB_"+CELL
PROCESSES = {"sky130": SKY130,"gf180": GF180}


def net_names(layout):
    nets = layout["nets"]
    pairs = [(nets[k],k.upper()) for k in ("vdd","vss")]
    pairs.extend([(nets["input"],"IN"),(nets["output"],"OUT")])
    pairs.extend(zip(nets["stack"],("P_TAP","N_TAP")))
    pairs.extend((node,"SENSE" if i==0 else "Q"+str(i)) for i,node in enumerate(nets["stages"][:-1]))
    for i,leg in enumerate(layout["groups"]["legs"]):
        pairs.extend((n,("N" if i else "P")+str(j+1)) for j,n in enumerate(leg["midpoints"]))
    return dict(pairs)


def primitive(model, kind):
    """Both pinned models use D G S B in their model decks. Preserve that order."""
    source = (MIRROR/"NMOS18.sym").read_text(encoding="utf-8")
    source = source.replace(SKY130.nmos,model.nmos if kind=="NMOS" else model.pmos)
    params = " ".join(k+"="+model.geometry(k,v) for k,v in dict(w=1,l=.5,ad=.3,pd=2.6).items())
    source = re.sub(r'template=".*"', 'template="name=X1 '+params+'"',source)
    if kind=="PMOS":
        source = source.replace('L 4 -3 0 5 -4 {}','L 4 6 0 -2 -4 {}')
        source = source.replace('L 4 -3 0 5 4 {}','L 4 6 0 -2 4 {}')
        source = source.replace('-42.5 2.5 -37.5 {name=D','37.5 2.5 42.5 {name=D')
        source = source.replace('37.5 2.5 42.5 {name=S','-42.5 2.5 -37.5 {name=S')
    return source.replace('T {@name} 9 -23 0 0 0.20 0.20 {}',
                          'T {@name} 14 -43 0 0 0.25 0.25 {}\nT {@w / @l} 14 -24 0 0 0.21 0.21 {}')


class Sheet:
    def __init__(self):
        self.lines = [HEADER]
        self.count = 0

    def text(self,x,y,text,size=.26):
        self.lines.append(f"T {{{text}}} {x} {y} 0 0 {size} {size} {{}}")

    def wire(self,name,*points):
        for (x,y),(u,v) in zip(points,points[1:]):
            if (x==u)==(y==v):
                raise ValueError("Expected Manhattan path")
            self.lines.append(f"N {x} {y} {u} {v} {{lab={name}}}")

    def device(self,cell,x,y,name,attrs="",rotation=0,flip=0):
        self.lines.append(f"C {{{cell}.sym}} {x} {y} {rotation} {flip} {{name={name}{attrs}}}")

    def pin(self,kind,x,y,net,rotation=0,flip=0):
        self.count+=1
        self.device("devices/"+kind,x,y,"P"+str(self.count)," lab="+net,rotation,flip)

    def label(self,x,y,net):
        self.pin("lab_pin",x,y,net,flip=1)

    def source(self):
        return "\n".join(self.lines)+"\n"


def core(data,drive,model):
    layout = plan(data,[drive])
    if layout["topology"]!="schmitt":
        raise ValueError("Expected complementary Schmitt topology")
    group = layout["groups"]
    parts = {m["instance"]:m for m in data["devices"]}
    if len({s.casefold() for s in parts}) != len(data["devices"]):
        raise ValueError("SPICE instance names must be unique ignoring case")
    names = net_names(layout)
    sheet = Sheet()
    def mos(name,x,y,flip=0):
        row = parts[name]
        w,l = row["width_um"],row["length_um"]
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*",name) or any(
                type(d) not in (float,int) or not math.isfinite(d) or d<=0 for d in (w,l)):
            raise ValueError("Use plain MOS names and physical dimensions in micrometres")
        fields = dict(w=w,l=l,ad=.30*w,pd=2*(w+.30))
        attrs = "".join(" "+k+"="+model.geometry(k,v) for k,v in fields.items())
        sheet.device(row["type"],x,y,"X"+name,attrs,flip=flip)
        bulk = names[row["terminals"]["B"]]
        direction = -1 if flip else 1
        sheet.wire(bulk,(x+30*direction,y),(x+60*direction,y))
        sheet.pin("lab_pin",x+60*direction,y,bulk,flip=1-flip)
    nets = layout["nets"]
    legs = group["legs"]
    extents = [360+140*(len(leg["stack"])+int(bool(leg["diode"]))-1) for leg in legs]
    top,bottom = 430-extents[0],430+extents[1]
    sheet.text(40,top-140,model.label+"    /    Schmitt trigger",.50)
    sheet.text(40,top-80,"Input stack",.33)
    sheet.text(440,top-80,"Regenerative feedback",.33)
    sheet.text(40,bottom+60,"W / L   in um     |     single finger")
    sheet.text(440,bottom+60,"P_TAP and N_TAP    /    feedback nodes")
    sense = names[nets["sense"]]
    rails = ("VDD","VSS")
    feedback_taps = []
    rail_x = [[280,400],[280,400]]
    tap_x = [[280,580],[280,580]]
    control = []
    for i,sign in enumerate((-1,1)):
        leg = legs[i]
        if leg["bypass"] and leg["arrangement"]=="parallel":
            raise ValueError("Two parallel controls on one leg require a separate branch")
        rail = rails[i]
        bus = 430+sign*extents[i]
        tap = names[nets["stack"][i]]
        yt,yi = 430+sign*190,430+sign*110
        mos(group["inner"][i],280,yi)
        sheet.wire(sense,(280,yi-sign*40),(280,430))
        gate_y = [430,yi]
        prev_y = yi+sign*40
        prior = tap
        stack = leg["stack"]+([leg["diode"]] if leg["diode"] else [])
        for index,part in enumerate(stack):
            y = 430+sign*(270+140*index)
            junction = yt if index==0 else y-sign*70
            sheet.wire(prior,(280,prev_y),(280,junction),(280,y-sign*40))
            if index:
                if leg["bypass"] and part==leg["diode"]:
                    sheet.pin("lab_wire",440,junction,prior)
                else:
                    sheet.label(280,junction,prior)
            mos(part,280,y)
            if part==leg["diode"]:
                sheet.wire(prior,(280,junction),(200,junction),(200,y),(240,y))
                if leg["bypass"]:
                    mos(leg["bypass"],580,y,1)
                    sheet.wire(prior,(280,junction),(580,junction),(580,y-sign*40))
                    sheet.wire(rail,(580,y+sign*40),(580,bus))
                    rail_x[i].append(580)
                    control.append(y)
            else:
                gate_y.append(y)
            prev_y = y+sign*40
            prior = names[parts[part]["terminals"]["S"]]
        sheet.wire(rail,(280,prev_y),(280,bus))
        sheet.wire("IN",*((120,y)for y in gate_y))
        for y in gate_y[1:]:
            sheet.wire("IN",(120,y),(240,y))
        if leg["arrangement"]=="parallel":
            y = 430+sign*270
            mos(leg["feedback"],580,y,1)
            sheet.wire(tap,(580,yt),(580,y-sign*40))
            sheet.wire(rail,(580,y+sign*40),(580,bus))
            rail_x[i].append(580)
            control.append(y)
        else:
            y = 430+sign*120
            mos(leg["feedback"],580,y)
            sheet.wire(tap,(580,yt),(580,y+sign*40))
            x = 460+40*i
            sheet.wire(sense,(x,430),(x,y),(540,y))
            feedback_taps.append(x)
            far = names[leg["return_to"]]
            stub = y-sign*70
            if far in rails:
                sheet.wire(far,(580,y-sign*40),(580,stub),(640,stub))
                sheet.label(640,stub,far)
            else:
                x = 710+20*i
                sheet.wire(far,(580,y-sign*40),(580,stub),(x,stub),(x,430-sign*190))
                tap_x[1-i].append(x)
    for i,xs in enumerate(tap_x):
        y = 430+(-190 if i==0 else 190)
        tap = names[nets["stack"][i]]
        sheet.wire(tap,*[(x,y) for x in xs])
        sheet.pin("lab_wire",440,y,tap)
    sheet.pin("ipin",40,430,"IN")
    sheet.wire("IN",(40,430),(120,430))
    buffers = group["buffers"]
    # Reserve the first inverter's name, W/L and body label before the return.
    left = 760
    sheet.wire(sense,*[(x,430)for x in [280]+feedback_taps+[760]])
    if buffers:
        sheet.pin("lab_wire",680,430,sense)
        sheet.text(770,top-80,"Output restoration",.33)
    for i,pair in enumerate(buffers):
        right = left+(320 if i==0 and control else 260)
        node,following = [names[n] for n in nets["stages"][i:i+2]]
        for j,sign in enumerate((-1,1)):
            y = 430+sign*120
            gate = left+30*j
            x = left+110
            mos(pair[j],x,y)
            sheet.wire(node,(gate,430),(gate,y),(x-40,y))
            sheet.wire(following,(x,y-sign*40),(x,430))
            sheet.wire(rails[j],(x,y+sign*40),(x,430+sign*extents[j]))
            rail_x[j].append(x)
        sheet.wire(node,(left,430),(left+30,430))
        taps = [x]
        if i==0 and control:
            xx = x+140
            taps.append(xx)
            for y in control:
                sheet.wire(following,(xx,430),(xx,y),(620,y))
        sheet.wire(following,*[(a,430)for a in taps+[right]])
        if i+1<len(buffers):
            sheet.pin("lab_wire",left+170,430,following)
        left = right
    for sign,rail in [(-1,"VDD"),(1,"VSS")]:
        y = 430+sign*extents[sign>0]
        taps=rail_x[sign>0]
        sheet.wire(rail,*[(x,y)for x in taps])
        sheet.wire(rail,(400,y),(400,y+sign*30))
        sheet.pin("iopin",400,y+sign*30,rail,1 if sign>0 else 3)
    sheet.pin("opin",left,430,"OUT")
    return sheet.source(), layout


def symbol(inverting):
    body = HEADER.replace("K {}",'K {type=subcircuit\nformat="@name @pinlist @symname"\ntemplate="name=XU"}')
    tip = 48 if inverting else 64
    lines = [body,"L 4 -64 -72 -64 72 {}",f"L 4 -64 -72 {tip} 0 {{}}",f"L 4 -64 72 {tip} 0 {{}}"]
    if inverting:
        lines.append("A 4 56 0 8 0 360 {}")
    reach = 72*(tip+20)/(tip+64)
    lines.extend(["L 4 -100 0 -64 0 {}","L 4 64 0 100 0 {}",
                  f"L 4 -20 -100 -20 {-reach:.5f} {{}}",f"L 4 -20 100 -20 {reach:.5f} {{}}",
                  "L 4 -50 20 -12 20 {}","L 4 -12 20 -12 -20 {}","L 4 -34 20 -34 -20 {}","L 4 -34 -20 4 -20 {}",
                  "T {@name} 8 -76 0 0 0.29 0.29 {}",
                  "T {VDD} -56 -88 0 0 0.21 0.21 {}","T {VSS} -56 75 0 0 0.21 0.21 {}",
                  "B 5 -102.5 -2.5 -97.5 2.5 {name=IN dir=in}",
                  "B 5 97.5 -2.5 102.5 2.5 {name=OUT dir=out}",
                  "B 5 -22.5 -102.5 -17.5 -97.5 {name=VDD dir=inout}",
                  "B 5 -22.5 97.5 -17.5 102.5 {name=VSS dir=inout}"])
    return "\n".join(lines)+"\n"


def bench(model,supply,load,fast,slow,wave):
    sheet = Sheet()
    sheet.text(20,-60,model.label+"    /    Hysteresis and state retention",.45)
    sheet.text(20,-10,"Input ramps     "+str(fast)+" ns and "+str(slow)+" ns")
    sheet.text(580,-10,"Threshold at OUT = VDD / 2")
    sheet.device(CELL,420,240,"XDUT")
    sheet.device("devices/vsource",160,150,"VRAIL"," value="+str(supply))
    sheet.device("RAMP",60,300,"VSTIM",' value="PWL('+wave+')"')
    sheet.device("devices/capa",760,300,"CLOAD",f" value={load:g}f")
    sheet.wire("VDD",(160,120),(160,80),(400,80),(400,140))
    sheet.label(400,80,"VDD")
    sheet.wire("0",(160,180),(160,200))
    sheet.pin("gnd",160,200,"0")
    sheet.wire("IN",(60,260),(60,240),(320,240))
    sheet.pin("lab_wire",260,240,"IN")
    sheet.wire("OUT",(520,240),(760,240),(760,270))
    sheet.pin("lab_wire",640,240,"OUT")
    for x,y in [(60,340),(400,340),(760,330)]:
        sheet.wire("0",(x,y),(x,380))
        sheet.pin("gnd",x,380,"0")
    sheet.text(20,445,"Repeat with both input histories at VDD / 2 for 180 ns.")
    sheet.text(20,480,"Read the final 40 ns of each hold. Check OUT and supply current.")
    return sheet.source()


RAMP = HEADER.replace("K {}",'K {type=primitive\nformat="@name @pinlist @value"\ntemplate="name=VSTIM value=0"}')+"""
L 4 0 -40 0 -23 {}
L 4 0 23 0 40 {}
A 4 0 0 23 0 360 {}
L 4 -15 8 -10 8 {}
L 4 -10 8 0 -9 {}
L 4 0 -9 10 8 {}
L 4 10 8 15 8 {}
B 5 -2.5 -42.5 2.5 -37.5 {name=P dir=inout}
B 5 -2.5 37.5 2.5 42.5 {name=N dir=inout}
T {@name} 33 -12 0 0 0.25 0.25 {}
"""


def sources(data,drive,process,supply,load,fast,slow,wave):
    if not re.fullmatch(r"[0-9n.+eE -]+",wave):
        raise ValueError("Supply a numeric PWL with times in ns")
    model = PROCESSES[process]
    drawing,layout = core(data,drive,model)
    files = {CELL+".sch":drawing, CELL+".sym":symbol(layout["inverting"]),
             TB+".sch":bench(model,supply,load,fast,slow,wave),"RAMP.sym":RAMP}
    for kind in ("PMOS","NMOS"):
        files[kind+".sym"] = primitive(model,kind)
    return files,layout


def audit(text,data,drive,process,supply,load,wave):
    """Bind every native device and the exact stepped parent to the requested trial."""
    model = PROCESSES[process]
    layout = plan(data,[drive])
    nets = net_names(layout)
    lines = re.sub(r"\n[ \t]*\+[ \t]*"," ",text)
    lines = [line.strip() for line in lines.splitlines() if line.strip() and not line.strip().startswith("*")]
    expected = [f"XDUT IN OUT VDD 0 {CELL}",f"VRAIL VDD 0 {supply}",f"VSTIM IN 0 PWL({wave})",
                f"CLOAD OUT 0 {load:g}f m=1",f".subckt {CELL} IN OUT VDD VSS"]
    if lines[:5]!=expected or lines[-2:]!=[".ends",".end"]:
        raise ValueError("Check native parent sources, PWL endpoints, load and hierarchy")
    parts = {"X"+m["instance"]:m for m in data["devices"]}
    for line in lines[5:-2]:
        tokens = line.split()
        name = tokens[0]
        if name not in parts or len(tokens)!=13:
            raise ValueError("Check missing, duplicate or extra devices: "+name)
        row = parts.pop(name)
        pins = [nets[row["terminals"][p]] for p in "DGSB"]
        master = model.nmos if row["type"]=="NMOS" else model.pmos
        if tokens[1:6]!=pins+[master]:
            raise ValueError("Model or terminal mismatch on "+name)
        width,length = row["width_um"],row["length_um"]
        geometry = dict(w=width,l=length,nf=1,ad=.3*width,pd=2*(width+.3),ps=2*(width+.3))
        geometry["as"]=geometry["ad"]
        if sorted(tokens[6:])!=sorted(k+"="+model.geometry(k,v) for k,v in geometry.items()):
            raise ValueError("Native geometry mismatch on "+name)
    if parts:
        raise ValueError("Missing devices: "+str(sorted(parts)))
    return "\n".join(lines[:-1])+"\n"
