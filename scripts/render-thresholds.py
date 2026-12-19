"""Render dashboard thresholds and the disk alert from shared limits."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'devices/macos'))
from node_modules_dashboard import render_modules  # noqa: E402
from provision import LIMITS, PALETTES, apply_limits  # noqa: E402

targets = {
    'linux': {'cpu': [9], 'gpu': [2026], 'temperature': [51, 1080, 3101], 'disk': [37]},
    'jetson': {'cpu': [6], 'gpu': [8], 'temperature': [11, 12, 4004]},
    'raspberry-pi-4b': {'cpu': [9], 'disk': [37], 'pi_temperature': [12, 21]},
    'overview': {'cpu': [1201, 1080], 'gpu': [1202, 1082], 'memory': [1203, 1081],
                 'disk': [1204, 1084], 'temperature': [1205, 1085]},
}
for device, metrics in targets.items():
    path = ROOT / ('grafana/dashboards/devices/overview.json' if device == 'overview'
                   else f'devices/{device}/dashboard.json')
    dashboard = json.loads(path.read_text())
    for metric, ids in metrics.items():
        for number in ids:
            viz = dashboard['spec']['elements'][f'panel-{number}']['spec']['vizConfig']
            color = PALETTES.get(metric, PALETTES['cpu'])[0]
            apply_limits(viz['group'], viz['spec'], metric, color)
    if device != 'overview':
        render_modules(dashboard['spec'], device)
    path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + '\n')

alert = LIMITS['disk_alert']
critical = LIMITS['disk'][1]
assert LIMITS['disk'][0] < alert['recovery'] < critical <= 100
(ROOT / 'prometheus/rules/disk.yml').write_text(f'''groups:
  - name: device_disk
    interval: 1m
    rules:
      - record: device:disk_used:percent
        expr: |
          max by (instance, device) (
            (100 * (1 - node_filesystem_avail_bytes{{job="node",mountpoint="/"}}
              / (node_filesystem_size_bytes{{job="node",mountpoint="/"}} > 0)))
            and on(instance) (up{{job="node"}} == 1)
          )
          or
          max by (instance, device) (
            (100 * (1 - stats_Disk_CapacityReader_array_0_free{{job="macos_otel"}}
              / ignoring(stats_field) (stats_Disk_CapacityReader_array_0_size{{job="macos_otel"}} > 0)))
            and on(device) (time() - macos_snapshot_timestamp_seconds{{job="macos_otel"}} < 300)
          )
      - alert: DeviceDiskCritical
        expr: |
          (device:disk_used:percent >= {critical})
          or ((device:disk_used:percent >= {alert["recovery"]})
            and on(instance, device) ALERTS{{alertname="DeviceDiskCritical",alertstate="firing"}})
        for: {alert["duration"]}
        labels:
          severity: critical
        annotations:
          summary: '磁盘空间不足 · {{{{ $labels.device }}}} · {{{{ $labels.instance }}}}'
          description: '磁盘使用率 {{{{ printf "%.1f" $value }}}}%，低于 {alert["recovery"]}% 后解除。'
''')
