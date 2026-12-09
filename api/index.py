"""Vercel Serverless WSGI entrypoint adapting VaultStepHandler without duplicating routes or security checks."""

from __future__ import annotations

import io
import sys
import threading
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import DB_PATH  # noqa: E402
from app.db import init_db, is_turso_active  # noqa: E402
from app.rates_policy import seed_rates_if_empty  # noqa: E402
from app.security import SlidingWindowRateLimiter  # noqa: E402
from app.server import MAX_JSON_BODY_BYTES, VaultStepHandler  # noqa: E402
from app.telemetry import configure_logging, get_logger, otel_status  # noqa: E402

_INIT_LOCK = threading.Lock()
_SERVER_SINGLETON: SimpleNamespace | None = None
_LOG = get_logger("vercel")


def _get_server_state() -> SimpleNamespace:
    global _SERVER_SINGLETON
    if _SERVER_SINGLETON is None:
        with _INIT_LOCK:
            if _SERVER_SINGLETON is None:
                configure_logging()
                init_db(DB_PATH)
                seed_rates_if_empty(DB_PATH)
                status = otel_status()
                _LOG.info(
                    "Vercel WSGI cold-start complete (storage=%s, log_level=%s, log_format=%s, otel_enabled=%s)",
                    "turso" if is_turso_active(DB_PATH) else "sqlite",
                    status["log_level"],
                    status["log_format"],
                    status["otel_enabled"],
                    extra={"event": "vercel.cold_start"},
                )
                _SERVER_SINGLETON = SimpleNamespace(
                    db_path=DB_PATH,
                    rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
                    auth_rate_limiter=SlidingWindowRateLimiter(max_requests=8, window_seconds=60),
                    admin_rate_limiter=SlidingWindowRateLimiter(max_requests=30, window_seconds=60),
                    quiet=True,
                )
    return _SERVER_SINGLETON


class _WSGIHandler(VaultStepHandler):
    """Execute VaultStepHandler over in-memory buffers for WSGI / serverless runtimes."""

    def __init__(self, raw_request: bytes, client_ip: str, server_obj: SimpleNamespace) -> None:
        self.rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()
        self.client_address = (client_ip, 0)
        self.server = server_obj
        self.raw_requestline = self.rfile.readline()
        self.error_code = self.error_message = None
        if not self.parse_request():
            return
        if self.command == "HEAD":
            self.do_GET()
        elif self.command == "POST":
            self.do_POST()
        else:
            self.do_GET()


def _parse_http_response(raw: bytes) -> tuple[str, list[tuple[str, str]], bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    status_line_bytes, _, header_bytes = head.partition(b"\r\n")
    status_parts = status_line_bytes.decode("latin-1").split(" ", 1)
    status = status_parts[1] if len(status_parts) > 1 else "200 OK"
    parsed = BytesParser(policy=email_policy).parsebytes(header_bytes + b"\r\n\r\n")
    headers: list[tuple[str, str]] = []
    for k, v in parsed.items():
        if k.lower() in ("transfer-encoding", "connection"):
            continue
        headers.append((k, v))
    return status, headers, body


def _wsgi_to_raw_request(environ: dict[str, Any]) -> bytes:
    method = str(environ.get("REQUEST_METHOD", "GET")).upper()
    path = environ.get("PATH_INFO", "/") or "/"
    query = environ.get("QUERY_STRING", "")
    # If Vercel internal rewrite sets PATH_INFO to /api/index.py, recover original URI cleanly
    if path == "/api/index.py":
        orig = str(environ.get("RAW_URI") or environ.get("REQUEST_URI") or "/").strip()
        if "?" in orig:
            orig_path, orig_q = orig.split("?", 1)
            path = orig_path or "/"
            if not query:
                query = orig_q
        else:
            path = orig or "/"
    target = f"{path}?{query}" if query else path

    body = b""
    if method in ("POST", "PUT", "PATCH"):
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > 0:
            body = environ["wsgi.input"].read(min(length, MAX_JSON_BODY_BYTES + 2048))

    lines = [f"{method} {target} HTTP/1.1"]
    host = environ.get("HTTP_HOST") or environ.get("SERVER_NAME") or "localhost"
    lines.append(f"Host: {host}")
    if environ.get("CONTENT_TYPE"):
        lines.append(f"Content-Type: {environ['CONTENT_TYPE']}")
    if body:
        lines.append(f"Content-Length: {len(body)}")
    elif method == "POST":
        lines.append("Content-Length: 0")

    for env_key, hdr_name in (
        ("HTTP_COOKIE", "Cookie"),
        ("HTTP_X_CSRF_TOKEN", "X-CSRF-Token"),
        ("HTTP_ORIGIN", "Origin"),
        ("HTTP_SEC_FETCH_SITE", "Sec-Fetch-Site"),
        ("HTTP_X_FORWARDED_HOST", "X-Forwarded-Host"),
        ("HTTP_X_FORWARDED_FOR", "X-Forwarded-For"),
        ("HTTP_X_REAL_IP", "X-Real-IP"),
        ("HTTP_X_FORWARDED_PROTO", "X-Forwarded-Proto"),
        ("HTTP_TRACEPARENT", "Traceparent"),
        ("HTTP_USER_AGENT", "User-Agent"),
        ("HTTP_ACCEPT", "Accept"),
    ):
        val = environ.get(env_key)
        if val:
            lines.append(f"{hdr_name}: {val}")

    header_blob = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
    return header_blob + body


def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """Standard WSGI callable exposed for Vercel Python runtime (`api/index.py`)."""
    server_state = _get_server_state()
    raw_req = _wsgi_to_raw_request(environ)
    client_ip = str(environ.get("REMOTE_ADDR") or "127.0.0.1")
    handler = _WSGIHandler(raw_req, client_ip, server_state)
    status, headers, body = _parse_http_response(handler.wfile.getvalue())
    start_response(status, headers)
    if str(environ.get("REQUEST_METHOD", "GET")).upper() == "HEAD":
        return [b""]
    return [body]


application = app
