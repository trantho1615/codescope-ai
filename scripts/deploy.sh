#!/usr/bin/env bash
# Deploy one environment of CodeScope AI on this Docker host from immutable, registry-hosted images.
#
#   ENV_FILE=/path/to/env IMAGE_REGISTRY=ghcr.io/<owner>/codescope scripts/deploy.sh <development|production> <commit-sha>
#
# Steps: pre-checks -> (production) database backup -> pull sha-<commit> images -> compose up --wait ->
# smoke test inside the project network -> success, or automatic rollback to <env>-last-good and exit 1.
# The caller (deploy workflow) moves the <env>-last-good git tag only when this script exits 0.
set -euo pipefail

ENVIRONMENT="${1:?usage: deploy.sh <development|production> <commit-sha>}"
SHA="${2:?usage: deploy.sh <development|production> <commit-sha>}"
: "${ENV_FILE:?ENV_FILE must point to the environment secrets file}"
: "${IMAGE_REGISTRY:?IMAGE_REGISTRY must be set, e.g. ghcr.io/owner/codescope}"
case "$ENVIRONMENT" in development|production) ;; *) echo "unknown environment $ENVIRONMENT" >&2; exit 2 ;; esac
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "commit sha must be 40 lowercase hex characters" >&2; exit 2; }

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Git Bash on Windows (local drills only) rewrites /paths in arguments; runners are Linux.
HOST_ROOT="$ROOT" HOST_ENV_FILE="$ENV_FILE"
if command -v cygpath >/dev/null 2>&1; then HOST_ROOT="$(cygpath -m "$ROOT")" HOST_ENV_FILE="$(cygpath -m "$ENV_FILE")"; fi
PROJECT="codescope-${ENVIRONMENT}"
LAST_GOOD_TAG="${ENVIRONMENT}-last-good"
LOG_DIR="${DEPLOY_LOG_DIR:-$ROOT/deploy-logs}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/codescope-backups}"
SMOKE_MODE="${SMOKE_MODE:-full}"
mkdir -p "$LOG_DIR"
# The isolated test runner (ADR 0009) only starts when the environment file enables it, and only for releases
# that ship a test-sandbox image: a rollback to an older release runs it without the runner.
RUNNER_WANTED=false
if grep -qx 'RUNNER_ENABLED=true' "$ENV_FILE"; then RUNNER_WANTED=true; fi
BASE_PROFILES="${COMPOSE_PROFILES:-}"
export IMAGE_REGISTRY DEPLOY_ENVIRONMENT="$ENVIRONMENT" COMPOSE_PROFILES="$BASE_PROFILES" RUNNER_ENABLED=false

# Configuration files travel inside the containers, never as mounts of this checkout (see compose.deploy.yaml).
OBS="$ROOT/infrastructure/observability"
CFG_RABBITMQ_PLUGINS="$(cat "$ROOT/infrastructure/rabbitmq/enabled_plugins")"
CFG_PROMETHEUS="$(cat "$OBS/prometheus.yml")"
CFG_PROMETHEUS_ALERTS="$(cat "$OBS/alerts.yml")"
CFG_TEMPO="$(cat "$OBS/tempo.yml")"
CFG_GRAFANA_DATASOURCE="$(cat "$OBS/grafana/provisioning/datasources/codescope.yml")"
CFG_GRAFANA_DASHBOARDS="$(cat "$OBS/grafana/provisioning/dashboards/codescope.yml")"
CFG_GRAFANA_OVERVIEW="$(cat "$OBS/grafana/dashboards/codescope-overview.json")"
hash_of() { printf '%s' "$@" | sha256sum | cut -c1-16; }
CFG_RABBITMQ_HASH="$(hash_of "$CFG_RABBITMQ_PLUGINS")"
CFG_PROMETHEUS_HASH="$(hash_of "$CFG_PROMETHEUS" "$CFG_PROMETHEUS_ALERTS")"
CFG_TEMPO_HASH="$(hash_of "$CFG_TEMPO")"
CFG_GRAFANA_HASH="$(hash_of "$CFG_GRAFANA_DATASOURCE" "$CFG_GRAFANA_DASHBOARDS" "$CFG_GRAFANA_OVERVIEW")"
export CFG_RABBITMQ_PLUGINS CFG_PROMETHEUS CFG_PROMETHEUS_ALERTS CFG_GRAFANA_DATASOURCE CFG_GRAFANA_DASHBOARDS \
  CFG_GRAFANA_OVERVIEW CFG_TEMPO CFG_RABBITMQ_HASH CFG_PROMETHEUS_HASH CFG_TEMPO_HASH CFG_GRAFANA_HASH
# Traces are exported only where the trace store runs (ADR 0011).
OTLP_TRACES_ENDPOINT=""
if [[ ",$BASE_PROFILES," == *,observability,* ]]; then OTLP_TRACES_ENDPOINT="http://tempo:4318/v1/traces"; fi
export OTLP_TRACES_ENDPOINT

