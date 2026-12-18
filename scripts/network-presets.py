#!/usr/bin/env python3
"""Combine public file_sd groups without modifying private target files."""
import argparse
import hashlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ROOT / 'prometheus/targets'
OUTPUT = TARGETS / 'network-presets.local.yml'
PRESETS = ROOT / 'prometheus/presets'
HEADER = '# infra-monitor presets: '


def load_groups(path, yaml):
    try:
        groups = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        sys.exit(f'[ERROR] Invalid YAML in {path.name}')
    if not isinstance(groups, list):
        sys.exit(f'[ERROR] {path.name}: expected a list of target groups')
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get('labels'), dict):
            sys.exit(f'[ERROR] {path.name}: missing labels')
        targets = group.get('targets')
        module = group['labels'].get('module')
        if not isinstance(module, str) or not module or not isinstance(targets, list) or not targets:
            sys.exit(f'[ERROR] {path.name}: missing probe module or targets')
        if not all(isinstance(t, str) and t.strip() for t in targets):
            sys.exit(f'[ERROR] {path.name}: invalid target')
        yield module, targets, group


def selected():
    if OUTPUT.is_symlink():
        sys.exit('[ERROR] Refusing to overwrite a symlink')
    if not OUTPUT.exists():
        return []
    header, _, body = OUTPUT.read_text().partition('\n')
    names, _, digest = header.rpartition(' # ')
    if not names.startswith(HEADER) or digest != hashlib.sha256(body.encode()).hexdigest():
        sys.exit('[ERROR] Preset output was edited manually. Move custom targets to network.local.yml first')
    return names[len(HEADER):].split()


def private_targets(files, yaml):
    seen = set()
    for path in files:
        for module, targets, _ in load_groups(path, yaml):
            for target in targets:
                key = (module, target)
                if key in seen:
                    sys.exit(f'[ERROR] Duplicate private target in {path.name}')
                seen.add(key)
    return seen


def combine_presets(names, seen, yaml):
    output = []
    for name in names:
        if name == 'none':
            break
        for module, targets, group in load_groups(PRESETS / (name + '.yml'), yaml):
            keep = []
            for target in targets:
                if (module, target) not in seen:
                    keep.append(target)
                    seen.add((module, target))
            if keep:
                output.append(dict(group, targets=keep))
    return output


def main():
    parser = argparse.ArgumentParser(description='Combine public probe presets. Preview by default. Use none to disable presets.')
    parser.add_argument('names', nargs='*', help='basic, china, global, developer or none')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Write targets for automatic discovery by Prometheus')
    mode.add_argument('--refresh', action='store_true', help='Refresh selected presets during deployment. Only new installations default to basic')
    args = parser.parse_args()
    previous = selected()
    files = sorted(p for p in TARGETS.glob('network*.local.yml') if p != OUTPUT)
    if args.refresh and args.names:
        parser.error('--refresh does not accept preset names')
    if args.refresh and not previous and (files or (ROOT / '.env').exists() or
                                          any(TARGETS.glob('hosts*.local.yml'))):
        return
    names = list(dict.fromkeys(args.names or previous or ['basic']))
    if names != ['none'] and any(n not in ('basic', 'china', 'global', 'developer') for n in names):
        parser.error('Unknown preset or invalid combination. Use none by itself')
    try:
        import yaml
    except ImportError:
        sys.exit('[ERROR] PyYAML is required. Run uv sync --locked in the project root')
    output = combine_presets(names, private_targets(files, yaml), yaml)
    body = yaml.safe_dump(output, allow_unicode=True, sort_keys=False)
    if not (args.apply or args.refresh):
        print(body, end='')
        return
    content = HEADER + ' '.join(names) + ' # ' + hashlib.sha256(body.encode()).hexdigest() + '\n' + body
    if OUTPUT.exists() and OUTPUT.read_text() == content:
        return
    with tempfile.NamedTemporaryFile('w', dir=TARGETS, delete=False) as f:
        f.write(content)
    os.chmod(f.name, 0o644)
    os.replace(f.name, OUTPUT)
    print(f'[INFO] Applied presets: {" ".join(names)}. Public probe targets: {sum(len(g["targets"]) for g in output)}')


if __name__ == '__main__':
    main()
