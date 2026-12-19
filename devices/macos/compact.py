"""Shared Business Text summary for classic and v2 device dashboards."""
import html
from base64 import b64encode

PLUGIN = 'marcusolsson-dynamictext-panel'
UNITS = {'percent': (1, '%'), 'percentunit': (100, '%'), 'celsius': (1, ' °C'),
         'Bps': (1 / 1024, ' KiB/s'), 'bytes': (1 / 2**30, ' GiB'), 'hertz': (1e-6, ' MHz'),
         'watt': (1, ' W'), 'rotrpm': (1, ' RPM'), 's': (1, ' 秒')}
LABELS = {'CPU 使用率': 'CPU', 'GPU 使用率': 'GPU', '内存使用率': '内存', '磁盘使用率': '磁盘',
          '电池电量': '电量', '电池健康度': '健康', '下载速率': '↓ 下载', '上传速率': '↑ 上传'}
MAC_THEME = {'cpu': '#0A84FF', 'gpu': '#BF5AF2', 'memory': '#30BFD0', 'disk': '#FF9F0A',
             'battery': '#30D158', 'network': '#818CF8', 'upload': '#C4B5FD'}
BLUE, CYAN, GREEN = '#5794F2', '#36C5D8', '#73BF69'


def value(key, suffix):
    return '{{#if ' + key + ' includeZero=true}}{{' + key + '}}' + suffix + '{{else}}—{{/if}}'


