"""Build the private Grafana home from the public template and local inventory."""
import argparse
import json
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS = runpy.run_path(str(ROOT / 'scripts/render-device-cards.py'))
SOURCE = {'type': 'prometheus', 'uid': 'home-prom'}


def extra(kind, ident):
    def slot(key, expr):
        return f' or label_replace(max({expr}),"slot","{key}","","")'

    if kind == 'mac':
        labels = 'job="macos_otel",device=' + json.dumps(ident)
        return (slot('gpu', '100 * stats_GPU_InfoReader_list_0_utilization{' + labels + '}')
                + slot('gt', 'stats_sensor_reading{' + labels + ',sensor_key="Average GPU",sensor_unit="°C"}'))
    labels = 'job="node",instance=' + json.dumps(ident)
    if kind == 'jetson':
        return (slot('gpu', 'jetson_gpu_busy_percent{' + labels + '}')
                + slot('gt', 'node_thermal_zone_temp{' + labels + ',type="gpu"}'))
    return slot('gpu', 'node_drm_gpu_busy_percent{' + labels + '}')


def panel(number, x, y, width, height, targets, code, title=''):
    return dict(id=number, title=title, transparent=not title, datasource=SOURCE, targets=targets,
                type='volkovlabs-echarts-panel', gridPos=dict(x=x, y=y, w=width, h=height),
                options=dict(editorMode='code', getOption=code), fieldConfig=dict(defaults={}, overrides=[]))


def render(devices):
    home = json.loads((ROOT / 'grafana/dashboards/overview.json').read_text())
    if not devices:
        return home
    first = home['panels'][0]
    online = [CARDS['readings'](k, ident)['online'] for k, ident, _, _ in devices]
    for target in first['targets']:
        target['expr'] = ' + '.join(f'(max({expr}) or vector(0))' for expr in online)
    options = first['options']
    options['getOption'] = options['getOption'].replace(' 台', f' / {len(devices)}')
    topo = CARDS['topology'](devices)['spec']
    targets = []
    for item in topo['data']['spec']['queries']:
        q = item['spec']
        targets.append(dict(q['query']['spec'], datasource=SOURCE, refId=q['refId']))
    height = max(12, 2 * len(devices) + 4)
    code = topo['vizConfig']['spec']['options']['getOption']
    panels = [panel(5, 0, 5, 24, height, targets, code, topo['title'])]
    script = (ROOT / 'scripts/home-card.js').read_text()
    for i, (kind, ident, title, link) in enumerate(devices):
        if kind == "raspberry":
            title = title.removesuffix(" · " + ident)
        if kind == 'mac':
            title = title.replace(' · Apple ', ' · ')
        if kind == 'jetson' and title.lower().endswith('jetson-orin-nano'):
            title = 'Jetson Orin Nano'
        label = {'mac': 'CPU', 'raspberry': 'SoC', 'jetson': 'CPU'}.get(kind, '最高')
        config = json.dumps([title, link, kind == 'mac', label]).replace('$', r'\u0024')
        query = dict(targets[i])
        if kind == 'jetson':
            query['expr'] = query['expr'].replace('node_thermal_zone_temp{', 'node_thermal_zone_temp{type="cpu",')
        query['expr'] += extra(kind, ident)
        panels.append(panel(100+i, i % 2 * 12, 5+height+i//2*5, 12, 5, [query],
                            'const [name,url,mac,tempLabel]=' + config + ';\n' + script))
    for item in home['panels'][4:]:
        item['gridPos']['y'] += height + (len(devices)+1)//2*5
    home['panels'][4:4] = panels
    return home


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', type=Path)
    parser.add_argument('--targets', type=Path, default=ROOT / 'prometheus/targets')
    parser.add_argument('--output', type=Path, default=ROOT / 'grafana/dashboards/home/overview.local.json')
    args = parser.parse_args()
    devices = list(CARDS['registrations'](args.targets, args.registry))
    result = json.dumps(render(devices), ensure_ascii=False, indent=2) + '\n'
    if not args.output.exists() or args.output.read_text() != result:
        args.output.write_text(result)
