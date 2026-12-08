#!/usr/bin/env bash
# One-time GitHub configuration (run it yourself; it changes repository settings):
#   gh auth login && bash scripts/setup-github.sh <owner>/<repo>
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

configure() {
  local env="$1" offset="$2"
  for pair in "BACKEND_PORT=$((8080 + offset))" "FRONTEND_PORT=$((3000 + offset))" "ANALYZER_PORT=$((8000 + offset))" \
              "POSTGRES_PORT=$((5432 + offset))" "RABBITMQ_PORT=$((5672 + offset))" "RABBITMQ_MGMT_PORT=$((15672 + offset))" \
              "PROMETHEUS_PORT=$((9090 + offset))" "GRAFANA_PORT=$((3001 + offset))" \
              "ALLOWED_GITHUB_PAIRS=1001:2001" "SOURCE_MODE=fixture" "CHECKS_ENABLED=false" "LLM_ENABLED=false" \
              "PUBLIC_UI_URL=http://127.0.0.1:$((3000 + offset))" "COMPOSE_PROFILES=observability"; do
    gh variable set "${pair%%=*}" --env "$env" --repo "$REPO" --body "${pair#*=}"
  done
  local copy="$HOME/.codescope/${REPO//\//_}-$env.secrets"
  mkdir -p "$HOME/.codescope" && (umask 077 && : > "$copy")
  for name in POSTGRES_PASSWORD RABBITMQ_PASSWORD WEBHOOK_SECRET DEV_API_TOKEN WORKER_TOKEN GRAFANA_ADMIN_PASSWORD; do
    local value; value="$(rand)"
    gh secret set "$name" --env "$env" --repo "$REPO" --body "$value"
    printf '%s=%s\n' "$name" "$value" >> "$copy"
  done
  echo "   $env secrets copied to $copy (mode 600; GitHub cannot show them again)"
}
# development and production run side by side on the same runner host, on different ports.
configure development 10000
configure production 0
echo "Done. Next: register a self-hosted runner with label 'codescope-deploy' (docs/operations/CI-CD.md)."
