"""Tests for the server-error signals the FixBugs demo stack exports over OTLP.

A 5xx request names its failure twice: on its request span (`polar.error`)
and in one error log line on `polar.server_errors`.
"""

import asyncio
import logging
from collections.abc import Iterator
from typing import Any, cast

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from starlette.types import Receive, Scope, Send

from polar.observability.server_errors import (
    ERROR_ATTRIBUTE,
    LOGGER_NAME,
    ServerErrorMiddleware,
    report_server_error,
)


@pytest.fixture
def spans() -> Iterator[tuple[trace.Tracer, InMemorySpanExporter]]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    yield provider.get_tracer(__name__), exporter
    provider.shutdown()


def _raise_outside_polar() -> None:
    raise AttributeError("'dict' object has no attribute 'to_dict'")


async def _noop_send(message: dict[str, Any]) -> None:
    pass


def test_report_marks_the_span_and_logs_one_error(
    spans: tuple[trace.Tracer, InMemorySpanExporter],
    caplog: pytest.LogCaptureFixture,
) -> None:
    tracer, exporter = spans
    error = RuntimeError("No pending billing entries found")

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with tracer.start_as_current_span("PATCH /v1/subscriptions/{id}"):
            report_server_error("NoPendingBillingEntries", error)

    (span,) = exporter.get_finished_spans()
    assert span.attributes is not None
    assert span.attributes[ERROR_ATTRIBUTE] == "NoPendingBillingEntries"
    assert [e.name for e in span.events] == ["exception"]

    (record,) = [r for r in caplog.records if r.name == LOGGER_NAME]
    assert record.levelno == logging.ERROR
    assert record.getMessage() == (
        "NoPendingBillingEntries: No pending billing entries found"
    )
    assert record.exc_info is not None
    assert record.exc_info[1] is error


def test_middleware_reports_an_unhandled_exception_and_reraises(
    spans: tuple[trace.Tracer, InMemorySpanExporter],
    caplog: pytest.LogCaptureFixture,
) -> None:
    tracer, exporter = spans

    async def failing_app(scope: Scope, receive: Receive, send: Send) -> None:
        _raise_outside_polar()

    middleware = ServerErrorMiddleware(failing_app)
    scope = cast(Scope, {"type": "http", "method": "PATCH", "path": "/v1/x"})

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with tracer.start_as_current_span("PATCH /v1/customers/{id}"):
            with pytest.raises(AttributeError):
                asyncio.run(
                    middleware(scope, cast(Receive, None), cast(Send, _noop_send))
                )

    (span,) = exporter.get_finished_spans()
    assert span.attributes is not None
    # Named as on the metric label; no polar frame raised it, so the type
    # alone (the middleware's own frame does not count as the site).
    assert span.attributes[ERROR_ATTRIBUTE] == "AttributeError"
    (record,) = [r for r in caplog.records if r.name == LOGGER_NAME]
    assert "'dict' object has no attribute 'to_dict'" in record.getMessage()


def test_middleware_passes_a_successful_request_through(
    caplog: pytest.LogCaptureFixture,
) -> None:
    called = False

    async def ok_app(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal called
        called = True

    middleware = ServerErrorMiddleware(ok_app)
    scope = cast(Scope, {"type": "http", "method": "GET", "path": "/v1/x"})

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        asyncio.run(middleware(scope, cast(Receive, None), cast(Send, _noop_send)))

    assert called
    assert [r for r in caplog.records if r.name == LOGGER_NAME] == []


def test_middleware_passes_non_http_scopes_through() -> None:
    called = False

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal called
        called = True

    asyncio.run(
        ServerErrorMiddleware(app)(
            cast(Scope, {"type": "lifespan"}), cast(Receive, None), cast(Send, None)
        )
    )

    assert called


def _request() -> Any:
    from starlette.requests import Request

    return Request(cast(Scope, {"type": "http", "method": "PATCH", "headers": []}))


def test_handled_5xx_polar_error_is_reported(
    spans: tuple[trace.Tracer, InMemorySpanExporter],
    caplog: pytest.LogCaptureFixture,
) -> None:
    from polar.exception_handlers import polar_exception_handler
    from polar.exceptions import PolarError

    class NoPendingBillingEntries(PolarError):
        pass

    tracer, exporter = spans
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with tracer.start_as_current_span("PATCH /v1/subscriptions/{id}"):
            response = asyncio.run(
                polar_exception_handler(
                    _request(), NoPendingBillingEntries("No pending billing entries")
                )
            )

    assert response is not None
    assert response.status_code == 500
    (span,) = exporter.get_finished_spans()
    assert span.attributes is not None
    assert span.attributes[ERROR_ATTRIBUTE] == "NoPendingBillingEntries"
    (record,) = [r for r in caplog.records if r.name == LOGGER_NAME]
    assert record.getMessage() == "NoPendingBillingEntries: No pending billing entries"


def test_handled_4xx_polar_error_is_not_reported(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from polar.exception_handlers import polar_exception_handler
    from polar.exceptions import PolarError

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        response = asyncio.run(
            polar_exception_handler(_request(), PolarError("Not found", 404))
        )

    assert response is not None
    assert response.status_code == 404
    assert [r for r in caplog.records if r.name == LOGGER_NAME] == []
