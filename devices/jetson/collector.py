"""Read Jetson counters only when the monitoring host scrapes /metrics."""
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address
from pathlib import Path

SYS = Path('/sys/class')
TICKS = os.sysconf('SC_CLK_TCK')


def read(path):
    try:
        with path.open('rb', buffering=0) as stream:
            return (stream.read(4096) or b'').decode().strip()
    except OSError:
        return ''


def number(path):
    value = read(path)
    return int(value) if value.isdigit() else None


def cpu_metrics():
    for line in Path('/proc/stat').read_text().splitlines():
        key, *fields = line.split()
        if key == 'btime':
            yield f'node_boot_time_seconds {fields[0]}'
        elif key.startswith('cpu') and key[3:].isdigit():
            cpu = key[3:]
            for idx, mode in enumerate(('user', 'nice', 'system', 'idle', 'iowait', 'irq', 'softirq', 'steal')):
                yield f'node_cpu_seconds_total{{cpu="{cpu}",mode="{mode}"}} {int(fields[idx])/TICKS}'
            freq = number(Path(f'/sys/devices/system/cpu/{key}/cpufreq/scaling_cur_freq'))
            if freq is not None:
                yield f'node_cpu_scaling_frequency_hertz{{cpu="{cpu}"}} {freq*1000}'


def system_metrics():
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value, *_ = line.split()
        if key in ('MemTotal:', 'MemAvailable:', 'SwapFree:', 'SwapTotal:'):
            yield f'node_memory_{key[:-1]}_bytes {int(value)*1024}'
    for line in Path('/proc/vmstat').read_text().splitlines():
        key, value = line.split()
        if key in ('pswpin', 'pswpout'):
            yield f'node_vmstat_{key} {value}'
    for minutes, value in zip((1, 5, 15), os.getloadavg()):
        yield f'node_load{minutes} {value}'
    disk = os.statvfs('/')
    for name, blocks in [('size', disk.f_blocks), ('avail', disk.f_bavail)]:
        yield f'node_filesystem_{name}_bytes{{mountpoint="/"}} {blocks*disk.f_frsize}'


def thermal_and_gpu_metrics():
    for zone in SYS.glob('thermal/thermal_zone*'):
        temp = read(zone / 'temp')
        if temp.lstrip('-').isdigit():
            label = read(zone / 'type').removesuffix('-thermal')
            yield f'node_thermal_zone_temp{{zone="{zone.name[12:]}",type="{label}"}} {int(temp)/1000}'
    for gpu in SYS.glob('devfreq/*.gpu'):
        for name, file, divisor in [('busy_percent', 'device/load', 10), ('frequency_hertz', 'cur_freq', 1)]:
            value = number(gpu / file)
            if value is not None:
                yield f'jetson_gpu_{name} {value/divisor}'


def hwmon_metrics():
    for hw in SYS.glob('hwmon/hwmon*'):
        name = read(hw / 'name')
        if name == 'pwm_tach':
            rpm = number(hw / 'rpm')
            if rpm is not None:
                yield f'jetson_fan_rpm {rpm}'
        elif name == 'ina3221':
            for i in range(1, 4):
                rail = read(hw / f'in{i}_label')
                mv = number(hw / f'in{i}_input')
                ma = number(hw / f'curr{i}_input')
                if rail and mv is not None and ma is not None:
                    yield f'jetson_power_watts{{rail="{rail}"}} {mv*ma/1e6}'


def network_metrics():
    for nic in SYS.glob('net/*'):
        if not (nic / 'device').exists() or not nic.name.startswith(('en', 'eth', 'wl')):
            continue
        if not nic.name.replace('-', '').replace('_', '').replace('.', '').isalnum():
            continue
        for counter in ('rx_bytes', 'tx_bytes', 'rx_errors', 'tx_errors'):
            value = number(nic / 'statistics' / counter)
            if value is not None:
                yield f'jetson_net_{counter}_total{{interface="{nic.name}"}} {value}'
        for field in ('carrier', 'speed'):
            value = number(nic / field)
            if value is not None:
                yield f'jetson_net_{field}{{interface="{nic.name}"}} {value}'


def metrics():
    yield f'node_time_seconds {time.time()}'
    yield from cpu_metrics()
    yield from system_metrics()
    yield from network_metrics()
    yield from thermal_and_gpu_metrics()
    yield from hwmon_metrics()
    yield f'jetson_collector_cpu_seconds_total {time.process_time()}'
    yield f'jetson_collector_rss_bytes {int(Path("/proc/self/statm").read_text().split()[1])*os.sysconf("SC_PAGE_SIZE")}'


class Server(HTTPServer):
    peer = str(IPv4Address(os.environ['COLLECTOR_IP']))

    last_read = -10.0

    def verify_request(self, request, address):
        request.settimeout(3)
        return address[0] == self.peer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/metrics':
            return self.send_error(404)
        now = time.monotonic()
        if now - self.server.last_read < 3:
            return self.send_error(429)
        self.server.last_read = now
        body = ('\n'.join(metrics()) + '\n').encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code='-', size='-'):
        if code != 200:
            super().log_request(code, size)


if __name__ == '__main__':
    bind = IPv4Address(os.environ['LISTEN_IP'])
    if bind.is_unspecified:
        raise ValueError('Specify the LAN address of this host')
    Server((str(bind), 9100), Handler).serve_forever()
