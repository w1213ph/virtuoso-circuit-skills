"""AS-08. Check both physical channels and the differential measurement plane."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]/"examples/smic18-mos-stages"
sys.path.insert(0, str(HERE))
from stage_views import sources
from transfer_measure import paired_transfer


class PairedReceiver(unittest.TestCase):
    def test_phase_and_full_difference(self):
        # Two independent complex drives. Include both directions of conversion.
        def circuit(p, n):
            d,c = p-n,(p+n)/2
            yd,yc = 2j*d+3*c, -d+(.25j)*c
            return yc+yd/2, yc-yd/2
        a,b = (1,1j),(-2j,3)
        gains = paired_transfer(a,circuit(*a),b,circuit(*b))
        for measured,known in zip(gains,((2j,3),(-1,.25j))):
            for value,target in zip(measured,known):
                self.assertAlmostEqual(value,target)
        for bad in [(0,0),(2,2j),(3,3j+1e-12),(float("nan"),1)]:
            with self.assertRaises(ValueError):
                paired_transfer(a,circuit(*a),bad,(0,0))

    def test_asymmetric_loads_follow_ports(self):
        raw = json.loads((HERE/"paired/baseline.json").read_bytes())
        raw["devices"].reverse()
        for pins,expected in [(["IP","IN"],"ON"),(["IN","IP"],"OP")]:
            code,table = sources(raw,pins,"example")
            bench = table["bench"]
            self.assertEqual(bench["CLN"]["terms"]["PLUS"],expected)
            self.assertEqual(bench["JN"]["terms"]["PLUS"],pins[1])
            self.assertIn("TIA B",code)
            self.assertNotIn("DARK",code)
            for key,attr,value in [("CLN","c","0.48p"),("CLP","c","0.75p"),("CDN","c","0.92p"),
                                   ("CDP","c","1.24p"),("JN","i2","3u"),("JN","acm","0.5u")]:
                self.assertEqual(bench[key]["parameters"][attr],value)
        reference = raw["bench"]["reference"]
        for key,value in [("ac_uA",-1),("step_uA",False),("load_pF",0),("junction_pF",float("nan"))]:
            raw["bench"]["reference"] = dict(reference,**{key:value})
            with self.assertRaises(ValueError):
                sources(raw,["IP","IN"],"example")
        raw["bench"]["reference"] = {"ac_uA":1}
        with self.assertRaises(ValueError):
            sources(raw,["IP","IN"],"example")
