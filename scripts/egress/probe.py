"""Compare the same HTTPS request over direct and proxy-only connections."""
import json
import random
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

snapshot = b''
tls = ssl.create_default_context()


def probe(host, path, route):
    if route == 'SG':
        conn = HTTPSConnection('127.0.0.1', 17890, timeout=8, context=tls)
        conn.set_tunnel(host, 443)
    else:
        conn = HTTPSConnection(host, 443, timeout=8, context=tls)
    start = time.monotonic()
    connected = float('nan')
    code = 0
    try:
        conn.connect()
        connected = time.monotonic() - start
        conn.request('HEAD', path, headers={'User-Agent': 'infra-monitor/egress', 'Connection': 'close'})
        code = conn.getresponse().status
    except TimeoutError:
        code = -1
    except (OSError, HTTPException):
        pass
    finally:
        conn.close()
    return {'http_status': max(code, 0), 'timeout': int(code == -1), 'success': int(200 <= code < 400),
            'connect_seconds': connected, 'duration_seconds': time.monotonic() - start}


def delay(interval):
    return random.randint(max(60, interval * 9 // 10), min(300, interval * 11 // 10))


def schedule(targets):
    now = time.monotonic()
    jobs = []
    for index, target in enumerate(targets):
        host, path, scope, *meta = target
        interval, group, name = meta or (300, '其他', host)
        # Randomize the initial phase independently of subsequent intervals.
        jobs.append([now + random.uniform(0, 60), index, host, path, scope, interval, group, name])
    return jobs


def sample(pool, jobs, pending, cache):
    now = time.monotonic()
    for index, (keys, interval) in list(pending.items()):
        if not all(f.done() for f in keys.values()):
            continue
        expires = time.time() + interval + 120
        for key, future in keys.items():
            cache[key] = dict(future.result(), valid_until_seconds=expires)
        del pending[index]

    # Start at most one pair per tick, with four pairs in flight at most.
    job = min((j for j in jobs if j[1] not in pending), default=None)
    if job and job[0] <= now and len(pending) < 4:
        _, index, host, path, scope, interval, group, name = job
        job[0] = now + delay(interval)
        keys = {}
        for route in ('DIRECT', 'SG'):
            labels = dict(site=host, scope=scope, route=route, category=group, service=name,
                          position=str(index), interval=str(interval))
            key = ','.join(f'{k}={json.dumps(v, ensure_ascii=False)}' for k, v in labels.items())
            keys[key] = pool.submit(probe, host, path, route)
        pending[index] = keys, interval
    if not cache:
        return b''
    lines = [f'egress_{name}{{{key}}} {value}' for key, values in cache.items() for name, value in values.items()]
    lines.append(f'egress_timestamp_seconds {time.time()}')
    return ('\n'.join(lines) + '\n').encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/metrics' or not snapshot:
            return self.send_error(503 if self.path == '/metrics' else 404)
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4')
        self.end_headers()
        self.wfile.write(snapshot)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    targets = json.loads(Path('/app/targets.json').read_text())
    server = HTTPServer(('0.0.0.0', 9187), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    jobs, pending, cache = schedule(targets), {}, {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            snapshot = sample(pool, jobs, pending, cache)
            time.sleep(1)
