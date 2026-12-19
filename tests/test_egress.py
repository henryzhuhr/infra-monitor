import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'scripts' / 'egress'


class EgressTest(unittest.TestCase):
    def test_primary_only(self):
        config = runpy.run_path(str(ROOT / 'configure.py'))['config']
        node = {'type': 'hysteria2', 'server': 'example.org', 'port': 443, 'password': 'example'}
        result = config({'proxies': [node, dict(node, server='backup.invalid')]}, 0)
        self.assertEqual(result['proxies'], [dict(node, name='SG')])
        self.assertFalse(result['allow-lan'])
        self.assertEqual(result['rules'], ['MATCH,SG'])

    def test_no_direct_fallback(self):
        probe = runpy.run_path(str(ROOT / 'probe.py'))['probe']
        conn = Mock()
        with patch.dict(probe.__globals__, HTTPSConnection=conn):
            conn.return_value.connect.side_effect = ConnectionRefusedError
            self.assertEqual(probe('example.org', '/', 'SG')['success'], 0)
            self.assertEqual(conn.call_count, 1)
            self.assertEqual(conn.call_args.args, ('127.0.0.1', 17890))
            conn.return_value.set_tunnel.assert_called_once_with('example.org', 443)

    def test_catalog_schedule(self):
        import json
        expand = runpy.run_path(str(ROOT / 'configure.py'))['expand']
        schedule = runpy.run_path(str(ROOT / 'probe.py'))['schedule']
        catalog = json.loads((ROOT / 'services.json').read_text())
        sites = expand([['github.com', '/robots.txt', 'overseas']], catalog)
        self.assertIn(['github.com', '/robots.txt', 'overseas', 180, '开发', 'GitHub'], sites)
        self.assertEqual([len(list(schedule(sites, t))) for t in (0, 60, 180, 300)], [30, 7, 17, 20])
