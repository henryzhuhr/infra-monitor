"""Render the provisioned device overview from private node and Mac registrations."""
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

import yaml

PULSE = """ .device-live{display:inline-block;position:relative;width:.72em;height:.72em;border-radius:50%;background:currentColor;vertical-align:.02em}
.device-live::after{content:'';position:absolute;inset:0;border-radius:50%;background:currentColor;animation:devicePulse 2.2s ease-out infinite}
@keyframes devicePulse{from{transform:scale(1);opacity:.7}to{transform:scale(2.55);opacity:0}}
@media(prefers-reduced-motion:reduce){.device-live::after{animation:none;display:none}}"""


def readings(kind, ident):
    if kind == 'mac':
        h = '{job="macos_otel",device=' + json.dumps(ident) + '}'
        disk = 'stats_Disk_CapacityReader_array_0_'
        net = 'stats_Network_UsageReader_bandwidth_'
        age = 'time()-max(max_over_time(macos_snapshot_timestamp_seconds' + h + '[24h]))'
        return {
            'online': f'({age}) < bool 300', 'age': age,
            'cpu': 'macos_cpu_percent' + h, 'ram': 'macos_memory_used_percent' + h,
            'disk': f'100*(1-max({disk}free{h})/max({disk}size{h}))',
            'down': net + 'download' + h, 'up': net + 'upload' + h,
            'extra': 'macos_battery_percent' + h,
        }
    h = '{job="node",instance=' + json.dumps(ident) + '}'
    cpu = 'node_cpu_seconds_total' + h
    root = h[:-1] + ',mountpoint="/"}'
    net = h[:-1] + ',exported_device!~"lo|veth.*|br-.*|docker.*|virbr.*|tun.*"}'
    data = {
        'online': 'up' + h,
        'age': 'time()-max(timestamp(up' + h + '))',
        'cpu': '100*(1-sum(rate(' + cpu[:-1] + ',mode="idle"}[5m]))/sum(rate(' + cpu + '[5m])))',
        'ram': f'100*(1-node_memory_MemAvailable_bytes{h}/node_memory_MemTotal_bytes{h})',
        'disk': f'100*(1-node_filesystem_avail_bytes{root}/node_filesystem_size_bytes{root})',
        'down': f'sum(rate(node_network_receive_bytes_total{net}[5m]))',
        'up': f'sum(rate(node_network_transmit_bytes_total{net}[5m]))',
        'extra': 'node_drm_gpu_busy_percent' + h,
    }
    if kind == 'raspberry':
        data.update(extra='node_thermal_zone_temp' + h[:-1] + ',zone="0"}',
                    down=f'sum(rate(pi_net_rx_bytes_total{h}[5m]))', up=f'sum(rate(pi_net_tx_bytes_total{h}[5m]))')
    if kind == 'jetson':
        data['extra'] = 'jetson_gpu_busy_percent' + h
    return data


def expression(kind, ident):
    parts = []
    for key, query in readings(kind, ident).items():
        scale = '/1024' if key in ('down', 'up') else ''
        value = f'round(max({query}){scale},0.1)'
        if key == 'online':
            value += ' or vector(0)'
        parts.append(f'label_replace(({value}),"slot","{key}","","")')
    return ' or '.join(parts)