def summary(title, fields, limits):  # noqa: C901
    parts, bars, details = [], {}, []
    age = ''

    def slot(key, expr):
        parts.append(f'label_replace(({expr}),"slot","{key}","","")')

    mac = any(unit == 'GHz' for _, unit, _ in fields)
    track = '#30343D' if mac else '#344050'
    sizes = (44, 60) if mac else (38, 56)
    readings = {}
    for index, (name, unit, expr) in enumerate(fields):
        if mac and name in ('电池健康度', '循环次数'):
            continue
        key = f'm{index}'
        scale, suffix = UNITS.get(unit, (1, ''))
        if name == '运行时间':
            scale, suffix = 1 / 86400, ' 天'
        number = f'max(({expr}))'
        if name in ('在线状态', '距上次上报'):
            if name == '距上次上报':
                slot(key, f'round({number})')
                age = '　' + value(key, ' 秒前')
                number += ' < bool 300'
            slot('online', number + ' or vector(0)')
            continue
        number += f' * {scale}'
        precision = '0.01' if unit == 'GHz' else '0.1'
        slot(key, f'round({number},{precision})')
        if unit == 'GHz':
            suffix = ' GHz'
        label = LABELS.get(name, name)
        color = {'CPU': BLUE, 'GPU': '#C189ED', '内存': CYAN, '磁盘': '#FF9830',
                 '电量': GREEN, '健康': GREEN, 'CPU 温度': BLUE, '电池温度': GREEN,
                 'CPU 频率': BLUE, 'GPU 温度': '#C189ED',
                 '↓ 下载': '#A5B4FC', '↑ 上传': '#A5B4FC'}.get(label, CYAN)
        metric = {'CPU': 'cpu', 'GPU': 'gpu', '内存': 'memory', '磁盘': 'disk', '电量': 'charge',
                  '健康': 'health', '电池温度': 'battery_temperature', 'CPU 温度': 'temperature',
                  '最高温度': 'temperature', 'SoC 温度': 'pi_temperature' if 'Pi' in title else 'temperature',
                  'GPU 温度': 'temperature', 'PMIC 温度': 'pi_temperature'}.get(label)
        if mac:
            group = {'CPU 频率': 'cpu', 'CPU 温度': 'cpu', 'GPU 温度': 'gpu', '电池温度': 'battery',
                     '电量': 'battery', '↓ 下载': 'network', '↑ 上传': 'upload'}.get(label, metric)
            color = MAC_THEME.get(group, color)
        if metric:
            warning, critical = limits[metric]
            op = '>=' if critical > warning else '<='
            for prefix, bound, tint in [('w', warning, '#F2CC0C'), ('c', critical, '#FF5252')]:
                slot(prefix + key, f'({number}) {op} bool {bound}')
                color = '{{#if ' + prefix + key + '}}' + tint + '{{else}}' + color + '{{/if}}'
        text = value(key, suffix)
        if (suffix == '%' and metric != 'health') or unit == 'GHz':
            if unit == 'GHz':
                key = 'freqFill'
            width = '{{#if ' + key + ' includeZero=true}}{{' + key + '}}{{else}}0{{/if}}'
            label_width, value_width = (64, 78) if mac and label in ('CPU 频率', 'GPU', '电量') else sizes
            bars[label] = (f'<span style="display:flex;align-items:center;gap:10px"><span style="width:{label_width}px">{label}</span>'
                           f'<span style="flex:1;background:{track};border-radius:5px;overflow:hidden">'
                           f'<span style="display:block;background:{color};width:{width}%;height:7px;border-radius:5px">'
                           f'</span></span><b style="text-align:right;width:{value_width}px;color:{color}">{text}</b></span>')
        else:
            if metric == 'health':
                label = name
            if mac:
                readings[label] = f'<b style="color:{color}">{text}</b>'
                continue
            details.append(f'<span style="white-space:nowrap">{label}　<b style="color:{color}">{text}</b></span>')
    safe_title = html.escape(title).replace('{', '&#123;').replace('}', '&#125;')
    if mac:
        return ' or '.join(parts), mac_overview(safe_title, age, bars, readings)
    order = [bars[k] for k in ('CPU', '内存', '磁盘', 'GPU') if k in bars]
    columns = [order[::2], order[1::2]]
    if len(order) == 3:
        columns = [order]
    body = ''.join('<span style="flex:1 1 238px;min-width:0;display:grid;gap:clamp(4px,1vw,12px)">' + ''.join(col) + '</span>' for col in columns)
    content = ('<div class="node-summary" style="padding:clamp(8px,1vw,16px) clamp(9px,1.5vw,20px);font-size:clamp(12px,2vw,14px);line-height:1.4;background:linear-gradient(110deg,#36C5D818,transparent);'
               'border:1px solid #36C5D855;border-radius:14px">'
               '<span style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:3px 10px;margin-bottom:9px">'
               f'<b style="font-size:clamp(15px,2.5vw,19px);overflow-wrap:anywhere;color:#36C5D8">{safe_title}</b><span style="white-space:nowrap">'
               '{{#if online}}<b style="color:#73BF69"><span class="device-live" aria-hidden="true"></span> 在线</b>{{else}}暂无上报{{/if}}' + age + '</span></span>'
               '{{#if online}}<span style="display:flex;flex-wrap:wrap;gap:clamp(4px,1vw,12px) 24px">' + body + '</span>'
               '<span style="display:flex;flex-wrap:wrap;gap:5px 10px;justify-content:space-between;'
               'border-top:1px solid #80808040;margin-top:10px;padding-top:8px">' + ''.join(details) +
               '</span>{{else}}暂无实时读数，请查看下方历史趋势{{/if}}</div>')
    return (' or '.join(parts), dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                                    content=content, defaultContent='暂无数据',
                                    styles=LIVE_CSS + '.dt-row { padding:0; width:100%; }',
                                    afterRender=NODE_SUMMARY_FIT))


LIVE_CSS = """ .device-live{display:inline-block;position:relative;width:.72em;height:.72em;border-radius:50%;background:currentColor;vertical-align:.02em}
.device-live::after{content:'';position:absolute;inset:0;border-radius:50%;background:currentColor;animation:devicePulse 2.2s ease-out infinite}
@keyframes devicePulse{from{transform:scale(1);opacity:.7}to{transform:scale(2.55);opacity:0}}
@media(prefers-reduced-motion:reduce){.device-live::after{animation:none;display:none}}"""


