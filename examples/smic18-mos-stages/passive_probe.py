"""Build one independent AC branch per candidate before choosing stage dimensions."""
import json
import math
from stage_views import HERE, SKILL, emit, identifier, number
from self_bias_views import STRIPS
from native_drawing import runtime, draw_wire, note, place, pt, q, view_procedure

LIBRARY = "STAGE18_PROBE"
CELL = "TB_STAGE18_PASSIVES"


def candidates(data):
    """Accept an explicit sweep or the passive devices of an existing stage."""
    if isinstance(data, list):
        return data, {}
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        raise ValueError("Supply a passive sweep or a stage with devices")
    rows, origins = [], {}
    for row in data["devices"] + data.get("resistors", []):
        if row["type"] in ("NMOS", "PMOS"):
            continue
        source = identifier(row["instance"])
        if source in origins.values():
            raise ValueError("Duplicate stage device " + source)
        origins["X"+str(len(rows)+1)] = source
        rows.append({k:v for k,v in row.items() if k not in ("instance","terminals")})
    return rows, origins


def parameters(row):
    master = row["type"]
    if master not in ("mim2", *STRIPS):
        raise ValueError("Select mim2 or a supported two-terminal strip")
    key = "resistance_ohm" if "resistance_ohm" in row and master != "mim2" else "length_um"
    if set(row) != {"type", "width_um", key}:
        raise ValueError("Give width_um and length_um or a strip resistance_ohm")
    w, target = [number(row[k], k, positive=True) for k in ("width_um",key)]
    if master == "mim2":
        return dict(calculatedParam="Capacitance", m="1", w=f"{w:.12g}u", l=f"{target:.12g}u")
    if key == "length_um":
        return dict(calculatedParam="Resistance", m="1", segments=1,
                    segW=f"{w:.12g}u", segL=f"{target:.12g}u")
    return dict(segments=1, connection="Series", calculatedParam="Length", m="1",
                segW=f"{w:.12g}u", r=f"{target:.12g}")


def annotation(name, x, y, cap):
    fields = '("w" "l" "c")' if cap else '("segW" "segL" "r")'
    units, scale = ("fF", "1e15") if cap else ("ohm", "1")
    return f'''let((cf values v)
      cf=cdfGetInstCDF(dbFindAnyInstByName(cv {q(name)}))
      values=foreach(mapcar k '{fields}
        v=cdfFindParamByName(cf k)~>value
        if(numberp(v) v cdfParseFloatString(v)))
      dbCreateLabel(cv list("text" "drawing") {pt(x,y)}
        sprintf(nil "CDF   %.8g x %.8g um" car(values)*1e6 cadr(values)*1e6)
        "lowerLeft" "R0" "roman" .1375)
      dbCreateLabel(cv list("text" "drawing") {pt(x,y-.375)}
        sprintf(nil "%.8g {units}" caddr(values)*{scale})
        "lowerLeft" "R0" "roman" .1625))'''


def sources(rows, pdk, origins=None):
    identifier(pdk)
    if not isinstance(rows,list) or not rows or not all(isinstance(r,dict) for r in rows):
        raise ValueError("Expected a nonempty list of passive candidates")
    origins = origins or {}
    if origins and (set(origins) != {"X"+str(i+1) for i in range(len(rows))}
                    or len(set(origins.values())) != len(rows)):
        raise ValueError("One stage instance per probe branch is required")
    ops, devices = [note(0,2.25,"AC  1 V     DC  0 V     Read current into each device",.15)], {}
    spacing = max(6.5, 3 + .1875*max((len(identifier(v)) for v in origins.values()),default=0))
    cols = math.ceil(math.sqrt(len(rows)*.8))
    for i,row in enumerate(rows):
        x,y = i%cols*spacing, -(i//cols)*3.75
        suffix = str(i+1)
        node, name = "A"+suffix, "X"+suffix
        params = parameters(row)
        target = (f"{row['length_um']:g} um" if "length_um" in row
                  else f"{row['resistance_ohm']:g} ohm")
        title = name+"   "+row["type"]
        if origins:
            title += "   /   "+origins[name]
        ops.append(note(x,y+1.375,title,.2))
        ops.append(note(x,y+.9375,f"Request   W {row['width_um']:g} um   "
                        + ("L " if "length_um" in row else "R ") + target,.1375))
        pair = dict(PLUS=node, MINUS="gnd!")
        place(ops,devices,"V"+suffix,"analogLib","vdc",(x,y),"R0",pair,dict(vdc="0",acm="1"))
        ops.append(f'printf("PROBE_BEGIN {name}\\n")')
        place(ops,devices,name,pdk,row["type"],(x+2,y),"R0",pair,params,use_cdf=True)
        ops.append(f'printf("PROBE_END {name}\\n")')
        ops.append(annotation(name,x+3,y,row["type"]=="mim2"))
        ops.append(draw_wire([(x,y),(x,y+.5),(x+2,y+.5),(x+2,y)],node,(x+.75,y+.5)))
        ops.append(draw_wire([(x,y-.375),(x,y-.875),(x+1,y-.875),(x+2,y-.875),(x+2,y-.375)]))
        place(ops,devices,"G"+suffix,"analogLib","gnd",(x+1,y-.875),"R0",{"gnd!":"gnd!"},{})
    keys = """if(equal(ii~>cellName "mim2") '("w" "l" "m" "c") '("r" "segW" "segL" "m" "segments"))"""
    reader = (HERE/"effective.il").read_text(encoding="utf-8").replace("@CDF_KEYS@",keys)
    readback = emit(LIBRARY,CELL,"schematic",CELL+"-schematic-geometry.json",True)[len(SKILL):]
    code = "\n".join([
        runtime(), SKILL, reader,
        view_procedure("stageProbe",CELL,"schematic",ops,LIBRARY),
        f"""procedure(probeBuild() let((lib dest)
          dest=strcat(getWorkingDir() "/{LIBRARY}")
          when(ddGetObj("{LIBRARY}") || isDir(dest) error("Use a fresh probe library"))
          lib=ddCreateLib("{LIBRARY}" dest)
          unless(lib && equal(lib~>readPath dest) error("Could not create the local library"))
          techBindTechFile(lib {q(pdk)})
          stageProbe()
          {readback}
          stageReadEffective({q(LIBRARY)} {q(CELL)} {q(pdk)})
          printf("PROBE_BUILD_OK\\n")
          t))
        unless(errset(probeBuild() t) exit(3))
        exit(0)"""])
    return code+"\n", json.loads(json.dumps(devices))
