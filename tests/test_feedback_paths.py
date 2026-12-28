"""Trace measured outputs without relying on device names or display coordinates."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills/paper-to-virtuoso/scripts"))
from plan_mos import output_feedback, miller_paths
from settling_diagnosis import paired_settling


def circuit(duplicate=False):
    rows=[]
    def add(kind,*pins):
        keys="DGSB" if kind.endswith("MOS") else ("PLUS","MINUS")
        rows.append(dict(instance="X%d"%len(rows),type=kind,terminals=dict(zip(keys,pins))))
    for i,node in enumerate(("ab","cd")):
        mid="k"+node
        add("NMOS",node,"gate",mid,"low")
        add("NMOS",mid,"err","low","low")
        add("PMOS","det","cd" if duplicate else node,"ref","high")
        add("C",node,"v"+node)
        add("R","err","v"+node)
    return dict(devices=rows[::-1],ports=["ab","cd"])


class ReturnPath(unittest.TestCase):
    def test_stacked_and_shared(self):
        for reverse in (False,True):
            data=circuit()
            if reverse:
                data["devices"].reverse()
            result=output_feedback(data,["cd","ab"])
            self.assertEqual(result["shared_return_gates"],["err"])
            self.assertEqual(result["outputs"]["cd"]["returns"][0]["stack"],["X5","X6"])
            self.assertEqual(result["outputs"]["ab"]["returns"][0]["via"],["X4","X3"])
            self.assertEqual(miller_paths(data),[])
        bad=output_feedback(circuit(True),["ab","cd"])["outputs"]
        self.assertEqual(bad["ab"]["sensing_gates"],[])
        self.assertEqual(bad["cd"]["sensing_gates"],["X2","X7"])

    def test_taps_are_not_floating_nodes(self):
        for kind in ["probe","C","port"]:
            data=circuit()
            if kind=="port":
                data["ports"].append("vab")
            else:
                data["devices"].append(dict(instance="p",type=kind,terminals={"PLUS":"vab","MINUS":"x"}))
            result=output_feedback(data,["ab","cd"])
            self.assertEqual(result["shared_return_gates"],[])
            self.assertFalse(result["outputs"]["ab"]["returns"])
            with self.assertRaises(ValueError):
                output_feedback(data,["cd","cd"])

    def test_settled_differential_does_not_excuse_common_shift(self):
        def measure(mode,p,n,target,quiet):
            return paired_settling([0,1,2,3],p,n,mode=mode,target=target,quiet_target=quiet,
                                   tolerance=.01,start=0,stop=3,max_sample_interval=1,direction="rising")
        d=measure("dm",[0,1.25,1,1],[0,-.75,-1,-1],2,0)
        self.assertEqual((d["permanent_entry_s"],d["quiet_error"],d["quiet_peak_s"]),(1,.25,1))
        c=measure("cm",[0,.8,1,1],[0,1.2,1,1],1,0)
        self.assertAlmostEqual(c["quiet_error"],-.4)
        with self.assertRaises(ValueError):
            measure("cm",[0,1,1],[0,1,1,1],1,0)
