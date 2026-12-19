"""Authenticate Stats devices and attach their registered identity to OTLP metrics."""
import base64
import hashlib
import hmac
import json
import math
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REGISTRY = Path(os.environ.get('OTEL_DEVICES_FILE', '/config/devices.json'))
COLLECTOR = os.environ.get('OTEL_COLLECTOR_URL', 'http://otel-collector:4318/v1/metrics')
SENSOR_COLLECTOR = os.environ.get('OTEL_SENSOR_COLLECTOR_URL', 'http://otel-collector:4320/v1/metrics')
SENSOR_STATE = Path(os.environ.get('OTEL_SENSOR_STATE_FILE', '/tmp/sensor-state.json'))
SENSOR_STATE_LOCK = threading.Lock()
FIELDS = {
    ('Disk@CapacityReader', 'array.0.free'): ('macos_disk_free_bytes', 1),
    ('CPU@LoadReader', 'totalUsage'): ('macos_cpu_percent', 100),
    ('RAM@UsageReader', 'total'): ('macos_memory_total_bytes', 1),
    ('RAM@UsageReader', 'used'): ('macos_memory_used_bytes', 1),
    ('Battery@UsageReader', 'level'): ('macos_battery_percent', 100),
    ('Battery@UsageReader', 'cycles'): ('macos_battery_cycles', 1),
    ('Battery@UsageReader', 'health'): ('macos_battery_health_percent', 1),
    ('CPU@TemperatureReader', ''): ('macos_cpu_temperature_celsius', 1),
}


def identify(header):
    registry = json.loads(REGISTRY.read_text())
    ids = set()
    match = None
    if not isinstance(registry, dict):
        raise ValueError('Invalid device registry')
    for token, device in registry.items():
        if (len(token) < 24 or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', device['id'])
                or device['id'] in ids or not isinstance(device['model'], str)
                or not 0 < len(device['model']) <= 100 or any(ord(c) < 32 for c in device['model'])):
            raise ValueError('Invalid device registration')
        ids.add(device['id'])
        if hmac.compare_digest(header.encode(), ('Bearer ' + token).encode()):
            match = device
    return match


def snapshot_points(metric):
    points = metric.get('gauge', {}).get('dataPoints', [])
    # Stats creates a separate gauge for every reader/field pair.
    is_sensor_metric = (metric['name'] == 'stats_sensor_reading' or metric['name'].startswith(
        ('stats.Sensors_SensorsReader.', 'stats_Sensors_SensorsReader.')))
    if (len(points) > 1 and metric['name'].startswith('stats.') and not is_sensor_metric):
        points[:] = [max(points, key=lambda item: int(item['timeUnixNano']))]
    return points


def add_derived_metrics(latest, volumes):
    # Stats omits the boolean root flag. Do not guess when multiple volumes exist.
    if len(volumes) != 1:
        latest.pop('macos_disk_free_bytes', None)
    if not latest:
        raise ValueError('No recognized Stats metrics')
    total = latest.get('macos_memory_total_bytes')
    used = latest.get('macos_memory_used_bytes')
    if total and used and total[1] > 0:
        latest['macos_memory_used_percent'] = (used[0], 100 * used[1] / total[1])
    stamp = max(t for t, _ in latest.values())
    latest['macos_snapshot_timestamp_seconds'] = (stamp, stamp / 1_000_000_000)


