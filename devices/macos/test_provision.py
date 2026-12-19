"""Check dashboard generation and device discovery."""
import json
import unittest
from pathlib import Path

from provision import dashboard_for, observed_devices


class ProvisionTest(unittest.TestCase):
    def test_device_dashboard(self):
        template = json.loads(Path(__file__).with_name('dashboard.json').read_text())
        first = dashboard_for(template, 'air-1', 'MacBook Air')
        second = dashboard_for(template, 'air-2', 'MacBook Air')
        self.assertNotEqual(first['uid'], second['uid'])
        self.assertNotIn('templating', first)
        self.assertIn('device="air-1"', first['panels'][0]['targets'][0]['expr'])
        self.assertFalse(any('repeat' in p for p in first['panels']))
        with self.assertRaises(ValueError):
            dashboard_for(template, 'bad"input', 'MacBook')

    def test_discovery(self):
        lines = ['macos_snapshot_timestamp_seconds{device="air",model="MacBook Air"} 123']
        self.assertEqual(observed_devices(lines, {'air': 'MacBook Air'}), {'air': 'MacBook Air'})
        self.assertEqual(observed_devices(lines, {}), {})
        otel = ['macos_snapshot_timestamp_seconds{device="air",job="Stats",model="MacBook Air"} 123']
        self.assertEqual(observed_devices(otel, {'air'}), {'air': 'MacBook Air'})

    def test_sensor_sections(self):
        from provision import (
            device_panels,
            grouped_panels,
            sensor_layout,
            sensor_panels,
        )
        lines = [
            'stats_sensor_reading{device="air",sensor_type="Temperature",sensor_section="温度",'
            'sensor_group="CPU",sensor_visible="yes",sensor_order="0001",sensor_unit="°C"} 42',
            'stats_sensor_reading{device="air",sensor_visible="no"} 0',
            'stats_sensor_reading{device="other",sensor_visible="yes"} 10',
        ]
        sections = sensor_layout(lines, 'air')
        self.assertEqual(sections, {('Temperature', '温度', '°C'): {'CPU': 1}})
        panels = sensor_panels(device_panels('air'), 'air', sections)
        sensor_panel = next(p for p in panels if p['id'] == 6000)
        self.assertEqual(sensor_panel['type'], 'timeseries')
        self.assertIn('sensor_type="Temperature"', sensor_panel['targets'][0]['expr'])
        self.assertFalse(sensor_panel['targets'][0]['instant'])
        dashboard_panels = grouped_panels(panels, 'air')
        sensor_row = next(p for p in dashboard_panels if p.get('title') == '传感器')
        self.assertTrue(sensor_row['collapsed'])
        self.assertIn(sensor_panel, sensor_row['panels'])

    def test_dashboard_rows(self):
        panels = dashboard_for({}, 'air', 'MacBook Air')['panels']
        self.assertEqual(panels[0]['gridPos']['h'], 6)
        self.assertFalse(any(p.get('title') == '详细读数' for p in panels))
        self.assertEqual(len([p for p in panels if p['type'] == 'row']), 8)
        self.assertEqual(len({p['id'] for p in panels}), len(panels))
        self.assertEqual({p['id'] for p in panels if p['type'] == 'timeseries'}, set(range(13, 32)) | {5013})
        memory = next(i for i, p in enumerate(panels) if p.get('title') == '内存')
        self.assertIn('SWAP', panels[memory + 1]['options']['content'])
        self.assertIn('pressure_percentage', panels[memory + 1]['targets'][0]['expr'])
        self.assertEqual(panels[memory + 2]['title'], '内存 · 负载历史')
        self.assertIn('pressure_level', panels[memory + 3]['targets'][0]['expr'])
        cpu_row = next(i for i, p in enumerate(panels) if p.get('title') == 'CPU · 处理器')
        cpu_summary = panels[cpu_row + 1]
        self.assertEqual(cpu_summary['id'], 5011)
        self.assertEqual((cpu_summary['gridPos']['w'], cpu_summary['gridPos']['h']), (8, 6))
        self.assertIn('1 分钟负载', cpu_summary['options']['content'])
        self.assertEqual([p['title'] for p in panels[cpu_row + 2:cpu_row + 4]],
                         ['CPU · 使用率', 'CPU · 各核心使用率'])
        for index, row in enumerate(panels):
            if row['type'] == 'row' and not row['collapsed']:
                card, trend = panels[index + 1:index + 3]
                self.assertEqual(card['gridPos']['w'], 8)
                self.assertEqual(trend['type'], 'timeseries')
                self.assertEqual(trend['gridPos'], dict(x=8, y=card['gridPos']['y'], w=16, h=card['gridPos']['h']))
        occupied = set()
        for panel in panels:
            pos = panel['gridPos']
            for y in range(pos['y'], pos['y'] + pos['h']):
                for x in range(pos['x'], pos['x'] + pos['w']):
                    self.assertNotIn((x, y), occupied)
                    occupied.add((x, y))

    def test_collapsed_tables(self):
        sections = {('Temperature', '温度', '°C'): {'CPU': 13, 'GPU': 10}}
        panels = dashboard_for({}, 'air', 'MacBook Air', sections)['panels']
        rows = [p for p in panels if p['type'] == 'row']
        self.assertEqual([r['title'] for r in rows if r['collapsed']], ['传感器', '原始指标'])
        self.assertEqual([len(r['panels']) for r in rows], [0] * 6 + [2, 2])
        chart, gpu = rows[-2]['panels']
        self.assertIn('sensor_group="CPU"', chart['targets'][0]['expr'])
        self.assertIn('sensor_group="GPU"', gpu['targets'][0]['expr'])
        self.assertEqual(chart['options']['legend']['calcs'], ['lastNotNull', 'min', 'max', 'mean'])
        self.assertEqual(len(chart['targets']), 1)
        self.assertIn('sensor_visible="yes"', chart['targets'][0]['expr'])
        self.assertIn('sensor_visible="no"', rows[-1]['panels'][0]['targets'][0]['expr'])
        for row in rows[-2:]:
            occupied = set()
            for item in row['panels']:
                pos = item['gridPos']
                self.assertGreater(pos['y'], row['gridPos']['y'])
                for y in range(pos['y'], pos['y'] + pos['h']):
                    for x in range(pos['x'], pos['x'] + pos['w']):
                        self.assertNotIn((x, y), occupied)
                        occupied.add((x, y))
        self.assertEqual(rows[-1]['gridPos']['y'], rows[-2]['gridPos']['y'] + 1)

    def test_module_colors(self):
        panels = dashboard_for({}, 'air', 'MacBook Air')['panels']
        configs = {p['title']: p['fieldConfig'] for p in panels if 'fieldConfig' in p}
        cards = [p for p in panels if p['id'] in (5011, 3, 4, 5, 6)]
        self.assertEqual(len(cards), 5)
        for card, color in zip(cards, ['#0A84FF', '#BF5AF2', '#30BFD0', '#FF9F0A', '#30D158']):
            self.assertIn(color, card['options']['content'])
            self.assertIn(color, panels[0]['options']['content'])
        network = panels[next(i for i, p in enumerate(panels) if p['title'] == '网络与 Wi-Fi') + 1]
        for color in ('#818CF8', '#C4B5FD'):
            self.assertIn(color, network['options']['content'])
        self.assertEqual(network['gridPos']['w'], 8)
        for field in ('bandwidth_download', 'bandwidth_upload', 'total_download', 'total_upload',
                      'wifiDetails_RSSI', 'wifiDetails_noise', 'interface_transmitRate'):
            self.assertIn('stats_Network_UsageReader_' + field, network['targets'][0]['expr'])
        temp = configs['温度 · CPU 与电池']['overrides']
        self.assertEqual(temp, [])

    def test_percentage_gauges(self):
        panels = dashboard_for({}, 'air', 'MacBook Air')['panels']
        for panel in panels:
            if panel['id'] in (5011, 3, 4, 5, 6):
                if panel['id'] == 6:
                    self.assertEqual(panel['options']['content'].count('class="battery-wave"'), 2)
                    self.assertIn('@keyframes batteryFlow', panel['options']['styles'])
                else:
                    self.assertIn('conic-gradient', panel['options']['content'])
                self.assertEqual(panel['options']['content'].count('<b '), 3)
        disk = next(p for p in panels if p['id'] == 5)
        self.assertIn('Disk_CapacityReader_array_0_size', disk['targets'][0]['expr'])
        self.assertIn('>= bool 90', disk['targets'][0]['expr'])
        cpu_panel = next(p for p in dashboard_for({}, 'air', 'MacBook Air')['panels'] if p['id'] == 5011)
        self.assertEqual(cpu_panel['type'], 'marcusolsson-dynamictext-panel')
        self.assertIn('温度', cpu_panel['options']['content'])
        self.assertIn('频率', cpu_panel['options']['content'])

    def test_disk_usage_is_in_overview(self):
        panels = dashboard_for({}, 'air', 'MacBook Air')['panels']
        disk = next(panel for panel in panels if panel['id'] == 5)
        self.assertIn('总容量', disk['options']['content'])
        self.assertIn('磁盘', panels[0]['options']['content'])
        self.assertFalse(any(panel.get('title') == '磁盘 · 使用率' for panel in panels))
        disk_row = next(i for i, panel in enumerate(panels)
                        if panel.get('type') == 'row' and panel.get('title') == '磁盘')
        contents = []
        for panel in panels[disk_row + 1:]:
            if panel['type'] == 'row':
                break
            contents.append(panel['title'])
        self.assertEqual(contents, ['', '磁盘 · 使用率趋势', '磁盘 · 容量', '磁盘 · 读写速率'])
