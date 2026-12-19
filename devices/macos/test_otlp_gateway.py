"""Validate Stats OTLP identity binding and dashboard metric conversion."""
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import otlp_gateway


def sample_payload():
    stamp = str(time.time_ns())
    metrics = []
    for reader, field, value in [
        ('CPU@LoadReader', 'totalUsage', .25),
        ('RAM@UsageReader', 'total', 100),
        ('RAM@UsageReader', 'used', 40),
    ]:
        metrics.append({'name': 'stats.' + reader + '.' + field, 'gauge': {'dataPoints': [{
            'timeUnixNano': stamp, 'asDouble': value, 'attributes': [
                {'key': 'stats.reader', 'value': {'stringValue': reader}},
                {'key': 'stats.field', 'value': {'stringValue': field}},
            ],
        }]}})
    return {'resourceMetrics': [{'resource': {'attributes': []}, 'scopeMetrics': [{'metrics': metrics}]}]}


class GatewayTest(unittest.TestCase):
    def test_identity_and_conversion(self):
        device = {'id': 'air-1', 'model': 'MacBook Air'}
        with TemporaryDirectory() as tmp:
            registry = Path(tmp) / 'devices.json'
            registry.write_text(json.dumps({'test-token-0123456789012345': device}))
            with patch.object(otlp_gateway, 'REGISTRY', registry):
                self.assertIsNone(otlp_gateway.identify('Bearer wrong'))
                self.assertEqual(otlp_gateway.identify('Bearer test-token-0123456789012345'), device)
        resource = otlp_gateway.prepare(sample_payload(), device)['resourceMetrics'][0]
        self.assertIn({'key': 'device', 'value': {'stringValue': 'air-1'}}, resource['resource']['attributes'])
        gauges = {m['name']: m['gauge']['dataPoints'][0]['asDouble']
                  for m in resource['scopeMetrics'][-1]['metrics']}
        self.assertEqual(gauges['macos_cpu_percent'], 25)
        self.assertEqual(gauges['macos_memory_used_percent'], 40)
        self.assertIn('macos_snapshot_timestamp_seconds', gauges)
        sensors = otlp_gateway.prepare(sample_payload(), device)['_sensorPayload']
        self.assertIsNone(sensors)

    def test_sensor_history_payload(self):
        payload = sample_payload()
        stamp = str(time.time_ns())
        attributes = {
            'stats.reader': 'Sensors@SensorsReader', 'stats.field': 'sensors.0.payload.value',
            'sensor_key': 'Average CPU', 'sensor_name': 'Average CPU', 'sensor_unit': '°C',
            'sensor_type': 'Temperature', 'sensor_section': '温度', 'sensor_group': 'CPU',
            'sensor_visible': 'yes', 'sensor_order': '0001',
        }
        metric = {'name': 'stats_sensor_reading', 'gauge': {'dataPoints': [
            {'timeUnixNano': stamp, 'asDouble': 42.5, 'attributes': [
                {'key': key, 'value': {'stringValue': value}} for key, value in attributes.items()]},
            {'timeUnixNano': str(int(stamp) - 1_000_000_000), 'asDouble': 41.5, 'attributes': [
                {'key': key, 'value': {'stringValue': value}} for key, value in attributes.items()]},
        ]}}
        payload['resourceMetrics'][0]['scopeMetrics'][0]['metrics'].append(metric)
        result = otlp_gateway.prepare(payload, {'id': 'air', 'model': 'MacBook'})
        sensor_resource = result['_sensorPayload']['resourceMetrics'][0]['resource']['attributes']
        self.assertIn({'key': 'service.name', 'value': {'stringValue': 'macos_sensors'}}, sensor_resource)
        self.assertEqual(len(result['_sensorPayload']['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]
                             ['gauge']['dataPoints']), 2)
        point = result['_sensorPayload']['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]
        self.assertEqual(point['name'], 'stats_sensor_reading')
        self.assertEqual([item['asDouble'] for item in point['gauge']['dataPoints']], [41.5, 42.5])
        self.assertEqual(point['gauge']['dataPoints'][-1]['timeUnixNano'], stamp)

    def test_sensor_retry_deduplicates_but_keeps_new_samples(self):
        payload = sample_payload()
        attributes = {
            'sensor_key': 'Average CPU', 'sensor_name': 'Average CPU', 'sensor_unit': '°C',
            'device': 'air', 'job': 'macos_sensors',
        }
        start = time.time_ns() - 2_000_000
        points = [{'timeUnixNano': str(start + i * 1_000_000), 'asDouble': value, 'attributes': [
            {'key': key, 'value': {'stringValue': item}} for key, item in attributes.items()]}
            for i, value in enumerate((40.0, 41.0))]
        payload['_sensorPayload'] = {'resourceMetrics': [{'scopeMetrics': [{'metrics': [
            {'name': 'stats_sensor_reading', 'gauge': {'dataPoints': points}},
        ]}]}]}
        with TemporaryDirectory() as tmp:
            with patch.object(otlp_gateway, 'SENSOR_STATE', Path(tmp) / 'state.json'):
                fresh = otlp_gateway.unseen_sensor_points(payload['_sensorPayload'], 'air')
                self.assertEqual(len(fresh), 2)
                otlp_gateway.remember_sensor_points(fresh)
                duplicate = otlp_gateway.unseen_sensor_points(payload['_sensorPayload'], 'air')
                self.assertEqual(duplicate, [])
                newer = dict(points[-1], timeUnixNano=str(time.time_ns() + 1_000_000))
                payload['_sensorPayload']['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]['gauge'][
                    'dataPoints'] = [newer]
                self.assertEqual(len(otlp_gateway.unseen_sensor_points(payload['_sensorPayload'], 'air')), 1)

    def test_latest_point(self):
        payload = sample_payload()
        points = payload['resourceMetrics'][0]['scopeMetrics'][0]['metrics'][0]['gauge']['dataPoints']
        points.append(dict(points[0], timeUnixNano='1', asDouble=.1))
        otlp_gateway.prepare(payload, {'id': 'air', 'model': 'MacBook'})
        self.assertEqual([point['asDouble'] for point in points], [.25])

    def test_invalid_payload(self):
        with self.assertRaises(ValueError):
            otlp_gateway.prepare({'resourceMetrics': []}, {'id': 'air', 'model': 'MacBook'})
