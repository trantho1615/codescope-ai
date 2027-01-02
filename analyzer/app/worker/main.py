"""Analysis worker: consumes AnalysisRequestedV2, claims the run, analyzes, posts AnalysisResultV1.

At-least-once: the message is acknowledged only after the backend durably accepted the result (or
reported the run as already finished/superseded). Never logs payloads, tokens or exception text.
"""

import json
import logging
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx
import pika
from jsonschema import ValidationError

from app import tracing
from app.config import Settings
from app.contracts import schemas
from app.execution.client import RunnerClient, SnapshotExecutor
from app.indexing.indexer import IndexerError
from app.indexing.source import FixtureSourceProvider, GitHubTarballProvider, SourceError
from app.llm.providers import provider_from_settings
from app.pipeline import analyze_snapshots, failed_result
from app.worker import metrics

LOG = logging.getLogger("codescope.worker")
QUEUE = "codescope.analysis.requested.v2"
EXCHANGE = "codescope.analysis"
ROUTING_KEY = "requested.v2"
MAX_EVENT_BYTES = 16_384
RETRIES = 3


class PermanentError(RuntimeError):
    """The backend rejected the request in a way retrying cannot fix."""


class Skip(RuntimeError):
    """The run no longer needs work (superseded or already finished)."""


def validate_event(body: bytes) -> dict:
    if len(body) > MAX_EVENT_BYTES:
        raise ValueError("Event exceeds 16 KiB")
    event = json.loads(body)
    schemas.validator(schemas.EVENT).validate(event)
    return event


def declare_topology(channel):
    channel.exchange_declare(EXCHANGE, exchange_type="direct", durable=True)
    channel.exchange_declare("codescope.dlx", exchange_type="direct", durable=True)
    channel.queue_declare("codescope.analysis.dlq", durable=True)
    channel.queue_bind("codescope.analysis.dlq", "codescope.dlx", "failed")
    channel.queue_declare(
        QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": "codescope.dlx",
            "x-dead-letter-routing-key": "failed",
            "x-max-length": 10000,
            "x-overflow": "reject-publish",
        },
    )
    channel.queue_bind(QUEUE, EXCHANGE, ROUTING_KEY)


@dataclass
class Backend:
    client: httpx.Client
    url: str
    token: str
    sleep: Callable[[float], None] = time.sleep

    def post(self, path: str, payload: dict, correlation: str) -> httpx.Response:
        step = path.rsplit("/", 1)[-1]
        with tracing.span(f"backend {step}", kind=tracing.CLIENT):
            return self._post(path, payload, correlation)

    def _post(self, path: str, payload: dict, correlation: str) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "X-Correlation-ID": correlation,
            **tracing.headers(),
        }
        reason = "BACKEND_UNAVAILABLE"
        for attempt in range(RETRIES):
            try:
                response = self.client.post(f"{self.url}{path}", json=payload, headers=headers)
                if response.status_code < 500 and response.status_code != 429:
                    return response
                reason = _error_code(response, reason)
            except httpx.TransportError:
                LOG.warning("backend_unavailable path=%s attempt=%d", path.rsplit("/", 1)[-1], attempt + 1)
            if attempt < RETRIES - 1:
                self.sleep(2**attempt)
        raise PermanentError(reason)

    def start(self, event: dict) -> dict:
        response = self.post(
            f"/internal/v1/analyses/{event['runId']}/start",
            {"schemaVersion": 1, "eventId": event["eventId"]},
            event["correlationId"],
        )
        if response.status_code == 409:
            raise Skip(_error_code(response))
        if response.status_code != 200:
            raise PermanentError(f"START_HTTP_{response.status_code}")
        start = response.json()
        schemas.validator(schemas.START).validate(start)
        return start

    def submit(self, event: dict, result: dict) -> None:
        response = self.post(f"/internal/v1/analyses/{event['runId']}/result", result, event["correlationId"])
        if response.status_code == 409:
            raise Skip(_error_code(response))
        if response.status_code not in (200, 204):
            raise PermanentError(f"RESULT_HTTP_{response.status_code}")


