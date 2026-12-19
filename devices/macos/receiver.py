"""Receive authorized Stats metrics and expose per-device Prometheus samples."""
import hmac
import json
import math
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

ALLOWED = {
    'cpu_percent', 'memory_total_bytes', 'memory_used_bytes', 'battery_percent',
    'battery_cycles', 'battery_health_percent', 'disk_free_bytes', 'cpu_temperature_celsius',
}
REGISTRY = os.environ.get('STATS_REGISTRY')
TOKEN = os.environ.get('STATS_TOKEN', '')
DEVICE = os.environ.get('STATS_DEVICE', 'macbook')
ID_PATTERN = re.compile(r'[a-zA-Z0-9_-]{1,64}')
if not REGISTRY and (len(TOKEN) < 24 or not ID_PATTERN.fullmatch(DEVICE)):
    raise SystemExit('Set STATS_REGISTRY or a valid STATS_TOKEN and STATS_DEVICE')
samples = {}
models = {}
reader_values = {}
lock = Lock()


def devices():
    """Read the registry on each request so revocation takes effect immediately."""
    if REGISTRY:
        raw = json.loads(Path(REGISTRY).read_text())
    else:
        raw = {TOKEN: {'id': DEVICE, 'model': os.environ.get('STATS_MODEL', DEVICE)}}
    ids = set()
    for token, info in raw.items():
        if (len(token) < 24 or not ID_PATTERN.fullmatch(info['id']) or info['id'] in ids
                or not isinstance(info.get('model'), str) or not 0 < len(info['model']) <= 100):
            raise ValueError('Invalid device registry')
        ids.add(info['id'])
    return raw


def identify(authorization, registry):
    for token, info in registry.items():
        if hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
            return info
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def authorized_device(self):
        try:
            device = identify(self.headers.get('Authorization', ''), devices())
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.send_error(503)
            return None
        if not device:
            self.send_error(401)
        return device

    def do_HEAD(self):
        if self.path != '/ingest':
            self.send_error(404)
            return
        if not self.authorized_device():
            return
        self.send_response(204)
        self.send_header('X-Stats-Protocol', 'infra-monitor')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def do_POST(self):
        if self.path != '/ingest':
            self.send_error(404)
            return
        device = self.authorized_device()
        if not device:
            return
        try:
            model, values, numeric = self.read_payload()
        except (ValueError, TypeError, KeyError, OverflowError, TimeoutError, AttributeError):
            self.send_error(400)
            return
        with lock:
            if model:
                models[device['id']] = model
            for reader, fields in numeric.items():
                reader_values[(device['id'], reader)] = (time.time(), fields)
            entry = samples.setdefault(device['id'], {})
            for key, value in values.items():
                entry[key] = (time.time(), value)
        self.send_response(204)
        self.end_headers()

    def read_payload(self):  # noqa: C901
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 < size <= 4 * 1024 * 1024:
            raise ValueError
        self.connection.settimeout(5)
        payload = json.loads(self.rfile.read(size))
        model = payload.get('model')
        if model is not None and (not isinstance(model, str) or not 0 < len(model) <= 100
                                  or any(ord(c) < 32 for c in model)):
            raise ValueError
        values = payload['metrics']
        if not isinstance(values, dict) or not values or not values.keys() <= ALLOWED:
            raise ValueError
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in values.values()):
            raise ValueError
        if 'memory_total_bytes' in values and 'memory_used_bytes' in values:
            if values['memory_total_bytes'] > 0:
                values['memory_used_percent'] = 100 * values['memory_used_bytes'] / values['memory_total_bytes']
        batch = payload.get('samples', [])
        if not isinstance(batch, list) or len(batch) > 10000:
            raise ValueError
        numeric = {}
        for sample in batch:
            reader = sample['reader']
            if not isinstance(reader, str) or not re.fullmatch(r'[A-Za-z]+@[A-Za-z]+', reader):
                raise ValueError
            fields = sample.get('values', {})
            if not isinstance(fields, dict) or len(fields) > 4096:
                raise ValueError
            for field, value in fields.items():
                if (not re.fullmatch(r'[A-Za-z0-9_.]{0,160}', field)
                        or type(value) not in (int, float) or not math.isfinite(value)):
                    raise ValueError
            numeric[reader] = fields
        return model, values, numeric

    def do_GET(self):  # noqa: C901
        if self.path != '/metrics':
            self.send_error(404)
            return
        try:
            registry = {v['id']: v for v in devices().values()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.send_error(503)
            return
        now = time.time()
        with lock:
            for device_id in list(samples):
                if device_id not in registry or now - max(t for t, _ in samples[device_id].values()) >= 86400:
                    del samples[device_id]
            current = {k: dict(v) for k, v in samples.items()}
        lines = []
        for device_id, values in sorted(current.items()):
            model = json.dumps(models.get(device_id, registry[device_id]['model']), ensure_ascii=False)
            labels = f'device="{device_id}",model={model}'
            for key, (timestamp, value) in sorted(values.items()):
                if now - timestamp < 300:
                    lines.append(f'macos_{key}{{{labels}}} {value}\n')
            for (owner, reader), (timestamp, fields) in list(reader_values.items()):
                if owner == device_id and now - timestamp < 300:
                    for field, value in fields.items():
                        lines.append(f'macos_stats_value{{{labels},reader="{reader}",field="{field}"}} {value}\n')
            last = max(t for t, _ in values.values())
            lines.append(f'macos_snapshot_timestamp_seconds{{{labels}}} {last}\n')
        body = ''.join(lines).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4')
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    ThreadingHTTPServer((os.environ.get('STATS_BIND', '127.0.0.1'), int(os.environ.get('STATS_PORT', '19201'))), Handler).serve_forever()
