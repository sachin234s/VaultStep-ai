"""Vercel Serverless WSGI entrypoint adapting VaultStepHandler without duplicating routes or security checks."""

from __future__ import annotations

import io
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import DB_PATH  # noqa: E402
from app.db import init_db, is_turso_active  # noqa: E402
from app.security import SlidingWindowRateLimiter  # noqa: E402
from app.server import MAX_EQUITY_BODY_BYTES, MAX_JSON_BODY_BYTES, VaultStepHandler  # noqa: E402
from app.telemetry import configure_logging, get_logger, otel_status  # noqa: E402

_INIT_LOCK = threading.Lock()
_SERVER_SINGLETON: SimpleNamespace | None = None
_DB_INIT_DONE = False
_DB_INIT_ERROR: str | None = None
_LOG = get_logger("vercel")


def _ensure_db_ready(db_path: Path) -> None:
    global _DB_INIT_DONE, _DB_INIT_ERROR
    if not _DB_INIT_DONE or db_path != DB_PATH:
        with _INIT_LOCK:
            if not _DB_INIT_DONE or db_path != DB_PATH:
                try:
                    init_db(db_path)
                    _DB_INIT_DONE = True
                    _DB_INIT_ERROR = None
                except Exception as exc:
                    _DB_INIT_ERROR = type(exc).__name__
                    _LOG.exception(
                        "Vercel DB initialization failed (%s)",
                        _DB_INIT_ERROR,
                        extra={"event": "vercel.db_init_error"},
                    )
                    raise


def _get_server_state() -> SimpleNamespace:
    global _SERVER_SINGLETON
    if _SERVER_SINGLETON is None:
        with _INIT_LOCK:
            if _SERVER_SINGLETON is None:
                configure_logging()
                _SERVER_SINGLETON = SimpleNamespace(
                    db_path=DB_PATH,
                    rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
                    auth_rate_limiter=SlidingWindowRateLimiter(max_requests=8, window_seconds=60),
                    admin_rate_limiter=SlidingWindowRateLimiter(max_requests=30, window_seconds=60),
                    # App logs (JSON, no personal data) must reach Vercel so production errors can be diagnosed.
                    quiet=False,
                    lazy_db_init=True,
                    ensure_db_ready=_ensure_db_ready,
                )
                status = otel_status()
                _LOG.info(
                    "Vercel WSGI cold-start complete (storage=%s, log_level=%s, log_format=%s, otel_enabled=%s)",
                    "turso" if is_turso_active(DB_PATH) else "sqlite",
                    status["log_level"],
                    status["log_format"],
                    status["otel_enabled"],
                    extra={"event": "vercel.cold_start"},
                )
    return _SERVER_SINGLETON


