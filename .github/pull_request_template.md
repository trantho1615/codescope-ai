## What and why

<!-- One paragraph. Link the spec section / ADR if the change touches architecture, schema or API. -->

## How it was verified

- [ ] `mvn -B verify -Pintegration` (Java unit + PostgreSQL/RabbitMQ integration)
- [ ] `pytest` + `ruff check` / `ruff format --check` (analyzer)
- [ ] `npm test && npm run lint && npm run typecheck` (frontend), if touched
- [ ] `python benchmark/run_benchmark.py` — note metric changes below
- [ ] `python scripts/smoke.py` against a local stack, if runtime behaviour changed

## Contracts, schema, security

- [ ] No contract/schema/API change, or: ADR + versioned schema + OpenAPI updated
- [ ] Flyway migration is backward compatible with the previous release (rollback safety)
- [ ] No secrets, raw payloads or exception messages logged