# Only the single-card AutoGrid row should follow the wrapped content height.
NODE_SUMMARY_FIT = """
const card = context.element.querySelector('.node-summary');
const row = card?.closest('.dashboard-row-wrapper');
const panel = card?.closest('[data-testid^="data-testid Panel header"]');
if (!row || !panel || row.querySelectorAll('.node-summary').length !== 1) return;
const targets = [];
for (let el = panel; el && row.contains(el); el = el.parentElement) {
  targets.push([el, el.style.minHeight, el.style.maxHeight]);
}
const fit = () => {
  if (!card.offsetHeight) return;
  const height = (card.offsetHeight + 2) + 'px';
  for (const [el] of targets) {
    el.style.minHeight = height;
    el.style.maxHeight = height;
  }
};
const observer = new ResizeObserver(fit);
observer.observe(card);
fit();
return () => {
  observer.disconnect();
  for (const [el, min, max] of targets) {
    el.style.minHeight = min;
    el.style.maxHeight = max;
  }
};
"""


def mac_overview(title, age, bars, readings):
    # The panel can be much narrower than the viewport when Grafana's sidebars are open.
    styles = LIVE_CSS + """
    .mac-overview { container-type:inline-size; }
    .mac-card {
      display:flex; flex-direction:column; justify-content:space-between;
      min-height:198px; box-sizing:border-box; padding:12px 20px; gap:10px;
      border:1px solid #30BFD055; border-radius:14px;
      background:linear-gradient(110deg,#30BFD020,transparent);
      font-size:14px; line-height:20px; font-variant-numeric:tabular-nums;
    }
    .mac-header, .mac-footer { display:flex; align-items:center; justify-content:space-between; gap:10px; }
    .mac-header { flex-wrap:wrap; }
    .mac-title { color:#30BFD0; font-size:17px; line-height:24px; overflow-wrap:anywhere; }
    .mac-age { white-space:nowrap; color:#a7b1c2; font-size:13px; }
    .mac-bars { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:36px; }
    .mac-column { display:grid; gap:14px; }
    .mac-column > span { white-space:nowrap; }
    .mac-footer { border-top:1px solid #80808040; padding-top:11px; color:#A5B4FC; }
    .mac-footer span { white-space:nowrap; }
    .mac-footer b { margin-left:8px; font-weight:500; }
    @container (min-width: 800px) {
      .mac-footer { gap:clamp(14px, 3cqw, 36px); flex-wrap:wrap; }
      .mac-footer > span:last-child { order:1; margin-right:auto; }
      .mac-footer .mac-temp { order:2; }
    }
    @container (width < 800px) {
      .mac-card { padding:16px 20px; gap:16px; }
      .mac-footer { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:14px 0; }
      .mac-footer > span { grid-column:span 3; white-space:normal; }
      .mac-footer > span:last-child { grid-area:1 / 4 / 2 / 7; text-align:right; }
      .mac-footer .mac-temp { grid-column:span 2; color:#a7b1c2; font-size:13px; }
      .mac-temp:nth-child(3) { text-align:center; }
      .mac-temp:nth-child(4) { text-align:right; }
      .mac-footer b { white-space:nowrap; display:inline-block; }
    }
    @container (width < 600px) {
      .mac-bars { grid-template-columns:minmax(0,1fr); gap:14px; }
      .mac-column > span > span:first-child { width:64px !important; }
      .mac-column > span > b { width:78px !important; }
      .mac-footer .mac-temp b { display:block; margin:3px 0 0; font-size:15px; }
    }
    @container (width < 380px) {
      .mac-card { padding:16px 12px; font-size:13px; }
      .mac-header { gap:4px; }
      .mac-title { font-size:16px; }
      .mac-footer b { margin-left:4px; }
      .mac-footer .mac-temp b { font-size:13px; }
      .mac-column > span > b { width:72px !important; }
    }
    """
    # Grafana's grid has a fixed height. Grow only the dedicated summary row
    # and its panel when the wrapped content exceeds that allocation.
    resize = """
    const card = context.element.querySelector('.mac-card');
    const row = card?.closest('.dashboard-row-wrapper');
    const panel = card?.closest('[data-testid^="data-testid Panel header"]');
    const item = card?.closest('.react-grid-item');
    if (!row || !panel || !item || row.querySelectorAll('.react-grid-item').length !== 1) return;
    const targets = [row, item, panel];
    const original = targets.map(el => el.style.minHeight);
    const fit = () => {
      const minHeight = card.offsetHeight > 198 ? (card.offsetHeight + 20) + 'px' : '';
      targets.forEach((el, i) => {
        el.style.minHeight = minHeight || original[i];
      });
    };
    const observer = new ResizeObserver(fit);
    observer.observe(card);
    fit();
    return () => {
      observer.disconnect();
      targets.forEach((el, i) => { el.style.minHeight = original[i]; });
    };
    """
    primary = ''.join(bars[k] for k in ('CPU', '内存', '磁盘'))
    extra = ''.join(bars[k] for k in ('GPU', 'CPU 频率', '电量'))
    temps = ''.join(f'<span class="mac-temp">{k}{readings[k]}</span>' for k in ('CPU 温度', 'GPU 温度', '电池温度'))
    content = (
        '<div class="mac-overview"><div class="mac-card"><div class="mac-header">'
        '<span class="mac-title" title="{{#if online}}在线{{else}}暂无上报{{/if}}' + age + '">'
        '{{#if online}}<span class="device-live" aria-hidden="true"></span>{{else}}○{{/if}}　' + title + '</span>'
        '<span class="mac-age">{{#if online}}在线{{else}}暂无上报{{/if}}' + age + '</span></div>'
        '{{#if online}}<div class="mac-bars"><div class="mac-column">' + primary +
        '</div><div class="mac-column mac-extra">' + extra + '</div></div>'
        '<div class="mac-footer"><span>↓<span class="mac-direction"> 下载</span>' + readings['↓ 下载'] +
        '</span>' + temps + '<span>↑<span class="mac-direction"> 上传</span>' + readings['↑ 上传'] +
        '</span></div>{{else}}暂无实时读数，请查看下方历史趋势{{/if}}</div></div>')
    return dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                styles=styles, afterRender=resize, content=content, defaultContent='暂无数据')


