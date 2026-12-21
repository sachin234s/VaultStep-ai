"""Comprehensive security & Indian compliance (DPDP Act 2023 / CERT-In / OWASP ASVS) tests."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.config import ADMIN_INVITE_CODE
from app.db import init_db
from app.rates_policy import seed_rates_if_empty
from app.security import (
    SlidingWindowRateLimiter,
    ValidationError,
    contains_sensitive_indian_id,
    hash_password,
    mask_email,
    mask_phone,
    sanitize_text,
    validate_register_payload,
    verify_password,
)
from app.telemetry import _JsonLogFormatter, configure_logging, get_logger
from tests._helpers import seed_superadmin
from tests.test_security_and_api import _InMemoryHandler, _parse_raw_http_response


class TestSecurityHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "hardening.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        self.server_obj = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
            auth_rate_limiter=SlidingWindowRateLimiter(max_requests=8, window_seconds=60),
            admin_rate_limiter=SlidingWindowRateLimiter(max_requests=30, window_seconds=60),
            quiet=True,
        )
        self.cookies: dict[str, str] = {}

    def tearDown(self) -> None:
        configure_logging(level="INFO", fmt="text")
        self.tmp.cleanup()

    def _cookie_header(self) -> str:
        return "Cookie: " + "; ".join(f"{k}={v}" for k, v in self.cookies.items()) + "\r\n" if self.cookies else ""

    def _req(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        csrf: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        hdrs = [
            f"{method} {path} HTTP/1.1",
            "Host: 127.0.0.1:8080",
        ]
        if payload is not None:
            hdrs.append("Content-Type: application/json")
            hdrs.append(f"Content-Length: {len(body)}")
        if csrf:
            hdrs.append(f"X-CSRF-Token: {csrf}")
        if self.cookies:
            hdrs.append(self._cookie_header().rstrip("\r\n"))
        for k, v in (extra_headers or {}).items():
            hdrs.append(f"{k}: {v}")
        raw = ("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + body
        h = _InMemoryHandler(raw, self.server_obj)
        status, raw_headers, sc, resp_body = _parse_raw_http_response(h.wfile.getvalue())
        headers = {k.lower(): v for k, v in raw_headers.items()}
        for c in sc:
            k, v = c.split(";", 1)[0].split("=", 1)
            self.cookies[k.strip()] = v.strip()
        return status, headers, resp_body

    def test_no_static_admin_secret_and_crypto_strength(self) -> None:
        self.assertNotEqual(ADMIN_INVITE_CODE, "VAULTSTEP-ADMIN-POC")
        self.assertGreaterEqual(len(ADMIN_INVITE_CODE), 16)

        hashed = hash_password("StrongPass99!")
        self.assertIn("$310000$", hashed)
        self.assertTrue(verify_password("StrongPass99!", hashed))

        # Forged downgrade hash (< 100k iterations) must be rejected
        forged_parts = hashed.split("$")
        forged_parts[1] = "100"
        self.assertFalse(verify_password("StrongPass99!", "$".join(forged_parts)))

        # Common / username-equal passwords rejected
        with self.assertRaises(ValidationError):
            validate_register_payload({"username": "good_user1", "password": "password123", "role": "USER"})
        with self.assertRaises(ValidationError):
            validate_register_payload({"username": "tester99", "password": "tester99", "role": "USER"})

    def test_bidi_strip_masking_and_indian_pii_detection(self) -> None:
        # Unicode RLO spoofing stripped
        cleaned = sanitize_text("Pay\u202eINR 5000\u200b")
        self.assertEqual(cleaned, "PayINR 5000")

        # Masking checks (DPDP Act 2023 minimization)
        self.assertEqual(mask_email("sachin.saver@example.com"), "sa***@example.com")
        self.assertEqual(mask_phone("+919876543210"), "+91******3210")

        # PAN & Aadhaar detection
        self.assertTrue(contains_sensitive_indian_id("My PAN is ABCDE1234F for FD"))
        self.assertTrue(contains_sensitive_indian_id("Aadhaar 2345 6789 0123"))
        self.assertFalse(contains_sensitive_indian_id("Invest 1000000 in 36 months"))

    def test_cross_origin_and_sec_fetch_site_blocked_even_with_csrf(self) -> None:
        _, _, s_body = self._req("GET", "/api/session")
        csrf = json.loads(s_body.decode("utf-8"))["csrf_token"]

        # Mismatched Origin rejected with 403
        st_origin, _, _ = self._req(
            "POST",
            "/api/consent",
            {"consent_analytics": True},
            csrf=csrf,
            extra_headers={"Origin": "https://evil-attacker.example"},
        )
        self.assertEqual(st_origin, 403)

        # Cross-site Sec-Fetch-Site rejected with 403
        st_fetch, _, _ = self._req(
            "POST",
            "/api/consent",
            {"consent_analytics": True},
            csrf=csrf,
            extra_headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(st_fetch, 403)

        # Valid same-origin Origin succeeds
        st_ok, headers, _ = self._req(
            "POST",
            "/api/consent",
            {"consent_analytics": True},
            csrf=csrf,
            extra_headers={"Origin": "http://127.0.0.1:8080", "Sec-Fetch-Site": "same-origin"},
        )
        self.assertEqual(st_ok, 200)
        self.assertEqual(headers.get("cross-origin-opener-policy"), "same-origin")
        self.assertEqual(headers.get("cross-origin-resource-policy"), "same-origin")
        self.assertIn("private", (headers.get("cache-control") or "").lower())

    def test_spoofed_xff_cannot_bypass_rate_limit_and_limiter_is_bounded(self) -> None:
        _, _, s_body = self._req("GET", "/api/session")
        csrf = json.loads(s_body.decode("utf-8"))["csrf_token"]

        # Rotate fake X-Forwarded-For headers locally -> must STILL trip after 8 auth attempts
        statuses = []
        for i in range(9):
            st, _, _ = self._req(
                "POST",
                "/api/auth/login",
                {"username": f"attacker_{i}", "password": "WrongPassword1"},
                csrf=csrf,
                extra_headers={"X-Forwarded-For": f"203.0.113.{i + 10}"},
            )
            statuses.append(st)
        self.assertEqual(statuses.count(401), 8)
        self.assertEqual(statuses[-1], 429)

        # Bounded key eviction prevents memory exhaustion DoS
        rl = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, max_keys=100)
        for i in range(250):
            rl.allow(f"ip-{i}")
        self.assertLessEqual(len(rl._hits), 100)

    def test_static_path_traversal_and_pan_aadhaar_input_blocked(self) -> None:
        st_trav, _, _ = self._req("GET", "/static/../app/config.py")
        self.assertEqual(st_trav, 404)

        _, _, s_body = self._req("GET", "/api/session")
        csrf = json.loads(s_body.decode("utf-8"))["csrf_token"]

        st_pan, _, _ = self._req("POST", "/api/plan/natural", {"prompt": "Invest 5L PAN ABCDE1234F"}, csrf=csrf)
        self.assertEqual(st_pan, 422)

        today = date.today()
        st_aadhaar, _, _ = self._req(
            "POST",
            "/api/portfolio",
            {
                "holder_name": "Self",
                "bank_id": "sbi",
                "deposit_type": "FD",
                "principal_or_monthly_inr": 100000,
                "interest_rate_pct": 6.5,
                "start_date": today.isoformat(),
                "maturity_date": (today + timedelta(days=90)).isoformat(),
                "notes": "Linked 2345 6789 0123",
            },
            csrf=csrf,
        )
        self.assertEqual(st_aadhaar, 422)

    def test_admin_pii_masking_and_dpdp_self_account_erasure(self) -> None:
        _, _, s_body = self._req("GET", "/api/session")
        csrf = json.loads(s_body.decode("utf-8"))["csrf_token"]

        # Bootstrap SuperAdmin
        seed_superadmin(self.db_path, "sec_super", "SuperSecure123")
        st_sup, _, sup_raw = self._req(
            "POST", "/api/auth/login", {"username": "sec_super", "password": "SuperSecure123"}, csrf=csrf
        )
        self.assertEqual(st_sup, 200)
        sup_csrf = json.loads(sup_raw.decode("utf-8"))["csrf_token"]

        # Sole SUPERADMIN self-delete must fail cleanly (422)
        st_sole, _, _ = self._req(
            "POST", "/api/account/delete", {"password": "SuperSecure123"}, csrf=sup_csrf
        )
        self.assertEqual(st_sole, 422)

        # Registering a second SUPERADMIN even WITH invite code must remain blocked (422)
        _, _, sup_out_raw = self._req("POST", "/api/auth/logout", {}, csrf=sup_csrf)
        out_csrf = json.loads(sup_out_raw.decode("utf-8"))["csrf_token"]
        st_dup_sup, _, _ = self._req(
            "POST",
            "/api/auth/register",
            {
                "username": "second_super",
                "password": "SuperSecure123",
                "role": "SUPERADMIN",
                "admin_invite_code": ADMIN_INVITE_CODE,
            },
            csrf=out_csrf,
        )
        self.assertEqual(st_dup_sup, 422)

        # Log back in as sec_super to continue test cleanly
        _, _, relogin_raw = self._req(
            "POST",
            "/api/auth/login",
            {"username": "sec_super", "password": "SuperSecure123"},
            csrf=out_csrf,
        )
        sup_csrf = json.loads(relogin_raw.decode("utf-8"))["csrf_token"]

        # Sign out and register a regular saver with Email + Mobile
        _, _, out_raw = self._req("POST", "/api/auth/logout", {}, csrf=sup_csrf)
        g_csrf = json.loads(out_raw.decode("utf-8"))["csrf_token"]
        st_reg, _, reg_raw = self._req(
            "POST",
            "/api/auth/register",
            {
                "username": "dpdp_saver",
                "display_name": "DPDP Saver",
                "password": "SaverPass123",
                "email": "private.saver@example.com",
                "phone": "9876543210",
                "role": "USER",
            },
            csrf=g_csrf,
        )
        self.assertEqual(st_reg, 201)
        u_csrf = json.loads(reg_raw.decode("utf-8"))["csrf_token"]

        # Add a sample deposit under dpdp_saver, then switch back to sec_super to check masked PII in /api/admin/users
        self._req("POST", "/api/portfolio/sample", {}, csrf=u_csrf)
        _, _, out2 = self._req("POST", "/api/auth/logout", {}, csrf=u_csrf)
        _, _, lin = self._req(
            "POST",
            "/api/auth/login",
            {"username": "sec_super", "password": "SuperSecure123"},
            csrf=json.loads(out2.decode("utf-8"))["csrf_token"],
        )
        _, _, admin_raw = self._req("GET", "/api/admin/users")
        admin_text = admin_raw.decode("utf-8")
        self.assertNotIn("private.saver@example.com", admin_text)
        self.assertNotIn("+919876543210", admin_text)
        self.assertIn("pr***@example.com", admin_text)
        self.assertIn("+91******3210", admin_text)

        # Log back in as dpdp_saver -> wrong password rejected (401), right password erases account + deposits
        _, _, out3 = self._req(
            "POST", "/api/auth/logout", {}, csrf=json.loads(lin.decode("utf-8"))["csrf_token"]
        )
        _, _, ulin = self._req(
            "POST",
            "/api/auth/login",
            {"username": "dpdp_saver", "password": "SaverPass123"},
            csrf=json.loads(out3.decode("utf-8"))["csrf_token"],
        )
        u_csrf2 = json.loads(ulin.decode("utf-8"))["csrf_token"]

        st_bad_pw, _, _ = self._req("POST", "/api/account/delete", {"password": "WrongPassword9"}, csrf=u_csrf2)
        self.assertEqual(st_bad_pw, 401)

        with self.assertLogs("vaultstep", level="INFO") as cm:
            st_del, _, del_raw = self._req(
                "POST", "/api/account/delete", {"password": "SaverPass123"}, csrf=u_csrf2
            )
        self.assertEqual(st_del, 200)
        self.assertTrue(json.loads(del_raw.decode("utf-8"))["deleted"])
        self.assertTrue(any("Account erased by owner role=USER" in line for line in cm.output))

        # Session rotated to empty guest + login now fails (401)
        _, _, ses_after = self._req("GET", "/api/session")
        parsed_after = json.loads(ses_after.decode("utf-8"))
        self.assertIsNone(parsed_after["current_user"])
        self.assertEqual(parsed_after["portfolio_summary"]["total_deposits"], 0)

        st_gone, _, _ = self._req(
            "POST",
            "/api/auth/login",
            {"username": "dpdp_saver", "password": "SaverPass123"},
            csrf=parsed_after["csrf_token"],
        )
        self.assertEqual(st_gone, 401)

    def test_certin_ist_timestamp_in_json_logs(self) -> None:
        configure_logging(level="INFO", fmt="json")
        logger = get_logger("audit")
        with self.assertLogs("vaultstep", level="INFO") as cm:
            logger.info("Audit test", extra={"event": "audit.ping"})
        parsed = json.loads(_JsonLogFormatter().format(cm.records[-1]))
        self.assertIn("+05:30", parsed["ts_ist"])

    def test_stateless_health_and_static_skip_db_and_wsgi_forwards_headers(self) -> None:
        from unittest.mock import patch
        from api.index import _wsgi_to_raw_request

        # /api/health, /static/*, and HTML shell routes must never call ensure_session
        with patch("app.server.ensure_session", side_effect=AssertionError("DB session hit unexpectedly!")):
            st_h, _, _ = self._req("GET", "/api/health")
            self.assertEqual(st_h, 200)
            st_css, _, _ = self._req("GET", "/static/styles.css")
            self.assertEqual(st_css, 200)
            for html_path in ("/", "/account", "/rates", "/portfolio"):
                st_pg, _, _ = self._req("GET", html_path)
                self.assertEqual(st_pg, 200)

        raw = _wsgi_to_raw_request(
            {
                "REQUEST_METHOD": "POST",
                "PATH_INFO": "/api/consent",
                "HTTP_HOST": "app.vercel.app",
                "HTTP_ORIGIN": "https://app.vercel.app",
                "HTTP_SEC_FETCH_SITE": "same-origin",
                "HTTP_X_FORWARDED_HOST": "app.vercel.app",
                "HTTP_TRACEPARENT": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
            }
        ).decode("utf-8")
        self.assertIn("Origin: https://app.vercel.app", raw)
        self.assertIn("Sec-Fetch-Site: same-origin", raw)
        self.assertIn("Traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01", raw)

        # Recover original path when Vercel internal rewrite passes __vs_route or RAW_URI
        rewritten = _wsgi_to_raw_request(
            {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": "/api/index.py",
                "RAW_URI": "/rates?tier=PSU",
                "HTTP_HOST": "app.vercel.app",
            }
        ).decode("utf-8")
        self.assertTrue(rewritten.startswith("GET /rates?tier=PSU HTTP/1.1"))

        from api.index import app as wsgi_app

        # Simulate Vercel rewrite delivering /static/styles.css via /api/index.py?__vs_route=/static/styles.css
        css_cap = {}
        css_body = b"".join(
            wsgi_app(
                {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/index.py",
                    "QUERY_STRING": "__vs_route=/static/styles.css",
                    "HTTP_HOST": "app.vercel.app",
                },
                lambda st, hdrs: css_cap.update({"status": st, "headers": dict(hdrs)}),
            )
        )
        self.assertEqual(css_cap["status"], "200 OK")
        self.assertIn("text/css", css_cap["headers"].get("Content-Type", ""))
        self.assertGreater(len(css_body), 500)

        # Normalize double-slash __vs_route=//static/styles.css cleanly as well
        css_cap2 = {}
        css_body2 = b"".join(
            wsgi_app(
                {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/index.py",
                    "QUERY_STRING": "__vs_route=//static/styles.css",
                    "HTTP_HOST": "app.vercel.app",
                },
                lambda st, hdrs: css_cap2.update({"status": st, "headers": dict(hdrs)}),
            )
        )
        self.assertEqual(css_cap2["status"], "200 OK")
        self.assertIn("text/css", css_cap2["headers"].get("Content-Type", ""))
        self.assertGreater(len(css_body2), 500)

        # Simulate Vercel rewrite merging query params (?tier=PSU&__vs_route=/api/rates)
        api_cap = {}
        api_body = b"".join(
            wsgi_app(
                {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": "/api/index.py",
                    "QUERY_STRING": "tier=PSU&page_size=2&__vs_route=/api/rates",
                    "HTTP_HOST": "app.vercel.app",
                },
                lambda st, hdrs: api_cap.update({"status": st, "headers": dict(hdrs)}),
            )
        )
        self.assertEqual(api_cap["status"], "200 OK")
        rates_json = json.loads(api_body.decode("utf-8"))
        self.assertEqual(len(rates_json["rates"]), 2)
        self.assertTrue(all(r["tier"] == "PSU" for r in rates_json["rates"]))

        # Guard against CRLF smuggling & spoofed __vs_route parameter in WSGI rewrite wrapper
        smuggled = _wsgi_to_raw_request(
            {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": "/api/index.py",
                "QUERY_STRING": "__vs_route=/api/health%0d%0aX-Injected:1&__vs_route=/rates",
                "HTTP_HOST": "app.vercel.app\r\nEvil: true",
                "HTTP_ORIGIN": "https://evil.com\r\nX-Bypass: 1",
            }
        ).decode("utf-8")
        self.assertNotIn("X-Injected:1\r\n", smuggled)
        self.assertNotIn("\r\nEvil: true", smuggled)
        self.assertNotIn("\r\nX-Bypass: 1", smuggled)
        self.assertTrue(smuggled.startswith("GET /rates HTTP/1.1"))

        # Chunked/omitted CONTENT_LENGTH POST through WSGI works cleanly (Vercel HTTP/2 fix)
        from unittest.mock import patch

        with patch("api.index.DB_PATH", self.db_path), patch("api.index._SERVER_SINGLETON", None), patch(
            "api.index._DB_INIT_DONE", False
        ):
            ses_cap = {}
            ses_hdrs_list = []

            def ses_sr(st, hdrs):
                ses_cap["status"] = st
                ses_hdrs_list.extend(hdrs)

            ses_bytes = b"".join(
                wsgi_app(
                    {
                        "REQUEST_METHOD": "GET",
                        "PATH_INFO": "/api/index.py",
                        "QUERY_STRING": "__vs_route=/api/session",
                        "HTTP_HOST": "app.vercel.app",
                    },
                    ses_sr,
                )
            )
            ses_json = json.loads(ses_bytes.decode("utf-8"))
            ses_cookie = next(v for k, v in ses_hdrs_list if k.lower() == "set-cookie").split(";", 1)[0]

            chunked_payload = json.dumps(
                {"username": "chunked_user1", "password": "ChunkedPass123", "role": "USER"}
            ).encode("utf-8")
            reg_cap = {}
            reg_bytes = b"".join(
                wsgi_app(
                    {
                        "REQUEST_METHOD": "POST",
                        "PATH_INFO": "/api/index.py",
                        "QUERY_STRING": "__vs_route=/api/auth/register",
                        "HTTP_HOST": "app.vercel.app",
                        "CONTENT_TYPE": "application/json",
                        "CONTENT_LENGTH": "",
                        "HTTP_COOKIE": ses_cookie,
                        "HTTP_X_CSRF_TOKEN": ses_json["csrf_token"],
                        "wsgi.input": io.BytesIO(chunked_payload),
                    },
                    lambda st, hdrs: reg_cap.update({"status": st}),
                )
            )
            self.assertEqual(reg_cap["status"], "201 Created")
            self.assertEqual(json.loads(reg_bytes.decode("utf-8"))["user"]["username"], "chunked_user1")

        # Strict PEP 3333 WSGI validation via wsgiref.validate (exact str headers/status)
        from wsgiref.validate import validator

        validated = validator(wsgi_app)
        captured = {}

        def sr(st, hdrs, exc_info=None):
            captured["status"] = st
            captured["headers"] = hdrs
            for hk, hv in hdrs:
                self.assertIs(type(hk), str)
                self.assertIs(type(hv), str)

        resp_iter = validated(
            {
                "REQUEST_METHOD": "GET",
                "SCRIPT_NAME": "",
                "PATH_INFO": "/",
                "QUERY_STRING": "",
                "SERVER_NAME": "127.0.0.1",
                "SERVER_PORT": "8080",
                "SERVER_PROTOCOL": "HTTP/1.1",
                "HTTP_HOST": "127.0.0.1:8080",
                "wsgi.version": (1, 0),
                "wsgi.url_scheme": "http",
                "wsgi.input": io.BytesIO(b""),
                "wsgi.errors": io.StringIO(),
                "wsgi.multithread": True,
                "wsgi.multiprocess": False,
                "wsgi.run_once": False,
            },
            sr,
        )
        try:
            chunks = list(resp_iter)
        finally:
            if hasattr(resp_iter, "close"):
                resp_iter.close()
        self.assertEqual(captured["status"], "200 OK")
        self.assertGreater(len(b"".join(chunks)), 1000)


if __name__ == "__main__":
    unittest.main()
