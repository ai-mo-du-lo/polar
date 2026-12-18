"""
OTLP export beside Logfire (FixBugs demo stack).

With OTEL_EXPORTER_OTLP_ENDPOINT set, Logfire adds OTLP exporters for spans,
metrics and log records. This module adds what it does not do:

- explicit-bucket histograms, so Prometheus remote write yields classic
  `_count` and `_bucket` series (Logfire's exponential buckets would become
  native histograms);
- an OTel logging handler on the server-error logger, so its lines reach the
  log backends as log records carrying their trace and span ids.

    logging "polar.server_errors" ──LoggingHandler──► Logfire logger provider ──OTLP──► collector
"""

import logging
import os

import logfire
from opentelemetry._logs import get_logger_provider
from opentelemetry.sdk._logs import LoggingHandler
from opentelemetry.sdk.metrics.view import ExponentialBucketHistogramAggregation

OTLP_ENDPOINT_ENV = "OTEL_EXPORTER_OTLP_ENDPOINT"
# Logger of polar.observability.server_errors; its records are exported.
SERVER_ERROR_LOGGER = "polar.server_errors"


def otlp_export_enabled() -> bool:
    return bool(os.environ.get(OTLP_ENDPOINT_ENV))


def metrics_options() -> logfire.MetricsOptions | None:
    """Logfire's default views minus exponential histograms; None keeps the defaults."""
    if not otlp_export_enabled():
        return None

    views = [
        view
        for view in logfire.MetricsOptions.DEFAULT_VIEWS
        if not isinstance(view._aggregation, ExponentialBucketHistogramAggregation)
    ]
    return logfire.MetricsOptions(views=views)


def log_export_handler() -> logging.Handler:
    """An OTel logging handler on the global (Logfire) logger provider."""
    return LoggingHandler(logger_provider=get_logger_provider())