def markup(kind, title, link):
    color = {'mac': '#36C5D8', 'jetson': '#BC8AFF', 'raspberry': '#73BF69'}.get(kind, '#5794F2')
    icon = {'mac': '◩', 'jetson': '▦', 'raspberry': '◈'}.get(kind, '▣')
    label, unit = {'mac': ('电池', '%'), 'raspberry': ('SoC', '°C')}.get(kind, ('GPU', '%'))
    unavailable = '未上报' if kind == 'mac' else '采集异常'
    title = html.escape(title).replace('{', '&#123;').replace('}', '&#125;')
    out = (f'<a href="{html.escape(link)}" style="display:block;color:inherit;text-decoration:none;'
           f'padding:16px;border:1px solid {color}55;border-radius:14px;'
           f'background:linear-gradient(110deg,{color}22,transparent)">'
           f'<div style="display:flex;justify-content:space-between;color:{color};font-size:16px">'
           f'<b>{icon}　{title}</b>'
           '{{#if online}}<span style="color:#73BF69"><span class="device-live" aria-hidden="true"></span> 在线 ↗</span>{{else}}'
           '<span style="color:#aaa">○ ' + unavailable + ' ↗</span>{{/if}}</div>{{#if online}}')
    for key, name, tint in [('cpu', 'CPU', '#5794F2'), ('ram', '内存', '#36C5D8'), ('disk', '磁盘', '#FF9830')]:
        val = '{{' + key + '}}'
        out += ('<div style="display:flex;align-items:center;margin:13px 0">'
                f'<span style="width:52px">{name}</span>{{{{#if {key} includeZero=true}}}}'
                '<div style="flex:1;background:#344050;border-radius:6px;overflow:hidden">'
                f'<div style="height:7px;border-radius:6px;background:{tint};width:{val}%"></div></div>'
                f'<b style="width:66px;text-align:right;color:{tint}">{val}%</b>'
                '{{else}}—{{/if}}</div>')
    out += ('<div style="border-top:1px solid #80808040;padding-top:10px;color:#A5B4FC;display:flex;'
            'justify-content:space-between"><span>↓ 下载　{{#if down includeZero=true}}{{down}} KiB/s'
            '{{else}}未采集{{/if}}</span><span>↑ 上传　{{#if up includeZero=true}}{{up}} KiB/s'
            '{{else}}未采集{{/if}}</span></div>'
            '{{else}}<div style="padding:52px 0">暂无实时读数 · 点击查看历史趋势</div>{{/if}}'
            '<div style="margin-top:12px;font-size:12px;color:#9CA7B7;display:flex;justify-content:space-between">'
            '<span>{{#if online}}{{#if extra includeZero=true}}' + label + ' {{extra}}' + unit +
            '{{/if}}{{/if}}</span><span>' + ('最近上报' if kind == 'mac' else '最近抓取') +
            ' {{#if age includeZero=true}}{{age}} 秒前{{else}}—{{/if}}</span></div></a>')
    # Keep block content out of the link so Markdown does not split it.
    return '<div>' + out.replace('<div ', '<span ').replace('</div>', '</span>').replace(
        'style="flex:1;', 'style="display:block;flex:1;').replace(
        'style="height:7px;', 'style="display:block;height:7px;').replace(
        'style="padding:52px', 'style="display:block;padding:52px') + '</div>'


def registrations(targets, registry):
    for mac in (json.loads(registry.read_text()).values() if registry else ()):
        ident = mac['id']
        if not re.fullmatch('[a-zA-Z0-9_-]{1,64}', ident):
            raise ValueError('Invalid registration')
        yield 'mac', ident, mac['model'], '/d/mac-' + hashlib.sha256(ident.encode()).hexdigest()[:24]
    files = sorted(targets.glob('hosts*.local.yml'))
    if not files:
        raise ValueError('Missing target files')
    for path in files:
        for group in yaml.safe_load(path.read_text()) or []:
            labels = group.get('labels', {})
            kind = labels.get('device', 'linux')
            uid = {'jetson': 'jetson-health', 'raspberry': 'pi-health'}.get(kind, 'linux-host')
            for addr in group['targets']:
                ident = labels.get('instance', addr)
                name = labels.get('hostname', ident)
                model = {'jetson': 'Jetson', 'raspberry': 'Raspberry Pi 4B'}.get(kind, 'Linux')
                yield kind, ident, model + ' · ' + name, '/d/' + uid + '?var-host=' + quote(ident, safe='')


TOPOLOGY = 'panel-900001'


def topology(devices):
    queries = []

    def add(ref, expr):
        query = dict(kind='DataQuery', group='prometheus', version='v0', datasource=dict(name='home-prom'),
                     spec=dict(expr=expr, instant=True, range=False, format='time_series'))
        queries.append(dict(kind='PanelQuery', spec=dict(query=query, refId=ref, hidden=False)))

    names = []
    for i, (kind, ident, title, link) in enumerate(devices):
        names.append([title, link, kind == 'mac'])
        metrics = readings(kind, ident)
        if kind == 'mac':
            mac = 'job="macos_otel",device=' + json.dumps(ident)
            metrics['temp'] = ('macos_cpu_temperature_celsius{' + mac + '} or on(device) '
                               'stats_sensor_reading{' + mac + ',sensor_key="Average CPU",sensor_unit="°C"}')
        else:
            selector = '{job="node",instance=' + json.dumps(ident) + '}'
            metrics['temp'] = 'node_thermal_zone_temp' + selector
            if kind == 'linux':
                metrics['temp'] += ' or node_hwmon_temp_celsius' + selector
        add(f'D{i}', ' or '.join(
            f'label_replace(max({metrics[k]}),"slot","{k}","","")' for k in ('online', 'age', 'cpu', 'ram', 'temp')))
    add('H', 'min(up{job="otel_hosts"})')
    add('M', 'min(up{job="macos_otel"})')
    add('P', 'vector(1)')
    code = Path(__file__).with_name('device-topology.js').read_text()
    config = json.dumps(names).replace('$', r'\u0024')
    options = dict(editorMode='code', getOption='const devices = ' + config + ';\n' + code)
    viz = dict(kind='VizConfig', group='volkovlabs-echarts-panel', version='',
               spec=dict(options=options, fieldConfig=dict(defaults={}, overrides=[])))
    data = dict(kind='QueryGroup', spec=dict(queries=queries, transformations=[], queryOptions={}))
    return dict(kind='Panel', spec=dict(id=900001, title='采集拓扑 · 指标流向', links=[], data=data, vizConfig=viz))


