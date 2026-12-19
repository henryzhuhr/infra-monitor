#!/bin/sh
set -eu
if [ "$#" -gt 0 ]; then
  exec "$(dirname "$0")/infra.py" deploy "$@"
fi
cd "$(dirname "$0")/.."
./scripts/network-presets.py --refresh
network_dashboard=grafana/dashboards/network/overview.local.json
if [ -f grafana/dashboards/network/topology.local.json ]; then
  echo '[ERROR] Back up the standalone topology outside Grafana and regenerate the network overview. See docs/deployment.md.' >&2
  exit 1
fi
if [ ! -f "$network_dashboard" ]; then
  cp grafana/templates/network-overview.json "$network_dashboard"
fi
if [ ! -e .env ]; then
  (
    umask 077
    set -C
    password=$(openssl rand -hex 24)
    printf 'GRAFANA_ADMIN_PASSWORD=%s\n' "$password" >.env
  )
fi
set -- prometheus/targets/hosts*.local.yml
if [ ! -f "$1" ]; then
  cp devices/linux/targets.yml.example prometheus/targets/hosts.local.yml
fi
if [ -n "${INFRA_MAC_REGISTRY:-}" ]; then
  python3 scripts/render-home.py --registry "$INFRA_MAC_REGISTRY"
else
  python3 scripts/render-home.py
fi
docker compose config --quiet
./scripts/check.sh --promtool
docker compose up -d --force-recreate
docker compose ps
