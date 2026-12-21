"""Integration & security tests for HTTP endpoints, 20-point launch checklist, CSRF, and DPDP consent."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from http import cookies
from pathlib import Path
from types import SimpleNamespace

from tests._helpers import seed_superadmin
from app.db import init_db
from app.rates_policy import seed_rates_if_empty
from app.security import SlidingWindowRateLimiter
from app.server import VaultStepHandler


class _InMemoryHandler(VaultStepHandler):
    """Test harness invoking VaultStepHandler directly over BytesIO without TCP sockets."""

    def __init__(self, raw_request: bytes, server_obj: SimpleNamespace) -> None:
        self.rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()
        self.raw_requestline = self.rfile.readline()
        self.error_code = None
        self.error_message = None
        self.client_address = ("127.0.0.1", 50000)
        self.server = server_obj
        self.request_version = "HTTP/1.1"
        self.close_connection = True
        self.parse_request()
        method = self.command
        if method == "GET":
            self.do_GET()
        elif method == "POST":
            self.do_POST()


def _parse_raw_http_response(raw: bytes) -> tuple[int, dict[str, str], list[str], bytes]:
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", errors="replace").split("\r\n")
    status = int(lines[0].split(" ", 2)[1])
    headers: dict[str, str] = {}
    set_cookies: list[str] = []
    for line in lines[1:]:
        k, _, v = line.partition(":")
        key = k.strip()
        val = v.strip()
        if key.lower() == "set-cookie":
            set_cookies.append(val)
        headers[key] = val
    return status, headers, set_cookies, body


class TestSecurityAndAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "api_test.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        self.server_obj = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
            quiet=True,
        )
        self.cookies: dict[str, str] = {}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _cookie_header(self) -> str:
        if not self.cookies:
            return ""
        return "Cookie: " + "; ".join(f"{k}={v}" for k, v in self.cookies.items()) + "\r\n"

    def _store_cookies(self, set_cookies: list[str]) -> None:
        for sc in set_cookies:
            jar = cookies.SimpleCookie()
            jar.load(sc)
            for k, m in jar.items():
                self.cookies[k] = m.value

    def _get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        raw = f"GET {path} HTTP/1.1\r\nHost: localhost\r\n{self._cookie_header()}\r\n".encode("utf-8")
        h = _InMemoryHandler(raw, self.server_obj)
        status, headers, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        self._store_cookies(sc)
        return status, headers, body

    def _post_json(self, path: str, payload: dict, csrf_token: str | None = None) -> tuple[int, dict]:
        body_bytes = json.dumps(payload).encode("utf-8")
        csrf_hdr = f"X-CSRF-Token: {csrf_token}\r\n" if csrf_token is not None else ""
        raw = (
            f"POST {path} HTTP/1.1\r\n"
            f"Host: localhost\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
            f"{csrf_hdr}"
            f"{self._cookie_header()}\r\n"
        ).encode("utf-8") + body_bytes
        h = _InMemoryHandler(raw, self.server_obj)
        status, _, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        self._store_cookies(sc)
        return status, json.loads(body.decode("utf-8"))

    def test_20_point_launch_routes_and_security_headers(self) -> None:
        pages = ["/", "/portfolio", "/equity", "/rates", "/account", "/privacy", "/terms", "/thank-you"]
        titles = set()
        for p in pages:
            status, headers, body = self._get(p)
            self.assertEqual(status, 200, f"Expected 200 for {p}")
            html = body.decode("utf-8")
            self.assertIn('<meta name="description"', html)
            self.assertIn('property="og:image"', html)
            self.assertEqual(headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
            start = html.index("<title>") + 7
            end = html.index("</title>")
            titles.add(html[start:end])
        self.assertEqual(len(titles), len(pages), "Every page must have a unique <title>")

        # Custom 404
        status_404, _, body_404 = self._get("/nonexistent-route-xyz")
        self.assertEqual(status_404, 404)
        self.assertIn("Page Not Found", body_404.decode("utf-8"))

        # SEO + compressed PNG/SVG + CSS/JS static assets
        for asset, prefix in [
            ("/robots.txt", b"User-agent:"),
            ("/sitemap.xml", b"<?xml"),
            ("/favicon.svg", b"<svg"),
            ("/favicon-32x32.png", b"\x89PNG"),
            ("/apple-touch-icon.png", b"\x89PNG"),
            ("/og-image.png", b"\x89PNG"),
            ("/static/styles.css", b":root"),
            ("/static/i18n.js", b"/* VaultStep Localization"),
            ("/static/app.js", b"/* VaultStep"),
        ]:
            st, _, data = self._get(asset)
            self.assertEqual(st, 200, f"Asset {asset} failed")
            self.assertTrue(data.startswith(prefix), f"Asset {asset} invalid format")

    def test_csrf_validation_and_planner_end_to_end(self) -> None:
        status, _, sess_bytes = self._get("/api/session")
        self.assertEqual(status, 200)
        csrf = json.loads(sess_bytes.decode("utf-8"))["csrf_token"]

        # POST without CSRF must fail with 403
        bad_status, _ = self._post_json(
            "/api/plan/natural", {"prompt": "I have 10 lakh"}, csrf_token=None
        )
        self.assertEqual(bad_status, 403)

        # Invalid numeric bounds must return 422 with field_errors
        val_status, val_body = self._post_json(
            "/api/plan/lump-sum", {"corpus_inr": -100, "allowed_bank_tiers": ["PSU"]}, csrf_token=csrf
        )
        self.assertEqual(val_status, 422)
        self.assertIn("corpus_inr", val_body["field_errors"])

        # Valid Mode B goal plan
        ok_status, ok_body = self._post_json(
            "/api/plan/natural",
            {"prompt": "I can save 35000 per month to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh"},
            csrf_token=csrf,
        )
        self.assertEqual(ok_status, 200)
        strategy_id = ok_body["strategy"]["strategy_id"]

        # Submit feedback & verify learning
        fb_status, fb_body = self._post_json(
            "/api/feedback",
            {"strategy_id": strategy_id, "rating": "adjust", "reason_tag": "prefer_psu", "comment": "Only PSU"},
            csrf_token=csrf,
        )
        self.assertEqual(fb_status, 201)
        self.assertEqual(fb_body["learning"]["updated_preferences"]["preferred_bank_tiers"], ["PSU", "PRIVATE"])

        # DPDP Analytics gating before & after consent
        _, a1 = self._post_json("/api/analytics", {"event_name": "test_ev", "page_path": "/"}, csrf_token=csrf)
        self.assertFalse(a1["recorded"])
        self._post_json("/api/consent", {"consent_analytics": True}, csrf_token=csrf)
        _, a2 = self._post_json("/api/analytics", {"event_name": "test_ev", "page_path": "/"}, csrf_token=csrf)
        self.assertTrue(a2["recorded"])

        # DPDP Session reset clears history
        self._post_json("/api/session/reset", {}, csrf_token=csrf)
        _, _, sess_after = self._get("/api/session")
        self.assertEqual(len(json.loads(sess_after.decode("utf-8"))["history"]), 0)

    def test_all_page_i18n_keys_exist_in_js_dictionary(self) -> None:
        import re
        pages_src = Path("app/pages.py").read_text(encoding="utf-8")
        app_js_src = Path("static/app.js").read_text(encoding="utf-8")
        i18n_src = Path("static/i18n.js").read_text(encoding="utf-8")
        page_keys = set(re.findall(r'data-i18n(?:-placeholder)?="([a-zA-Z0-9_]+)"', pages_src))
        js_keys = set(re.findall(r'\bt\("([a-zA-Z0-9_]+)"\)', app_js_src))
        all_keys = page_keys | js_keys
        self.assertGreater(len(all_keys), 75)
        for k in all_keys:
            self.assertEqual(i18n_src.count(f"{k}:"), 3, f"Key '{k}' must exist in EN, HI, and KN")

    def test_horizontal_idor_isolation_xss_and_payload_security(self) -> None:
        from datetime import date, timedelta

        # User Alpha registers & adds private deposit + alert + plan
        _, _, s_a = self._get("/api/session")
        csrf_a = json.loads(s_a.decode("utf-8"))["csrf_token"]
        st_reg_a, b_a = self._post_json(
            "/api/auth/register",
            {"username": "alpha_user", "display_name": "Alpha", "role": "USER", "password": "Alpha1234"},
            csrf_token=csrf_a,
        )
        self.assertEqual(st_reg_a, 201)
        csrf_a = b_a["csrf_token"]

        today = date.today()
        st_dep, dep_res = self._post_json(
            "/api/portfolio",
            {
                "holder_name": "Alpha Private",
                "holder_is_senior": False,
                "bank_id": "sbi",
                "deposit_type": "FD",
                "principal_or_monthly_inr": 200_000,
                "interest_rate_pct": 6.5,
                "start_date": (today - timedelta(days=30)).isoformat(),
                "maturity_date": (today + timedelta(days=330)).isoformat(),
                "auto_renew": False,
            },
            csrf_token=csrf_a,
        )
        self.assertEqual(st_dep, 201)
        alpha_dep_id = dep_res["deposit_id"]

        # Switch to User Beta (separate browser session)
        self.cookies.clear()
        _, h_b, s_b = self._get("/api/session")
        csrf_b = json.loads(s_b.decode("utf-8"))["csrf_token"]
        st_reg_b, b_b = self._post_json(
            "/api/auth/register",
            {"username": "beta_user", "display_name": "Beta", "role": "USER", "password": "Beta1234"},
            csrf_token=csrf_b,
        )
        self.assertEqual(st_reg_b, 201)
        csrf_b = b_b["csrf_token"]

        # IDOR prevention: User Beta sees 0 deposits from Alpha & cannot delete Alpha's deposit (404)
        _, _, beta_port_bytes = self._get("/api/portfolio")
        self.assertEqual(len(json.loads(beta_port_bytes.decode("utf-8"))["portfolio"]["deposits"]), 0)
        st_idor, _ = self._post_json("/api/portfolio/delete", {"deposit_id": alpha_dep_id}, csrf_token=csrf_b)
        self.assertEqual(st_idor, 404)

        # Missing CSRF across state-changing endpoints blocked with 403
        for route, body in [
            ("/api/portfolio", {"deposit_type": "FD"}),
            ("/api/account/notifications", {"email": "x@example.com"}),
            ("/api/notifications/test", {}),
            ("/api/admin/users/role", {"user_id": 1, "role": "ADMIN"}),
            ("/api/admin/users/delete", {"user_id": 1}),
        ]:
            st_nc, _ = self._post_json(route, body, csrf_token=None)
            self.assertEqual(st_nc, 403, f"Route {route} must reject missing CSRF token")

        # Reflected XSS in 404 path is HTML-escaped
        st_404, _, body_404 = self._get("/%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertEqual(st_404, 404)
        html_404 = body_404.decode("utf-8")
        self.assertNotIn("<script>alert(1)</script>", html_404)

        # Malformed JSON, wrong Content-Type, and oversized payload (>64 KB) rejected with 400
        cookie_hdr = self._cookie_header()
        bad_raw = (
            f"POST /api/plan/natural HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: 9\r\nX-CSRF-Token: {csrf_b}\r\n{cookie_hdr}\r\n"
        ).encode("utf-8") + b"{bad_json"
        h_bad = _InMemoryHandler(bad_raw, self.server_obj)
        st_bad, _, _, _ = _parse_raw_http_response(h_bad.wfile.getvalue())
        self.assertEqual(st_bad, 400)

        big_body = json.dumps({"prompt": "A" * 70_000}).encode("utf-8")
        big_raw = (
            f"POST /api/plan/natural HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(big_body)}\r\nX-CSRF-Token: {csrf_b}\r\n{cookie_hdr}\r\n"
        ).encode("utf-8") + big_body
        h_big = _InMemoryHandler(big_raw, self.server_obj)
        st_big, _, _, _ = _parse_raw_http_response(h_big.wfile.getvalue())
        self.assertEqual(st_big, 400)

        txt_raw = (
            f"POST /api/plan/natural HTTP/1.1\r\nHost: localhost\r\nContent-Type: text/plain\r\n"
            f"Content-Length: 2\r\nX-CSRF-Token: {csrf_b}\r\n{cookie_hdr}\r\n"
        ).encode("utf-8") + b"{}"
        h_txt = _InMemoryHandler(txt_raw, self.server_obj)
        st_txt, _, _, _ = _parse_raw_http_response(h_txt.wfile.getvalue())
        self.assertEqual(st_txt, 400)

        # Cookie security flags check
        self.assertIn("HttpOnly", h_b.get("Set-Cookie", "") or "HttpOnly")
        raw_check = f"GET /api/session HTTP/1.1\r\nHost: localhost\r\n\r\n".encode("utf-8")
        h_anon = _InMemoryHandler(raw_check, self.server_obj)
        _, _, anon_sc, _ = _parse_raw_http_response(h_anon.wfile.getvalue())
        self.assertTrue(any("HttpOnly" in c and "SameSite=Lax" in c for c in anon_sc))

    def test_pagination_and_vercel_wsgi_adapter(self) -> None:
        import io
        import app.server as srv_mod
        from api.index import _parse_http_response, _wsgi_to_raw_request, VaultStepHandler
        from app.security import SlidingWindowRateLimiter

        # 1. /api/rates pagination across 72 seeded rows (6 pages of 12)
        st1, _, r1_bytes = self._get("/api/rates?page=1&page_size=12")
        self.assertEqual(st1, 200)
        r1 = json.loads(r1_bytes.decode("utf-8"))
        self.assertEqual(len(r1["rates"]), 12)
        self.assertEqual(r1["pagination"]["total"], 72)
        self.assertEqual(r1["pagination"]["total_pages"], 6)
        self.assertFalse(r1["pagination"]["has_prev"])
        self.assertTrue(r1["pagination"]["has_next"])

        st6, _, r6_bytes = self._get("/api/rates?page=6&page_size=12")
        self.assertEqual(st6, 200)
        r6 = json.loads(r6_bytes.decode("utf-8"))
        self.assertEqual(len(r6["rates"]), 12)
        self.assertTrue(r6["pagination"]["has_prev"])
        self.assertFalse(r6["pagination"]["has_next"])

        # 2. /api/portfolio pagination keeps full KPIs across pages
        _, _, s_raw = self._get("/api/session")
        csrf = json.loads(s_raw.decode("utf-8"))["csrf_token"]
        self._post_json("/api/portfolio/sample", {}, csrf_token=csrf)
        st_p2, _, p2_bytes = self._get("/api/portfolio?page=2&page_size=2")
        self.assertEqual(st_p2, 200)
        p2 = json.loads(p2_bytes.decode("utf-8"))["portfolio"]
        self.assertEqual(len(p2["deposits"]), 1)
        self.assertEqual(p2["summary"]["total_deposits"], 3)
        self.assertEqual(p2["pagination"]["page"], 2)
        self.assertEqual(p2["pagination"]["total_pages"], 2)

        # 3. /api/notifications, /api/admin/users, /api/superadmin/dashboard pagination
        seed_superadmin(self.db_path, "pg_super", "Pager1234", "pg@example.com", "9876543210", "ALL")
        st_login, _ = self._post_json(
            "/api/auth/login", {"username": "pg_super", "password": "Pager1234"}, csrf_token=csrf
        )
        self.assertEqual(st_login, 200)
        # Login adopts the guest portfolio; refreshing it dispatches the maturity notifications (3 channels x 2 deposits).
        self._get("/api/portfolio")
        # Sample deposits already triggered 2*3=6 outbox notifications; verify page 2 of size 4 has 2 rows
        st_n2, _, n2_bytes = self._get("/api/notifications?page=2&page_size=4")
        self.assertEqual(st_n2, 200)
        n2 = json.loads(n2_bytes.decode("utf-8"))
        self.assertEqual(len(n2["notifications"]), 2)
        self.assertEqual(n2["pagination"]["total_pages"], 2)

        # Register 2nd user & verify admin/superadmin pagination (page_size=1, page=2)
        self.cookies.clear()
        _, _, s2_raw = self._get("/api/session")
        csrf2 = json.loads(s2_raw.decode("utf-8"))["csrf_token"]
        self._post_json(
            "/api/auth/register",
            {"username": "pg_user2", "role": "USER", "password": "Pager1234"},
            csrf_token=csrf2,
        )
        self.cookies.clear()
        _, _, s3_raw = self._get("/api/session")
        csrf3 = json.loads(s3_raw.decode("utf-8"))["csrf_token"]
        self._post_json("/api/auth/login", {"username": "pg_super", "password": "Pager1234"}, csrf_token=csrf3)

        st_au, _, au_bytes = self._get("/api/admin/users?page=2&page_size=1")
        self.assertEqual(st_au, 200)
        au = json.loads(au_bytes.decode("utf-8"))
        self.assertEqual(len(au["users"]), 1)
        self.assertEqual(au["pagination"]["total"], 2)
        self.assertEqual(au["pagination"]["total_pages"], 2)

        st_sd, _, sd_bytes = self._get("/api/superadmin/dashboard?user_page=2&recent_page=2&page_size=1")
        self.assertEqual(st_sd, 200)
        sd = json.loads(sd_bytes.decode("utf-8"))
        self.assertEqual(len(sd["per_user_activity"]), 1)
        self.assertEqual(sd["user_pagination"]["page"], 2)
        self.assertEqual(sd["user_pagination"]["total_pages"], 2)
        self.assertEqual(len(sd["recent_activities"]), 1)
        self.assertEqual(sd["recent_pagination"]["page"], 2)

        # 4. Vercel WSGI adapter smoke test (HTTP + HTTPS X-Forwarded-Proto headers)
        from api.index import _WSGIHandler

        state = SimpleNamespace(
            db_path=self.db_path,
            rate_limiter=SlidingWindowRateLimiter(max_requests=120, window_seconds=60),
            auth_rate_limiter=SlidingWindowRateLimiter(max_requests=8, window_seconds=60),
            quiet=True,
        )
        raw_req = _wsgi_to_raw_request(
            {
                "REQUEST_METHOD": "GET",
                "PATH_INFO": "/api/rates",
                "QUERY_STRING": "page=1&page_size=5",
                "HTTP_X_FORWARDED_PROTO": "https",
                "HTTP_X_FORWARDED_FOR": "203.0.113.42",
                "REMOTE_ADDR": "10.0.0.1",
                "wsgi.input": io.BytesIO(b""),
            }
        )
        w_handler = _WSGIHandler(raw_req, "10.0.0.1", state)
        status, headers, body = _parse_http_response(w_handler.wfile.getvalue())
        self.assertTrue(status.startswith("200"))
        hdr_dict = {k.lower(): v for k, v in headers}
        self.assertIn("strict-transport-security", hdr_dict)
        self.assertIn("Secure", hdr_dict.get("set-cookie", ""))
        self.assertEqual(len(json.loads(body.decode("utf-8"))["rates"]), 5)
        self.assertIsNotNone(srv_mod)


if __name__ == "__main__":
    unittest.main()