def _error_code(response: httpx.Response, default: str = "CONFLICT") -> str:
    try:
        return str(response.json().get("code", default))[:60]
    except (ValueError, AttributeError):
        return default


def make_source(start: dict, settings: Settings, client: httpx.Client):
    source = start["source"]
    if source["kind"] in ("github", "github-public"):
        return GitHubTarballProvider(
            client,
            source["fullName"],
            source.get("token"),
            max_archive_bytes=settings.limits.archive_max_bytes,
            max_extracted_bytes=settings.limits.extracted_max_bytes,
            excluded_paths=settings.excluded_paths,
        )
    if settings.fixture_manifest is None:
        raise SourceError("FIXTURE_SOURCE_NOT_CONFIGURED")
    return FixtureSourceProvider(settings.fixture_manifest)


def run_analysis(event: dict, start: dict, settings: Settings, client: httpx.Client, provider=None) -> dict:
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=settings.work_dir))
    try:
        source = make_source(start, settings, client)
        with tracing.span("fetch snapshots", source=start["source"]["kind"]):
            merge_base, notes = None, []
            if isinstance(source, GitHubTarballProvider):
                merge_base = source.merge_base(event["baseSha"], event["headSha"])
                if merge_base is None:
                    notes.append("MERGE_BASE_UNAVAILABLE")
            base = source.materialize(merge_base or event["baseSha"], work / "base")
            head = source.materialize(event["headSha"], work / "head")
        executor = None
        if settings.runner.allows(start["source"]):
            runner = RunnerClient(
                client, settings.runner.url, settings.runner.token, settings.runner.timeout_s
            )
            executor = SnapshotExecutor(runner, head, base, event["runId"])
        result = analyze_snapshots(
            base,
            head,
            work,
            event_id=event["eventId"],
            indexer_jar=settings.indexer_jar,
            java=settings.java_bin,
            limits=settings.limits,
            provider=provider,
            test_executor=executor,
            max_tests=settings.runner.max_tests,
        )
        if isinstance(source, GitHubTarballProvider):
            if merge_base is not None:
                result["summary"]["mergeBaseSha"] = merge_base
            # Say so in the report: changes under these folders were not looked at.
            folders = [*settings.excluded_paths, *sorted(source.skipped)[:20]]
            notes += [f"PATH_EXCLUDED:{p}"[:200] for p in folders]
            result["warnings"] = (notes + result["warnings"])[:100]
        return result
    except (SourceError, IndexerError) as error:
        LOG.warning("analysis_failed runId=%s code=%s", event["runId"], error.code)
        return failed_result(event["eventId"], error.code)
    except Exception as error:  # noqa: BLE001 - an escape would redeliver the event and fail again, forever
        LOG.error("analysis_error runId=%s errorType=%s", event["runId"], type(error).__name__)
        return failed_result(event["eventId"], "ANALYSIS_ERROR")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _report_failure(backend: Backend, event: dict, code: str) -> None:
    """A claimed run must not stay RUNNING forever: FAILED is visible and can be retried."""
    try:
        backend.submit(event, failed_result(event["eventId"], code))
    except (Skip, PermanentError):
        LOG.warning("failure_not_recorded runId=%s", event["runId"])


def process(
    body: bytes, backend: Backend, analyze: Callable[[dict, dict], dict], headers: dict | None = None
) -> str:
    """Returns 'ack' or 'dead-letter'. Pure of broker concerns so it is unit-testable."""
    try:
        event = validate_event(body)
    except (ValueError, ValidationError) as error:
        LOG.warning("event_rejected errorType=%s", type(error).__name__)
        metrics.EVENTS.labels("rejected").inc()
        return "dead-letter"
    with tracing.span(
        "process analysis",
        kind=tracing.CONSUMER,
        parent=headers,
        run_id=event["runId"],
        attempt=event["attempt"],
    ) as current:
        return _process(event, backend, analyze, current)