def transform():
    return dict(id='rowsToFields', options=dict(mappings=[
        dict(fieldName='slot', handlerKey='field.name'), dict(fieldName='Value', handlerKey='field.value')]))


READING_ICONS = {
    '温度': 'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0ZM12 9v9m5-12h2m-2 4h2',
    '频率': 'M2 12h5l3-9 4 18 3-9h5',
    '1 分钟负载': 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l-4 2',
    '帧率': 'M2 4h20v13H2ZM8 21h8m-4-4v4M10 8l4 2.5-4 2.5Z',
    '显存占用': 'M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
    '已用': 'M10 3a9 9 0 1 0 11 11H10ZM14 2v8h8a9 9 0 0 0-8-8Z',
    '应用': 'M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z',
    '压缩': 'M3 12h18M12 2v7m-4-4 4 4 4-4M12 22v-7m-4 4 4-4 4 4',
    '总容量': 'M2 13l4-9h12l4 9v7H2ZM2 13h20M6 16.5h1m3 0h1',
    '可用': 'M3 9V4h18v16H3V9ZM3 14h5l2 3h4l2-3h5',
    '健康度': 'M12 21 4 13C-2 6 7 0 12 6c5-6 14 0 8 7Z',
    '循环次数': 'M3 11a9 9 0 0 1 16-5l2 2m0-5v5h-5M21 13a9 9 0 0 1-16 5l-2-2m0 5v-5h5',
}


READING_ICONS.update({'用量': READING_ICONS['显存占用'], '内存压力': READING_ICONS['频率'],
                      'SWAP': READING_ICONS['1 分钟负载']})


def network_panel(card, device, y):

    def metric(name):
        return f'max(stats_Network_UsageReader_{name}{{job="macos_otel",device="{device}"}})'

    return network_card(card, y, metric, [('signal', 'Wi-Fi 信号', 'wifiDetails_RSSI', ' dBm'),
                                          ('noise', '噪声', 'wifiDetails_noise', ' dBm'),
                                          ('link', '链路速率', 'interface_transmitRate', ' Mbps')])


