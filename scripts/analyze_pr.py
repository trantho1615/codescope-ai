"""Analyse a real pull request of an allowlisted public repository with the running local stack.

python scripts/analyze_pr.py <number> [--repo owner/name] [--backend URL] [--ui URL]

Needs SOURCE_MODE=github-public (no GitHub App) or github, and the repository id in ALLOWED_GITHUB_PAIRS.
Reads the pull request from the public GitHub API and sends the signed event GitHub would have sent when it
was opened, so no tunnel and no open port is needed. Nothing is written to GitHub unless CHECKS_ENABLED=true.
"""

import argparse
import json
import os
import re
import subprocess
import sys

import httpx
from fixture_client import ROOT, load_env, require_env, send_webhook, wait_finished, wait_ready


def origin_repo() -> str:
    url = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    return re.sub(r"(\.git)?/?$", "", re.split(r"github\.com[:/]", url)[-1])


def installation_for(repository_id: int, pairs: str) -> int | None:
    for pair in filter(None, (p.strip() for p in pairs.split(","))):
        installation, _, repository = pair.partition(":")
        if repository == str(repository_id):
            return int(installation)
    return None


def event_for(pull: dict, installation: int) -> bytes:
    repo = pull["base"]["repo"]
    return json.dumps(
        {
            "action": "opened",
            "number": pull["number"],
            "installation": {"id": installation},
            "repository": {
                "id": repo["id"],
                "full_name": repo["full_name"],
                "default_branch": repo["default_branch"],
                "owner": {"login": repo["owner"]["login"]},
            },
            "pull_request": {
                "number": pull["number"],
                "title": pull["title"],
                "state": "open",  # replays the moment the pull request was opened
                "base": {"sha": pull["base"]["sha"], "repo": {"id": repo["id"]}},
                "head": {"sha": pull["head"]["sha"]},
            },
        }
    ).encode()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("number", type=int)
    parser.add_argument("--repo", help="owner/name; default: this checkout's origin")
    parser.add_argument("--backend", default="http://127.0.0.1:8080")
    parser.add_argument("--ui", help="default: PUBLIC_UI_URL")
    args = parser.parse_args()
    load_env()
    env = require_env("GITHUB_WEBHOOK_SECRET", "DEV_API_TOKEN", "ALLOWED_GITHUB_PAIRS")
    repo = args.repo or origin_repo()
    response = httpx.get(f"https://api.github.com/repos/{repo}/pulls/{args.number}", timeout=20)
    if response.status_code != 200:
        print(f"GitHub returned {response.status_code} for {repo}#{args.number}", file=sys.stderr)
        return 1
    pull = response.json()
    repository_id = pull["base"]["repo"]["id"]
    installation = installation_for(repository_id, env["ALLOWED_GITHUB_PAIRS"])
    if installation is None:
        print(f"Add 1:{repository_id} to ALLOWED_GITHUB_PAIRS, then restart the backend.", file=sys.stderr)
        return 1
    with httpx.Client(base_url=args.backend, timeout=15) as client:
        wait_ready(client, timeout=60)
        accepted = send_webhook(client, env["GITHUB_WEBHOOK_SECRET"], event_for(pull, installation))
        if accepted.status_code != 202:
            print(f"Backend returned {accepted.status_code}: {accepted.text[:200]}", file=sys.stderr)
            return 1
        run = wait_finished(client, env["DEV_API_TOKEN"], accepted.json()["runId"], timeout=420)
    risk = run["risk"]
    print(f"{repo}#{args.number} {pull['title']}")
    print(run["status"], f"risk {risk['score']} {risk['level']}" if risk else run.get("errorCode") or "")
    if run.get("warnings"):
        print("Warnings:", ", ".join(run["warnings"]))
    ui = args.ui or os.environ.get("PUBLIC_UI_URL", "http://127.0.0.1:3000")
    print(f"Report: {ui.rstrip('/')}/runs/{run['id']}")
    return 0 if run["status"] in ("COMPLETED", "PARTIAL") else 1


if __name__ == "__main__":
    sys.exit(main())
