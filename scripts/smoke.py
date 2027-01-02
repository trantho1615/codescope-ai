"""End-to-end smoke test against a running stack. Used locally, by CI (e2e job) and by CD after deploy.

  python scripts/smoke.py [--backend http://127.0.0.1:8080] [--ui http://127.0.0.1:3000] [--broker-outage]

Checks: readiness, auth boundaries, signed webhook -> outbox -> RabbitMQ -> worker -> Java indexer ->
analysis -> persisted report matching benchmark ground truth, duplicate delivery, UI proxy, metrics.
--broker-outage additionally stops/starts this compose project's RabbitMQ (local only, disruptive).
When the isolated test runner is enabled for the owned fixtures (RUNNER_ENABLED=true and fixture:* in
RUNNER_REPOSITORY_ALLOWLIST, ADR 0009), selected tests must be executed instead: discount-body-change breaks
DiscountPolicyTest, so it must be reported as a TEST_REGRESSION with a base PASS and the sandbox image digest.
Exit code 0 only if every check passed.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import uuid

import httpx
from fixture_client import (
    ROOT,
    load_env,
    require_env,
    send_webhook,
    wait_finished,
    wait_ready,
    webhook_payload,
)

CASES = ("discount-body-change", "repository-find-change", "parse-error")
REGRESSION_CASE = "discount-body-change"
REGRESSION_TEST = "com.acme.orders.pricing.DiscountPolicyTest#discountsLoyalCustomers()"
PASSED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        print(f"FAIL {name} {detail}", file=sys.stderr)
        raise SystemExit(1)
    PASSED.append(name)
    print(f"PASS {name}")


def expected(case_id: str) -> dict:
    return json.loads((ROOT / f"benchmark/cases/{case_id}/case.json").read_text())["expected"]


def runner_enabled() -> bool:
    allowlist = {a.strip() for a in os.environ.get("RUNNER_REPOSITORY_ALLOWLIST", "").split(",")}
    return os.environ.get("RUNNER_ENABLED") == "true" and "fixture:*" in allowlist


def check_executed(client: httpx.Client, headers: dict, case_id: str, run: dict) -> None:
    run_id = run["id"]
    tests = client.get(f"/api/v1/analyses/{run_id}/tests", headers=headers).json()["tests"]
    executed = [t for t in tests if t["status"] != "SKIPPED"]
    check(
        f"{case_id}: every executed test names its sandbox image",
        all(t["runnerImageDigest"] for t in executed),
    )
    if case_id != REGRESSION_CASE:
        return
    check(f"{case_id}: selected tests were executed", run["testsExecuted"] is True and bool(executed))
    target = next((t for t in tests if t["testIdentifier"] == REGRESSION_TEST), None)
    check(
        f"{case_id}: broken test fails on head and passes on base",
        target is not None and target["status"] == "FAIL" and target["baseline"] == "PASS",
        json.dumps(target),
    )
    page = client.get(f"/api/v1/analyses/{run_id}/findings?page=0&size=50", headers=headers)
    findings = page.json()["items"]
    regression = [f for f in findings if f["ruleId"] == "TEST_REGRESSION"]
    check(
        f"{case_id}: TEST_REGRESSION is TEST_SUPPORTED",
        len(regression) == 1 and regression[0]["verificationStatus"] == "TEST_SUPPORTED",
    )


def run_case(client: httpx.Client, env: dict, case_id: str, pr_number: int) -> str:
    body = webhook_payload(case_id, pr_number)
    delivery = str(uuid.uuid4())
    accepted = send_webhook(client, env["GITHUB_WEBHOOK_SECRET"], body, delivery)
    check(f"{case_id}: webhook accepted", accepted.status_code == 202, accepted.text)
    # A reused run was produced by an earlier release and would hide a broken worker in this one.
    check(f"{case_id}: a new run was scheduled", accepted.json()["outcome"] == "QUEUED", accepted.text)
    duplicate = send_webhook(client, env["GITHUB_WEBHOOK_SECRET"], body, delivery)
    check(f"{case_id}: duplicate delivery ignored", duplicate.json().get("outcome") == "DUPLICATE_DELIVERY")
    run_id = accepted.json()["runId"]
    run = wait_finished(client, env["DEV_API_TOKEN"], run_id)
    want = expected(case_id)
    check(
        f"{case_id}: status {want['status']}",
        run["status"] == want["status"],
        run["status"] + str(run.get("errorCode")),
    )
    headers = {"Authorization": f"Bearer {env['DEV_API_TOKEN']}"}
    if runner_enabled():
        check_executed(client, headers, case_id, run)
    else:
        check(f"{case_id}: tests never claimed executed", run["testsExecuted"] is False)
    changes = client.get(f"/api/v1/analyses/{run_id}/changes", headers=headers).json()["items"]
    changed = sorted(c["symbolKey"] for c in changes if c["symbolKey"])
    check(f"{case_id}: changed symbols match ground truth", changed == want["changed"], str(changed))
    if run["status"] == "COMPLETED" and not runner_enabled():
        check(
            f"{case_id}: risk scored and marked incomplete",
            run["risk"] is not None and run["risk"]["complete"] is False,
        )
    return run_id


def broker_outage(client: httpx.Client, env: dict) -> None:
    def compose(*args):
        subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True)

    compose("stop", "rabbitmq")
    try:
        body = webhook_payload("next-id-change", secrets.randbelow(10**8) + 10**6)  # fresh PR -> new run
        accepted = send_webhook(client, env["GITHUB_WEBHOOK_SECRET"], body)
        check("outage: webhook still accepted durably", accepted.status_code == 202)
        run_id = accepted.json()["runId"]
        time.sleep(5)
        status = client.get(
            f"/api/v1/analyses/{run_id}", headers={"Authorization": f"Bearer {env['DEV_API_TOKEN']}"}
        ).json()["status"]
        check("outage: run waits in QUEUED", status == "QUEUED", status)
    finally:
        compose("up", "-d", "--wait", "rabbitmq")
    run = wait_finished(client, env["DEV_API_TOKEN"], run_id, timeout=300)
    check("outage: same run completes after broker recovery", run["status"] == "COMPLETED", run["status"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="http://127.0.0.1:8080")
    parser.add_argument("--ui", default="http://127.0.0.1:3000")
    parser.add_argument("--broker-outage", action="store_true")
    parser.add_argument(
        "--mode",
        choices=["full", "readonly"],
        default="full",
        help="readonly: probes, auth and UI only; writes no fixture data (real-repository environments)",
    )
    args = parser.parse_args()
    load_env()
    env = require_env("GITHUB_WEBHOOK_SECRET", "DEV_API_TOKEN", "WORKER_TOKEN")
    auth = {"Authorization": f"Bearer {env['DEV_API_TOKEN']}"}
    with httpx.Client(base_url=args.backend, timeout=15) as client:
        wait_ready(client)
        check("readiness probe is anonymous", client.get("/actuator/health/readiness").status_code == 200)
        check("API rejects missing token", client.get(f"/api/v1/analyses/{uuid.uuid4()}").status_code == 401)
        worker_auth = {"Authorization": f"Bearer {env['WORKER_TOKEN']}"}
        rejected = client.get("/api/v1/repositories", headers=worker_auth)
        check("API rejects worker token", rejected.status_code == 401)
        bad_signature = {
            "X-Hub-Signature-256": "sha256=" + "0" * 64,
            "X-GitHub-Delivery": str(uuid.uuid4()),
            "X-GitHub-Event": "pull_request",
        }
        forged = client.post("/webhooks/github", content=b"{}", headers=bad_signature)
        check("webhook rejects bad signature", forged.status_code == 401)
        check(
            "API accepts the API token", client.get("/api/v1/repositories", headers=auth).status_code == 200
        )
        if args.mode == "full":
            # Runs are reused per PR, SHAs and analyzer config: fresh numbers make this release do the work.
            first = secrets.randbelow(10**8) + 10**6
            for number, case in enumerate(CASES, first):
                run_case(client, env, case, number)
            if args.broker_outage:
                broker_outage(client, env)
        metrics = client.get("/actuator/prometheus").text
        check("backend exports domain metrics", "codescope_outbox_pending" in metrics)
    if args.ui:
        with httpx.Client(base_url=args.ui, timeout=15) as ui:
            check("UI serves the SPA", '<div id="root">' in ui.get("/").text)
            proxied = ui.get("/api/v1/repositories", headers=auth)
            check("UI proxies the read API", proxied.status_code == 200, str(proxied.status_code))
            internal = ui.post(f"/internal/v1/analyses/{uuid.uuid4()}/start", json={})
            check("UI does not proxy internal endpoints", internal.status_code in (404, 405))
    print(f"\nAll {len(PASSED)} smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
