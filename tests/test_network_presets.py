import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


class Presets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        repo = Path(__file__).resolve().parents[1]
        self.script = root / 'scripts/network-presets.py'
        self.script.parent.mkdir()
        shutil.copy(repo / 'scripts/network-presets.py', self.script)
        shutil.copytree(repo / 'prometheus/presets', root / 'prometheus/presets')
        targets = root / 'prometheus/targets'
        targets.mkdir()
        self.output = targets / 'network-presets.local.yml'
        self.private = targets / 'network.local.yml'

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, self.script, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_first_install_and_opt_out(self):
        self.cli('--refresh')
        self.assertEqual(len(yaml.safe_load(self.output.read_text())), 2)
        self.cli('--apply', 'none')
        self.cli('--refresh')
        self.assertEqual(yaml.safe_load(self.output.read_text()), [])

    def test_existing_and_override(self):
        data = '- targets: ["1.1.1.1"]\n  labels: {module: ping, scope: internet, __scrape_interval__: 2m}\n'
        self.private.write_text(data)
        self.cli('--refresh')
        self.assertFalse(self.output.exists())
        self.cli('--apply', 'basic', 'global')
        groups = yaml.safe_load(self.output.read_text())
        self.assertNotIn('1.1.1.1', [t for g in groups for t in g['targets']])
        self.assertEqual(self.private.read_text(), data)
        self.private.write_text(data * 2)
        self.cli('--refresh', ok=False)

    def test_preview_and_intervals(self):
        groups = yaml.safe_load(self.cli('basic', 'global', 'china', 'developer', 'basic'))
        self.assertFalse(self.output.exists())
        keys = []
        for group in groups:
            labels = group['labels']
            module = labels['module']
            intervals = {'ping': '30s', 'dns': '60s', 'wan_https': '5m'}
            self.assertEqual(labels['__scrape_interval__'], intervals[module])
            keys.extend((module, t) for t in group['targets'])
        self.assertEqual(len(keys), 17)
        self.assertEqual(len(set(keys)), len(keys))

    def test_invalid_selection_and_manual_edit(self):
        self.cli('--apply', '../outside', ok=False)
        self.cli('--apply', 'none', 'basic', ok=False)
        self.output.write_text('[]\n')
        self.cli('--apply', 'basic', ok=False)
        self.assertEqual(self.output.read_text(), '[]\n')


if __name__ == '__main__':
    unittest.main()
