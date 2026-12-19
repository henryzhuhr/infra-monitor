import json
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class PrivateConfiguration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / 'private config'
        shutil.copytree(ROOT / 'examples/network', self.src)

    def test_topology_and_multiple_hosts(self):
        out = subprocess.check_output(['ruby', ROOT / 'scripts/render-topology.rb', self.src])
        data = json.loads(out)
        self.assertEqual(data['uid'], 'network-overview')
        self.assertEqual(data['panels'][4]['type'], 'volkovlabs-echarts-panel')
        self.assertIn('var-dns=', data['panels'][4]['options']['getOption'])
        self.assertIn(b'192.0.2.20%3A9100', out)
        self.assertIn(b'node%3A9100', out)

    def test_invalid_input(self):
        for file in ['hosts', 'network']:
            path = self.src / (file + '.yml')
            path.write_text(path.read_text() * 2)
            result = subprocess.run(['ruby', ROOT / 'scripts/check-targets.rb', path],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_staging_allowlist(self):
        (self.src / '.env').write_text('EXAMPLE=ignore')
        (self.src / 'private.pem').touch()
        stage = self.base / 'stage'
        stage.mkdir()
        cli = runpy.run_path(str(ROOT / 'scripts/infra.py'))
        cli['prepare'](self.src, stage, None)
        self.assertEqual({p.name for p in stage.iterdir()},
                         {'hosts.local.yml', 'network.local.yml', 'topology.local.json'})
        (self.src / 'hosts.local.yml').touch()
        with self.assertRaises(SystemExit):
            cli['prepare'](self.src, stage, None)

    def test_restore_pi_override(self):
        backend = runpy.run_path(str(ROOT / 'scripts/apply-config.py'))
        load = backend['deployment_files']
        profile = ROOT / backend['PROFILE']
        current = profile.read_bytes()
        legacy = (
            'services:\n  grafana:\n    volumes:\n'
            '      - ./devices/raspberry-pi-4b/dashboard.json:'
            '/etc/grafana/dashboards/03 · 设备监控/pi.json:ro\n'
        ).encode()
        backup = self.base / '20260101-000000-abcdefgh'
        backup.mkdir()
        override = backup / 'compose.override.yaml'
        (backup / 'manifest.json').write_text(json.dumps([override.name]))
        with patch.dict(load.__globals__, BACKUPS=self.base, PROFILE=profile):
            for saved in (legacy, current, current + b'# custom\n'):
                override.write_bytes(saved)
                files = load('restore', None, backup.name)
                self.assertEqual(files[override.name], current if saved == legacy else saved)
                self.assertEqual(override.read_bytes(), saved)
            custom = legacy + b'    restart: always\n'
            override.write_bytes(custom)
            with self.assertRaisesRegex(SystemExit, 'Custom override'):
                load('restore', None, backup.name)
            self.assertEqual(override.read_bytes(), custom)

    def test_restore_and_failed_deployment(self):
        backend = runpy.run_path(str(ROOT / 'scripts/apply-config.py'))
        work = self.base / 'destination'
        work.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(work)
        for f in backend['FILES'].values():
            f.parent.mkdir(parents=True, exist_ok=True)
        Path('scripts').mkdir()
        for name in ('scripts/deploy.sh', 'scripts/check.sh', 'prometheus/prometheus.yml'):
            Path(name).touch()
        (self.src / 'hosts.local.yml').write_text('new')
        dest = backend['FILES']['hosts.local.yml']
        dest.write_text('old')
        main = backend['main']
        with patch.dict(main.__globals__, run=lambda *a, **k: None, healthy=lambda: None):
            main('preview', self.src, '')
            self.assertEqual(dest.read_text(), 'old')
            main('deploy', self.src, '')
            self.assertEqual(dest.read_text(), 'new')
            backup = next(backend['BACKUPS'].iterdir())
            main('restore', self.src, backup.name)
            self.assertEqual(dest.read_text(), 'old')
            with self.assertRaises(SystemExit):
                main('restore', self.src, '../invalid')
            def fail_health():
                raise RuntimeError('test')
            with patch.dict(main.__globals__, healthy=fail_health), self.assertRaises(SystemExit):
                main('deploy', self.src, '')
            self.assertEqual(dest.read_text(), 'old')


if __name__ == '__main__':
    unittest.main()