def network_card(card, y, metric, indicators):
    fields = []
    columns = []
    for key, label, arrow, color in [('download', '下载', '↓', MAC_THEME['network']),
                                     ('upload', '上传', '↑', MAC_THEME['upload'])]:
        speed = metric('bandwidth_' + key)
        total = metric('total_' + key)
        fields.extend([(key, f'round({speed} / 1024,0.1)'),
                       (key + 'Fast', f'round(({speed} >= 1048576) / 1048576,0.01)'),
                       (key + 'Total', f'round({total} / 1073741824,0.01)')])
        rate = ('{{#if ' + key + 'Fast}}{{' + key + 'Fast}}<small> MiB/s</small>{{else}}'
                + value(key, '<small> KiB/s</small>') + '{{/if}}')
        columns.append(
            f'<div class="net-side" style="color:{color}"><div><span style="background:{color}22">'
            f'{arrow}</span> {label}</div><strong>{rate}</strong>'
            '<div class="net-total">累计 ' + value(key + 'Total', ' GiB') + '</div></div>')
    footer = []
    for key, label, name, unit in indicators:
        fields.append((key, f'round({metric(name)})'))
        footer.append('<div>' + label + '<strong>' + value(key, unit) + '</strong></div>')
    content = ('<div class="net-card"><div class="net-pair">' + ''.join(columns)
               + '</div><div class="net-radio">' + ''.join(footer) + '</div></div>')
    styles = """
    .dt-row {padding:0;height:100%;width:100%;box-sizing:border-box}
    .net-card {container-type:inline-size;height:100%;display:grid;grid-template-rows:2fr 1fr;
      background:linear-gradient(110deg,#818CF816,#C4B5FD09);border:1px solid #818CF855;
      border-radius:14px;text-align:center;font-variant-numeric:tabular-nums}
    .net-pair,.net-radio {display:grid;grid-template-columns:repeat(2,1fr);align-items:center}
    .net-side {font-size:14px;font-weight:600;line-height:1.3}
    .net-side + .net-side {border-left:1px solid #80808040}
    .net-side span {display:inline-block;border-radius:50%;width:24px;line-height:24px;font-size:18px}
    .net-side strong {display:block;font-size:clamp(17px,5cqw,32px);margin:6px 0}
    .net-side small {font-size:clamp(12px,2.5cqw,16px)}
    .net-total,.net-radio {color:#A7B1C2;font-size:clamp(12px,2cqw,14px);font-weight:400}
    .net-radio {grid-template-columns:repeat(3,1fr);border-top:1px solid #80808040;margin:0 3%}
    .net-radio strong {display:block;color:#D8DCE5;margin-top:3px;font-size:clamp(12px,2.5cqw,16px)}
    @container (max-width:320px) {
      .net-side small {display:block}
      .net-radio {margin:0}
    }
    """
    query = ' or '.join(f'label_replace(({expr}),"slot","{key}","","")' for key, expr in fields)
    return dict(id=card['id'], type=PLUGIN, title='', transparent=True, datasource=card['datasource'],
                gridPos=dict(x=0, y=y, w=24, h=6),
                options=dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                             styles=styles, content=content, defaultContent='暂无实时数据'),
                transformations=[transform()], targets=[dict(refId='A', expr=query, format='table',
                                                            instant=True, range=False)])


