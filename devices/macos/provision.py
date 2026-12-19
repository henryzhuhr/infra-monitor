"""Maintain one Grafana dashboard per registered Mac observed by the receiver."""
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from compact import MAC_THEME, classic, memory_details, module_panel, network_panel

LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)=("(?:\\.|[^"\\])*")')
SAMPLE = re.compile(r'^macos_snapshot_timestamp_seconds\{(.*)\} ')


PALETTES = {
    'cpu': ['#5794F2', '#99CCFF', '#3978CF', '#70C4FF', '#87A7FF',
            '#3EABF5', '#B9DAFF', '#6584DF', '#4EBAEA', '#83B6EE'],
    'gpu': ['#B877D9', '#DAA6F5', '#9966CC'],
    'memory': ['#36C5D8', '#94EAF1', '#2496AF', '#62DAD0', '#56ADD4'],
    'disk': ['#FF9830', '#FFBF80'],
    'battery': ['#73BF69', '#A6E3A1', '#40A779'],
    'network': ['#818CF8', '#B2BAFF'],
}


def fixed_color(color):
    return {'mode': 'fixed', 'fixedColor': color}


LIMITS = json.loads(Path(__file__).with_name('thresholds.json').read_text())


def thresholds(metric, color, scale=1):
    warning, critical = LIMITS[metric]
    if warning > critical:
        # Grafana lower bounds are inclusive. Include the boundary in the lower band.
        steps = [('red', None), ('yellow', math.nextafter(critical * scale, math.inf)),
                 (color, math.nextafter(warning * scale, math.inf))]
    else:
        steps = [(color, None), ('yellow', warning * scale), ('red', critical * scale)]
    return {'mode': 'absolute', 'steps': [{'color': c, 'value': v} for c, v in steps]}


def apply_limits(kind, spec, metric, color, scale=1):
    defaults = spec['fieldConfig']['defaults']
    defaults['thresholds'] = thresholds(metric, color, scale)
    if kind == 'timeseries':
        defaults.setdefault('custom', {})['thresholdsStyle'] = {'mode': 'dashed'}
    else:
        defaults['color'] = {'mode': 'thresholds'}
        if kind == 'gauge':
            spec['options'].update(showThresholdMarkers=True, showThresholdLabels=False)


