"""Exercise the local Stats receiver without external traffic."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ReceiverTest(unittest.TestCase):
    def test_ingest(self):
        token = 'local-test-token-0123456789'
        env = dict(os.environ, STATS_TOKEN=token, STATS_PORT='19291')
        process = subprocess.Popen([sys.executable, 'devices/macos/receiver.py'], env=env)
        try:
            base = 'http://127.0.0.1:19291'
            for _ in range(50):
                try:
                    urlopen(base + '/metrics', timeout=1).close()
                    break
                except URLError:
                    time.sleep(.1)
            body = json.dumps({'metrics': {'cpu_percent': 12}}).encode()
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(base + '/ingest', data=body))
            self.assertEqual(error.exception.code, 401)
            req = Request(base + '/ingest', data=body, headers={'Authorization': 'Bearer ' + token})
            self.assertEqual(urlopen(req).status, 204)
            self.assertIn(b'macos_cpu_percent', urlopen(base + '/metrics').read())
            req.data = json.dumps({'metrics': {'cpu_percent': 13}, 'samples': [
                {'timestamp': time.time(), 'reader': 'CPU@LoadReader',
                 'metrics': {'cpu_percent': 13}, 'values': {'totalUsage': 0.13}}
            ]}).encode()
            self.assertEqual(urlopen(req).status, 204)
            with urlopen(base + '/metrics') as response:
                self.assertIn(b'macos_stats_value', response.read())
            req.data = b'{"metrics":{"secret":1}}'
            with self.assertRaises(HTTPError) as error:
                urlopen(req)
            self.assertEqual(error.exception.code, 400)
        finally:
            process.terminate()
            process.wait()

    def test_multiple_devices_and_revocation(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = Path(directory) / 'devices.json'
            first, second = 'first-token-0123456789012345', 'second-token-0123456789012345'
            entries = {
                first: {'id': 'air', 'model': 'MacBook Air'},
                second: {'id': 'pro', 'model': 'MacBook Pro'},
            }
            registry.write_text(json.dumps(entries))
            env = dict(os.environ, STATS_REGISTRY=str(registry), STATS_PORT='19292')
            process = subprocess.Popen([sys.executable, 'devices/macos/receiver.py'], env=env)
            try:
                base = 'http://127.0.0.1:19292'
                for _ in range(50):
                    try:
                        urlopen(base + '/metrics', timeout=1).close()
                        break
                    except URLError:
                        time.sleep(.1)
                def send(token, model):
                    body = json.dumps({'metrics': {'cpu_percent': 12}, 'model': model}).encode()
                    req = Request(base + '/ingest', data=body, headers={'Authorization': 'Bearer ' + token})
                    with urlopen(req) as response:
                        return response.status
                self.assertEqual(send(first, 'MacBook Air'), 204)
                self.assertEqual(send(second, 'MacBook Pro'), 204)
                with urlopen(base + '/metrics') as response:
                    metrics = response.read()
                self.assertIn(b'device="air"', metrics)
                self.assertIn(b'device="pro"', metrics)
                del entries[second]
                registry.write_text(json.dumps(entries))
                with self.assertRaises(HTTPError) as error:
                    send(second, 'MacBook Pro')
                self.assertEqual(error.exception.code, 401)
                with urlopen(base + '/metrics') as response:
                    self.assertNotIn(b'device="pro"', response.read())
            finally:
                process.terminate()
                process.wait()
