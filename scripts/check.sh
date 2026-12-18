#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
GRAFANA_ADMIN_PASSWORD=validation-only docker compose config --quiet
if [ "${1:-}" = --promtool ]; then
  GRAFANA_ADMIN_PASSWORD=validation-only docker compose run --rm --no-deps --entrypoint /bin/promtool prometheus check config /etc/prometheus/prometheus.yml
fi
