"""Decision boundaries for the supplied Spectre/SPICE statements."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

folder = Path(__file__).resolve().parents[1]/"skills/paper-to-virtuoso/scripts"
sys.path.insert(0,str(folder))
from compare_netlists import canonical


class StatementOrder(unittest.TestCase):
    rc = "R1 (A net3) resistor r=2k\nC1 (net3 0) capacitor c=1p\n"

    def test_language_and_parameters_are_barriers(self):
        head, switch = "simulator lang=spectre\n","simulator lang=spice\n"
        self.assertNotEqual(canonical(head+self.rc+switch),canonical(head+switch+self.rc))
        for p in ["parameters",".param"]:
            a,b=p+" x=1\n",p+" x=2\n"
            self.assertNotEqual(canonical(a+b),canonical(b+a))
            self.assertNotEqual(canonical(self.rc+a),canonical(a+self.rc))
            sub="subckt top A\n"+self.rc+"ends top\n"
            self.assertNotEqual(canonical(a+sub+b),canonical(a+b+sub))
            self.assertNotEqual(canonical("subckt x A\n"+a+b+"ends x"),
                                canonical("subckt x A\n"+b+a+"ends x"))

    def test_clear_terminal_evidence_only(self):
        a=self.rc
        b="\n".join(reversed(a.replace("net3","net10").splitlines()))
        self.assertEqual(canonical(a),canonical(b))
        self.assertNotEqual(canonical(a,anonymous=False),canonical(b,anonymous=False))
        for record in [a.splitlines()[0],a+"save net3",a+"global net3",a+"save X1.net3",
                       a+"parameters c=V(net3)",a+"R3 (B net3) resistor r=net3",
                       "subckt filter A net3\n"+a+"ends filter"]:
            self.assertNotEqual(canonical(record),canonical(record.replace("net3","net10")))
        self.assertNotEqual(canonical(a),canonical(b.replace("net10 0","0 net10")))
        self.assertNotEqual(canonical(a),canonical(b.replace("net10","signal")))
        self.assertNotEqual(canonical(a),canonical(b.replace("A net10","A net11")))
        self.assertNotEqual(canonical(a),canonical(b.replace("capacitor","resistor")))
        with self.assertRaisesRegex(ValueError,"Duplicate instance"):
            canonical(a+a)

    def test_comments_quotes_and_control(self):
        commands="simulator lang=spice\n.control\necho $value ; run\n.endc"
        for b in (commands.replace("run","quit"),commands.replace("$value","$other")):
            self.assertNotEqual(canonical(commands),canonical(b))
        self.assertEqual(canonical(self.rc),canonical(self.rc.replace("2k","2k // topology")))
        a='include "dir//path  a" section=ss'
        self.assertEqual(canonical(a),canonical(a+" // comment"))
        self.assertNotEqual(canonical(a),canonical(a.replace("  "," ")))
        spice="simulator lang=spice\nR1 A 0 1k"
        self.assertEqual(canonical(spice),canonical(spice+" $ description"))
        for bad in ['.if x\nR1 A 0 1k\n.endif','include "unterminated','simulator lang=other',
                    'subckt x p n\nsimulator lang=spice\nends x','/* compound */']:
            with self.assertRaises(ValueError):
                canonical(bad)

    def test_byte_status_separate_from_supported_equivalence(self):
        with tempfile.TemporaryDirectory() as d:
            p,q=Path(d)/"before",Path(d)/"after"
            p.write_bytes(self.rc.encode())
            for data,status in [(p.read_bytes(),"BYTE_IDENTICAL"),(p.read_bytes()+b"// title","SUPPORTED_STATEMENTS_EQUIVALENT")]:
                q.write_bytes(data)
                result=subprocess.run([sys.executable,"-B",str(folder/"compare_netlists.py"),
                                       "--before",str(p),"--after",str(q)],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout.splitlines()[0],status)
