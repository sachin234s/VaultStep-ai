"""Unit & integration tests for User/Role RBAC, Existing FD/RD Portfolio, Maturity Alerts & Reinvestment."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.db import init_db
from app.rates_policy import seed_rates_if_empty
from app.security import SlidingWindowRateLimiter
from tests.test_security_and_api import _InMemoryHandler, _parse_raw_http_response


class TestPortfolioAndRoles(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "port_test.db"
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
        return "Cookie: " + "; ".join(f"{k}={v}" for k, v in self.cookies.items()) + "\r\n" if self.cookies else ""

    def _get(self, path: str) -> tuple[int, dict]:
        raw = f"GET {path} HTTP/1.1\r\nHost: localhost\r\n{self._cookie_header()}\r\n".encode("utf-8")
        h = _InMemoryHandler(raw, self.server_obj)
        status, _, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        for c in sc:
            k, v = c.split(";", 1)[0].split("=", 1)
            self.cookies[k.strip()] = v.strip()
        return status, json.loads(body.decode("utf-8"))

    def _post(self, path: str, payload: dict, csrf: str) -> tuple[int, dict]:
        b = json.dumps(payload).encode("utf-8")
        raw = (
            f"POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(b)}\r\nX-CSRF-Token: {csrf}\r\n{self._cookie_header()}\r\n"
        ).encode("utf-8") + b
        h = _InMemoryHandler(raw, self.server_obj)
        status, _, _, body = _parse_raw_http_response(h.wfile.getvalue())
        return status, json.loads(body.decode("utf-8"))

    def test_portfolio_maturity_alerts_dicgc_and_reinvestment(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]
        today = date.today()

        # Add FD maturing in 4 days (URGENT_5_DAY) + another in same bank crossing ₹5L DICGC
        st1, p1 = self._post(
            "/api/portfolio",
            {
                "holder_name": "Self",
                "holder_is_senior": False,
                "bank_id": "sbi",
                "deposit_type": "FD",
                "principal_or_monthly_inr": 300_000,
                "interest_rate_pct": 6.50,
                "start_date": (today - timedelta(days=361)).isoformat(),
                "maturity_date": (today + timedelta(days=4)).isoformat(),
                "auto_renew": True,
            },
            csrf,
        )
        self.assertEqual(st1, 201)
        self.assertEqual(p1["portfolio"]["summary"]["urgent_5_day_count"], 1)
        self.assertEqual(p1["portfolio"]["maturity_alerts"][0]["stage"], "URGENT_5_DAY")
        self.assertGreaterEqual(len(p1["portfolio"]["deposits"][0]["reinvestment_plan"]["steps"]), 3)

        # Add second FD in SBI maturing in 20 days (NOTICE_1_MONTH) -> crosses ₹5L DICGC cap
        st2, p2 = self._post(
            "/api/portfolio",
            {
                "holder_name": "Self",
                "holder_is_senior": False,
                "bank_id": "sbi",
                "deposit_type": "FD",
                "principal_or_monthly_inr": 250_000,
                "interest_rate_pct": 6.80,
                "start_date": (today - timedelta(days=345)).isoformat(),
                "maturity_date": (today + timedelta(days=20)).isoformat(),
                "auto_renew": False,
            },
            csrf,
        )
        self.assertEqual(st2, 201)
        self.assertEqual(p2["portfolio"]["summary"]["notice_1_month_count"], 1)
        self.assertGreater(len(p2["portfolio"]["dicgc_warnings"]), 0)

        # Localized Kannada portfolio check
        st_kn, p_kn = self._get("/api/portfolio?lang=kn")
        self.assertEqual(st_kn, 200)
        self.assertIn("ಮೆಚ್ಯೂರಿಟಿ", p_kn["portfolio"]["deposits"][0]["reinvestment_plan"]["summary"])

    def test_user_registration_migration_and_admin_rbac(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]

        # Create sample deposit as guest first
        st_sample, _ = self._post("/api/portfolio/sample", {}, csrf)
        self.assertEqual(st_sample, 201)

        # Register as regular USER -> migrates guest deposits & denies admin endpoint
        st_reg, reg_body = self._post(
            "/api/auth/register",
            {"username": "rahul_k", "display_name": "Rahul K", "role": "USER", "password": "secret123"},
            csrf,
        )
        self.assertEqual(st_reg, 201)
        self.assertEqual(reg_body["user"]["role"], "USER")

        _, port_after_reg = self._get("/api/portfolio")
        self.assertEqual(port_after_reg["portfolio"]["summary"]["total_deposits"], 3)

        # Non-admin must be blocked with 403 on official admin rate publish
        st_forbidden, _ = self._post(
            "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf
        )
        self.assertEqual(st_forbidden, 403)

        # Logout, register ADMIN, and verify admin rate update succeeds
        self._post("/api/auth/logout", {}, csrf)
        st_admin, _ = self._post(
            "/api/auth/register",
            {"username": "rate_admin", "display_name": "Rate Admin", "role": "ADMIN", "password": "admin123"},
            csrf,
        )
        self.assertEqual(st_admin, 201)
        st_pub, pub_body = self._post(
            "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf
        )
        self.assertEqual(st_pub, 200)
        self.assertEqual(pub_body["updated_by"], "rate_admin")


if __name__ == "__main__":
    unittest.main()
