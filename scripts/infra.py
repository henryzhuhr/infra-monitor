#!/usr/bin/env python3
"""Prepare a private configuration locally and run the same installer on either host."""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'
INSTALLER = SCRIPTS / 'apply-config.py'


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def stage_config(config, stage):
    for name in ('hosts', 'network', 'topology'):
        sources = [config / (name + suffix) for suffix in ('.yml', '.local.yml')]
        found = [f for f in sources if f.is_file()]
        if len(found) > 1:
            sys.exit(f'[ERROR] Found two configuration files for {name}. Keep only one')
        if not found:
            if name == 'hosts':
                sys.exit('[ERROR] Provide hosts.yml or hosts.local.yml')
            continue
        shutil.copyfile(found[0], stage / (name + '.local.yml'))


def prepare(config, stage, profile):
    stage_config(config, stage)
    hosts = stage / 'hosts.local.yml'
    network = stage / 'network.local.yml'
    run('ruby', SCRIPTS / 'check-targets.rb', hosts, *([network] if network.exists() else []))
    if (stage / 'topology.local.yml').exists():
        if not network.exists():
            sys.exit('[ERROR] Topology requires a network target list. Use [] for an empty list')
        with (stage / 'topology.local.json').open('w') as out:
            run('ruby', SCRIPTS / 'render-topology.rb', stage, stdout=out)
        (stage / 'topology.local.yml').unlink()
        print('[INFO] Generated network topology')

    for folder in (ROOT / 'devices', ROOT / 'grafana/dashboards'):
        for file in folder.rglob('*.json'):
            if not file.name.endswith('.local.json'):
                json.loads(file.read_text())
    compose = ['docker', 'compose', '--env-file', os.devnull, '-p', 'infra-check',
               '-f', ROOT / 'compose.yaml']
    if profile:
        shutil.copyfile(ROOT / 'devices' / profile / 'compose.yaml', stage / 'compose.override.yaml')
        compose.extend(['-f', stage / 'compose.override.yaml'])
    run(*compose, 'config', '--quiet', cwd=stage,
        env=dict(os.environ, GRAFANA_ADMIN_PASSWORD='validation-only'))
    print('[INFO] Target lists, dashboards and Compose configuration passed validation', flush=True)


def parse_args():
    parser = argparse.ArgumentParser(description='Deploy and manage infra-monitor. The check command validates local files only.')
    parser.add_argument('action', choices=['check', 'deploy', 'status', 'backup', 'restore', 'doctor'])
    parser.add_argument('--config', type=Path, help='Configuration directory containing *.yml or *.local.yml files')
    parser.add_argument('--host', help='SSH host alias (default: local project)')
    parser.add_argument('--remote-dir', default='infra-monitor', help='Remote project directory, relative to the login directory')
    parser.add_argument('--profile', choices=['raspberry-pi-4b'], help='Additional device-specific Compose configuration')
    parser.add_argument('--backup-id', help='Configuration backup ID to restore')
    parser.add_argument('--dry-run', action='store_true', help='Run deployment checks without writing target configuration')
    args = parser.parse_args()
    if args.host and not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]*', args.host):
        parser.error('Specify a valid SSH alias')
    if args.action == 'check' and args.host:
        parser.error('check validates local files only. Use deploy --dry-run for remote checks')
    if args.dry_run and args.action != 'deploy':
        parser.error('--dry-run is only valid with deploy')
    if (args.action == 'restore') != bool(args.backup_id):
        parser.error('--backup-id is required for restore and invalid for other actions')
    if args.action not in ('check', 'deploy') and (args.config or args.profile):
        parser.error('--config and --profile are only valid with check or deploy')

    if not args.config and (args.action == 'deploy' or args.profile):
        parser.error('Specify the configuration directory with --config')
    return args


def main():
    args = parse_args()
    if args.action == 'check' and not args.config:
        run(SCRIPTS / 'check.sh')
        return
    with tempfile.TemporaryDirectory(prefix='infra-monitor-') as tmp:
        stage = Path(tmp)
        if args.action in ('check', 'deploy'):
            prepare(args.config.resolve(), stage, args.profile)
            if args.action == 'check':
                return
        action = 'preview' if args.dry_run else args.action
        if not args.host:
            run(sys.executable, INSTALLER, action, stage, args.backup_id or '', cwd=ROOT)
            return

        host = args.host
        cd = 'cd ' + shlex.quote(args.remote_dir) + ' && '
        remote = ''
        try:
            if args.action == 'deploy':
                remote = run('ssh', host, cd + 'mktemp -d /tmp/infra-monitor.XXXXXXXX',
                             stdout=subprocess.PIPE, text=True).stdout.strip()
                if not re.fullmatch(r'/tmp/infra-monitor\.[A-Za-z0-9]{8}', remote):
                    sys.exit('[ERROR] Unexpected remote temporary directory')
                run('scp', '-q', *stage.iterdir(), host + ':' + remote + '/')
            cmd = shlex.join(['python3', '-', action, remote, args.backup_id or ''])
            run('ssh', host, cd + cmd, input=INSTALLER.read_bytes())
        finally:
            if re.fullmatch(r'/tmp/infra-monitor\.[A-Za-z0-9]{8}', remote):
                run('ssh', host, 'rm -rf -- ' + remote)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f'[ERROR] {exc.cmd[0]} failed with exit code {exc.returncode}')
    except (OSError, ValueError) as exc:
        sys.exit(f'[ERROR] {exc}')