log() { printf '%s [%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$ENVIRONMENT" "$*" | tee -a "$LOG_DIR/deploy.log"; }
# Shell variables win over --env-file in compose interpolation, so RUNNER_ENABLED here decides per release.
compose() { IMAGE_TAG="$1" VCS_REF="$1" docker compose -p "$PROJECT" -f "$ROOT/compose.yaml" -f "$ROOT/compose.deploy.yaml" --env-file "$ENV_FILE" "${@:2}"; }

smoke() {
  local tag="$1"
  log "smoke test ($SMOKE_MODE) against sha-${tag#sha-}"
  MSYS_NO_PATHCONV=1 docker run --rm --network "${PROJECT}_default" --env-file "$HOST_ENV_FILE" \
    -e RUNNER_ENABLED="$RUNNER_ENABLED" -v "$HOST_ROOT:/repo:ro" -w /repo \
    "$IMAGE_REGISTRY/analyzer:$tag" \
    python scripts/smoke.py --backend http://backend:8080 --ui http://frontend:8080 --mode "$SMOKE_MODE" \
    2>&1 | tee -a "$LOG_DIR/smoke.log"
}

release() {
  local tag="$1"
  log "pulling $IMAGE_REGISTRY/{backend,analyzer,frontend}:$tag"
  compose "$tag" pull --quiet backend analyzer-api worker frontend
  RUNNER_ENABLED=false COMPOSE_PROFILES="$BASE_PROFILES"
  if [[ "$RUNNER_WANTED" == true ]]; then
    # Sandboxes are started by the runner through the Docker API, which cannot pull: fetch the image here.
    if docker pull --quiet "$IMAGE_REGISTRY/test-sandbox:$tag" >/dev/null 2>&1; then
      log "pulled $IMAGE_REGISTRY/test-sandbox:$tag; enabling the test runner"
      RUNNER_ENABLED=true COMPOSE_PROFILES="${BASE_PROFILES:+$BASE_PROFILES,}runner"
      compose "$tag" pull --quiet docker-socket-proxy
    else
      log "WARNING: no test-sandbox image for $tag (release older than ADR 0009?); starting without the runner"
    fi
  fi
  export RUNNER_ENABLED COMPOSE_PROFILES
  if [[ "$RUNNER_ENABLED" != true ]]; then
    # Services outside the active profiles are not orphans to compose: stop a runner left by a newer release.
    COMPOSE_PROFILES=runner compose "$tag" rm --stop --force test-runner docker-socket-proxy >/dev/null 2>&1 || true
  fi
  log "starting $PROJECT with $tag"
  compose "$tag" up -d --no-build --remove-orphans --wait --wait-timeout 300
}

summary() {
  log "running images:"
  compose "$1" ps --format 'table {{.Service}}\t{{.Image}}\t{{.Status}}' | tee -a "$LOG_DIR/deploy.log"
  compose "$1" exec -T postgres psql -U codescope -d codescope -tAc \
    "SELECT status, count(*) FROM analysis_runs GROUP BY status ORDER BY status" 2>/dev/null \
    | sed 's/^/  runs by status: /' | tee -a "$LOG_DIR/deploy.log" || true
}

rollback() {
  local previous
  previous="$(git -C "$ROOT" rev-list -n 1 "$LAST_GOOD_TAG" 2>/dev/null || true)"
  if [[ -z "$previous" || "$previous" == "$SHA" ]]; then
    log "ROLLBACK IMPOSSIBLE: no previous $LAST_GOOD_TAG; leaving the failed release for diagnosis"
    return 1
  fi
  log "ROLLBACK to $LAST_GOOD_TAG = $previous"
  if release "sha-$previous" && smoke "sha-$previous"; then
    log "rollback healthy on $previous"
    summary "sha-$previous"
  else
    log "ROLLBACK FAILED: manual intervention required (see docs/operations/RUNBOOK.md)"
  fi
  return 1
}

backup() {
  if [[ "$ENVIRONMENT" != "production" ]]; then return 0; fi
  # Not a pipe: with pipefail, grep -q can end the pipe early and make a running database look absent.
  local running
  running="$(compose "sha-$SHA" ps --status running --services 2>/dev/null || true)"
  if ! grep -qx postgres <<<"$running"; then
    log "no running database yet; skipping backup (first deployment)"
    return 0
  fi
  mkdir -p "$BACKUP_DIR"
  local file
  file="$BACKUP_DIR/${PROJECT}-$(date -u +%Y%m%dT%H%M%SZ)-${SHA:0:12}.sql.gz"
  log "backing up database to $file"
  compose "sha-$SHA" exec -T postgres pg_dump -U codescope -d codescope --no-owner | gzip > "$file"
  ls -1t "$BACKUP_DIR/${PROJECT}-"*.sql.gz | tail -n +11 | xargs -r rm -f  # keep the 10 newest
}

log "plan: $PROJECT -> sha-$SHA (last good: $(git -C "$ROOT" rev-list -n 1 "$LAST_GOOD_TAG" 2>/dev/null || echo none))"
docker info --format '{{.ServerVersion}}' >/dev/null || { log "docker is not reachable"; exit 1; }
[[ -r "$ENV_FILE" ]] || { log "ENV_FILE is not readable"; exit 1; }
compose "sha-$SHA" config --quiet

backup
if release "sha-$SHA" && smoke "sha-$SHA"; then
  summary "sha-$SHA"
  log "DEPLOYED sha-$SHA"
  exit 0
fi
log "deployment of sha-$SHA failed health/smoke verification"
compose "sha-$SHA" logs --no-color --tail 200 > "$LOG_DIR/failed-release.log" 2>&1 || true
rollback
