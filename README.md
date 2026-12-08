# CodeScope AI

[![CI](https://github.com/trantho1615/codescope-ai/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/trantho1615/codescope-ai/actions/workflows/ci.yml)
[![Deploy development](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml/badge.svg?branch=develop)](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml)
[![Deploy production](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml)

<!-- Replace trantho1615/codescope-ai after creating the GitHub repository. -->

Evidence-based change-impact analysis for Java pull requests. For a PR snapshot (base/head SHA) CodeScope
answers: which symbols changed, which callers and HTTP endpoints may be affected, which existing tests are
related, and which deterministic risk signals exist — each with machine-checkable evidence and stated limits.
It informs review; it never blocks merges, rewrites code or runs untrusted code.

```
GitHub webhook (HMAC) → Spring Boot → PostgreSQL + transactional outbox → RabbitMQ → Python worker
   → java-indexer (JavaParser + Symbol Solver) → symbol diff → call graph, reverse BFS → rules + heuristic score
   → optional LLM hypotheses (validated) → report API → React UI / GitHub Check Run (neutral)
```

## What works today

| Area | Status |
|---|---|
| Signed webhook ingestion, dedup, durable outbox, supersede/retry run lifecycle | ✅ |
| Java indexing: stable symbol keys (overloads, nested types, constructors), Spring endpoints, overrides | ✅ |
| Formatting-insensitive symbol diff, bounded reverse impact (depth 3), cycle-safe | ✅ |
| Deterministic rules + `heuristic-v1` score (always marked incomplete: tests not executed) | ✅ |
| Optional LLM (Claude via official SDK, structured output, fabricated references rejected) | ✅ off by default |
| Report API, React dashboard with impact graph and finding feedback | ✅ |
| GitHub App source download + Check Runs | ✅ implemented, tested against a fake GitHub only |
| Isolated test runner | ❌ not built — selected tests are always `SKIPPED` |
| Production login | ❌ dev bearer tokens only; bind to localhost |

Benchmark on 14 hand-labelled fixture cases: impact precision 1.00 / recall 0.89, test-selection
precision 1.00 / recall 0.93 (graph) vs recall 0.00 / 0.50 without the graph. Small, self-authored dataset —
see [the report](docs/evaluation/benchmark-report.md) for misses and caveats.

## Quick start (≤ 30 min)

Requires Docker (Desktop with WSL2 on Windows). No API keys.

```bash
cp .env.example .env            # replace every placeholder with a random 24+ char value
docker compose up -d --build --wait
python -m venv .venv && .venv/bin/pip install -r analyzer/requirements-dev.lock
.venv/bin/python scripts/demo.py discount-body-change    # prints the report URL
.venv/bin/python scripts/smoke.py --broker-outage         # 29 end-to-end checks
```

Open `http://127.0.0.1:3000`, paste `DEV_API_TOKEN` from `.env`. Windows: use `.venv\Scripts\python` and
`.\scripts\dev.ps1 dev-up|test|lint|demo|smoke`. Details: [SETUP](docs/operations/SETUP.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | Spring Boot 4 API, Flyway migrations, outbox relay, GitHub App client |
| `java-indexer/` | JavaParser CLI producing `JavaIndexArtifactV1` |
| `analyzer/` | Python worker: snapshot, diff, graph, rules, scoring, LLM |
| `frontend/` | React + TypeScript dashboard served by nginx |
| `contracts/` | Versioned JSON Schemas shared by Java and Python (+ a Python-produced example) |
| `benchmark/` | Owned fixture repository, labelled cases, benchmark runner |
| `infrastructure/` | Dockerfiles, nginx, Prometheus/Grafana provisioning, alert rules |
| `scripts/` | dev task runners, demo, smoke/E2E, deploy, GitHub setup |
| `docs/` | Architecture, ADRs, operations (CI/CD, runbook, testing), security, evaluation (Vietnamese) |

## CI/CD

- **CI** on every PR to `develop`/`main`: PR title/size checks, lint, Java unit + PostgreSQL/RabbitMQ
  integration, Python tests (coverage ≥ 80%, cross-language contracts, benchmark), frontend tests, image
  build + Trivy + SBOM + full-stack end-to-end with a broker outage.
- **CD**: images built once per commit to GHCR; a self-hosted runner deploys `develop` → development and
  `main` → production (approval required), backs up the database, smoke-tests inside the compose network and
  automatically rolls back to `<env>-last-good` on failure. Deployment metrics and weekly security scans.

See [CI-CD](docs/operations/CI-CD.md), [RUNBOOK](docs/operations/RUNBOOK.md), [TESTING](docs/operations/TESTING.md),
[ARCHITECTURE](docs/architecture/ARCHITECTURE.md), [ADRs](docs/adr/), [OpenAPI](docs/api/openapi.yaml),
[SECURITY](docs/security/SECURITY.md), [delivery report](docs/architecture/delivery-report.md).

## Honest limitations

Static analysis cannot see reflection, proxies, dependency injection wiring or composed Spring annotations;
impact is depth-bounded; scores are a heuristic ranking aid, not defect probabilities; tests are never
executed. No public deployment: there is no production authentication yet.

## AI disclosure

Developed with AI coding assistants (Codex, Claude Code). Design decisions are recorded in ADRs; every claim
about test results in the docs comes from commands that were actually run.
