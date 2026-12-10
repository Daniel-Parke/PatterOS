import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_capacity_report import fixtures

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'capacity_report.py'


class CapacityIsolation(unittest.TestCase):
    def test_cli_runs_without_profile_or_other_project_modules(self):
        probe = '''
import pathlib, runpy, sys
class Disallow:
    def find_spec(self, name, path=None, target=None):
        root = name.split('.')[0]
        if root not in sys.stdlib_module_names and root != 'capacity_validation':
            raise ImportError('Unexpected import: ' + name)
sys.meta_path.insert(0, Disallow())
def no_network(event, args):
    if event.startswith("socket."):
        raise RuntimeError("Network not allowed in capacity isolation test")
sys.addaudithook(no_network)
script = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(script.parent))
sys.argv = [str(script), *sys.argv[2:]]
runpy.run_path(str(script), run_name="__main__")
'''
        report, context = fixtures()
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            script = root / SCRIPT.name
            validator = SCRIPT.with_name('capacity_validation.py')
            script.write_bytes(SCRIPT.read_bytes())
            (root / validator.name).write_bytes(validator.read_bytes())
            report_path = root / 'report.json'
            context_path = root / 'context.json'
            report_path.write_text(json.dumps(report), encoding='utf-8')
            context_path.write_text(json.dumps(context), encoding='utf-8')
            result = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', probe,
                                     str(script), str(report_path), str(context_path)],
                                    cwd=root, capture_output=True, text=True, timeout=5)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual({'schema': 1, 'mode': 'evidence-only', 'result': 'consistent',
                          'reason': None, 'authority': 'none'}, json.loads(result.stdout))
