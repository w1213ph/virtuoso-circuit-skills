from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / 'skills/paper-to-virtuoso'
ASSET = SKILL / 'assets/classic-symbols.json'
SCRIPTS = SKILL / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from symbol_data import load


class ClassicSymbolCatalogTests(unittest.TestCase):
    def test_each_terminal_has_a_straight_lead_on_its_declared_side(self):
        expected = {'CLASSIC_GAIN_SE', 'CLASSIC_OTA_DIFF', 'CLASSIC_MIXER',
                    'CLASSIC_MIRROR_N', 'CLASSIC_TRANSMISSION_GATE'}
        catalog = load(ASSET)
        self.assertEqual({symbol['cell'] for symbol in catalog['symbols']}, expected)
        for symbol in catalog['symbols']:
            extent = {'L': (0, 0, 1), 'R': (0, symbol['width'], -1),
                      'B': (1, 0, 1), 'T': (1, symbol['height'], -1)}
            lines = [shape['data'] for shape in symbol['shapes'] if shape['kind'] == 'line']
            segments = [(start, end) for line in lines for start, end in zip(line, line[1:])]
            for pin in symbol['pins']:
                anchor = [pin['x'], pin['y']]
                axis, edge, inward = extent[pin['side']]
                with self.subTest(cell=symbol['cell'], pin=pin['name']):
                    self.assertEqual(anchor[axis], edge)
                    ends = [end if start == anchor else start for start, end in segments
                            if anchor in (start, end)]
                    self.assertEqual(len(ends), 1)
                    self.assertEqual(ends[0][1-axis], anchor[1-axis])
                    self.assertGreater(inward * (ends[0][axis] - anchor[axis]), 0)

    def test_both_commands_can_select_the_catalog_with_historical_defaults_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for arguments, label, count in (([], 'reference', 18), (['--data', str(ASSET)], 'classic', 5)):
                previews, skill = folder / label, folder / (label + '.il')
                output = subprocess.check_output([
                    sys.executable, '-B', str(SCRIPTS / 'render_symbols.py'), *arguments, '--out', str(previews),
                ], text=True)
                self.assertIn(f'REFERENCE_SVG_CREATED {count}', output)
                self.assertEqual(len(list(previews.glob('*.svg'))), count)
                subprocess.check_call([
                    sys.executable, '-B', str(SCRIPTS / 'emit_symbols.py'), *arguments,
                    '--library', 'TEST_SYMBOLS', '--lib-path', '/isolated/TEST_SYMBOLS',
                    '--tech-library', 'TEST_TECH', '--out', str(skill),
                ], stdout=subprocess.DEVNULL)
                source = skill.read_text(encoding='utf-8')
                self.assertEqual(source.count('schGetPinOrder(cv)'), count)
                if label == 'classic':
                    for path in previews.glob('*.svg'):
                        stored = ASSET.parent / 'classic-symbols-preview' / path.name
                        self.assertEqual(path.read_bytes(), stored.read_bytes())
                        self.assertIn(f'"{path.stem}" "symbol" "schematicSymbol"', source)
