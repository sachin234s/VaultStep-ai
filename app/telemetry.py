from __future__ import annotations

import contextlib
import contextvars
import importlib.util
import json
import logging
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from .config import (
    IS_VERCEL,
    LOG_FORMAT,
    LOG_LEVEL,
    OTEL_ENABLED,
    OTEL_ENDPOINT,
    OTEL_SERVICE_NAME,
)

# W3C Trace Context contextvars so every structured log line correlates automatically.
_trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("vaultstep_trace_id", default="-")
_span_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("vaultstep_span_id", default="-")
_quiet_var: contextvars.ContextVar[bool] = contextvars.ContextVar("vaultstep_quiet_logging", default=False)

_TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$")
_VALID_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_ROOT_LOGGER_NAME = "vaultstep"

_otel_tracer_cache: Any = None
_otel_init_attempted = False
_logging_configured = False


def normalize_log_level(level: str | None) -> str:
    candidate = (level or LOG_LEVEL or "INFO").strip().upper()
    return candidate if candidate in _VALID_LEVELS else "INFO"


def parse_traceparent(header_val: str | None) -> tuple[str, str | None]:
    """Parse W3C `traceparent` header or generate a fresh trace_id.

    Returns (trace_id_32hex, parent_span_id_16hex_or_None).
    """
    raw = (header_val or "").strip().lower()
    m = _TRACEPARENT_RE.match(raw)
    if m:
        trace_id, parent_span_id = m.group(1), m.group(2)
        if trace_id != "0" * 32 and parent_span_id != "0" * 16:
            return trace_id, parent_span_id
    return secrets.token_hex(16), None


def format_traceparent(trace_id: str, span_id: str) -> str:
    return f"00-{trace_id}-{span_id}-01"


def current_trace_context() -> tuple[str, str]:
    return _trace_id_var.get(), _span_id_var.get()


def is_otel_sdk_installed() -> bool:
    return importlib.util.find_spec("opentelemetry") is not None


def _get_optional_otel_tracer() -> Any:
    """Lazily load optional OpenTelemetry SDK tracer when explicitly enabled and installed."""
    global _otel_tracer_cache, _otel_init_attempted
    if not (OTEL_ENABLED or os.environ.get("VAULTSTEP_OTEL_ENABLED", "").strip().lower() in {"1", "true", "yes"}):
        return None
    if _otel_init_attempted:
        return _otel_tracer_cache
    _otel_init_attempted = True
    try:
        from opentelemetry import trace  # type: ignore[import-not-found]
        from opentelemetry.sdk.resources import Resource  # type: ignore[import-not-found]
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-not-found]

        provider = TracerProvider(resource=Resource.create({"service.name": OTEL_SERVICE_NAME}))
        endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", OTEL_ENDPOINT).strip()
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (  # type: ignore[import-not-found]
                    OTLPSpanExporter,
                )
                from opentelemetry.sdk.trace.export import BatchSpanProcessor  # type: ignore[import-not-found]

                # Let OTLPSpanExporter natively pick up OTEL_EXPORTER_OTLP_HEADERS / auth headers too
                exporter_endpoint = endpoint if endpoint.rstrip("/").endswith("/v1/traces") else f"{endpoint.rstrip('/')}/v1/traces"
                provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=exporter_endpoint)))
            except Exception:
                pass
        trace.set_tracer_provider(provider)
        _otel_tracer_cache = trace.get_tracer(OTEL_SERVICE_NAME)
    except Exception:
        _otel_tracer_cache = None
    return _otel_tracer_cache


class _TraceContextFilter(logging.Filter):
    """Injects active trace_id and span_id into every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        trace_id, span_id = current_trace_context()
        if not hasattr(record, "trace_id"):
            record.trace_id = trace_id
        if not hasattr(record, "span_id"):
            record.span_id = span_id
        return True


class _QuietHandlerFilter(logging.Filter):
    """Suppresses stderr emission when quiet test server mode is enabled."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not _quiet_var.get()


_IST_TZ = timezone(timedelta(hours=5, minutes=30))


class _JsonLogFormatter(logging.Formatter):
    """Single-line JSON log formatter ideal for Vercel Logs, CERT-In IST + UTC alignment, and log drains."""

    def format(self, record: logging.LogRecord) -> str:
        now_utc = datetime.now(timezone.utc)
        payload: dict[str, Any] = {
            "ts": now_utc.isoformat(timespec="milliseconds"),
            "ts_ist": now_utc.astimezone(_IST_TZ).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": getattr(record, "trace_id", "-"),
            "span_id": getattr(record, "span_id", "-"),
        }
        for extra_key in ("method", "path", "status", "duration_ms", "storage", "event"):
            val = getattr(record, extra_key, None)
            if val is not None:
                payload[extra_key] = val
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=True)


