"""Shared helpers for demo/smoke: signed fixture webhooks against a running stack (owned fixtures only)."""

import hashlib
import hmac
import json
import os
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def fixture_sha(label: str) -> str:
    return hashlib.sha1(label.encode("utf-8"), usedforsecurity=False).hexdigest()


def load_env(path: Path = ROOT / ".env") -> None:
    """Fill os.environ from .env without overriding values already set (CI passes them explicitly)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("'"))


def require_env(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit(f"Missing configuration: {', '.join(missing)} (see .env.example)")
    return {n: os.environ[n] for n in names}


def base_label(case_id: str) -> str:
    """Label behind the synthetic base SHA of the case's fixture, e.g. 'orders-service:base'."""
    case = json.loads((ROOT / "benchmark/cases" / case_id / "case.json").read_text(encoding="utf-8"))
    return case["base"].split("/")[1] + ":base"


def webhook_payload(case_id: str, pr_number: int) -> bytes:
    payload = json.loads((ROOT / "benchmark/fixtures/pull-request-opened.json").read_text())
    payload["number"] = pr_number
    payload["pull_request"]["number"] = pr_number
    payload["pull_request"]["title"] = f"Fixture: {case_id}"
    payload["pull_request"]["base"]["sha"] = fixture_sha(base_label(case_id))
    payload["pull_request"]["head"]["sha"] = fixture_sha(f"case:{case_id}")
    return json.dumps(payload).encode()


def send_webhook(
    client: httpx.Client, secret: str, body: bytes, delivery: str | None = None
) -> httpx.Response:
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-Hub-Signature-256": f"sha256={signature}",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": delivery or str(uuid.uuid4()),
            "Content-Type": "application/json",
        },
    )


def wait_ready(client: httpx.Client, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.get("/actuator/health/readiness", timeout=3).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(2)
    raise SystemExit(f"Backend at {client.base_url} not ready after {timeout:.0f}s")


def wait_finished(client: httpx.Client, token: str, run_id: str, timeout: float = 180) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/analyses/{run_id}", headers=headers)
        response.raise_for_status()
        run = response.json()
        if run["status"] in ("COMPLETED", "PARTIAL", "FAILED", "SUPERSEDED"):
            return run
        time.sleep(2)
    raise SystemExit(f"Run {run_id} did not finish within {timeout:.0f}s")