def prepare(payload, device):  # noqa: C901
    """Keep the newest Stats reading per field for the snapshot exporter."""
    latest = {}
    volumes = set()
    sensor_points = {}
    resources = payload['resourceMetrics']
    if not isinstance(resources, list) or not resources:
        raise ValueError('Missing resource metrics')
    for resource in resources:
        resource['resource'] = {'attributes': [
            {'key': key, 'value': {'stringValue': value}}
            for key, value in [('device', device['id']), ('model', device['model']), ('service.name', 'Stats')]
        ]}
        for scope in resource['scopeMetrics']:
            for metric in scope['metrics']:
                # Stats reader identifiers contain @, which is outside the OTel metric name grammar.
                metric['name'] = re.sub(r'[^a-zA-Z0-9_.\-/]', '_', metric['name'])[:255]
                for point in snapshot_points(metric):
                    attrs = {a['key']: a['value'].get('stringValue', '') for a in point.get('attributes', [])}
                    if (metric['name'] == 'stats_sensor_reading' or metric['name'].startswith(
                            ('stats.Sensors_SensorsReader.', 'stats_Sensors_SensorsReader.'))):
                        labels = {key: attrs[key] for key in (
                            'sensor_key', 'sensor_name', 'sensor_unit', 'sensor_type',
                            'sensor_section', 'sensor_group', 'sensor_visible', 'sensor_order') if key in attrs}
                        stamp = int(point.get('timeUnixNano', '0'))
                        value = point.get('asDouble', point.get('asInt'))
                        if (labels.get('sensor_key') and labels.get('sensor_name')
                                and type(value) in (int, float) and math.isfinite(value)
                                and 0 < stamp <= time.time_ns() + 60_000_000_000):
                            key = (labels['sensor_key'], stamp)
                            sensor_points[key] = {
                                'timeUnixNano': stamp, 'asDouble': value, 'attributes': labels}
                    if attrs.get('stats.reader') == 'Disk@CapacityReader' and re.fullmatch(
                            r'array\.\d+\.free', attrs.get('stats.field', '')):
                        volumes.add(attrs['stats.field'])
                    mapping = FIELDS.get((attrs.get('stats.reader'), attrs.get('stats.field')))
                    stamp = int(point['timeUnixNano'])
                    value = point.get('asDouble', point.get('asInt'))
                    if (not mapping or type(value) not in (int, float) or not math.isfinite(value)
                            or not 0 < stamp <= (time.time_ns() + 60_000_000_000)):
                        continue
                    name, multiplier = mapping
                    if name not in latest or stamp > latest[name][0]:
                        latest[name] = (stamp, value * multiplier)
    add_derived_metrics(latest, volumes)
    resources[0]['scopeMetrics'].append({
        'scope': {'name': 'infra-monitor.compat'},
        'metrics': [
            {'name': name, 'gauge': {'dataPoints': [{'timeUnixNano': str(t), 'asDouble': value}]}}
            for name, (t, value) in sorted(latest.items())
        ],
    })
    sensor_data = []
    for (key, _), point in sorted(sensor_points.items()):
        point_labels = dict(point['attributes'])
        point_labels.update({'device': device['id'], 'model': device['model'], 'job': 'macos_sensors'})
        sensor_data.append({'key': key, 'timeUnixNano': point['timeUnixNano'],
                            'asDouble': point['asDouble'], 'attributes': point_labels})
    sensor_resource = {'attributes': [
        {'key': key, 'value': {'stringValue': 'macos_sensors' if key == 'service.name' else value}}
        for key, value in [(item['key'], item['value']['stringValue'])
                           for item in resources[0]['resource']['attributes']]
    ]}
    payload['_sensorPayload'] = {
        'resourceMetrics': [{
            'resource': sensor_resource,
            'scopeMetrics': [{
                'scope': {'name': 'Stats.Sensors'},
                'metrics': [{'name': 'stats_sensor_reading', 'gauge': {'dataPoints': [
                    {'timeUnixNano': str(point['timeUnixNano']), 'asDouble': point['asDouble'],
                     'attributes': [
                         {'key': key, 'value': {'stringValue': value}}
                         for key, value in point['attributes'].items()
                     ]}
                    for point in sensor_data
                ]}}],
            }],
        }],
    } if sensor_data else None
    return payload


