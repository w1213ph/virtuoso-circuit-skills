"""A request, its saved CDF and the response of that geometry are separate."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]/"examples/smic18-mos-stages"
sys.path.insert(0,str(HERE))
from passive_probe import candidates, parameters, sources
from passive_readback import at_frequency, check_si, summarize, warnings_by_device


class Probe(unittest.TestCase):

    def test_existing_stage(self):
        data = json.loads((HERE/"photo-tia.json").read_bytes())
        original = deepcopy(data)
        rows, names = candidates(data)
        self.assertEqual(list(names.values()),["CFP","CFN","RFP","RFN"])
        code, items = sources(rows,"example",names)
        self.assertIn("X1   mim2   /   CFP",code)
        self.assertEqual(items["X3"]["parameters"]["segL"],"49.41u")
        self.assertEqual(items["V4"]["terms"],items["X4"]["terms"])
        self.assertEqual(data,original)
        with self.assertRaises(ValueError):
            sources(rows,"example",dict(names,X2="CFP"))
        with self.assertRaises(ValueError):
            sources(rows,"example",dict(names,X1='A")'))

    def test_parameter_modes(self):
        row = dict(type="rhrpo",width_um=2,resistance_ohm=1e4)
        self.assertEqual(parameters(row)["calculatedParam"],"Length")
        for bad in (dict(row,type="mim2"),dict(row,length_um=2),dict(row,type="other"),
                    dict(row,width_um=True),dict(row,resistance_ohm=float("inf")),
                    dict(row,width_um=-3),dict(row,segments=2)):
            with self.assertRaises(ValueError):
                parameters(bad)

    def test_callback_attribution(self):
        log = "\\o PROBE_BEGIN X1\n\\e *Warning* Check model\n\\o PROBE_END X1\n"
        log += "\\o PROBE_BEGIN X2\n\\o PROBE_END X2\n"
        self.assertEqual(warnings_by_device(log,["X1","X2"]),{"X1":["Check model"],"X2":[]})
        for bad in (log.replace("END X1","END X2"),log+log,log.split("END X2")[0]):
            with self.assertRaises(ValueError):
                warnings_by_device(bad,["X1","X2"])



    def test_si_and_polarity(self):
        rows = [dict(type="mim2",width_um=30,length_um=12)]
        cdf = {"X1":dict(w="30u",l="12u",m="1",c="716.4f")}
        text = "V1 (A1 0) vsource dc=0 mag=1 type=dc\nX1 (A1 0) mim2 w=30u l=12u m=1\n"
        _,devices = sources(rows,"example")
        check_si(text,devices,cdf)
        for old,new in (("mag=1","mag=0"),("X1 (A1 0)","X1 (0 A1)"),("w=30u","w=31u"),("m=1","m=2")):
            with self.assertRaises(ValueError):
                check_si(text.replace(old,new),devices,cdf)
        r = summarize(rows,cdf,{"X1":[]})
        for value in (0,1j,complex(0,math.nan)):
            with self.assertRaises(ValueError):
                at_frequency(r,1e6,{"V1:p":value})
        with self.assertRaises(ValueError):
            summarize(rows,{"X1":dict(cdf["X1"],m="2")},{"X1":[]})
        with self.assertRaises(ValueError):
            at_frequency(r,1e6,{})
