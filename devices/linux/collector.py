"""Expose local Node Exporter and optional Linux sensors to one IPv4 peer."""
import os
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address
from pathlib import Path

SYS = Path('/sys/class')


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''


def sample(path, name, labels, scale=1):
    value = read(path)
    if value.lstrip('-').isdigit():
        yield f'infra_{name}{{{labels}}} {int(value) / scale}\n'


def power_supply_metrics():
    for path in SYS.glob('power_supply/*'):
        labels = f'supply="{path.name}"'
        for key, unit in [('energy_now', 'wh'), ('energy_full', 'wh'),
                          ('energy_full_design', 'wh'), ('power_now', 'watts'),
                          ('voltage_now', 'volts')]:
            yield from sample(path / key, key + '_' + unit, labels, 1000000)
        for key in ('online', 'capacity', 'cycle_count'):
            yield from sample(path / key, 'supply_' + key, labels)


def sensors():
    for path in SYS.glob('thermal/cooling_device*'):
        if read(path / 'type').lower() == 'fan':
            for key in ('cur_state', 'max_state'):
                yield from sample(path / key, 'fan_' + key, f'fan="{path.name}"')

    yield from power_supply_metrics()

    for path in SYS.glob('drm/card[0-9]*'):
        if path.name[4:].isdigit():
            yield from sample(path / 'device/vcn_busy_percent', 'video_busy_percent',
                              f'gpu="{path.name}"')

    for line in read(Path('/proc/net/wireless')).splitlines()[2:]:
        fields = line.split()
        if len(fields) >= 4 and fields[3].rstrip('.').lstrip('-').isdigit():
            yield f'infra_wifi_dbm{{iface="{fields[0][:-1]}"}} {int(fields[3].rstrip("."))}\n'


class Server(HTTPServer):
    peer = str(IPv4Address(os.environ['COLLECTOR_IP']))

    def verify_request(self, request, address):
        request.settimeout(8)
        return address[0] == self.peer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/metrics':
            return self.send_error(404)
        node = HTTPConnection('127.0.0.1', 19100, timeout=6)
        try:
            node.request('GET', '/metrics')
            result = node.getresponse()
            if result.status != 200:
                return self.send_error(502)
            data = result.read() + ''.join(sensors()).encode()
        except (OSError, HTTPException):
            return self.send_error(502)
        finally:
            node.close()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    bind = IPv4Address(os.environ['LISTEN_IP'])
    if bind.is_unspecified:
        raise ValueError('Specify the LAN address of this host')
    Server((str(bind), 9100), Handler).serve_forever()
