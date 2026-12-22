"""Unit & integration tests for structured logging, W3C tracing, and OpenTelemetry status."""

from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import unittest
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.db import init_db
from app.rates_policy import seed_rates_if_empty
from app.security import SlidingWindowRateLimiter
from app.server import VaultStepHandler
from app.telemetry import (
    _JsonLogFormatter,
    configure_logging,
    get_logger,
    otel_status,
    parse_traceparent,
    start_span,
)


class _TelemetryHandler(VaultStepHandler):
    def __init__(self, raw_request: bytes, server_obj: SimpleNamespace) -> None:
        self.rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()
        self.raw_requestline = self.rfile.readline()
        self.error_code = None
        self.error_message = None
        self.client_address = ("127.0.0.1", 50001)
        self.server = server_obj
        self.request_version = "HTTP/1.1"
        self.close_connection = True
        self.parse_request()
        if self.command == "GET":
            self.do_GET()
        elif self.command == "POST":
            self.do_POST()


def _parse_resp(raw: bytes) -> tuple[int, dict[str, str], bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", errors="replace").split("\r\n")
    status = int(lines[0].split(" ", 2)[1])
    msg = BytesParser(policy=email_policy).parsebytes(("\r\n".join(lines[1:]) + "\r\n\r\n").encode("latin-1"))
    headers = {k.lower(): v for k, v in msg.items()}
    return status, headers, body


class TelemetryTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "telemetry.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        self.server = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
            auth_rate_limiter=SlidingWindowRateLimiter(max_requests=8, window_seconds=60),
            quiet=True,
        )

    def tearDown(self) -> None:
        configure_logging(level="INFO", fmt="text")
        self.tmp.cleanup()

    def test_parse_traceparent_valid_and_invalid(self) -> None:
        valid = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        tid, psid = parse_traceparent(valid)
        self.assertEqual(tid, "4bf92f3577b34da6a3ce929d0e0e4736")
        self.assertEqual(psid, "00f067aa0ba902b7")

        # All-zero or malformed traceparent falls back cleanly to a fresh trace_id
        for bad in ("", "invalid", "00-" + ("0" * 32) + "-" + ("0" * 16) + "-01"):
            gen_tid, gen_psid = parse_traceparent(bad)
            self.assertEqual(len(gen_tid), 32)
            self.assertIsNone(gen_psid)

    def test_configure_logging_levels_and_json_format(self) -> None:
        logger = configure_logging(level="DEBUG", fmt="json")
        self.assertEqual(logger.level, logging.DEBUG)

        configure_logging(level="WARNING", fmt="json")
        self.assertEqual(logger.level, logging.WARNING)

        configure_logging(level="NOT_A_LEVEL", fmt="text")
        self.assertEqual(logger.level, logging.INFO)

        configure_logging(level="DEBUG", fmt="json")
        mod_log = get_logger("unit")
        with self.assertLogs("vaultstep", level="DEBUG") as cm:
            with start_span("unit.span", {"step": 1}, trace_id="a" * 32):
                mod_log.info("Structured ping", extra={"event": "unit.ping", "status": 200})
        rec = cm.records[-2]
        self.assertEqual(getattr(rec, "trace_id", None), "a" * 32)
        self.assertEqual(len(getattr(rec, "span_id", "")), 16)
        rendered = _JsonLogFormatter().format(rec)
        parsed = json.loads(rendered)
        self.assertEqual(parsed["level"], "INFO")
        self.assertEqual(parsed["trace_id"], "a" * 32)
        self.assertEqual(parsed["event"], "unit.ping")
        self.assertEqual(parsed["status"], 200)
        self.assertIn("span=unit.span duration_ms=", cm.output[-1])

    def test_health_endpoint_exposes_telemetry_and_propagates_traceparent(self) -> None:
        configure_logging(level="DEBUG", fmt="text")
        incoming_tid = "11223344556677889900aabbccddeeff"
        req = (
            b"GET /api/health HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            + f"traceparent: 00-{incoming_tid}-1234567890abcdef-01\r\n\r\n".encode("ascii")
        )
        with self.assertLogs("vaultstep", level="DEBUG") as cm:
            handler = _TelemetryHandler(req, self.server)
        status, headers, body = _parse_resp(handler.wfile.getvalue())
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("x-trace-id"), incoming_tid)
        self.assertTrue((headers.get("traceparent") or "").startswith(f"00-{incoming_tid}-"))

        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["telemetry"]["w3c_trace_context"])
        self.assertIn(payload["telemetry"]["log_level"], {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})

        joined = "\n".join(cm.output)
        self.assertIn("HTTP GET /api/health -> 200", joined)
        self.assertIn("span=http.request duration_ms=", joined)

    def test_csrf_and_rate_limit_log_warnings(self) -> None:
        configure_logging(level="INFO", fmt="text")
        body = json.dumps({"amount_inr": 100000}).encode("utf-8")
        req = (
            b"POST /api/plan/lump-sum HTTP/1.1\r\n"
            b"Host: localhost\r\n"
            b"Content-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
            + body
        )
        with self.assertLogs("vaultstep", level="WARNING") as cm:
            handler = _TelemetryHandler(req, self.server)
        status, _, _ = _parse_resp(handler.wfile.getvalue())
        self.assertEqual(status, 403)
        self.assertTrue(any("CSRF validation failed" in line for line in cm.output))

        # Acquire session cookie first, then exhaust rate limiter within the same session
        ses_h = _TelemetryHandler(b"GET /api/session HTTP/1.1\r\nHost: localhost\r\n\r\n", self.server)
        _, ses_headers, _ = _parse_resp(ses_h.wfile.getvalue())
        cookie_kv = (ses_headers.get("set-cookie") or "").split(";", 1)[0]

        self.server.rate_limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
        h1 = _TelemetryHandler(
            b"POST /api/plan/lump-sum HTTP/1.1\r\nHost: localhost\r\n"
            + f"Cookie: {cookie_kv}\r\n".encode("ascii")
            + b"Content-Length: 2\r\n\r\n{}",
            self.server,
        )
        h1_status, _, _ = _parse_resp(h1.wfile.getvalue())
        self.assertEqual(h1_status, 403)
        with self.assertLogs("vaultstep", level="WARNING") as cm2:
            h2 = _TelemetryHandler(
                b"POST /api/plan/lump-sum HTTP/1.1\r\nHost: localhost\r\n"
                + f"Cookie: {cookie_kv}\r\n".encode("ascii")
                + b"Content-Length: 2\r\n\r\n{}",
                self.server,
            )
        self.assertEqual(_parse_resp(h2.wfile.getvalue())[0], 429)
        self.assertTrue(any("Rate limit exceeded" in line for line in cm2.output))

    def test_auth_logs_never_leak_secrets_or_pii(self) -> None:
        import base64
        import time
        from urllib.parse import parse_qs, urlparse

        configure_logging(level="INFO", fmt="text")
        env = {"VAULTSTEP_GOOGLE_CLIENT_ID": "cid", "VAULTSTEP_GOOGLE_CLIENT_SECRET": "shh-secret-value", "VAULTSTEP_PUBLIC_URL": "https://x.example.com"}
        ses_handler = _TelemetryHandler(b"GET /api/session HTTP/1.1\r\nHost: localhost\r\n\r\n", self.server)
        _, ses_headers, _ = _parse_resp(ses_handler.wfile.getvalue())
        cookie_kv = (ses_headers.get("set-cookie") or "").split(";", 1)[0]
        with patch.dict(os.environ, env):
            start = _TelemetryHandler(f"GET /auth/google/start HTTP/1.1\r\nHost: localhost\r\nCookie: {cookie_kv}\r\n\r\n".encode("ascii"), self.server)
            st, start_headers, _ = _parse_resp(start.wfile.getvalue())
            self.assertEqual(st, 302)
            q = parse_qs(urlparse(start_headers["location"]).query)
            now = int(time.time())
            enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
            token = f"{enc({'alg': 'RS256'})}." + enc({
                "iss": "https://accounts.google.com", "aud": "cid", "sub": "google-sub-123456789", "email": "private-pii@example.com",
                "email_verified": True, "name": "Secret Tester", "nonce": q["nonce"][0], "iat": now, "exp": now + 600,
            }) + ".sig"
            cb = (f"GET /auth/google/callback?code=authcode-abc123&state={q['state'][0]} HTTP/1.1\r\nHost: localhost\r\n"
                  f"Cookie: {cookie_kv}\r\n\r\n").encode("ascii")
            with patch("app.google_auth.exchange_code", lambda code, verifier, http_post=None: {"id_token": token}):
                with self.assertLogs("vaultstep", level="INFO") as cm:
                    cb_h = _TelemetryHandler(cb, self.server)
        self.assertEqual(_parse_resp(cb_h.wfile.getvalue())[0], 302)
        joined = "\n".join(cm.output)
        self.assertIn("Google sign-in ok", joined)
        for secret in ("private-pii@example.com", "Secret Tester", "google-sub-123456789", "authcode-abc123", "shh-secret-value", q["state"][0], q["nonce"][0]):
            self.assertNotIn(secret, joined)

    def test_otel_status_reports_safely_with_env_override(self) -> None:
        with patch.dict(
            os.environ,
            {"VAULTSTEP_LOG_LEVEL": "DEBUG", "VAULTSTEP_LOG_FORMAT": "json", "VAULTSTEP_OTEL_ENABLED": "true"},
            clear=False,
        ):
            st = otel_status()
            self.assertEqual(st["log_level"], "DEBUG")
            self.assertEqual(st["log_format"], "json")
            self.assertTrue(st["w3c_trace_context"])
            self.assertIsInstance(st["otel_sdk_installed"], bool)
            self.assertEqual(st["otel_enabled"], st["otel_sdk_installed"])


if __name__ == "__main__":
    unittest.main()
