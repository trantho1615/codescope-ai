# CodeScope AI

[![CI](https://github.com/trantho1615/codescope-ai/actions/workflows/ci.yml/badge.svg?event=pull_request)](https://github.com/trantho1615/codescope-ai/actions/workflows/ci.yml)
[![Deploy development](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml/badge.svg?branch=develop)](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml)
[![Deploy production](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/trantho1615/codescope-ai/actions/workflows/deploy.yml)

Evidence-based change-impact analysis for Java pull requests. For a PR snapshot (base/head SHA) CodeScope
answers: which symbols changed, which callers and HTTP endpoints may be affected, which existing tests are
related, and which deterministic risk signals exist — each with machine-checkable evidence and stated limits.
It informs review; it never blocks merges or rewrites code. Tests run only when explicitly enabled, only for
allowlisted repositories you own, inside a network-less sandbox ([ADR 0009](docs/adr/0009-isolated-test-runner.md)):
a test that passes on the base and fails on the head is reported as a `TEST_REGRESSION` with its log and the
sandbox image digest; everything else that was not executed stays `SKIPPED`.

```
GitHub webhook (HMAC) → Spring Boot → PostgreSQL + transactional outbox → RabbitMQ → Python worker
   → java-indexer (JavaParser + Symbol Solver) → symbol diff → call graph, reverse BFS → rules + heuristic score
   → optional LLM hypotheses (validated) → report API → React UI / GitHub Check Run (neutral)
   ↳ optional test-runner → Docker socket proxy → sandbox (no network, read-only, offline Maven), base vs head
```

## Quick start (≤ 30 min)

Requires Docker (Desktop with WSL2 on Windows). No API keys.

```bash
cp .env.example .env            # replace every placeholder with a random 24+ char value
docker compose up -d --build --wait
python -m venv .venv && .venv/bin/pip install -r analyzer/requirements-dev.txt
.venv/bin/python scripts/demo.py discount-body-change    # prints the report URL
.venv/bin/python scripts/smoke.py --broker-outage         # 29 end-to-end checks
```

Open `http://127.0.0.1:3000`, paste `DEV_API_TOKEN` from `.env`. Windows: use `.venv\Scripts\python` and
`.\scripts\dev.ps1 dev-up|test|lint|demo|smoke`. Details: [SETUP](docs/operations/SETUP.md).

To execute selected tests as well (owned fixtures only), build the sandbox image and enable the runner profile:

```bash
docker build -f infrastructure/test-sandbox.Dockerfile -t codescope/test-sandbox:local .
# in .env: RUNNER_ENABLED=true, RUNNER_TOKEN=<random 24+ chars>, RUNNER_REPOSITORY_ALLOWLIST=fixture:*
docker compose --profile runner up -d --wait
.venv/bin/python scripts/smoke.py    # discount-body-change must now show a TEST_REGRESSION
```

## Benchmark

58 hand-labelled cases on two owned Java fixtures. The 14 `dev` cases (`orders-service`) were used to fix
bugs earlier; the 44 `holdout` cases (`inventory-service`: abstract template method, interface dispatch,
lambdas, method references, enums, records, constants, deletions and renames) were labelled from a
hand-written dependency model before the analyzer ever ran on them, and are not used for tuning. Baseline A
is the symbol diff plus static rules only; B adds the call graph with reverse BFS (depth 3), which is what
ships. Holdout numbers:

| Metric | A precision / recall | B precision / recall |
|---|---|---|
| Changed symbols | 1.00 / 1.00 | 1.00 / 1.00 |
| Potentially impacted symbols | – / 0.00 | 1.00 / 0.80 |
| Impacted HTTP endpoints | 1.00 / 0.11 | 1.00 / 0.63 (24/38) |
| Related tests | 0.76 / 0.37 | 1.00 / 0.90 |

All 58 cases get the expected status and required rules. Impact recall is below the 0.85 target: every hop
through an interface costs one level of the depth-3 bound (with no bound, recall is 1.00). Field and enum
constant accesses are graph edges, followed only for the fields that changed.
Reproduce with `python benchmark/run_benchmark.py`; details and a depth sensitivity table in the
[benchmark report](docs/evaluation/benchmark-report.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | Spring Boot 4 API, Flyway migrations, outbox relay, GitHub App client |
| `java-indexer/` | JavaParser CLI producing `JavaIndexArtifactV1` |
| `analyzer/` | Python worker: snapshot, diff, graph, rules, scoring, LLM; `app/runner` is the isolated test runner |
| `frontend/` | React + TypeScript dashboard served by nginx |
| `contracts/` | Versioned JSON Schemas shared by Java and Python (+ a Python-produced example) |
| `benchmark/` | Owned fixture repository, labelled cases, benchmark runner |
| `infrastructure/` | Dockerfiles (incl. the offline `test-sandbox`), nginx, Prometheus/Grafana provisioning, alert rules |
| `scripts/` | dev task runners, demo, smoke/E2E, deploy, GitHub setup |
| `docs/` | Architecture, ADRs, operations (CI/CD, runbook, testing), security, evaluation (Vietnamese) |

## CI/CD

- **CI** on every PR to `develop`/`main`: PR title/size checks, lint, Java unit + PostgreSQL/RabbitMQ
  integration, Python tests (coverage ≥ 80%, cross-language contracts, benchmark), frontend tests, image
  build + Trivy + SBOM + full-stack end-to-end with a broker outage, real sandbox runs, and a second end-to-end
  pass with the test runner on that must surface a known regression.
- **CD**: images built once per commit to GHCR; a self-hosted runner deploys `develop` → development and
  `main` → production (approval required), backs up the database, smoke-tests inside the compose network and
  automatically rolls back to `<env>-last-good` on failure. Deployment metrics and weekly security scans.

See [CI-CD](docs/operations/CI-CD.md), [RUNBOOK](docs/operations/RUNBOOK.md), [TESTING](docs/operations/TESTING.md),
[ARCHITECTURE](docs/architecture/ARCHITECTURE.md), [ADRs](docs/adr/), [OpenAPI](docs/api/openapi.yaml),
[SECURITY](docs/security/SECURITY.md), [delivery report](docs/architecture/delivery-report.md).