def device_panels(device):  # noqa: C901
    panels = []
    source = {'type': 'prometheus', 'uid': 'home-prom'}
    labels = f'job="macos_otel",device="{device}"'
    both = f'job=~"macos|macos_otel",device="{device}"'
    stamp = 'macos_snapshot_timestamp_seconds{' + both + '}'
    fresh = ' and on(device, model, job) (time() - ' + stamp + ' < 300)'
    age = 'time() - max(max_over_time(' + stamp + '[30d]))'

    def metric(name):
        if name.startswith('macos_'):
            query = name + '{' + both + '}' + fresh
            if name == 'macos_cpu_temperature_celsius':
                average = 'stats_sensor_reading{' + labels + ',sensor_key="Average CPU",sensor_unit="°C"}'
                return '(' + query + ' or on(device) (' + average + fresh + '))'
            return query
        return 'stats_' + name + '{' + labels + '}'

    disk_total = metric('Disk_CapacityReader_array_0_size')
    disk_free = metric('Disk_CapacityReader_array_0_free')
    # Capacity and free space have distinct stats_field labels on the same volume.
    disk_used_percent = f'100 * (1 - {disk_free} / ignoring(stats_field) ({disk_total} > 0))'

    def panel(title, kind, unit, series, x, y, width, height, gauge=False):
        targets = [{'refId': chr(65 + i), 'expr': expr, 'legendFormat': legend,
                    'instant': kind != 'timeseries', 'range': kind == 'timeseries'}
                   for i, (legend, expr) in enumerate(series)]
        panels.append({
            'id': len(panels) + 1, 'title': title, 'type': kind, 'datasource': source,
            'gridPos': {'x': x, 'y': y, 'w': width, 'h': height},
            'fieldConfig': {'defaults': {'unit': unit, 'noValue': '暂无数据'}, 'overrides': []},
            'options': {'showThresholdLabels': False, 'showThresholdMarkers': True} if gauge else {},
            'targets': targets,
        })
        return panels[-1]

    cards = [
        (None, '距上次上报', 's', age), ('cpu', 'CPU 使用率', 'percent', metric('macos_cpu_percent')),
        ('gpu', 'GPU 使用率', 'percentunit', metric('GPU_InfoReader_list_0_utilization')),
        ('memory', '内存使用率', 'percent', metric('macos_memory_used_percent')),
        ('disk', '磁盘使用率', 'percent', disk_used_percent),
        ('battery', '电池电量', 'percent', metric('macos_battery_percent')),
        ('cpu', 'CPU 温度', 'celsius', metric('macos_cpu_temperature_celsius')),
        ('battery', '电池温度', 'celsius', metric('Battery_UsageReader_temperature')),
        ('battery', '电池健康度', 'percent', metric('macos_battery_health_percent')),
        ('battery', '循环次数', 'short', metric('macos_battery_cycles')),
        ('network', '下载速率', 'Bps', metric('Network_UsageReader_bandwidth_download')),
        ('network', '上传速率', 'Bps', metric('Network_UsageReader_bandwidth_upload')),
    ]
    for i, (module, title, unit, expr) in enumerate(cards):
        # Keep existing panel IDs while placing battery readings together.
        slot = (11, 0, 1, 2, 3, 7, 6, 8, 9, 10, 4, 5)[i]
        is_gauge = title in ('CPU 使用率', 'GPU 使用率', '内存使用率', '磁盘使用率', '电池电量')
        card = panel(title, 'gauge' if is_gauge else 'stat', unit, [(title, expr)], slot % 6 * 4, slot // 6 * 4, 4, 4, gauge=is_gauge)
        card['options'] = {'textMode': 'value', 'graphMode': 'none', 'colorMode': 'value'}
        defaults = card['fieldConfig']['defaults']
        if module:
            defaults['color'] = fixed_color(MAC_THEME['upload'] if title == '上传速率' else MAC_THEME[module])
        if is_gauge:
            defaults['min'] = 0
            defaults['max'] = 1 if unit == 'percentunit' else 100
        limit = {'CPU 使用率': 'cpu', 'GPU 使用率': 'gpu', '内存使用率': 'memory', '磁盘使用率': 'disk',
                 'CPU 温度': 'temperature', '电池温度': 'battery_temperature', '电池电量': 'charge',
                 '电池健康度': 'health'}.get(title)
        if limit:
            apply_limits(card['type'], card, limit, MAC_THEME[module], 0.01 if unit == 'percentunit' else 1)
        if module is None:
            defaults['color'] = {'mode': 'thresholds'}
            defaults['thresholds'] = {'mode': 'absolute', 'steps': [
                {'value': None, 'color': 'green'}, {'value': 300, 'color': 'orange'},
                {'value': 600, 'color': 'red'}]}

    panels.sort(key=lambda item: (item["gridPos"]["y"], item["gridPos"]["x"]))

    def chart(module, title, unit, prefix, fields):
        index = len(panels) - len(cards)
        series = [(label, metric(prefix + field)) for label, field in fields]
        item = panel(title, 'timeseries', unit, series, index % 2 * 12, 8 + index // 2 * 8, 12, 8)
        item['options'] = {'tooltip': {'mode': 'multi'}, 'legend': {'showLegend': True, 'calcs': ['lastNotNull']}}

        if title in ('CPU · 使用率', 'GPU · 使用率', 'CPU · 各核心使用率'):
            apply_limits('timeseries', item, module, PALETTES[module][0], 0.01)

    chart('cpu', 'CPU · 使用率', 'percentunit', 'CPU_LoadReader_', [
        ('总计', 'totalUsage'), ('用户', 'userLoad'), ('系统', 'systemLoad')])
    panels[-1]['targets'][0]['expr'] += ' or on(device) ((' + metric('macos_cpu_percent') + ') / 100)'
    chart('cpu', 'CPU · 各核心使用率', 'percentunit', '', [('{{stats_field}}', 'CPU_LoadReader_usagePerCore_0')])
    panels[-1]['targets'][0]['expr'] = '{__name__=~"stats_CPU_LoadReader_usagePerCore_[0-9]+",' + labels + '}'
    chart('cpu', 'CPU · 频率', 'MHz', 'CPU_FrequencyReader_', [
        ('平均', 'value'), ('能效核', 'eCore'), ('性能核', 'pCore'), ('超级核', 'sCore')])
    chart('cpu', 'CPU · 平均负载', 'short', 'CPU_AverageLoadReader_', [
        ('1 分钟', 'load1'), ('5 分钟', 'load5'), ('15 分钟', 'load15')])
    chart('gpu', 'GPU · 使用率', 'percentunit', 'GPU_InfoReader_list_0_', [
        ('总计', 'utilization'), ('渲染', 'renderUtilization'), ('分块', 'tilerUtilization')])
    chart('gpu', 'GPU · 帧率', 'fps', 'GPU_InfoReader_list_0_', [('帧率', 'fps')])
    chart('memory', '内存 · 使用明细', 'bytes', 'RAM_UsageReader_', [
        ('已用', 'used'), ('应用', 'app'), ('压缩', 'compressed'), ('固定', 'wired'), ('缓存', 'cache')])
    panels[-1]['targets'][0]['expr'] += ' or on(device) (' + metric('macos_memory_used_bytes') + ')'
    chart('memory', '内存 · 交换空间', 'bytes', 'RAM_UsageReader_swap_', [('已用', 'used'), ('可用', 'free')])
    chart('memory', '内存 · 压力', 'percent', 'RAM_UsageReader_', [('压力', 'pressure_percentage')])
    chart('gpu', 'GPU · 内存占用', 'bytes', 'GPU_InfoReader_list_0_', [('已用', 'memory')])
    chart('disk', '磁盘 · 容量', 'bytes', 'Disk_CapacityReader_array_0_', [('总容量', 'size'), ('可用', 'free')])
    chart('disk', '磁盘 · 读写速率', 'Bps', 'Disk_ActivityReader_array_0_activity_', [('读取', 'read'), ('写入', 'write')])
    chart('network', '网络 · 实时速率', 'Bps', 'Network_UsageReader_bandwidth_', [('下载', 'download'), ('上传', 'upload')])
    chart('network', 'Wi-Fi · 信号与噪声', 'dBm', 'Network_UsageReader_wifiDetails_', [('信号', 'RSSI'), ('噪声', 'noise')])
    chart('battery', '电池 · 电量与健康度', 'percent', 'macos_', [('电量', 'battery_percent'), ('健康度', 'battery_health_percent')])
    chart('cpu', '温度 · CPU 与电池', 'celsius', '', [
        ('CPU', 'macos_cpu_temperature_celsius'), ('电池', 'Battery_UsageReader_temperature')])
    chart('battery', '电源 · 功率', 'watt', 'Battery_UsageReader_', [('适配器', 'adapterPower'), ('电池', 'batteryPower')])
    chart('battery', '电池 · 容量', 'mAh', 'Battery_UsageReader_', [
        ('当前', 'currentCapacity'), ('最大', 'maxCapacity'), ('设计', 'designedCapacity')])
    usage = panel('磁盘 · 使用率趋势', 'timeseries', 'percent', [('已用', disk_used_percent)], 0, 0, 12, 8)
    apply_limits('timeseries', usage, 'disk', PALETTES['disk'][0])
    for title, module, unit, expr, limit in [
        ('CPU 频率', 'cpu', 'GHz', metric('CPU_FrequencyReader_value') + ' / 1000', None),
        ('GPU 温度', 'gpu', 'celsius',
         'stats_sensor_reading{' + labels + ',sensor_key="Average GPU",sensor_unit="°C"}', 'temperature'),
    ]:
        card = panel(title, 'stat', unit, [(title, expr)], 0, 0, 8, 4)
        card['options'] = {'textMode': 'value', 'graphMode': 'none', 'colorMode': 'value'}
        card['fieldConfig']['defaults']['color'] = fixed_color(MAC_THEME['upload'] if title == '上传速率' else MAC_THEME[module])
        if limit:
            apply_limits('stat', card, limit, MAC_THEME[module])
    for title, pattern in [('传感器 · 原始读数（单位各异）', 'stats_Sensors_.*_payload_value'),
                           ('Stats · 全部原始指标', 'stats_.*')]:
        expr = '{__name__=~"' + pattern + '",' + labels + '}'
        table = panel(title, 'table', 'none', [('', expr)], 0,
                      panels[-1]['gridPos']['y'] + 8, 24, 8)
        table['targets'][0]['format'] = 'table'
        table['transformations'] = [{'id': 'filterFieldsByName', 'options': {
            'include': {'names': ['stats_reader', 'stats_field', 'Value']}}}]
    return panels


def sensor_layout(lines, device):
    sensors = []
    for line in lines:
        if not line.startswith('stats_sensor_reading{'):
            continue
        labels = {k: json.loads(v) for k, v in LABEL.findall(line.split('}', 1)[0])}
        if labels.get('device') == device and labels.get('sensor_visible') == 'yes':
            sensors.append(labels)
    sensors.sort(key=lambda s: (s['sensor_type'] != 'Fans', s['sensor_order']))
    sections = {}
    for sensor in sensors:
        section = (sensor['sensor_type'], sensor['sensor_section'], sensor['sensor_unit'])
        groups = sections.setdefault(section, {})
        group = sensor['sensor_group']
        groups[group] = groups.get(group, 0) + 1
    return sections


def sensor_options():
    return dict(tooltip=dict(mode='multi', sort='desc'),
                legend=dict(showLegend=True, placement='bottom', displayMode='table',
                            calcs=['lastNotNull', 'min', 'max', 'mean']))


def sensor_panels(panels, device, sections):
    if not sections:
        return panels
    raw = panels.pop()
    panels.pop()
    number = 6000
    for (kind, title, unit), groups in sections.items():
        decimals = {'Temperature': 1, 'Voltage': 3, 'Fans': 0}.get(kind, 2)
        for group in (groups if kind == 'Temperature' else [None]):
            labels = dict(job='macos_sensors', instance='', device=device, sensor_visible='yes',
                          sensor_type=kind, sensor_unit=unit)
            if group is not None:
                labels['sensor_group'] = group
            expr = 'stats_sensor_reading{' + ','.join(
                k + '=' + json.dumps(v, ensure_ascii=False) for k, v in labels.items()) + '}'
            name = {'Systems': '系统', 'Sensors': '其他'}.get(group, group)
            panels.append(dict(id=number, title=f'{name} · {title}' if name else title,
                               type='timeseries', datasource=raw['datasource'],
                               targets=[dict(refId='A', expr=expr, instant=False, range=True,
                                             legendFormat='{{sensor_name}}')],
                               fieldConfig=dict(defaults=dict(unit='suffix:' + unit, decimals=decimals), overrides=[]),
                               options=sensor_options()))
            number += 1
    panels.append({
        'id': 5999, 'type': 'table', 'title': 'Stats · 默认隐藏的传感器',
        'datasource': raw['datasource'], 'gridPos': dict(x=0, y=0, w=24, h=10),
        'targets': [dict(refId='A', instant=True, range=False, format='table',
                         expr='stats_sensor_reading{job="macos_otel",device="' + device + '",sensor_visible="no"}')],
        'transformations': [dict(id='filterFieldsByName', options={'include': {
            'names': ['sensor_key', 'sensor_section', 'sensor_unit', 'Value']}}),
            dict(id='organize', options={'renameByName': {'sensor_key': '标识', 'sensor_section': '类别',
                                                          'sensor_unit': '单位', 'Value': '当前值'}})],
        'fieldConfig': {'defaults': {'custom': {'filterable': True}}, 'overrides': []},
    })
    raw['gridPos']['y'] = 10
    raw['transformations'][0]['options']['include']['names'].extend(['sensor_name', 'sensor_unit', 'sensor_group'])
    panels.append(raw)
    return panels


def grouped_panels(panels, device):
    cards = {p['title']: p for p in panels if p['type'] in ('stat', 'gauge')}
    charts = {p['title']: p for p in panels if p['type'] == 'timeseries' and p['id'] < 100}
    tables = [p for p in panels if p['type'] == 'table' and p['id'] < 6000]
    sensor_charts = [p for p in panels if p['id'] >= 6000 and p['type'] == 'timeseries']
    groups = [
        ('CPU · 处理器', ['CPU 使用率', 'CPU 温度', 'CPU 频率'],
         ['CPU · 使用率', 'CPU · 各核心使用率', 'CPU · 频率', 'CPU · 平均负载']),
        ('GPU · 图形处理器', ['GPU 使用率', 'GPU 温度'],
         ['GPU · 使用率', 'GPU · 帧率', 'GPU · 内存占用']),
        ('内存', ['内存使用率'], ['内存 · 使用明细', '内存 · 交换空间', '内存 · 压力']),
        ('磁盘', ['磁盘使用率'], ['磁盘 · 使用率趋势', '磁盘 · 容量', '磁盘 · 读写速率']),
        ('网络与 Wi-Fi', ['下载速率', '上传速率'], ['网络 · 实时速率', 'Wi-Fi · 信号与噪声']),
        ('电池与电源', ['电池电量', '电池温度', '电池健康度', '循环次数'],
         ['电池 · 电量与健康度', '温度 · CPU 与电池', '电源 · 功率', '电池 · 容量']),
    ]
    sections = [(name, [cards[title] for title in readings], [charts[t] for t in titles])
                for name, readings, titles in groups]
    sections.extend([('传感器', [], sensor_charts), ('原始指标', [], tables if sensor_charts else tables[-1:])])
    def source(title, index=0):
        return (cards.get(title) or charts[title])['targets'][index]['expr']

    gib = 1 / 2**30
    total, free = source('磁盘 · 容量'), source('磁盘 · 容量', 1)
    segments = {
        'CPU 使用率': [('系统', '#FF453A', source('CPU · 使用率', 2)),
                    ('用户', '#0A84FF', source('CPU · 使用率', 1))],
        '内存使用率': [('应用', '#0A84FF', source('内存 · 使用明细', 1)),
                   ('固定', '#FF9F0A', source('内存 · 使用明细', 3)),
                   ('压缩', '#FF375F', source('内存 · 使用明细', 2))],
    }
    details = {
        'CPU 使用率': [('温度', source('CPU 温度'), 1, ' °C'), ('频率', source('CPU 频率'), 1, ' GHz'),
                    ('1 分钟负载', source('CPU · 平均负载'), 1, '')],
        'GPU 使用率': [('温度', source('GPU 温度'), 1, ' °C'), ('帧率', source('GPU · 帧率'), 1, ' FPS'),
                    ('显存占用', source('GPU · 内存占用'), 1 / 2**20, ' MiB')],
        '内存使用率': [('用量', source('内存 · 使用明细'), gib, ' GB'),
                   ('内存压力', source('内存 · 压力'), 1, '%'),
                   ('SWAP', source('内存 · 交换空间'), 1 / 2**20, ' MB')],
        '磁盘使用率': [('总容量', total, gib, ' GiB'),
                   ('已用', f'{total} - ignoring(stats_field) {free}', gib, ' GiB'),
                   ('可用', free, gib, ' GiB')],
        '电池电量': [('温度', source('电池温度'), 1, ' °C'), ('健康度', source('电池健康度'), 1, '%'),
                 ('循环次数', source('循环次数'), 1, '')],
    }
    result, y = [], 6
    for index, (name, readings, trends) in enumerate(sections):
        items = readings + trends
        collapsed = name in ('传感器', '原始指标')
        result.append({'type': 'row', 'id': 1000 + index, 'title': name,
                       'collapsed': collapsed, 'panels': items if collapsed else [],
                       'gridPos': {'x': 0, 'y': y, 'w': 24, 'h': 1}})
        y += 1
        if name == '网络与 Wi-Fi':
            readings = [network_panel(readings[0], device, y)]
        elif readings and readings[0]['type'] == 'gauge':
            gauge = readings[0]
            readings = [module_panel(gauge, details[gauge['title']], y, segments.get(gauge['title']))]
        else:
            for i, item in enumerate(readings):
                item['gridPos'] = dict(x=i * 12, y=y, w=12, h=4)
        if name == '内存':
            history = dict(id=5013, title='内存 · 负载历史', type='timeseries', datasource=gauge['datasource'],
                           targets=[dict(refId='A', expr=source('内存使用率'), legendFormat='使用率',
                                         instant=False, range=True)],
                           fieldConfig=dict(defaults=dict(unit='percent', min=0, max=100,
                                                          color=fixed_color('#0A84FF'),
                                                          custom=dict(fillOpacity=65, gradientMode='opacity',
                                                                      lineWidth=1, showPoints='never')),
                                            overrides=[]),
                           options=dict(legend=dict(showLegend=False)))
            trends[:0] = [history, memory_details(gauge['datasource'], device, segments['内存使用率'],
                                                  source('内存 · 使用明细'))]
        if readings:
            readings[0]['gridPos'].update(w=8, h=6)
            primary = trends.pop(0)
            primary['gridPos'] = dict(x=8, y=y, w=16, h=6)
            readings.append(primary)
        chart_y = y + (6 if readings else 0)
        height = 11 if name == '传感器' else 8
        for i, item in enumerate(trends):
            width = 24 if i == len(trends) - 1 and i % 2 == 0 else 12
            item_y = chart_y + i // 2 * height
            item['gridPos'] = {'x': i % 2 * 12, 'y': item_y, 'w': width, 'h': height}
        if not collapsed:
            result.extend(readings)
            result.extend(trends)
            y = chart_y + (len(trends) + 1) // 2 * height
    return result


def dashboard_for(template, device, model, sections=None):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', device):
        raise ValueError('Invalid device ID')
    dashboard = json.loads(json.dumps(template))
    dashboard['uid'] = 'mac-' + hashlib.sha256(device.encode()).hexdigest()[:24]
    dashboard['title'] = model + ' · ' + device
    dashboard.pop('id', None)
    dashboard.pop('version', None)
    dashboard.pop('templating', None)
    panels = sensor_panels(device_panels(device), device, sections)
    dashboard['panels'] = [classic(panels, model, LIMITS, device)] + grouped_panels(panels, device)
    return dashboard


def observed_devices(lines, authorized):
    observed = {}
    for line in lines:
        match = SAMPLE.match(line)
        if not match:
            continue
        labels = {key: json.loads(value) for key, value in LABEL.findall(match[1])}
        if labels.get('device') in authorized and 'model' in labels:
            observed[labels['device']] = labels['model']

    return observed


def discover_devices(authorized):
    prometheus = os.environ.get('INFRA_STATS_PROMETHEUS_URL')
    if prometheus:
        query = urllib.parse.urlencode({'query': 'macos_snapshot_timestamp_seconds{job=~"macos|macos_otel"}'})
        with urllib.request.urlopen(prometheus.rstrip('/') + '/api/v1/query?' + query, timeout=10) as response:
            result = json.load(response)
        if result.get('status') != 'success':
            raise ValueError('Prometheus query failed')
        observed = {item['metric']['device']: item['metric']['model']
                    for item in result['data']['result']
                    if item['metric'].get('device') in authorized and 'model' in item['metric']}
    else:
        observed = {}
        available = False
        endpoints = [
            'http://127.0.0.1:19201/metrics',
            os.environ.get('INFRA_STATS_OTEL_METRICS_URL', 'http://127.0.0.1:18889/metrics'),
        ]
        for endpoint in endpoints:
            try:
                with urllib.request.urlopen(endpoint, timeout=10) as response:
                    lines = response.read().decode().splitlines()
                available = True
                observed.update(observed_devices(lines, authorized))
            except urllib.error.URLError:
                continue
        if not available:
            raise RuntimeError('No Stats metrics endpoint available')

    return observed


def collector_lines():
    endpoint = os.environ.get('INFRA_STATS_OTEL_METRICS_URL', 'http://127.0.0.1:18889/metrics')
    try:
        with urllib.request.urlopen(endpoint, timeout=10) as response:
            lines = response.read().decode().splitlines()
    except urllib.error.URLError:
        lines = []
    return lines


def disk_reminders(api, base):
    """Write hourly dashboard annotations while Prometheus reports a firing alert."""
    path = base / 'disk-reminders.json'
    previous = json.loads(path.read_text()) if path.exists() else {}
    expr = ('device:disk_used:percent and on(instance,device) '
            'ALERTS{alertname="DeviceDiskCritical",alertstate="firing"}')
    query = urllib.parse.urlencode({'query': expr})
    response = api('api/datasources/proxy/uid/home-prom/api/v1/query?' + query)
    if response.get('status') != 'success':
        raise ValueError('Disk alert query failed')
    now = int(time.time())
    current = {}
    for series in response['data']['result']:
        labels = series['metric']
        key = labels['device'] + ' · ' + labels['instance']
        last = previous.get(key, 0)
        if now - last >= LIMITS['disk_alert']['repeat_seconds']:
            value = float(series['value'][1])
            api('api/annotations', {'dashboardUID': 'device-overview', 'time': now * 1000,
                                    'tags': ['DeviceDiskCritical'],
                                    'text': f'磁盘空间不足 · {key} · 已用 {value:.1f}%'})
            last = now
        current[key] = last
    if current != previous:
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(current))
        tmp.chmod(0o600)
        tmp.replace(path)


def main():
    base = Path(os.environ.get('INFRA_STATS_DIR', str(Path.home() / 'infra-stats')))
    registry = json.loads((base / 'devices.json').read_text())
    authorized = {v['id']: v['model'] for v in registry.values()}
    template = json.loads((base / 'dashboard.json').read_text())
    state_path = base / 'dashboards-state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    observed = discover_devices(authorized)

    envs = json.loads(subprocess.check_output(
        ['docker', 'inspect', 'home-monitor-grafana-1', '--format', '{{json .Config.Env}}']
    ))
    settings = dict(item.split('=', 1) for item in envs if '=' in item)
    auth = base64.b64encode(('admin:' + settings['GF_SECURITY_ADMIN_PASSWORD']).encode()).decode()

    def api(path, body=None, method=None):
        req = urllib.request.Request(
            'http://127.0.0.1:3000/' + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json'},
            method=method,
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)

    folders = api('api/folders?limit=1000')
    folder = next((f['uid'] for f in folders if '设备监控' in f['title']), None)
    lines = collector_lines()
    for device, model in observed.items():
        sections = sensor_layout(lines, device)
        if not sections and state.get(device, {}).get('sensors'):
            continue
        dashboard = dashboard_for(template, device, model, sections)
        fingerprint = hashlib.sha256(json.dumps(dashboard, sort_keys=True).encode()).hexdigest()
        if state.get(device, {}).get('fingerprint') == fingerprint:
            continue
        payload = {'dashboard': dashboard, 'overwrite': True}
        if folder:
            payload['folderUid'] = folder
        api('api/dashboards/db', payload)
        state[device] = {'uid': dashboard['uid'], 'fingerprint': fingerprint, 'sensors': bool(sections)}
    # Only an explicit removal from the authorization registry retires a managed dashboard.
    for device in list(state):
        if device not in authorized:
            try:
                api('api/dashboards/uid/' + state[device]['uid'], method='DELETE')
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
            del state[device]
    tmp = state_path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state))
    tmp.chmod(0o600)
    tmp.replace(state_path)
    disk_reminders(api, base)


if __name__ == '__main__':
    main()
