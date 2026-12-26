import sys,unittest,copy
import json
import subprocess
import tempfile
from pathlib import Path
SCRIPTS = Path(__file__).resolve().parents[1]/'skills/paper-to-virtuoso/scripts'
sys.path.insert(0, str(SCRIPTS))
from audit_electrical import compare
from compare_netlists import canonical
from symbol_data import load
class ElectricalContracts(unittest.TestCase):
 def test_section_parameters_cannot_escape_their_library_scope(self):
  for a,b in [(1,2),(2,1)]:
   deck=(f"library L\nsection tt\nparameters bias={a}\nendsection tt\n"
         f"section ss\nparameters bias={b}\nendsection ss\nendlibrary L")
   with self.assertRaisesRegex(ValueError,"Library/section"):canonical(deck)
   with self.assertRaisesRegex(ValueError,"Library/section"):canonical(deck.upper(),prefixes=["res"])
  self.assertNotEqual(canonical('include "models" section=tt'),canonical('include "models" section=ss'))
 def setUp(self):
  self.d=dict(cell='AMP',ports=[dict(name='IP',direction='input',net='IP')],instances=[dict(name='M1',lib='PDK',cell='NMOS',xy=[0,0],props=[['l','string','180n']],terms=[dict(name='G',net='IP'),dict(name='D',net='OP')])])
 def test_display_only_change(self):
  a=copy.deepcopy(self.d);a['instances'][0]['xy']=[20,4];a['instances'][0]['orient']='MY';self.assertTrue(compare(self.d,a)['supplied_electrical_data_equal'])
 def test_gate_short_is_rejected(self):
  a=copy.deepcopy(self.d);a['instances'][0]['terms'][0]['net']='OP';self.assertFalse(compare(self.d,a)['supplied_electrical_data_equal'])
 def test_size_change_is_rejected(self):
  a=copy.deepcopy(self.d);a['instances'][0]['props'][0][2]='90n';self.assertFalse(compare(self.d,a)['supplied_electrical_data_equal'])
 def test_port_direction_is_rejected(self):
  a=copy.deepcopy(self.d);a['ports'][0]['direction']='output';self.assertFalse(compare(self.d,a)['supplied_electrical_data_equal'])
 def test_missing_port_net_is_not_passed(self):
  a=copy.deepcopy(self.d);del a['ports'][0]['net']
  with self.assertRaisesRegex(ValueError, 'AMP.IP.*net'):compare(self.d,a)
 def test_invalid_snapshot_is_rejected_with_python_optimization(self):
  with tempfile.TemporaryDirectory() as tmp:
   source = Path(tmp)/'snapshot.json'
   for failure in ('Duplicate instance AMP.M1', 'Invalid port direction'):
    snapshot = copy.deepcopy(self.d)
    if failure.startswith('Duplicate'):
     snapshot['instances'].append(snapshot['instances'][0])
    else:
     snapshot['ports'][0]['direction'] = 'sideways'
    source.write_text(json.dumps(snapshot), encoding='utf-8')
    run = subprocess.run([sys.executable, '-B', '-O', str(SCRIPTS/'audit_electrical.py'),
                          '--before', str(source), '--after', str(source)], capture_output=True, text=True)
    with self.subTest(failure=failure):
     self.assertEqual(run.returncode, 1)
     self.assertIn(failure, run.stderr)
     self.assertEqual(run.stdout, '')
 def test_terminal_net_may_be_disconnected_but_must_be_present(self):
  snapshot = copy.deepcopy(self.d)
  terminal = snapshot['instances'][0]['terms'][0]
  terminal['net'] = None
  self.assertTrue(compare(snapshot,snapshot)['supplied_electrical_data_equal'])
  del terminal['net']
  with self.assertRaisesRegex(ValueError, 'Missing terminal net for AMP.M1.G'):
   compare(snapshot,snapshot)
 def test_empty_electrical_snapshot_is_rejected(self):
  for empty_cells in ([], {}):
   with self.subTest(cells=empty_cells), self.assertRaises(ValueError):
    compare({'cells': empty_cells}, {'cells': empty_cells})
 def test_explicit_rename(self):
  a=copy.deepcopy(self.d);a['cell']='AFE_AMP';self.assertTrue(compare(self.d,a,{'AMP':'AFE_AMP'})['supplied_electrical_data_equal'])
