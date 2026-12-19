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
        jobs = schedule(sites)
        self.assertEqual(len(jobs), 30)
        self.assertEqual({job[5] for job in jobs}, {60, 180, 300})
        delay = schedule.__globals__['delay']
        for interval, low, high in [(60, 60, 66), (180, 162, 198), (300, 270, 300)]:
            with patch('random.randint', side_effect=lambda a, b: (a, b)):
                self.assertEqual(delay(interval), (low, high))

    def test_stagger_pairs(self):
        from concurrent.futures import Future
        module = runpy.run_path(str(ROOT / 'probe.py'))
        jobs = module['schedule']([['example.org', '/', 'public']] * 5)
        for job in jobs:
            job[0] = 0
        pool, pending, cache = Mock(), {}, {}
        pool.submit.side_effect = lambda *args: Future()
        for count in (1, 2, 3, 4, 4):
            self.assertFalse(module['sample'](pool, jobs, pending, cache))
            self.assertEqual(len(pending), count)
        self.assertEqual([call.args[-1] for call in pool.submit.call_args_list], ['DIRECT', 'SG'] * 4)
        for future in pending[0][0].values():
            future.set_result({'success': 1})
        self.assertEqual(module['sample'](pool, jobs, pending, cache).count(b'egress_success'), 2)
        self.assertEqual(set(pending), {1, 2, 3, 4})
