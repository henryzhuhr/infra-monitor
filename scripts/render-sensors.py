"""Render native sensor charts for node dashboards."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'devices/macos'))
from provision import sensor_options  # noqa: E402

HOST = '{job="node",instance="$host"}'


def named(metric, name):
    return f'label_replace({metric}{HOST},"reading","{name}","","")'


def by_label(metric, label, name='$1'):
    return f'label_replace({metric}{HOST},"reading","{name}","{label}","(.+)")'


def channels(metric):
    raw = 'node_hwmon_' + metric + HOST
    # Fall back to chip and channel IDs when the kernel does not supply names.
    chip = (f'{raw} * on(instance,chip) group_left(chip_name) node_hwmon_chip_names{HOST}'
            f' or on(instance,chip) label_replace({raw},"chip_name","$1","chip","(.+)")')
    sensor = (f'node_hwmon_sensor_label{HOST} or on(instance,chip,sensor) '
              f'label_replace(({raw} * 0 + 1),"label","$1","sensor","(.+)")')
    return f'label_join(({chip}) * on(instance,chip,sensor) group_left(label) ({sensor}),"reading"," · ","chip_name","label")'


GROUPS = {
    'linux': [
        ('硬件温度', '°C', 1, channels('temp_celsius')),
        ('芯片与供电电压', 'V', 3, channels('in_volts')),
        ('供电电流', 'A', 2, channels('curr_amps')),
        ('硬件功率', 'W', 2, channels('power_watt')),
        ('硬件时钟', 'MHz', 0, channels('freq_freq_mhz')),
        ('散热档位', '', 0, by_label('infra_fan_cur_state', 'fan')),
    ],
    'jetson': [
        ('芯片热区', '°C', 1, by_label('node_thermal_zone_temp', 'type')),
        ('风扇转速', 'RPM', 0, named('jetson_fan_rpm', '风扇')),
        ('供电功率', 'W', 2, by_label('jetson_power_watts', 'rail')),
    ],
    'raspberry-pi-4b': [
        ('芯片温度', '°C', 1, named('node_thermal_zone_temp', 'SoC') + ' or ' +
         named('pi_pmic_temperature_celsius', 'PMIC')),
        ('供电轨电压 · 非 USB 输入', 'V', 3, by_label('pi_voltage_volts', 'rail')),
        ('欠压状态 · 1 表示触发', '', 0, named('node_hwmon_in_lcrit_alarm_volts', '欠压')),
    ],
}


def render(device, groups):
    path = ROOT / 'devices' / device / 'dashboard.json'
    dashboard = json.loads(path.read_text())
    spec = dashboard['spec']
    rows = spec['layout']['spec']['rows']
    for row in rows:
        if row['spec']['title'] == '传感器':
            for item in row['spec']['layout']['spec']['items']:
                spec['elements'].pop(item['spec']['element']['name'])
    items = []
    for number, (title, unit, decimals, expr) in enumerate(groups, 6100):
        query = dict(kind='DataQuery', group='prometheus', version='v0', datasource=dict(name='home-prom'),
                     spec=dict(expr=expr, instant=False, range=True, legendFormat='{{reading}}'))
        target = dict(kind='PanelQuery', spec=dict(query=query, refId='A', hidden=False))
        data = dict(kind='QueryGroup', spec=dict(queries=[target], transformations=[], queryOptions={}))
        defaults = dict(unit='suffix:' + unit if unit else 'short', decimals=decimals)
        viz = dict(kind='VizConfig', group='timeseries', version='',
                   spec=dict(options=sensor_options(), fieldConfig=dict(defaults=defaults, overrides=[])))
        key = f'panel-{number}'
        spec['elements'][key] = dict(kind='Panel', spec=dict(id=number, title=title, links=[], data=data, vizConfig=viz))
        items.append(dict(kind='AutoGridLayoutItem', spec=dict(element=dict(kind='ElementReference', name=key))))
    grid = dict(kind='AutoGridLayout', spec=dict(columnWidthMode='custom', columnWidth=480,
                rowHeightMode='custom', rowHeight=410, maxColumnCount=2, items=items))
    row = dict(kind='RowsLayoutRow', spec=dict(title='传感器', collapse=True, hideHeader=False, layout=grid))
    rows[:] = [r for r in rows if r['spec']['title'] != '传感器'] + [row]
    path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    for device, groups in GROUPS.items():
        render(device, groups)