class NetlistContracts(unittest.TestCase):
 def test_master_mapping_does_not_rename_nets(self):
  a='subckt A A O\nX1 (A O) B\nends A\n';b='subckt NEW_A A O\nX1 (A O) NEW_B\nends NEW_A\n';self.assertEqual(canonical(a,{'A':'NEW_A','B':'NEW_B'}),canonical(b))
 def test_scope_is_preserved(self):
  a='subckt A I O\nR0 (I O) resistor r=1k\nends A\nsubckt B I O\nR0 (I O) resistor r=2k\nends B\n';b=a.replace('r=1k','r=TEMP').replace('r=2k','r=1k').replace('r=TEMP','r=2k');self.assertNotEqual(canonical(a),canonical(b))
 def test_spice_subcircuit_scope_survives_reordering_and_continuation(self):
  amplifier = '.SUBCKT AMP I O\nM1 O I 0 0 NMOS W=1u\n+ L=0.5u\n.ends amp\n'
  buffer = '.subckt BUF I O\nM2 O I 0 0 PMOS W=2u L=0.5u\n.ends\n'
  original = amplifier + buffer
  rewrapped = buffer + amplifier.replace('\n+ ', ' ')
  swapped = amplifier.replace('M1 O I 0 0 NMOS W=1u\n+ L=0.5u', 'M2 O I 0 0 PMOS W=2u L=0.5u')
  swapped += buffer.replace('M2 O I 0 0 PMOS W=2u L=0.5u', 'M1 O I 0 0 NMOS W=1u L=0.5u')
  self.assertEqual(canonical(original), canonical(rewrapped))
  self.assertNotEqual(canonical(original), canonical(swapped))
 def test_malformed_scopes_and_continuations_are_rejected(self):
  for netlist, error in (
      ('.subckt A P N\n.end', r'Unexpected SPICE .end'),
      ('.subckt A P N\n.ends B', 'end name does not match'),
      ('subckt A P N\nends B', 'end name does not match'),
      ('.subckt', 'Missing or invalid subcircuit name'),
      ('.ends A', 'Unexpected subcircuit ending'),
      ('.subckt A P N\n.ends\n.subckt a P N\n.ends', 'Duplicate subcircuit'),
      ('.subckt A P N\n.subckt B P N\n.ends\n.ends', 'Nested subcircuits'),
      ('.subckt A P N\n', 'Unclosed subcircuit'),
      ('.end\nR1 A 0 1k', 'Statement after SPICE .end'),
      ('+ W=1u', 'Unexpected SPICE continuation'),
      ('subckt A P \\', 'Unfinished netlist continuation'),
  ):
   with self.subTest(netlist=netlist), self.assertRaisesRegex(ValueError, error):
    canonical(netlist)
 def test_spice_control_order_is_preserved(self):
  prefix = 'R1 A 0 1k\n.control\n'
  suffix = '.endc\n.end\n'
  self.assertNotEqual(canonical(prefix+'op\nwrdata out.dat v(a)\n'+suffix),
                      canonical(prefix+'wrdata out.dat v(a)\nop\n'+suffix))
 def test_port_order_is_preserved(self):
  self.assertNotEqual(canonical('subckt A I O\nends A'),canonical('subckt A O I\nends A'))
 def test_dependency_order_is_preserved(self):
  setup = 'simulator lang=spectre\n'
  model = 'include "foundry.scs" section=tt\n'
  overrides = 'include "overrides.scs"\n'
  self.assertNotEqual(canonical(setup + model + overrides), canonical(setup + overrides + model))
 def test_empty_netlist_is_rejected(self):
  with self.assertRaises(ValueError):
   canonical('// Header only\n')
 def test_pcell_alias_preserves_body(self):
  a='subckt r_pcell_0 P N\nR0 (P N) resistor r=1k\nends r_pcell_0\nX1 (A B) r_pcell_0\n';b=a.replace('r_pcell_0','r_pcell_12');self.assertEqual(canonical(a,prefixes=['r_pcell_']),canonical(b,prefixes=['r_pcell_']));self.assertNotEqual(canonical(a,prefixes=['r_pcell_']),canonical(b.replace('1k','2k'),prefixes=['r_pcell_']))
class ReferenceContracts(unittest.TestCase):
 def test_reference_interfaces_and_grid(self):
  d=load();self.assertEqual(len(d['symbols']),18);self.assertEqual(len({s['cell'] for s in d['symbols']}),18)
if __name__=='__main__':unittest.main()
