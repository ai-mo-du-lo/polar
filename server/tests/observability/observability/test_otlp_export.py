"""Tests for OTLP export beside Logfire (FixBugs demo stack)."""

import logging

import pytest
from opentelemetry.sdk._logs import LoggingHandler
from opentelemetry.sdk.metrics.view import ExponentialBucketHistogramAggregation

from polar.logging import Development
from polar.observability.otlp import (
    OTLP_ENDPOINT_ENV,
    metrics_options,
    otlp_export_enabled,
)
from polar.observability.server_errors import LOGGER_NAME

COLLECTOR = "http://otel-collector:4318"


@pytest.fixture
def restore_logging() -> None:
    yield
    Development.configure_stdlib(logfire=False)


def test_export_follows_the_otlp_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(OTLP_ENDPOINT_ENV, raising=False)
    assert otlp_export_enabled() is False

    monkeypatch.setenv(OTLP_ENDPOINT_ENV, COLLECTOR)
    assert otlp_export_enabled() is True


def test_metrics_keep_logfire_defaults_without_export(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(OTLP_ENDPOINT_ENV, raising=False)
    assert metrics_options() is None


def test_exported_histograms_use_explicit_buckets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Remote write turns explicit buckets into classic _count/_bucket series.
    monkeypatch.setenv(OTLP_ENDPOINT_ENV, COLLECTOR)
    options = metrics_options()

    assert options is not None
    assert options.views
    assert not any(
        isinstance(view._aggregation, ExponentialBucketHistogramAggregation)
        for view in options.views
    )


def test_logging_config_keeps_the_server_error_logger_enabled(
    monkeypatch: pytest.MonkeyPatch, restore_logging: None
) -> None:
    # Created at import, before dictConfig, which disables unlisted loggers.
    monkeypatch.delenv(OTLP_ENDPOINT_ENV, raising=False)
    logger = logging.getLogger(LOGGER_NAME)

    Development.configure_stdlib(logfire=False)

    assert logger.disabled is False
    assert logger.propagate is True
    assert not any(isinstance(h, LoggingHandler) for h in logger.handlers)


def test_logging_config_exports_server_errors_when_otlp_is_on(
    monkeypatch: pytest.MonkeyPatch, restore_logging: None
) -> None:
    monkeypatch.setenv(OTLP_ENDPOINT_ENV, COLLECTOR)

    Development.configure_stdlib(logfire=False)

    handlers = logging.getLogger(LOGGER_NAME).handlers
    assert [type(h) for h in handlers] == [LoggingHandler]
    assert handlers[0].level == logging.ERROR