class _TextLogFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s [%(levelname)s] %(name)s [trace=%(trace_id)s span=%(span_id)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )


def configure_logging(level: str | None = None, fmt: str | None = None) -> logging.Logger:
    """Configure the root `vaultstep` logger cleanly without duplicating handlers."""
    global _logging_configured
    resolved_level = normalize_log_level(level or os.environ.get("VAULTSTEP_LOG_LEVEL", LOG_LEVEL))
    resolved_fmt = (fmt or os.environ.get("VAULTSTEP_LOG_FORMAT", LOG_FORMAT) or "text").strip().lower()
    if resolved_fmt not in {"json", "text"}:
        resolved_fmt = "json" if IS_VERCEL else "text"

    logger = logging.getLogger(_ROOT_LOGGER_NAME)
    logger.setLevel(getattr(logging, resolved_level, logging.INFO))
    logger.propagate = False

    if not any(isinstance(f, _TraceContextFilter) for f in logger.filters):
        logger.addFilter(_TraceContextFilter())

    # Replace existing VaultStep stream handlers so level/format reloads apply deterministically.
    for existing in list(logger.handlers):
        if getattr(existing, "_vaultstep_managed", False):
            logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stderr)
    handler._vaultstep_managed = True  # type: ignore[attr-defined]
    handler.addFilter(_TraceContextFilter())
    handler.addFilter(_QuietHandlerFilter())
    handler.setFormatter(_JsonLogFormatter() if resolved_fmt == "json" else _TextLogFormatter())
    logger.addHandler(handler)
    _logging_configured = True
    return logger


def get_logger(name: str) -> logging.Logger:
    if not _logging_configured:
        configure_logging()
    short = name.removeprefix("app.")
    child = logging.getLogger(f"{_ROOT_LOGGER_NAME}.{short}")
    if not any(isinstance(f, _TraceContextFilter) for f in child.filters):
        child.addFilter(_TraceContextFilter())
    return child


@contextlib.contextmanager
def quiet_logs(enabled: bool = True) -> Iterator[None]:
    """Suppress stderr stream output during quiet unit tests while keeping assertLogs working."""
    tok = _quiet_var.set(enabled)
    try:
        yield
    finally:
        _quiet_var.reset(tok)


@contextlib.contextmanager
def start_span(
    name: str,
    attributes: dict[str, Any] | None = None,
    trace_id: str | None = None,
    parent_span_id: str | None = None,
) -> Iterator[dict[str, str]]:
    """Lightweight W3C span context manager with DEBUG timing logs + optional OTel SDK export."""
    active_trace = trace_id or _trace_id_var.get()
    if not active_trace or active_trace == "-":
        active_trace = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    tok_trace = _trace_id_var.set(active_trace)
    tok_span = _span_id_var.set(span_id)
    started = time.perf_counter()
    span_logger = get_logger("telemetry")

    otel_tracer = _get_optional_otel_tracer()
    otel_cm = (
        otel_tracer.start_as_current_span(name, attributes=attributes or {})
        if otel_tracer is not None
        else contextlib.nullcontext()
    )

    try:
        with otel_cm:
            yield {
                "trace_id": active_trace,
                "span_id": span_id,
                "parent_span_id": parent_span_id or "",
                "traceparent": format_traceparent(active_trace, span_id),
            }
    finally:
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if span_logger.isEnabledFor(logging.DEBUG):
            attr_summary = " ".join(f"{k}={v}" for k, v in (attributes or {}).items())
            span_logger.debug(
                "span=%s duration_ms=%.2f %s",
                name,
                duration_ms,
                attr_summary,
                extra={"duration_ms": duration_ms, "event": f"span.{name}"},
            )
        _trace_id_var.reset(tok_trace)
        _span_id_var.reset(tok_span)


def otel_status() -> dict[str, Any]:
    """Safe, non-secret telemetry capability summary for `/api/health`."""
    level = normalize_log_level(os.environ.get("VAULTSTEP_LOG_LEVEL", LOG_LEVEL))
    fmt = (os.environ.get("VAULTSTEP_LOG_FORMAT", LOG_FORMAT) or "text").strip().lower()
    otel_flag = os.environ.get("VAULTSTEP_OTEL_ENABLED", "").strip().lower()
    enabled = (otel_flag in {"1", "true", "yes"}) if otel_flag else OTEL_ENABLED
    sdk_installed = is_otel_sdk_installed()
    return {
        "log_level": level,
        "log_format": fmt if fmt in {"json", "text"} else "text",
        "w3c_trace_context": True,
        "otel_sdk_installed": sdk_installed,
        "otel_enabled": bool(enabled and sdk_installed),
    }