def _process(
    event: dict, backend: Backend, analyze: Callable[[dict, dict], dict], current: tracing.Span
) -> str:
    run, correlation = event["runId"], event["correlationId"]
    try:
        start = backend.start(event)
        LOG.info(
            "analysis_started runId=%s correlationId=%s traceId=%s source=%s",
            run,
            correlation,
            tracing.trace_id(),
            start["source"]["kind"],
        )
        with metrics.DURATION.time():
            result = analyze(event, start)
        backend.submit(event, result)
    except Skip as skip:
        LOG.info("analysis_skipped runId=%s correlationId=%s reason=%s", run, correlation, skip)
        metrics.EVENTS.labels("skipped").inc()
        current.set_attribute("codescope.outcome", "SKIPPED")
        return "ack"
    except (PermanentError, ValidationError, ValueError) as error:
        reason = str(error) if isinstance(error, PermanentError) else type(error).__name__
        LOG.error("analysis_dead_lettered runId=%s correlationId=%s reason=%s", run, correlation, reason)
        current.set_attribute("codescope.outcome", "DEAD_LETTERED")
        tracing.fail(current, reason)
        metrics.EVENTS.labels("dead_lettered").inc()
        if not isinstance(error, PermanentError) or reason.startswith("RESULT_HTTP_"):
            _report_failure(backend, event, "WORKER_CONTRACT_ERROR")
        elif reason != "BACKEND_UNAVAILABLE" and not reason.startswith("START_HTTP_"):
            # The backend answered with its own code after claiming the run, e.g. GITHUB_UNAVAILABLE.
            _report_failure(backend, event, reason)
        return "dead-letter"
    LOG.info("analysis_submitted runId=%s correlationId=%s status=%s", run, correlation, result["status"])
    metrics.EVENTS.labels(result["status"].lower()).inc()
    current.set_attribute("codescope.outcome", result["status"])
    if result["status"] == "FAILED":
        tracing.fail(current, result["errorCode"])
    return "ack"


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs every URL at INFO, and GitHub's redirect to a private tarball has a token in it.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def main():
    configure_logging()
    settings = Settings.from_env()
    traced = tracing.configure()
    metrics.serve(settings.metrics_port)
    provider = provider_from_settings(settings.llm)
    credentials = pika.PlainCredentials(
        os.environ.get("RABBITMQ_USERNAME", "codescope"), os.environ["RABBITMQ_PASSWORD"]
    )
    params = pika.ConnectionParameters(
        host=os.environ.get("RABBITMQ_HOST", "localhost"),
        virtual_host=os.environ.get("RABBITMQ_VHOST", "/"),
        port=int(os.environ.get("RABBITMQ_PORT", "5672")),
        credentials=credentials,
        heartbeat=30,
        blocked_connection_timeout=10,
        socket_timeout=5,
    )
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")
    with pika.Connection(params) as connection, httpx.Client(timeout=30, follow_redirects=False) as client:
        backend = Backend(client, settings.backend_url, settings.worker_token)
        channel = connection.channel()
        declare_topology(channel)
        channel.basic_qos(prefetch_count=1)
        failed = threading.Event()

        def work(tag, body, headers):
            metrics.IN_PROGRESS.inc()
            try:
                outcome = process(
                    body,
                    backend,
                    lambda event, start: run_analysis(event, start, settings, client, provider),
                    headers,
                )
                if outcome == "ack":
                    channel.basic_ack(delivery_tag=tag)
                else:
                    channel.basic_nack(delivery_tag=tag, requeue=False)
            except Exception as error:  # noqa: BLE001 - last-resort guard; message is redelivered
                LOG.error("consumer_failed errorType=%s", type(error).__name__)
                failed.set()
            finally:
                metrics.IN_PROGRESS.dec()

        def consume(ch, method, props, body):
            # Runs on the IOLoop thread: hand off so heartbeats keep flowing during analysis.
            executor.submit(work, method.delivery_tag, body, props.headers)

        channel.basic_consume(QUEUE, on_message_callback=consume, auto_ack=False)
        metrics.READY.set(1)
        LOG.info(
            "worker_ready queue=%s llm=%s runner=%s tracing=%s",
            QUEUE,
            settings.llm.provider,
            settings.runner.enabled,
            traced,
        )
        while connection.is_open and channel.is_open and not failed.is_set():
            time.sleep(1)
        metrics.READY.set(0)
        raise RuntimeError("Broker connection closed or consumer failed; restart for redelivery")


if __name__ == "__main__":
    main()