def main():
    template, targets, registry, output = map(Path, sys.argv[1:])
    dashboard = json.loads(template.read_text())
    if template == output:
        spec = dashboard["spec"]
        if TOPOLOGY in spec["elements"]:
            del spec["elements"][TOPOLOGY]
            rows = spec["layout"]["spec"]["rows"]
            for row in rows:
                items = row['spec']['layout']['spec'].get('items', [])
                if len(items) == 1 and items[0]['spec'].get('element', {}).get('name') == TOPOLOGY:
                    rows.remove(row)
                    break
            else:
                raise ValueError('Unexpected topology layout')
        first = dashboard['spec']['layout']['spec']['rows'][0]['spec']
        keys = [item['spec']['element']['name'] for item in first['layout']['spec']['items']]
        elements = dashboard['spec']['elements']
        if all(elements[k]['spec']['vizConfig']['group'] == 'marcusolsson-dynamictext-panel' for k in keys):
            dashboard['spec']['layout']['spec']['rows'].pop(0)
            for key in keys:
                del elements[key]
    spec = dashboard['spec']
    rows = spec['layout']['spec']['rows']
    rows[0]['spec'].update(title='指标对比', collapse=True, hideHeader=False)
    items = []
    devices = list(registrations(targets, registry))
    for kind, ident, title, link in devices:
        number = 10000 + int(hashlib.sha256((kind + ident).encode()).hexdigest()[:7], 16)
        key = f'panel-{number}'
        query = dict(kind='DataQuery', group='prometheus', version='v0', datasource=dict(name='home-prom'),
                     spec=dict(expr=expression(kind, ident), instant=True, range=False, format='table'))
        transforms = [dict(kind='rowsToFields', spec=dict(id='rowsToFields', options=dict(mappings=[
            dict(fieldName='slot', handlerKey='field.name'), dict(fieldName='Value', handlerKey='field.value')])))]
        data = dict(kind='QueryGroup', spec=dict(queries=[
            dict(kind='PanelQuery', spec=dict(query=query, refId='A', hidden=False))],
            transformations=transforms, queryOptions={}))
        options = dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                       styles=PULSE, content=markup(kind, title, link), defaultContent='暂无数据')
        viz = dict(kind='VizConfig', group='marcusolsson-dynamictext-panel', version='',
                   spec=dict(options=options, fieldConfig=dict(defaults={}, overrides=[])))
        spec['elements'][key] = dict(kind='Panel', spec=dict(id=number, title='', transparent=True,
                                                           links=[], data=data, vizConfig=viz))
        items.append(dict(kind='AutoGridLayoutItem', spec=dict(element=dict(kind='ElementReference', name=key))))
    grid = dict(kind='AutoGridLayout', spec=dict(columnWidthMode='custom', columnWidth=370,
                rowHeightMode='custom', rowHeight=263, maxColumnCount=2, items=items))
    rows.insert(0, dict(kind='RowsLayoutRow', spec=dict(title='', collapse=False, hideHeader=True, layout=grid)))
    spec['elements'][TOPOLOGY] = topology(devices)
    item = dict(kind='AutoGridLayoutItem', spec=dict(element=dict(kind='ElementReference', name=TOPOLOGY)))
    layout = dict(kind='AutoGridLayout', spec=dict(columnWidthMode='custom', columnWidth=370,
                  rowHeightMode='custom', rowHeight=max(490, len(devices)*76+70), maxColumnCount=1, items=[item]))
    rows.insert(1, dict(kind='RowsLayoutRow', spec=dict(title='', collapse=False, hideHeader=True, layout=layout)))
    result = json.dumps(dashboard, ensure_ascii=False, indent=2) + '\n'
    if not output.exists() or output.read_text() != result:
        # Preserve the inode of the single-file Grafana bind mount.
        output.write_text(result)


if __name__ == '__main__':
    main()
