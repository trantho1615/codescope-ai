#!/usr/bin/env bash
# One-time GitHub configuration (run it yourself; it changes repository settings):
#   gh auth login && bash scripts/setup-github.sh <owner>/<repo> [--vars-only]
# Creates the develop branch ruleset, the development/production environments (production requires
# your approval), environment variables with distinct ports, and freshly generated secrets.
set -euo pipefail
REPO="${1:?usage: setup-github.sh <owner>/<repo>}"
ME="$(gh api user --jq .id)"
rand() {
  local value
  value="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))' 2>/dev/null || python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  [ "${#value}" -ge 32 ] || { echo "could not generate a random secret (python missing?)" >&2; exit 1; }
  printf '%s' "$value"
}

echo "== ruleset (PR required, 6 required checks, no force-push/deletion) on main and develop"
gh api -X POST "repos/$REPO/rulesets" --input .github/rulesets/protect-main-develop.json >/dev/null \
  || echo "   ruleset exists or plan does not support rulesets on private repos; configure it in Settings"

echo "== environments"
gh api -X PUT "repos/$REPO/environments/development" -F wait_timer=0 >/dev/null
gh api -X PUT "repos/$REPO/environments/production" --input - >/dev/null <<JSON
{"reviewers":[{"type":"User","id":$ME}],"deployment_branch_policy":{"protected_branches":true,"custom_branch_policies":false}}
JSON

# Each environment gets its own port range so development, production and a local `docker compose up`
# (default ports) can all run on the same host: 18xxx = development, 28xxx = production.
ports() {
  local p="$1"
  echo "BACKEND_PORT=${p}080 FRONTEND_PORT=${p}300 ANALYZER_PORT=${p}000 POSTGRES_PORT=${p}432"        "RABBITMQ_PORT=${p}672 RABBITMQ_MGMT_PORT=${p}673 PROMETHEUS_PORT=${p}090 GRAFANA_PORT=${p}301"        "PUBLIC_UI_URL=http://127.0.0.1:${p}300"
}

configure_vars() {
  local env="$1" prefix="$2"
  for pair in $(ports "$prefix") "ALLOWED_GITHUB_PAIRS=1001:2001" "SOURCE_MODE=fixture" "CHECKS_ENABLED=false"               "LLM_ENABLED=false" "COMPOSE_PROFILES=observability"; do
    gh variable set "${pair%%=*}" --env "$env" --repo "$REPO" --body "${pair#*=}"
  done
}

configure_secrets() {
  local env="$1"
  local copy="$HOME/.codescope/${REPO//\//_}-$env.secrets"
  mkdir -p "$HOME/.codescope" && (umask 077 && : > "$copy")
  for name in POSTGRES_PASSWORD RABBITMQ_PASSWORD WEBHOOK_SECRET DEV_API_TOKEN WORKER_TOKEN GRAFANA_ADMIN_PASSWORD; do
    local value; value="$(rand)"
    gh secret set "$name" --env "$env" --repo "$REPO" --body "$value"
    printf '%s=%s\n' "$name" "$value" >> "$copy"
  done
  echo "   $env secrets copied to $copy (mode 600; GitHub cannot show them again)"
}

configure_vars development 18
configure_vars production 28
if [[ "${2:-}" != "--vars-only" ]]; then
  configure_secrets development
  configure_secrets production
fi
echo "Done. Next: register a self-hosted runner with label 'codescope-deploy' (docs/operations/CI-CD.md)."
