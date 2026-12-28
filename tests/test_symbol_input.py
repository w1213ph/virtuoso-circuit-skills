import subprocess
from pathlib import Path
import sys
import unittest


class Catalog(unittest.TestCase):
    def test_validation_survives_optimized_python(self):
        script = r'''
from symbol_data import load
from emit_symbols import emit
from copy import deepcopy
import tempfile,json
from pathlib import Path

d=load()
args=["VALID", "/scratch/isolated", "tech",d]
emit(*args)
def reject(fn,*argv):
    try:
        fn(*argv)
    except ValueError:
        return
    raise RuntimeError("Bad symbol input accepted")

for i,x in [(0,"abc"),(1,"/scratch/../X"),(1,"/"),(1,"/tmp/x\nz"),(2,"tech-x")]:
    a=args.copy()
    a[i]=x
    reject(emit,*a)
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/"test.json"
    for field,x in [("schema",True),("reference_dbu",0),("pin_half_size",float("inf")),
                    ("cell","a"),("width",float("nan")),("term_order",[]),
                    ("direction","maybe"),("x",.000001),("y",True),
                    ("kind","other"),("data",[[0,0],[0,float("nan")]])]:
        data=deepcopy(d)
        cell=data["symbols"][0]
        obj=next(item for item in [data,cell,cell["pins"][0],cell["shapes"][0]] if field in item)
        obj[field]=x
        p.write_text(json.dumps(data),encoding="utf-8")
        reject(load,p)
        reject(emit,*args[:3],data)
'''
        for options in [[],["-O"]]:
            subprocess.run([sys.executable,"-B",*options,"-c",script],check=True,
                           cwd=Path(__file__).resolve().parents[1]/"skills/paper-to-virtuoso/scripts")