def memory_details(datasource, device, segments, used):
    def ram(name):
        return f'max(stats_RAM_UsageReader_{name}{{job="macos_otel",device="{device}"}})'

    total = '(' + ram('total') + ' > 0)'
    level = ram('pressure_level')
    fields = [('used', f'round(max({used}) / 1073741824,0.01)'),
              ('normal', level + ' == bool 1'), ('warning', level + ' == bool 2'),
              ('critical', level + ' == bool 4')]
    bars, rows = [], []
    for i, (label, shade, expr) in enumerate([*segments, ('可用', '#30343D', ram('free'))]):
        key = f'm{i}'
        fields.extend([(key, f'round(max({expr}) / 1073741824,0.01)'),
                       ('p' + key, f'round(max({expr}) * 100 / {total},0.01)')])
        bars.append('<span style="background:' + shade + ';width:{{p' + key + '}}%"></span>')
        rows.append(f'<div><span style="color:{shade}">■</span> {label}</div><strong>'
                    + value(key, ' GB') + '</strong>')
    content = (
        '<div style="display:grid;grid-template-columns:1fr auto;gap:10px;line-height:1.35;'
        'font-size:14px;font-variant-numeric:tabular-nums"><div>已用</div><strong>'
        + value('used', ' GB') + '</strong>'
        '<div style="display:flex;grid-column:1/-1;height:10px;border-radius:5px;overflow:hidden">'
        '{{#if pm0 includeZero=true}}{{#if pm1 includeZero=true}}{{#if pm2 includeZero=true}}'
        + ''.join(bars) + '{{/if}}{{/if}}{{/if}}</div>' + ''.join(rows)
        + '<div>内存压力</div><strong>{{#if critical}}严重{{else}}{{#if warning}}警告{{else}}'
        '{{#if normal}}正常{{else}}—{{/if}}{{/if}}{{/if}}</strong></div>')
    query = ' or '.join(f'label_replace(({expr}),"slot","{key}","","")' for key, expr in fields)
    return dict(id=5012, type=PLUGIN, title='内存 · 详细信息', datasource=datasource,
                options=dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                             content=content, defaultContent='暂无实时数据'),
                transformations=[transform()], targets=[dict(refId='A', expr=query, format='table',
                                                            instant=True, range=False)])


def ring_style(usage, fields, segments, color):
    end = '{{#if usage includeZero=true}}{{usage}}{{else}}0{{/if}}%'
    fallback = color + ' 0 ' + end
    if not segments:
        return fallback, ''
    # Scale component boundaries to the displayed total, including a zero first segment.
    parts = [f'clamp_min(max({expr}),0)' for _, _, expr in segments]
    total = ' + '.join(parts)
    stops, labels = [], []
    for i, (label, shade, _) in enumerate(segments):
        labels.append({'#FF453A': '红', '#0A84FF': '蓝', '#FF9F0A': '橙', '#FF375F': '粉'}[shade] + '色 ' + label)
        boundary = end
        if i < len(parts) - 1:
            key = f'cut{i}'
            partial = ' + '.join(parts[:i + 1])
            fields.append((key, f'round(({usage}) * ({partial}) / (({total}) > 0),0.01)'))
            boundary = '{{' + key + '}}%'
        stops.append(shade + ' 0 ' + boundary)
    start = '{{#if cut0 includeZero=true}}'
    return (start + ','.join(stops) + '{{else}}' + fallback + '{{/if}}',
            start + ' · '.join(labels) + '{{/if}}')


WAVE_CSS = """
@keyframes batteryFlow { to { transform: translateX(-50%); } }
@media (prefers-reduced-motion: reduce) {
  .battery-wave { animation: none !important; }
}
"""


def battery_water(tint):
    waves = []
    for shade, motion in [('#66E99B', '6s reverse'), ('#159553', '4s normal')]:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" preserveAspectRatio="none">'
            f'<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="{shade}"/>'
            '<stop offset="1" stop-color="#08683F"/></linearGradient></defs>'
            '<path fill="url(#g)" d="M0 4Q25 -4 50 4T100 4V100H0Z"/></svg>')
        image = b64encode(svg.encode()).decode()
        waves.append(
            '<span class="battery-wave" style="position:absolute;left:0;width:200%;height:100%;'
            'bottom:calc({{usage}}% - 96%);background:url(data:image/svg+xml;base64,' + image
            + ') repeat-x 0 0/50% 100%;animation:batteryFlow ' + motion + ' linear infinite"></span>')
    return (
        '<div style="width:min(42%,176px);aspect-ratio:1;border-radius:50%;flex:none;'
        'box-sizing:border-box;border:2px solid ' + tint + ';padding:3px;background:#101B18">'
        '<div style="position:relative;width:100%;height:100%;overflow:hidden;border-radius:50%;'
        'display:grid;place-items:center;background:{{#if full}}#08683F{{else}}linear-gradient(#172D25,#101B18){{/if}}">'
        '{{#if usage includeZero=true}}{{#if usage}}' + ''.join(waves) + '{{/if}}'
        '<span style="position:relative;color:white;font-size:clamp(12px,7cqw,32px);font-weight:700;'
        'text-shadow:0 1px 4px #162035">{{usage}}%</span>{{else}}—{{/if}}</div></div>')


