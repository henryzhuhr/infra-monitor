#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
GRAFANA_ADMIN_PASSWORD=validation-only docker compose config --quiet
if [ "${1:-}" = --promtool ]; then
  export GRAFANA_ADMIN_PASSWORD=validation-only
  docker compose run --rm --no-deps --entrypoint /bin/amtool alertmanager check-config /etc/alertmanager/alertmanager.yml
  docker compose run --rm --no-deps -v "$PWD/tests/alerts.yml:/etc/tests/alerts.yml:ro" --entrypoint /bin/promtool prometheus test rules /etc/tests/alerts.yml
  docker compose run --rm --no-deps --entrypoint /bin/promtool prometheus check config /etc/prometheus/prometheus.yml
fi
