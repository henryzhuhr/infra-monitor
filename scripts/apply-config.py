"""Run in the destination checkout, using only the explicitly managed paths."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

TARGETS = Path('prometheus/targets')
FILES = {
    'hosts.local.yml': TARGETS / 'hosts.local.yml',
    'network.local.yml': TARGETS / 'network.local.yml',
    'network-presets.local.yml': TARGETS / 'network-presets.local.yml',
    'topology.local.json': Path('grafana/dashboards/network/overview.local.json'),
    'compose.override.yaml': Path('compose.override.yaml'),
}
BACKUPS = Path('local/backups')
PROFILE = Path('devices/raspberry-pi-4b/compose.yaml')


def run(*args, **kwargs):
    subprocess.run(args, check=True, stdin=subprocess.DEVNULL, **kwargs)


def snapshot():
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = Path(tempfile.mkdtemp(prefix=time.strftime('%Y%m%d-%H%M%S-'), dir=BACKUPS))
    present = []
    for name, path in FILES.items():
        if path.is_file():
            shutil.copyfile(path, dest / name)
            present.append(name)
    (dest / 'manifest.json').write_text(json.dumps(present))
    print(f'[INFO] Configuration backup ID: {dest.name}', flush=True)
    return dest


def restore_set(source):
    present = json.loads((source / 'manifest.json').read_text())
    if not isinstance(present, list) or not set(present) <= FILES.keys():
        sys.exit('[ERROR] Invalid backup manifest')
    files = {name: (source / name).read_bytes() if name in present else None for name in FILES}
    return files


def write_files(files):
    for name, data in files.items():
        dest = FILES[name]
        if data is None:
            dest.unlink(missing_ok=True)
        elif not dest.exists() or dest.read_bytes() != data:
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
                tmp.write(data)
            os.chmod(tmp.name, 0o644)
            os.replace(tmp.name, dest)


def healthy():
    for _ in range(15):
        try:
            with urllib.request.urlopen('http://127.0.0.1:3000/api/health', timeout=2) as res:
                if json.load(res).get('database') == 'ok':
                    print('[INFO] Grafana health check passed')
                    return
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError('Grafana health check failed')


def validate_paths():
    if any(p.is_symlink() for p in FILES.values() if p != FILES['compose.override.yaml']):
        sys.exit('[ERROR] Refusing to overwrite a symlinked target list or topology')
    if not all(f.parent.is_dir() for f in FILES.values()):
        sys.exit('[ERROR] Incomplete deployment directory. Update the project first')
    if Path('.git').exists():
        for path in [*FILES.values(), BACKUPS / 'check']:
            run('git', 'check-ignore', '-q', '--', str(path))


def migrate_pi_override(files):
    key = 'compose.override.yaml'
    saved = files.get(key)
    legacy_dir = '/etc/grafana/dashboards/03 · 设备监控'.encode()
    if not saved or legacy_dir not in saved:
        return
    current = PROFILE.read_bytes()
    legacy = current.replace(b'/etc/grafana/dashboards/devices', legacy_dir)
    if saved.replace(b'\r\n', b'\n') != legacy.replace(b'\r\n', b'\n'):
        sys.exit('[ERROR] Custom override uses the old dashboard path. Merge a copy of the '
                 'backup override with devices/raspberry-pi-4b/compose.yaml before restoring')
    files[key] = current
    print('[INFO] Migrated the Raspberry Pi dashboard mount for this restore')


def deployment_files(action, stage, backup_id):
    if action == 'restore':
        if not re.fullmatch(r'[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}', backup_id):
            sys.exit('[ERROR] Invalid configuration backup ID')
        files = restore_set(BACKUPS / backup_id)
        migrate_pi_override(files)
    elif action in ('deploy', 'preview'):
        files = {name: (stage / name).read_bytes() for name in FILES
                 if name != 'network-presets.local.yml' and (stage / name).is_file()}
        if 'hosts.local.yml' not in files:
            sys.exit('[ERROR] Missing validated host list')
        override = 'compose.override.yaml'
        if override in files:
            if files[override] != PROFILE.read_bytes():
                sys.exit('[ERROR] Local and remote device profiles differ')
            if FILES[override].exists() and FILES[override].read_bytes() != files[override]:
                sys.exit('[ERROR] A different Compose override exists. Merge the files first')
    else:
        sys.exit('[ERROR] Unknown action')
    topology = files.get('topology.local.json')
    if topology and json.loads(topology).get('uid') != 'network-overview':
        sys.exit('[ERROR] Regenerate the network overview from private configuration before deploying')
    return files


def preflight(files):
    if FILES['compose.override.yaml'].is_symlink() and 'compose.override.yaml' in files:
        if files['compose.override.yaml'] != FILES['compose.override.yaml'].read_bytes():
            sys.exit('[ERROR] Refusing to overwrite an existing Compose symlink')
    if not Path('scripts/check.sh').is_file() or not Path('prometheus/prometheus.yml').is_file():
        sys.exit('[ERROR] Missing monitoring configuration or deployment check script')
    run('docker', 'compose', 'ps', '--services', '--status', 'running',
        env=dict(os.environ, GRAFANA_ADMIN_PASSWORD='validation-only'))


def main(action, stage, backup_id):
    if not Path('scripts/deploy.sh').is_file() or not TARGETS.is_dir():
        sys.exit('[ERROR] Verify that the target directory is the infra-monitor project root')
    if action in ('status', 'doctor'):
        run('docker', 'compose', 'ps')
        if action == 'doctor':
            run('./scripts/check.sh', '--promtool')
            healthy()
        return

    validate_paths()
    if action == 'backup':
        snapshot()
        return
    files = deployment_files(action, stage, backup_id)
    preflight(files)
    if action == 'preview':
        print('[INFO] Preflight passed. Files to update: ' + ', '.join(files))
        return
    previous = snapshot()
    try:
        write_files(files)
        with (previous / 'deploy.log').open('wb') as log:
            if action == 'restore':
                run('./scripts/check.sh', '--promtool', stdout=log, stderr=subprocess.STDOUT)
                run('docker', 'compose', 'up', '-d', '--force-recreate', stdout=log, stderr=subprocess.STDOUT)
            else:
                run('./scripts/deploy.sh', stdout=log, stderr=subprocess.STDOUT)
        healthy()
    except (OSError, RuntimeError, subprocess.CalledProcessError):
        write_files(restore_set(previous))
        sys.exit(f'[ERROR] Restored the previous configuration. Check container status and {previous}/deploy.log')


if __name__ == '__main__':
    try:
        main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f'[ERROR] {exc}')