def module_panel(gauge, readings, y, segments=None, primary=None):
    defaults = gauge['fieldConfig']['defaults']
    scale = defaults['max']
    steps = defaults['thresholds']['steps']
    low = steps[0]['color'] == 'red'
    color = steps[-1 if low else 0]['color']
    op = '<' if low else '>='
    usage = 'max(' + gauge['targets'][0]['expr'] + f') * 100 / {scale}'
    fields = [('usage', f'round({usage},0.1)')]
    arc, legend = ring_style(usage, fields, segments, color)
    battery = gauge['title'] == '电池电量'
    if battery:
        fields.append(('full', f'({usage}) >= bool 100'))
    tint = color if battery else '#D8DCE5'
    for key, step in zip(('warning', 'critical'), steps[:0:-1] if low else steps[1:]):
        fields.append((key, f'({usage}) {op} bool {step["value"] * 100 / scale}'))
        shade = '#FF5252' if key == 'critical' else '#F2CC0C'
        tint = '{{#if ' + key + '}}' + shade + '{{else}}' + tint + '{{/if}}'
    rows = []
    for i, (label, expr, factor, suffix) in enumerate(readings):
        key = f'r{i}'
        fields.append((key, f'round(max({expr}) * {factor},0.01)'))
        # Business Text removes inline SVG elements.
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{READING_ICONS[label]}"/></svg>')
        icon = b64encode(svg.encode()).decode()
        rows.append(
            '<div style="display:flex;align-items:center;gap:clamp(6px,1.5cqw,12px)">'
            '<span aria-hidden="true" style="flex:none;width:clamp(16px,3.2cqw,22px);aspect-ratio:1;'
            f'background:url(data:image/svg+xml;base64,{icon}) center/contain no-repeat"></span>'
            '<div style="display:grid;gap:2px">'
            f'<b style="white-space:nowrap;font-size:clamp(14px,3.3cqw,22px);color:{color}">'
            + value(key, suffix) + '</b>'
            f'<span style="color:#a7b1c2;font-size:clamp(12px,2.1cqw,14px)">{label}</span></div></div>')
    if primary:
        fields = [(k, v) for k, v in fields if k.startswith('r')]
        fields.append(('main', primary[0]))
    query = ' or '.join(f'label_replace(({expr}),"slot","{name}","","")' for name, expr in fields)
    visual = battery_water(tint) if battery else (
        '<div style="width:min(42%,176px);aspect-ratio:1;border-radius:50%;'
        'background:conic-gradient(' + arc + ',#30343D 0);color:' + tint + ';'
        'display:grid;place-items:center;flex:none" title="' + legend + '"><div style="width:76%;aspect-ratio:1;border-radius:50%;'
        'background:#181a1f;display:grid;place-items:center;font-size:clamp(12px,7cqw,32px);font-weight:700">'
        '{{#if usage includeZero=true}}{{usage}}%{{else}}—{{/if}}</div></div>'
    )
    if primary:
        visual = (f'<div style="color:{color};text-align:center;font-weight:700;font-size:clamp(18px,5cqw,32px)">'
                  + value('main', '') + f'<div style="font-size:13px">{primary[1]}</div></div>')
    styles = '.dt-row { padding:0; height:100%; width:100%; box-sizing:border-box; }'
    if battery:
        styles += WAVE_CSS
    content = (
        '<div style="display:flex;align-items:center;justify-content:space-evenly;gap:clamp(8px,4%,64px);container-type:inline-size;height:100%;'
        'width:100%;box-sizing:border-box;padding:8px 3%;'
        f'background:linear-gradient(110deg,{color}18,transparent);'
        f'border:1px solid {color}55;border-radius:14px">'
        + visual +
        '<div style="display:grid;gap:clamp(10px,2cqw,16px);line-height:1.2">'
        + ''.join(rows) + '</div></div>')
    return dict(id=5011 if gauge['id'] == 2 else gauge['id'], type=PLUGIN, title='', transparent=True,
                gridPos=dict(x=0, y=y, w=24, h=6), datasource=gauge['datasource'],
                options=dict(renderMode='everyRow', editor=dict(language='html', format='auto'),
                             styles=styles,
                             content=content, defaultContent='暂无实时数据'),
                transformations=[transform()], targets=[dict(refId='A', expr=query, format='table',
                                                               instant=True, range=False)])


