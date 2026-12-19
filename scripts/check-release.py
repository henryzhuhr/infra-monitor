"""Validate the release version, changelog and dashboard identifiers offline."""
import json
import re
import subprocess
import sys
from pathlib import Path

from packaging.version import InvalidVersion, Version

root = Path(__file__).resolve().parents[1]
version = (root / 'VERSION').read_text().strip()
number = r'(?:0|[1-9][0-9]*)'
pre = rf'(?:{number}|[0-9]*[a-zA-Z-][a-zA-Z0-9-]*)'
pattern = rf'{number}\.{number}\.{number}(?:-{pre}(?:\.{pre})*)?(?:\+[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*)?'
if not re.fullmatch(pattern, version):
    sys.exit('[ERROR] VERSION must follow Semantic Versioning')
if sys.argv[1:] and sys.argv[1:] != ['v' + version]:
    sys.exit('[ERROR] Tag does not match VERSION')
project_version = subprocess.check_output(['uv', 'version', '--short'], cwd=root, text=True).strip()
try:
    if str(Version(project_version)) != str(Version(version)):
        sys.exit('[ERROR] Project version does not match VERSION')
except InvalidVersion as exc:
    sys.exit(f'[ERROR] Version cannot be represented as a Python package version: {exc}')
entries = re.findall(r'^## \[([^\]]+)\] - \d{4}-\d{2}-\d{2}$',
                     (root / 'CHANGELOG.md').read_text(), re.M)
if not entries or entries[0] != version or len(set(entries)) != len(entries):
    sys.exit('[ERROR] The first changelog entry must match VERSION and versions must be unique')
uids = set()
for folder in (root / 'grafana/dashboards', root / 'devices'):
    for path in folder.rglob('*.json'):
        if path.name.endswith('.local.json'):
            continue
        data = json.loads(path.read_text())
        if folder == root / 'devices' and path.name in ('summary-fields.json', 'thresholds.json'):
            continue
        uid = data.get('uid') or data.get('metadata', {}).get('name')
        if not uid or uid in uids:
            sys.exit(f'[ERROR] Missing or duplicate dashboard UID in {path.name}')
        uids.add(uid)
print(f'[INFO] v{version}: {len(uids)} dashboards')
