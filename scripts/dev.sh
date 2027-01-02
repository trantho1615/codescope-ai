#!/usr/bin/env bash
# Developer task runner (Linux/WSL2/macOS). Windows PowerShell equivalent: scripts/dev.ps1
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f .env ]]; then set -a; source .env; set +a; fi
PY=.venv/bin/python

test_broker() {
  local vhosts
  vhosts="$(docker compose exec -T rabbitmq rabbitmqctl -q list_vhosts name | tr -d '\r')"
  printf '%s\n' "$vhosts" | grep -Fx codescope-it >/dev/null || docker compose exec -T rabbitmq rabbitmqctl add_vhost codescope-it
  docker compose exec -T rabbitmq rabbitmqctl set_permissions -p codescope-it codescope '.*' '.*' '.*' >/dev/null
}

case "${1:-help}" in
  dev-up)    docker compose up -d --build --wait ;;
  dev-down)  docker compose down ;;
  observability) OTLP_TRACES_ENDPOINT=http://tempo:4318/v1/traces docker compose --profile observability up -d ;;
  migrate)   docker compose up -d --wait postgres backend ;;
  lint)
    $PY -m ruff check analyzer benchmark scripts
    $PY -m ruff format --check analyzer benchmark/run_benchmark.py benchmark/run_llm.py benchmark/measure_scale.py benchmark/labeling scripts
    (cd frontend && npm run lint && npm run typecheck) ;;
  test)
    docker compose up -d --wait postgres rabbitmq
    test_broker
    mvn -B verify -Pintegration
    # CI fails when these generated files are stale: commit what they change.
    $PY benchmark/labeling/inventory_labels.py
    $PY benchmark/labeling/billing_labels.py
    $PY scripts/generate_contract_examples.py
    $PY benchmark/run_benchmark.py --jobs 4
    (cd analyzer && CONTRACT_INTEGRATION=true ../$PY -m pytest -q --cov=app --cov-fail-under=80)
    (cd frontend && npm test) ;;
  benchmark) $PY benchmark/run_benchmark.py --jobs 4 ;;
  demo)      $PY scripts/demo.py "${2:-discount-body-change}" ;;
  smoke)     $PY scripts/smoke.py "${@:2}" ;;
  *) echo 'Usage: bash scripts/dev.sh dev-up|dev-down|observability|migrate|lint|test|benchmark|demo [case]|smoke [--broker-outage]' >&2; exit 2 ;;
esac
