from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills/paper-to-virtuoso/scripts"))
from straight_routes import stagger_tap


class Replay(unittest.TestCase):

    def test_split_tees_without_moving_terminals(self):
        for a in (-1,1):
            for b in (-1,1):
                center=[0,0]
                corner=[2*a,0]
                end=[2*a,2]
                wires=[[center,v] for v in (corner,[-2*a,0],[0,2],[0,-2])]+[[end,corner]]
                result=stagger_tap(wires,center,corner,b*.5,fixed=[end])
                self.assertEqual(result[-1],[[0,0],[0,b*.5]])
                self.assertEqual(result[4],[end,[2*a,b*.5]])
                self.assertEqual(wires[4],[end,corner])
                for fixed,box in [([center],[]),([],[([a,.1*b],[a,.3*b])])]:
                    with self.assertRaises(ValueError):
                        stagger_tap(wires,center,corner,b*.5,fixed=fixed,obstacles=box)
                with self.assertRaises(ValueError):
                    stagger_tap(wires,center,corner,2*b,fixed=[])
                with self.assertRaises(ValueError):
                    stagger_tap(wires+[[[a,-2],[a,2]]],center,corner,b*.5,fixed=[])
