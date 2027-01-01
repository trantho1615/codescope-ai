"""HTTP entry point of the isolated test runner (ADR 0009). Reachable only on the internal runner network;
authenticated with RUNNER_TOKEN. It holds no database, broker or GitHub credentials."""

import hmac
import logging
import os
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.runner.docker_api import DockerApi, DockerError
from app.runner.sandbox import SandboxLimits, cleanup_orphans, run
from app.runner.service import BadRequest, Busy, RunnerService, docker_client, split_body

LOG = logging.getLogger("codescope.runner")
MAX_BODY = 20_000_000 + 200_001


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status)


def create_app(
    service: RunnerService,
    token: str,
    *,
    max_body: int = MAX_BODY,
    on_startup: Callable[[], object] | None = None,
) -> FastAPI:
    if len(token) < 16:
        raise ValueError("RUNNER_TOKEN must be at least 16 characters")
    expected = f"Bearer {token}".encode()

    @asynccontextmanager
    async def lifespan(_app):
        if on_startup is not None:
            on_startup()
        yield

    app = FastAPI(title="CodeScope test runner", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "UP"}

    @app.post("/v1/runs")
    async def runs(request: Request):
        given = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(given, expected):
            return _error(401, "UNAUTHORIZED")
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_body:
            return _error(413, "SNAPSHOT_TOO_LARGE")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > max_body:
                return _error(413, "SNAPSHOT_TOO_LARGE")
        try:
            payload, snapshot = split_body(bytes(body))
        except BadRequest:
            return _error(422, "INVALID_REQUEST")
        try:
            result = await run_in_threadpool(service.execute, payload, snapshot)
        except Busy:
            return _error(429, "RUNNER_BUSY")
        except ValueError:
            return _error(422, "INVALID_SNAPSHOT")
        except DockerError as error:
            LOG.warning(
                "sandbox_unavailable correlationId=%s operation=%s", payload["correlationId"], error.operation
            )
            return _error(503, "SANDBOX_UNAVAILABLE")
        statuses = [r["status"] for r in result["results"]]
        LOG.info(
            "tests_executed correlationId=%s tests=%d failed=%d timedOut=%s",
            payload["correlationId"],
            len(statuses),
            sum(s != "PASS" for s in statuses),
            result["timedOut"],
        )
        return result

    return app


def from_env() -> FastAPI:
    env = os.environ.get("CODESCOPE_ENV", "local")
    image = os.environ["RUNNER_SANDBOX_IMAGE"]
    limits = SandboxLimits(
        timeout_s=float(os.environ.get("RUNNER_TIMEOUT_SECONDS", "180")),
    )
    client = docker_client(
        os.environ.get("RUNNER_DOCKER_URL", "http://docker-socket-proxy:2375"), timeout_s=60.0
    )
    api = DockerApi(client)
    service = RunnerService(lambda snapshot, tests: run(api, image, env, snapshot, tests, limits))
    return create_app(service, os.environ["RUNNER_TOKEN"], on_startup=lambda: cleanup_orphans(api, env))


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per Engine API call is noise
    uvicorn.run(
        from_env(),
        host="0.0.0.0",  # noqa: S104 - internal runner network only
        port=int(os.environ.get("RUNNER_PORT", "8090")),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
