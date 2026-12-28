"""Shared deterministic reference data. No Cadence installation needed."""
from pathlib import Path
import json,math,re
ASSET=Path(__file__).resolve().parents[1]/'assets/ctdsm18-symbols.json'

def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def text(x):
    return isinstance(x,str) and bool(x.strip()) and x.isprintable()


def shape(row):
    kind,a=row['kind'],row['data']
    if kind=='line':
        return len(a)>=2 and all(len(p)==2 and all(map(number,p)) for p in a)
    if kind in ('rect','circle'):
        return len(a)==4 and all(map(number,a)) and a[0]<a[2] and a[1]<a[3]
    return (kind=='text' and len(a)==4 and all(map(number,(a[0],a[1],a[3])))
            and text(a[2]) and a[3]>0)


def validate(d):
    try:
        require(type(d['schema']) is int and d['schema']==1,'Unsupported symbol schema')
        dbu,half=d['reference_dbu'],d['pin_half_size']
        require(type(dbu) is int and dbu>0 and number(half) and half>0,'Invalid pin grid')
        require(isinstance(d['symbols'],list) and d['symbols'],'Missing symbols')
        names=set()
        for s in d['symbols']:
            cell=s['cell']
            require(re.fullmatch(r'[A-Z][A-Z0-9_]*',cell) and cell not in names,'Invalid or duplicate cell')
            names.add(cell)
            w,h=s['width'],s['height']
            require(number(w) and number(h) and min(w,h)>0,'Invalid size in '+cell)
            pins={p['name']:p for p in s['pins']}
            order=s['term_order']
            require(isinstance(order,list) and len(pins)==len(s['pins'])==len(order)
                    and set(order)==set(pins) and all(map(text,pins)),'Invalid terminal order in '+cell)
            for p in pins.values():
                require(p['side'] in ('L','R','T','B') and p['direction'] in
                        ('input','output','inputOutput'),'Invalid pin role in '+cell)
                x,y=p['x'],p['y']
                require(number(x) and number(y) and 0<=x<=w and 0<=y<=h,'Pin outside '+cell)
                require(all(abs(v*dbu-round(v*dbu))<1e-8 for v in (x,y,x+half,y-half)),
                        'Pin off grid in '+cell)
            require(all(map(shape,s['shapes'])) and any(r['kind']=='line' for r in s['shapes']),
                    'Invalid symbol geometry in '+cell)
    except (TypeError,KeyError,IndexError,OverflowError) as exc:
        raise ValueError('Malformed symbol catalog') from exc
    return d


def load(path=ASSET):
    return validate(json.loads(Path(path).read_text(encoding='utf8')))
