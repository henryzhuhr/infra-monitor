import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DeviceCardsTest(unittest.TestCase):
    def test_repeated_rows_and_separate_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy(ROOT / 'examples/network/hosts.yml', folder / 'hosts.local.yml')
            template = ROOT / 'grafana/dashboards/devices/overview.json'
            output = folder / 'overview.json'
            (folder / 'registry').write_text('{}')
            args = [sys.executable, ROOT / 'scripts/render-device-cards.py']
            subprocess.run([*args, template, folder, folder / 'registry', output], check=True)
            expected = output.read_bytes()
            dashboard = json.loads(expected)
            rows = dashboard['spec']['layout']['spec']['rows']
            rows[:0] = rows[:2]
            rows[2]['spec'].update(title='指标对比', collapse=True)
            output.write_text(json.dumps(dashboard))
            for dest in [output, folder / 'copy.json']:
                subprocess.run([*args, output, folder, folder / 'registry', dest], check=True)
                self.assertEqual(dest.read_bytes(), expected)