def classic(panels, title, limits, device):
    cards = [p for p in panels if 2 <= p.get('id', 0) <= 12 and p['type'] in ('stat', 'gauge')]
    fields = [(p['title'], p['fieldConfig']['defaults']['unit'], p['targets'][0]['expr']) for p in cards]
    labels = f'job="macos_otel",device="{device}"'
    stamp = f'macos_snapshot_timestamp_seconds{{job=~"macos|macos_otel",device="{device}"}}'
    fields.insert(0, ('距上次上报', 's', 'time() - max(max_over_time(' + stamp + '[30d]))'))
    current = 'stats_CPU_FrequencyReader_value{' + labels + '}'
    maximum = 'stats_CPU_FrequencyReader_weightedMaxMHz{' + labels + '}'
    gpu = 'stats_sensor_reading{' + labels + ',sensor_key="Average GPU",sensor_unit="°C"}'
    fields.insert(7, ('GPU 温度', 'celsius', gpu))
    fields.append(('CPU 频率', 'GHz', current + ' / 1000'))
    expr, options = summary(title, fields, limits)
    expr += (f' or label_replace(clamp(100 * max({current}) / (max({maximum}) > 0),0,100),'
             '"slot","freqFill","","")')
    card = dict(id=5010, type=PLUGIN, title='', transparent=True, gridPos=dict(x=0, y=0, w=24, h=6),
                datasource=cards[0]['datasource'], options=options, transformations=[transform()],
                targets=[dict(refId='A', expr=expr, format='table', instant=True, range=False)])
    return card


def modern(spec, title, limits, fields):
    rows = spec['layout']['spec']['rows']
    if 'panel-5010' in spec['elements']:
        rows.pop(0)
    expr, options = summary(title, fields, limits)
    query = dict(kind='DataQuery', group='prometheus', version='v0', datasource=dict(name='home-prom'),
                 spec=dict(expr=expr, instant=True, range=False, format='table'))
    data = dict(kind='QueryGroup', spec=dict(queries=[dict(kind='PanelQuery', spec=dict(query=query, refId='A',
                                                                                       hidden=False))],
                transformations=[dict(kind='rowsToFields', spec=transform())], queryOptions={}))
    viz = dict(kind='VizConfig', group=PLUGIN, version='',
               spec=dict(options=options, fieldConfig=dict(defaults={}, overrides=[])))
    spec['elements']['panel-5010'] = dict(kind='Panel', spec=dict(id=5010, title='', transparent=True,
                                                                 links=[], data=data, vizConfig=viz))
    item = dict(kind='AutoGridLayoutItem', spec=dict(element=dict(kind='ElementReference', name='panel-5010')))
    grid = dict(kind='AutoGridLayout', spec=dict(columnWidthMode='custom', columnWidth=370,
                rowHeightMode='custom', rowHeight=300, maxColumnCount=1, items=[item]))
    rows.insert(0, dict(kind='RowsLayoutRow', spec=dict(title='', collapse=False, hideHeader=True, layout=grid)))
