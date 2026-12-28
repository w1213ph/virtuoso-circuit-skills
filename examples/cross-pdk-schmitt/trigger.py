"""Build a transistor-level Schmitt stage and replay its native ngspice export."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import os
import re
import sys

from trigger_views import HERE, TB, PROCESSES, sources, audit
sys.path.insert(0,str(HERE.parent/"cross-pdk-current-mirror"))
import fetch_models
import transfer_models
from mos_table import command
from transfer_measure import switching_window

STATES = {"tt": (27,1.8,3.3,150,10,400),
          "ss": (85,1.62,2.97,205,12,620),
          "ff": (-40,1.8,3.3,95,8,320)}
TCL = "append XSCHEM_LIBRARY_PATH :[file join $XSCHEM_SHAREDIR xschem_library] :$::env(TRIGGER_VIEWS)"


def stimulus(vdd,fast,slow):
    knots = [(0,0),(40,0)]
    windows = {}
    def step(ns,level):
        knots.append((knots[-1][0]+ns,level))
    for speed,ramp in [("fast",fast),("slow",slow)]:
        for direction,x in [("rising",1),("falling",0)]:
            start = knots[-1][0]
            step(ramp,x)
            step(50,x)
            windows[speed+"_"+direction] = [start,knots[-1][0]]
    for label,opposite in [("from_low",1),("from_high",0)]:
        step(40,.5)
        step(180,.5)
        end = knots[-1][0]
        windows[label] = [end-40,end]
        step(40,opposite)
        step(55,opposite)
    wave = " ".join("%gn %.9g"%(t,vdd*x)for t,x in knots)
    return wave,knots[-1][0],windows


def fixture(process,corner,load=None,fast=None,slow=None):
    temp,sky,gf,cap,a,b = STATES[corner]
    v = sky if process=="sky130" else gf
    c,f,s = [x if x is not None else default for x,default in ((load,cap),(fast,a),(slow,b))]
    if not all(isinstance(x,(float,int)) and math.isfinite(x) and x>0 for x in (c,f,s)) or s<=f:
        raise ValueError("Set positive load and distinct increasing ramp times")
    wave,stop,windows = stimulus(v,f,s)
    return dict(process=process,corner=corner,temperature_C=temp,supply=v,load=c,fast=f,slow=s,
                wave=wave,stop=stop,windows=windows)


def design(folder,data,drive,setup):
    inputs = [setup[k]for k in ("process","supply","load","fast","slow","wave")]
    views,layout = sources(data,drive,*inputs)
    if not layout["inverting"]:
        raise ValueError("This benchmark measures an inverting trigger")
    folder.mkdir(parents=True)
    for name,content in views.items():
        (folder/name).write_text(content,encoding="utf-8")
    record = dict(circuit=data,input=drive,fixture=setup,layout=layout)
    (folder/"request.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    return layout


def geometry(data,process):
    model = PROCESSES[process]
    result = {}
    for m in data["devices"]:
        inner = model.inner_n if m["type"]=="NMOS" else model.inner_p
        for param,key in [("w","width_um"),("l","length_um")]:
            result["@m.xdut.x{}.{}[{}]".format(m["instance"].lower(),inner,param)] = m[key]
    return result


def native_deck(text,data,drive,setup,lib):
    body = audit(text,data,drive,*[setup[k]for k in ("process","supply","load","wave")])
    if any(t in str(lib) for t in ('"',"\n","\r")):
        raise ValueError("Unexpected model path")
    vectors = " ".join(geometry(data,setup["process"]))
    return "\n".join(["* Paired ramp and retention",
        '.lib "{}" {}'.format(lib,setup["corner"]),".temp "+str(setup["temperature_C"]),body,
        ".control","set wr_singlescale","set wr_vecnames","set numdgt=12",
        "save all "+vectors,"op","wrdata geometry.dat "+vectors,
        "tran .10n %gn 0 .2n"%setup["stop"],
        "wrdata observed.dat v(in) v(out) i(vrail)","echo TRIGGER_DONE","quit",".endc",".end",""])


def read_geometry(path,expected):
    lines = path.read_text().lower().splitlines()
    if len(lines)!=2 or lines[0].split()[1:]!=list(expected) or len(lines[1].split())!=1+len(expected):
        raise ValueError("Missing MOS operating point or unexpected vector order")
    measured = {k:float(v)*1e6 for k,v in zip(expected,lines[1].split()[1:])}
    for k,v in measured.items():
        if not math.isclose(v,expected[k],rel_tol=1e-6):
            raise ValueError("Effective dimension in metres differs from the requested um on "+k)
    return measured


def measure(path,setup):
    with path.open() as stream:
        if next(stream,"").lower().split()!=["time","v(in)","v(out)","i(vrail)"]:
            raise ValueError("Check input, output and supply-current channels")
        raw = [tuple(map(float,line.split())) for line in stream]
    if (not raw or not all(len(row)==4 and math.isfinite(row[3]) for row in raw)
            or raw[0][0]!=0 or abs(raw[-1][0]-setup["stop"]*1e-9)>1e-14):
        raise ValueError("Incomplete supply current or simulation time")
    samples = [(t,x,y) for t,x,y,_ in raw]
    windows = {k:(a*1e-9,b*1e-9)for k,(a,b) in setup["windows"].items()}
    result = {}
    for rate in ("fast","slow"):
        result[rate] = switching_window(samples,vdd=setup["supply"],max_step=.251e-9,
            rising=windows[rate+"_rising"],falling=windows[rate+"_falling"],
            from_low=windows["from_low"],from_high=windows["from_high"])
        result[rate]["normalized_window"] = result[rate]["apparent_window_V"]/setup["supply"]
        for direction in ("rising","falling"):
            start,stop = setup["windows"][rate+"_"+direction]
            result[rate][direction+"_fraction"] = result[rate][direction+"_V"]/setup["supply"]
            result[rate][direction+"_delay_ns"] = result[rate][direction+"_s"]*1e9-start-setup[rate]/2
            level = [y/setup["supply"] for t,_,y in samples if start-1e-7<=t*1e9<=stop+1e-7]
            result[rate][direction+"_rails"] = [level[0],level[-1]]
    result["peak_uA"] = max(-i*1e6 for _,_,_,i in raw)
    result["hold_uA"] = max(abs(i)*1e6 for k in ("from_low","from_high")for t,_,_,i in raw
                            if windows[k][0]-1e-16<=t<=windows[k][1]+1e-16)
    result["energy_pJ"] = -1e12*setup["supply"]*math.fsum(
        (b[0]-a[0])*(b[3]+a[3])/2 for a,b in zip(raw,raw[1:]))
    return result


def verify_models(folder,process):
    if process=="sky130":
        return fetch_models.verify(folder)
    for name,digest in transfer_models.LOCK["files"].items():
        if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=digest:
            raise ValueError("GF180 model mismatch: "+name)
    lib = folder/fetch_models.LIB
    if lib.read_bytes()!=transfer_models.wrapper():
        raise ValueError("GF180 process wrapper mismatch")
    return lib


def run(folder,models,xschem,ngspice):
    req = json.loads((folder/"request.json").read_text(encoding="utf-8"))
    setup,data = req["fixture"],req["circuit"]
    lib = verify_models(models,setup["process"])
    env = dict(os.environ,TRIGGER_VIEWS=str(folder),LC_ALL="C")
    command([xschem,"-n","-q","-x","-s","--tcl",TCL,"--netlist_path",folder,folder/(TB+".sch")],
            folder,"xschem.log",env)
    log = (folder/"xschem.log").read_text(errors="replace")
    if re.search("(?im)^error:|^warning:|unable to open|symbol not found|^skipping",log):
        raise ValueError("Review Xschem log")
    text = (folder/(TB+".spice")).read_text(encoding="utf-8")
    deck = native_deck(text,data,req["input"],setup,lib)
    (folder/"input.spice").write_text(deck,encoding="utf-8")
    command([ngspice,"-b","input.spice"],folder,"ngspice.log",env)
    log = (folder/"ngspice.log").read_text(errors="replace")
    if "TRIGGER_DONE" not in log or re.search(r"(?im)^\s*(error|fatal|warning)\b|timestep too small",log):
        raise ValueError("Review ngspice diagnostics")
    result = measure(folder/"observed.dat",setup)
    result["sum_wl_um2"] = math.fsum(m["width_um"]*m["length_um"] for m in data["devices"])
    result["readback_um"] = read_geometry(folder/"geometry.dat",geometry(data,setup["process"]))
    result["evidence"] = {f.name:hashlib.sha256(f.read_bytes()).hexdigest()
                           for f in folder.iterdir() if f.is_file() and f.suffix in (".dat",".spice",".sch",".sym")}
    (folder/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("circuit",type=Path)
    p.add_argument("--drive",default="in")
    p.add_argument("--process",choices=PROCESSES,required=True)
    p.add_argument("--corner",choices=STATES,default="tt")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--models",type=Path,help="Pinned mirror model directory. Omit to create editable views only.")
    p.add_argument("--xschem",default="xschem")
    p.add_argument("--ngspice",default="ngspice")
    p.add_argument("--load-ff",type=float)
    p.add_argument("--fast-ns",type=float)
    p.add_argument("--slow-ns",type=float)
    a = p.parse_args()
    if a.out.exists():
        p.error("Choose a new output directory")
    data = json.loads(a.circuit.read_text(encoding="utf-8"))
    setup = fixture(a.process,a.corner,a.load_ff,a.fast_ns,a.slow_ns)
    folder = a.out.resolve()
    layout = design(folder,data,a.drive,setup)
    if a.models:
        print(json.dumps(run(folder,a.models.resolve(),a.xschem,a.ngspice),indent=2))
    else:
        print("VIEWS_ONLY",layout["topology"],folder)


if __name__=="__main__":
    main()
