"""Check dashboard queries against the isolated local Prometheus."""
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


def query(expr):
    url = 'http://127.0.0.1:19090/api/v1/query?' + urlencode({'query': expr})
    with urlopen(url, timeout=5) as response:
        return json.load(response)['data']['result']


dashboard = json.loads(Path(__file__).with_name('dashboard.json').read_text())
for panel in dashboard['panels']:
    expr = panel['targets'][0]['expr']
    result = query(expr)
    if panel['id'] in (1, 2, 3, 7, 8) and not result:
        raise SystemExit(f'Missing samples for {expr}')
    if query(expr.replace('time()', '(time() + 600)')):
        raise SystemExit(f'Stale values for {expr}')
    print(f"Panel {panel['id']}: {len(result)} series")
