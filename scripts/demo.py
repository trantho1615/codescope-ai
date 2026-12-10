"""Send one owned fixture PR through the running stack and print where to look at the report.

python scripts/demo.py [case-id]     (default: discount-body-change; see benchmark/cases/)
"""

import sys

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


def main() -> int:
    case_id = sys.argv[1] if len(sys.argv) > 1 else "discount-body-change"
    if not (ROOT / "benchmark/cases" / case_id / "case.json").exists():
        print(f"Unknown case {case_id!r}; choose one of benchmark/cases/", file=sys.stderr)
        return 2
    load_env()
    env = require_env("GITHUB_WEBHOOK_SECRET", "DEV_API_TOKEN")
    try:
        with httpx.Client(base_url="http://127.0.0.1:8080", timeout=15) as client:
            wait_ready(client, timeout=60)
            pr_number = 200 + sorted(p.name for p in (ROOT / "benchmark/cases").iterdir()).index(case_id)
            response = send_webhook(client, env["GITHUB_WEBHOOK_SECRET"], webhook_payload(case_id, pr_number))
            response.raise_for_status()
            run_id = response.json()["runId"]
            run = wait_finished(client, env["DEV_API_TOKEN"], run_id)
    except httpx.HTTPError as error:
        print(
            f"Demo failed: {type(error).__name__}. Is the stack running? (docker compose up -d)",
            file=sys.stderr,
        )
        return 1
    risk = run["risk"]
    print(f"Run {run_id}: {run['status']}", f"risk {risk['score']} {risk['level']}" if risk else "not scored")
    print(f"Report: http://127.0.0.1:3000/runs/{run_id}")
    return 0 if run["status"] in ("COMPLETED", "PARTIAL") else 1


if __name__ == "__main__":
    sys.exit(main())