class _WSGIHandler(VaultStepHandler):
    """Execute VaultStepHandler over in-memory buffers for WSGI / serverless runtimes."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - BaseHTTPRequestHandler signature
        """Vercel already records each request; skip the duplicate access line."""

    def __init__(self, raw_request: bytes, client_ip: str, server_obj: SimpleNamespace) -> None:
        self.rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()
        self.client_address = (client_ip, 0)
        self.server = server_obj
        self.request_version = "HTTP/1.1"
        self.close_connection = True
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
    status = str(status_parts[1]) if len(status_parts) > 1 else "200 OK"
    headers: list[tuple[str, str]] = []
    for raw_line in header_bytes.split(b"\r\n"):
        if b":" not in raw_line:
            continue
        k_b, v_b = raw_line.split(b":", 1)
        k = k_b.decode("latin-1").strip()
        v = v_b.decode("latin-1").strip()
        if k.lower() in ("transfer-encoding", "connection"):
            continue
        headers.append((k, v))
    return status, headers, body


def _clean_http_token(val: Any) -> str:
    """Strip CR, LF, and NUL bytes to neutralize HTTP request-line / header smuggling."""
    return str(val or "").replace("\r", "").replace("\n", "").replace("\x00", "")


def _wsgi_to_raw_request(environ: dict[str, Any]) -> bytes:
    raw_method = _clean_http_token(environ.get("REQUEST_METHOD", "GET")).upper()
    method = raw_method if raw_method in ("GET", "POST", "HEAD", "PUT", "PATCH", "DELETE", "OPTIONS") else "GET"
    path = _clean_http_token(environ.get("PATH_INFO", "/") or "/")
    query = _clean_http_token(environ.get("QUERY_STRING", ""))

    # Extract explicit rewritten path injected by vercel.json (`__vs_route=/$1`)
    if "__vs_route=" in query:
        q_dict = parse_qs(query, keep_blank_values=True)
        route_vals = q_dict.pop("__vs_route", None)
        if route_vals:
            raw_route = _clean_http_token(route_vals[-1])
            path = "/" + raw_route.lstrip("/")
        query = urlencode(q_dict, doseq=True)
    elif path == "/api/index.py":
        orig = _clean_http_token(environ.get("RAW_URI") or environ.get("REQUEST_URI") or "/").strip()
        if "?" in orig:
            orig_path, orig_q = orig.split("?", 1)
            path = orig_path or "/"
            if not query:
                query = orig_q
        else:
            path = orig or "/"
    # Prevent whitespace inside request-target path from splitting the HTTP request line
    path = path.split()[0] if path.split() else "/"
    target = f"{path}?{query}" if query else path

    body = b""
    max_body = MAX_EQUITY_BODY_BYTES if path == "/api/equity/upload" else MAX_JSON_BODY_BYTES
    if method in ("POST", "PUT", "PATCH"):
        raw_cl = environ.get("CONTENT_LENGTH") or environ.get("HTTP_CONTENT_LENGTH") or ""
        stream = environ.get("wsgi.input")
        if stream is not None:
            try:
                length = int(raw_cl) if str(raw_cl).strip() else -1
            except (TypeError, ValueError):
                length = -1
            if length > 0:
                body = stream.read(min(length, max_body + 2048))
            elif length < 0:
                # HTTP/2 / chunked WSGI adapters omit CONTENT_LENGTH; read bounded stream directly
                body = stream.read(max_body + 2048)

    lines = [f"{method} {target} HTTP/1.1"]
    host = _clean_http_token(environ.get("HTTP_HOST") or environ.get("SERVER_NAME") or "localhost")
    lines.append(f"Host: {host}")
    ctype = _clean_http_token(environ.get("CONTENT_TYPE") or environ.get("HTTP_CONTENT_TYPE"))
    if ctype:
        lines.append(f"Content-Type: {ctype}")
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
        val = _clean_http_token(environ.get(env_key))
        if val:
            lines.append(f"{hdr_name}: {val}")

    header_blob = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
    return header_blob + body


def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """Standard WSGI callable exposed for Vercel Python runtime (`api/index.py`)."""
    try:
        server_state = _get_server_state()
        raw_req = _wsgi_to_raw_request(environ)
        client_ip = str(environ.get("REMOTE_ADDR") or "127.0.0.1")
        handler = _WSGIHandler(raw_req, client_ip, server_state)
        status, headers, body = _parse_http_response(handler.wfile.getvalue())
        if _DB_INIT_ERROR and environ.get("PATH_INFO") == "/api/health" and body:
            try:
                health = json.loads(body.decode("utf-8"))
                health["storage_error"] = _DB_INIT_ERROR
                body = json.dumps(health).encode("utf-8")
                headers = [(k, str(len(body)) if k.lower() == "content-length" else v) for k, v in headers]
            except Exception:
                pass
        start_response(status, headers)
        if str(environ.get("REQUEST_METHOD", "GET")).upper() == "HEAD":
            return [b""]
        return [body]
    except Exception as exc:
        _LOG.exception("Unhandled Vercel WSGI error (%s)", type(exc).__name__, extra={"event": "vercel.wsgi_error"})
        err_body = json.dumps({"error": "Internal server error.", "error_type": type(exc).__name__}).encode("utf-8")
        start_response(
            "500 Internal Server Error",
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", str(len(err_body))),
                ("Cache-Control", "no-store"),
            ],
        )
        return [err_body]


application = app
