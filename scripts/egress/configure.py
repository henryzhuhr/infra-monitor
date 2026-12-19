"""Emit only the explicitly selected Hysteria2 proxy or existing HTTPS targets."""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml


def config(source, index):
    node = source['proxies'][index]
    if index < 0 or node['type'] != 'hysteria2' or node.get('skip-cert-verify'):
        raise ValueError('Expected a verified Hysteria2 proxy')
    fields = ('type', 'server', 'port', 'password', 'fingerprint', 'sni', 'udp', 'obfs', 'obfs-password')
    proxy = {k: node[k] for k in fields if k in node}
    proxy['name'] = 'SG'
    return {'port': 17890, 'allow-lan': False, 'mode': 'rule', 'log-level': 'silent',
            'proxies': [proxy], 'rules': ['MATCH,SG']}


def targets(groups):
    result = []
    for group in groups:
        labels = group['labels']
        if labels.get('module') != 'wan_https':
            continue
        for target in group['targets']:
            url = urlsplit(target)
            if (url.scheme != 'https' or not url.hostname or url.username is not None
                    or url.port not in (None, 443) or url.query or url.fragment):
                raise ValueError('Expected a public HTTPS URL without credentials or query')
            result.append([url.hostname, url.path or '/', labels['scope']])
    if not result or len(set(t[0] for t in result)) != len(result):
        raise ValueError('Expected distinct HTTPS hosts')
    return result


def expand(existing, catalog):
    sites = {host: (path, scope) for host, path, scope in existing}
    result = []
    for group, interval, name, host, *override in catalog:
        path, scope = sites.pop(host, ('/', 'public'))
        if override:
            path = override[0]
        result.append([host, path, scope, interval, group, name])
    for host, (path, scope) in sites.items():
        result.append([host, path, scope, 300, '其他', host])
    if len({(x[0], x[1]) for x in result}) != len(result):
        raise ValueError('Duplicate HTTPS endpoint')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('index', type=int, nargs='?')
    parser.add_argument('--services', action='store_true', help='Include the optional public service catalog')
    args = parser.parse_args()
    try:
        data = yaml.safe_load(args.source.read_text())
        output = config(data, args.index) if args.index is not None else targets(data)
        if args.services and args.index is None:
            output = expand(output, json.loads(Path(__file__).with_name('services.json').read_text()))
    except Exception:
        sys.exit('Invalid proxy or HTTPS inventory')
    print(json.dumps(output))
