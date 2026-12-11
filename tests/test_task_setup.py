"""Task setup is offline, leaves evidence unfilled and protects existing work."""
import json
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/paper-to-virtuoso/scripts/new_task.py'
REPO = SCRIPT.parents[3]

class TaskSetup(unittest.TestCase):
    def run_setup(self, mode, dest):
        return subprocess.run([sys.executable, str(SCRIPT), '--project', 'AFE', '--mode', mode,
                               '--out', str(dest)], capture_output=True, text=True)

    def test_original_brief_is_retained_without_inventing_targets(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "amplifier"
            brief = "低功耗传感器放大器，驱动 ADC；输入幅度待确认。"
            env = dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
            result = subprocess.run([sys.executable, str(SCRIPT), "--mode", "design", "--project", "AFE",
                                     "--brief", brief, "--out", str(dest)], capture_output=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads((dest / "requirements.json").read_text(encoding="utf-8"))
            self.assertEqual(record["purpose"], brief)
            self.assertEqual(record["goals"], [])
            self.assertFalse(record["electrical_changes_authorized"])

    def test_new_design_and_paper_start_without_completed_results(self):
        with tempfile.TemporaryDirectory() as td:
            for mode in ['design', 'paper']:
                dest = Path(td) / mode
                result = self.run_setup(mode, dest)
                self.assertEqual(result.returncode, 0, result.stderr)
                requirements = json.loads((dest / 'requirements.json').read_text())
                self.assertEqual(requirements['mode'], mode)
                self.assertFalse(requirements['electrical_changes_authorized'])
                self.assertFalse(requirements['new_simulations_authorized'])
                self.assertIsNone(requirements['purpose'])
                self.assertEqual(requirements['open_questions'], [])
                self.assertTrue((dest / 'DESIGN_PLAN.md').is_file())
                self.assertEqual(len((dest / 'optimization-candidates.csv').read_text().splitlines()), 1)
                acceptance = json.loads((dest / 'acceptance.json').read_text())
                self.assertEqual(acceptance['task'], 'AFE')
                self.assertEqual(acceptance['mode'], mode)
                self.assertEqual(acceptance['behavioral_simulation']['status'], 'not_run')
                prelayout = json.loads((dest / 'prelayout.json').read_text())
                self.assertEqual(prelayout['tests'], [])
                self.assertEqual(prelayout['results'], {})
                for check in acceptance['gui_visual_review']['checks'].values():
                    self.assertEqual(check['status'], 'not_verified')
                    self.assertEqual(check['evidence'], [])
                self.assertEqual(acceptance['gui_visual_review']['reviewed_views'], [])
                self.assertEqual(acceptance['physical_implementation']['status'], 'not_verified')
                self.assertIsNone(acceptance['physical_implementation']['area_budget'])
                self.assertEqual(acceptance['physical_implementation']['large_device_exceptions'], [])
                for name in ['evidence', 'screenshots', 'netlists', 'simulation']:
                    self.assertEqual(list((dest / name).iterdir()), [])

    def test_existing_task_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / 'task'
            self.assertEqual(self.run_setup('design', dest).returncode, 0)
            note = dest / 'DESIGN_PLAN.md'
            note.write_bytes(b'User work must survive\n')
            before = {str(f.relative_to(dest)): f.read_bytes() for f in dest.rglob('*') if f.is_file()}
            self.assertNotEqual(self.run_setup('paper', dest).returncode, 0)
            after = {str(f.relative_to(dest)): f.read_bytes() for f in dest.rglob('*') if f.is_file()}
            self.assertEqual(before, after)

    def test_non_electrical_tasks_keep_their_scope(self):
        with tempfile.TemporaryDirectory() as td:
            for mode in ['redraw', 'environment', 'export']:
                dest = Path(td) / mode
                result = self.run_setup(mode, dest)
                self.assertEqual(result.returncode, 0, result.stderr)
                req = json.loads((dest / 'requirements.json').read_text())
                self.assertFalse(req['electrical_changes_authorized'])
                self.assertFalse(req['new_simulations_authorized'])
                self.assertFalse((dest / 'prelayout.json').exists())
                self.assertFalse((dest / 'optimization-candidates.csv').exists())
                self.assertNotIn('(prelayout.json)', (dest / 'TASK.md').read_text(encoding='utf-8'))

    def test_bias_project_index_links_current_files_and_records_unconfirmed_questions(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / 'bias'
            result = subprocess.run([sys.executable, str(SCRIPT), '--project', 'ADC_BIAS', '--mode', 'design',
                                     '--family', 'bias-mirror', '--brief', '给 ADC 复制 8 µA 参考电流。',
                                     '--out', str(dest)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            task = (dest / 'TASK.md').read_text(encoding='utf-8')
            self.assertIn('## 当前进度', task)
            self.assertIn('## 规格与工程', task)
            self.assertIn('## 验证与证据', task)
            for target in re.findall(r'\]\(([^)]+)\)', task):
                self.assertTrue((dest / target).exists(), target)
            record = json.loads((dest / 'requirements.json').read_text(encoding='utf-8'))
            self.assertEqual(record['circuit_family'], 'bias-mirror')
            questions = '\n'.join(record['open_questions'])
            for topic in ('失配', '工艺角', '顺从电压', '计时起点'):
                self.assertIn(topic, questions)
            self.assertEqual(record['goals'], [])
            self.assertFalse(record['new_simulations_authorized'])

    def test_public_example_requires_its_homepage_in_the_case_catalog(self):
        spec = importlib.util.spec_from_file_location('repo_index_check', REPO / 'scripts/check_repo.py')
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            example = root / 'examples/new-circuit'
            example.mkdir(parents=True)
            (example / 'README.md').write_text('# New circuit', encoding='utf-8')
            (example / 'review.md').write_text('# Recorded result', encoding='utf-8')
            index = root / 'skills/paper-to-virtuoso/references/case-index.md'
            index.parent.mkdir(parents=True)
            index.write_text('## 按电路找工程\n\n'
                             '[External example](https://example.com/README.md)\n'
                             '[Deep report](../../../examples/new-circuit/review.md)\n'
                             '\n## 电路与失效现象\n\n'
                             '[Homepage in the wrong section](../../../examples/new-circuit/README.md)\n',
                             encoding='utf-8')
            self.assertEqual(check.unindexed_examples(root), ['new-circuit'])
            index.write_text('## 按电路找工程\n\n'
                             '[Local example](../../../examples/new-circuit/README.md)\n', encoding='utf-8')
            self.assertEqual(check.unindexed_examples(root), [])

if __name__ == '__main__':
    unittest.main()