def unseen_sensor_points(payload, device_id):
    """Drop already delivered samples so Stats retries remain idempotent."""
    try:
        state = json.loads(SENSOR_STATE.read_text())
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}
    metric = payload['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]
    points = metric['gauge']['dataPoints']
    fresh = []
    last_seen = dict(state)
    points.sort(key=lambda point: (
        next((item['value'].get('stringValue', '') for item in point.get('attributes', [])
              if item['key'] == 'sensor_key'), ''), int(point['timeUnixNano'])))
    for point in points:
        attrs = {item['key']: item['value'].get('stringValue', '') for item in point.get('attributes', [])}
        key = f"{device_id}|{attrs.get('sensor_key', '')}"
        stamp = int(point['timeUnixNano'])
        if stamp > int(last_seen.get(key, 0)):
            fresh.append((key, stamp, point))
            last_seen[key] = stamp
    metric['gauge']['dataPoints'] = [point for _, _, point in fresh]
    return fresh


def remember_sensor_points(fresh):
    if not fresh:
        return
    try:
        state = json.loads(SENSOR_STATE.read_text())
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}
    for key, stamp, _ in fresh:
        state[key] = max(stamp, int(state.get(key, 0)))
    SENSOR_STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.sensor-state-', dir=SENSOR_STATE.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(state, stream, separators=(',', ':'))
        os.replace(temporary, SENSOR_STATE)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def disk_alerts():
    """Return only active disk incidents, without forwarding internal addresses."""
    expr = ('device:disk_used:percent and on(instance,device) '
            'ALERTS{alertname="DeviceDiskCritical",alertstate="firing"}')
    url = 'http://prometheus:9090/api/v1/query?' + urllib.parse.urlencode({'query': expr})
    with urllib.request.urlopen(url, timeout=2) as response:
        result = json.load(response)
    alerts = []
    for item in result['data']['result']:
        labels = item['metric']
        device = labels['device']
        key = hashlib.sha256((device + '|' + labels['instance']).encode()).hexdigest()[:16]
        alerts.append({'id': key, 'device': device[:64], 'percent': float(item['value'][1])})
    return base64.b64encode(json.dumps(alerts, allow_nan=False).encode()).decode()


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        if self.path != '/v1/metrics':
            self.send_error(404)
            return
        try:
            device = identify(self.headers.get('Authorization', ''))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.send_error(503)
            return
        if not device:
            self.send_error(401)
            return
        self.send_response(204)
        self.send_header('X-Stats-Protocol', 'otlp-http-json')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def send_alerts(self, device):
        if device.get('receive_alerts') is True and self.headers.get('X-Stats-Alerts') == 'disk-v1':
            try:
                alerts = disk_alerts()
                if len(alerts) <= 6000:
                    self.send_header('X-Stats-Alerts', alerts)
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                print('Disk alert query unavailable', flush=True)

    def do_POST(self):
        if self.path != '/v1/metrics':
            self.send_error(404)
            return
        try:
            device = identify(self.headers.get('Authorization', ''))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.send_error(503)
            return
        if not device:
            self.send_error(401)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 64 * 1024 * 1024:
                raise ValueError('Invalid request size')
            self.connection.settimeout(10)
            payload = prepare(json.loads(self.rfile.read(size)), device)
            sensor_payload = payload.pop('_sensorPayload')
            self.sensor_count = (len(sensor_payload['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]
                                     ['gauge']['dataPoints']) if sensor_payload else 0)
            data = json.dumps(payload, allow_nan=False).encode()
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, TimeoutError):
            self.send_error(400)
            return
        request = urllib.request.Request(COLLECTOR, data=data, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read()
            if sensor_payload:
                with SENSOR_STATE_LOCK:
                    fresh = unseen_sensor_points(sensor_payload, device['id'])
                    if fresh:
                        sensor_data = json.dumps(sensor_payload, allow_nan=False).encode()
                        sensor_request = urllib.request.Request(
                            SENSOR_COLLECTOR, data=sensor_data, headers={'Content-Type': 'application/json'})
                        with urllib.request.urlopen(sensor_request, timeout=10):
                            pass
                        remember_sensor_points(fresh)
            self.send_response(response.status)
            self.send_alerts(device)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(body)
        except urllib.error.HTTPError as exc:
            print(f'Collector status={exc.code}', flush=True)
            self.send_error(502)
        except OSError:
            self.send_error(502)

    def log_request(self, code='-', size='-'):
        length = self.headers.get('Content-Length', '') if hasattr(self, 'headers') else ''
        sensor_count = getattr(self, 'sensor_count', 0)
        print(f'OTLP status={code} bytes={length if length.isdecimal() else "unknown"} '
              f'sensors={sensor_count}', flush=True)

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 4318), Handler).serve_forever()
