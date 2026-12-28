"""Both acceptance paths must preserve a signed margin or require review."""
import cmath
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"skills/paper-to-virtuoso/scripts"),str(ROOT/"examples/dynamic-comparator"),
              str(ROOT/"examples/smic18-ota-sizing")]
import check_prelayout
from ota_measure import unity, samples


class SignedMargin(unittest.TestCase):
    def trial(self, angles, amplitudes=(10,2,1,.5,.1),sign=1):
        freq=[10**i for i in range(len(angles))]
        z=[cmath.rect(m,math.radians(a)) for m,a in zip(amplitudes,angles)]
        spec=dict(real="real",imag="imag",range_Hz=[freq[0],freq[-1]],max_step_decades=1.01,return_sign=sign)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ratio.csv"
            path.write_text("frequency_Hz,real,imag\n"+"".join(
                f"{f},{v.real},{v.imag}\n" for f,v in zip(freq,z)),encoding="ascii")
            value,detail=check_prelayout.loop_phase_margin(path,spec,"deg")
        alt=unity(freq,[sign*v for v in z],explain=True)
        self.assertEqual(alt["phase_margin_deg"],value)
        self.assertEqual(alt["problems"],detail["problems"])
        return value, detail

    def test_lag_wrap_and_positive_branch(self):
        self.assertAlmostEqual(self.trial([0,-60,-120,-150,-175])[0],60)
        self.assertAlmostEqual(self.trial([0,-110,-210,-245,-260])[0],-30)
        self.assertAlmostEqual(self.trial([180,120,60,30,5],sign=-1)[0],60)
        for phases in ([0,80,150,160,165],[0,60,140,160,165]):
            v,d=self.trial(phases,(10,2,1,.5,.1) if phases[1]==80 else (10,4,2,.5,.1))
            self.assertIsNone(v)
            self.assertIsNone(d["crossings"][0]["phase_margin_deg"])
            self.assertIn("lag branch",d["problems"][0])

    def test_specific_review_reasons(self):
        for phases,reason in [([-18,-55,-120,-145,-160],"lower"),
                              ([180,120,60,30,5],"probe sign"),
                              ([0,-90,-270,-285,-320],"ambiguous")]:
            v,d=self.trial(phases)
            self.assertIsNone(v)
            self.assertIn(reason," ".join(d["problems"]))
        for mags in [(10,.5,2,.5,.1),(10,1,1,.5,.1),(10,1,2,.5,.1),(10,4,3,2,1)]:
            self.assertIsNone(self.trial([0]*5,mags)[0])
        for x,y in [([1,2],[1]),([2,1],[3,1]),([1,2],[3,float("nan")]),([1,2],[3,0])]:
            with self.assertRaises(ValueError):
                unity(x,y)

    def test_custom_grid_preserves_default_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"stb"
            freq=[10**(i/60-2) for i in range(661)]
            p.write_text("HEADER\nVALUE\n"+"".join(
                f'"freq" {f}\n"loopGain" (1 0)\n' for f in freq)+"END\n",encoding="ascii")
            self.assertEqual(samples(p,"freq",["loopGain"],expected_grid=freq)["freq"],freq)
            for bad in (None,freq[1:],freq[:50]+freq[51:],freq[::-1],[x*2 for x in freq]):
                with self.assertRaises(ValueError):
                    samples(p,"freq",["loopGain"],expected_grid=bad)
