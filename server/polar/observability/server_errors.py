"""
Server-error signals for OpenTelemetry backends (FixBugs demo stack).

A request that ends in a 5xx names its failure twice, so traces and logs
can be found by it and joined:

    request span  polar.error = "IntegrityError in polar.subscription.service:update_product"
    log record    "IntegrityError in ...: duplicate key ..."  (same trace_id, span_id)

ServerErrorMiddleware reports unhandled exceptions; the PolarError exception
handler reports handled ones with a 5xx status. The log goes to
`polar.server_errors`, which `polar.observability.otlp` exports as OTel log
records when OTLP export is on. Sentry already captures these exceptions,
so its logging integration ignores this logger.
"""

import logging

from opentelemetry import trace
from sentry_sdk.integrations.logging import ignore_logger
from starlette.types import ASGIApp, Receive, Scope, Send

from polar.observability.http_middleware import describe_exception
from polar.observability.otlp import SERVER_ERROR_LOGGER

ERROR_ATTRIBUTE = "polar.error"
LOGGER_NAME = SERVER_ERROR_LOGGER
SERVER_ERROR_MIN_STATUS = 500

logger = logging.getLogger(LOGGER_NAME)
ignore_logger(LOGGER_NAME)


def report_server_error(name: str, exc: BaseException) -> None:
    """Mark the current request span with `name` and log one error line."""
    span = trace.get_current_span()
    span.set_attribute(ERROR_ATTRIBUTE, name)
    span.record_exception(exc)

    logger.error("%s: %s", name, exc, exc_info=exc)


class ServerErrorMiddleware:
    """Report an unhandled exception inside the request span, then re-raise."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        try:
            await self.app(scope, receive, send)
        except Exception as exc:
            report_server_error(describe_exception(exc), exc)
            raise
