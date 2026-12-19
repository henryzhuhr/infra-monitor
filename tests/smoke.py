"""Check the running test stack without sending additional public probes."""
import base64
import json
import os
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

port = int(os.getenv('INFRA_TEST_PORT', '3000'))
root = Path(__file__).resolve().parents[1]
password = next(line.split('=', 1)[1] for line in (root / '.env').read_text().splitlines()
                if line.startswith('GRAFANA_ADMIN_PASSWORD='))
auth = base64.b64encode(('admin:' + password).encode()).decode()


def get(path):
    req = Request(f'http://127.0.0.1:{port}/' + path, headers={'Authorization': 'Basic ' + auth})
    with urlopen(req, timeout=5) as response:
        return json.load(response)


def dashboard_uids():
    expected = set()
    for folder in [root / 'grafana/dashboards', root / 'devices/linux', root / 'devices/jetson',
                   root / 'devices/macos']:
        for f in folder.rglob('*.json'):
            if f.name in {"summary-fields.json", "thresholds.json"}:
                continue
            d = json.loads(f.read_text())
            expected.add(d.get('uid') or d['metadata']['name'])
    return expected


def row_titles(spec):
    return [row['spec'].get('title', '') for row in spec['layout']['spec']['rows']]


def check():
    if get('api/health')['database'] != 'ok':
        return 'Grafana database is not ready'
    expected = dashboard_uids()
    missing = expected - {d['uid'] for d in get('api/search?type=dash-db')}
    if missing:
        return 'Missing dashboards: ' + ', '.join(sorted(missing))
    if not get('api/frontend/settings')['featureToggles'].get('dashboardNewLayouts'):
        return 'Dynamic layouts are disabled'
    for uid in ['linux-host', 'device-overview']:
        spec = get('apis/dashboard.grafana.app/v2beta1/namespaces/default/dashboards/' + uid)['spec']
        if 'ConditionalRenderingData' not in str(spec):
            return uid + ': missing dynamic panels'
    jetson = get('apis/dashboard.grafana.app/v2beta1/namespaces/default/dashboards/jetson-health')['spec']
    expected_jetson = json.loads((root / 'devices/jetson/dashboard.json').read_text())['spec']
    if jetson['elements'].keys() != expected_jetson['elements'].keys():
        return 'Jetson panels do not match the provisioned dashboard'
    if row_titles(jetson) != row_titles(expected_jetson):
        return 'Jetson dashboard groups do not match the provisioned dashboard'
    for expression in ['up{job="node"} == 1', 'node_memory_MemTotal_bytes{job="node"} > 0']:
        query = urlencode({'query': expression})
        if not get('api/datasources/proxy/uid/home-prom/api/v1/query?' + query)['data']['result']:
            return 'Waiting for samples: ' + expression
    print(f'[INFO] Grafana is ready. Loaded {len(expected)} required dashboards. Prometheus collected host metrics')
    return None


deadline = time.monotonic() + 150
while True:
    try:
        issue = check()
    except (URLError, TimeoutError, ConnectionError) as exc:
        issue = str(exc)
    if not issue:
        break
    if time.monotonic() > deadline:
        raise SystemExit('[ERROR] ' + issue)
    time.sleep(3)
