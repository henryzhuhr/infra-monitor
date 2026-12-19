# /// script
# requires-python = ">=3.9"
# dependencies = ["psutil==7.2.2"]
# ///
"""Collect one macOS snapshot for the Node Exporter textfile collector."""
import argparse
import json
import platform
import subprocess
import time
from pathlib import Path
from tempfile import NamedTemporaryFile


def health():
    result = subprocess.check_output(
        ['/usr/sbin/system_profiler', 'SPPowerDataType', '-json'], timeout=10
    )
    for item in json.loads(result)['SPPowerDataType']:
        info = item.get('sppower_battery_health_info', {})
        for key, metric in [('cycle_count', 'battery_cycles'),
                            ('health_maximum_capacity', 'battery_health_percent')]:
            value = str(info.get('sppower_battery_' + key, '')).rstrip('%')
            if value.isdigit():
                yield metric, int(value)


def collect():
    import psutil

    memory = psutil.virtual_memory()
    disk = psutil.disk_usage('/System/Volumes/Data')
    net = psutil.net_io_counters()
    values = {
        'snapshot_timestamp_seconds': int(time.time()),
        'apple_silicon': int(platform.machine() == 'arm64' or
                             subprocess.run(['/usr/sbin/sysctl', '-n', 'hw.optional.arm64'],
                                            capture_output=True).stdout.strip() == b'1'),
        'cpu_percent': psutil.cpu_percent(interval=1),
        'memory_used_percent': memory.percent,
        'memory_total_bytes': memory.total,
        'disk_free_bytes': disk.free,
        'disk_used_percent': disk.percent,
        'network_received_bytes_total': net.bytes_recv,
        'network_sent_bytes_total': net.bytes_sent,
    }
    try:
        values['swap_used_bytes'] = psutil.swap_memory().used
    except OSError:
        pass
    try:
        values['boot_timestamp_seconds'] = int(psutil.boot_time())
    except OSError:
        pass
    battery = psutil.sensors_battery()
    if battery:
        values['battery_percent'] = battery.percent
        if battery.power_plugged is not None:
            values['power_connected'] = int(battery.power_plugged)
        try:
            values.update(health())
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    return ''.join(f'macos_{key} {value}\n' for key, value in values.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if platform.system() != 'Darwin':
        parser.error('Run the collector on the macOS host')
    data = collect()
    if not args.output:
        print(data, end='')
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', dir=args.output.parent, delete=False) as stream:
        stream.write(data)
    tmp = Path(stream.name)
    tmp.chmod(0o644)
    tmp.replace(args.output)


if __name__ == '__main__':
    main()
