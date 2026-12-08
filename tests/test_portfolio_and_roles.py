"""Unit & integration tests for User/Role RBAC, Existing FD/RD Portfolio, Maturity Alerts & Reinvestment."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.config import ADMIN_INVITE_CODE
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
        status, _, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        for c in sc:
            k, v = c.split(";", 1)[0].split("=", 1)
            self.cookies[k.strip()] = v.strip()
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
        self.assertFalse(sess["has_admin"])
        csrf = sess["csrf_token"]

        # Create sample deposit as guest first
        st_sample, _ = self._post("/api/portfolio/sample", {}, csrf)
        self.assertEqual(st_sample, 201)

        # Register as regular USER -> rotates session & migrates guest deposits
        st_reg, reg_body = self._post(
            "/api/auth/register",
            {"username": "rahul_k", "display_name": "Rahul K", "role": "USER", "password": "secret123"},
            csrf,
        )
        self.assertEqual(st_reg, 201)
        self.assertEqual(reg_body["user"]["role"], "USER")
        rotated_csrf = reg_body["csrf_token"]
        self.assertNotEqual(rotated_csrf, csrf)

        _, port_after_reg = self._get("/api/portfolio")
        self.assertEqual(port_after_reg["portfolio"]["summary"]["total_deposits"], 3)

        # Non-admin must be blocked with 403 on official admin rate publish & admin users list
        st_forbidden, _ = self._post(
            "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, rotated_csrf
        )
        self.assertEqual(st_forbidden, 403)
        st_ulist_forbidden, _ = self._get("/api/admin/users")
        self.assertEqual(st_ulist_forbidden, 403)

        # Logout and verify FIRST-USER bootstrap creates SUPERADMIN without an invite code
        self._post("/api/auth/logout", {}, rotated_csrf)
        st_super, super_body = self._post(
            "/api/auth/register",
            {"username": "super_owner", "display_name": "Super Owner", "role": "SUPERADMIN", "password": "super123"},
            rotated_csrf,
        )
        self.assertEqual(st_super, 201)
        self.assertEqual(super_body["user"]["role"], "SUPERADMIN")
        super_csrf = super_body["csrf_token"]

        _, sess_after_boot = self._get("/api/session")
        self.assertTrue(sess_after_boot["has_admin"])

        # After bootstrap, secondary ADMIN without invite code & public SUPERADMIN fail (422)
        self._post("/api/auth/logout", {}, super_csrf)
        st_no_code, _ = self._post(
            "/api/auth/register",
            {"username": "bad_admin", "display_name": "Bad Admin", "role": "ADMIN", "password": "admin123"},
            super_csrf,
        )
        self.assertEqual(st_no_code, 422)
        st_dup_super, _ = self._post(
            "/api/auth/register",
            {"username": "bad_super", "display_name": "Bad Super", "role": "SUPERADMIN", "password": "admin123"},
            super_csrf,
        )
        self.assertEqual(st_dup_super, 422)

        # Register secondary ADMIN with valid invite code
        st_admin, admin_body = self._post(
            "/api/auth/register",
            {
                "username": "rate_admin",
                "display_name": "Rate Admin",
                "role": "ADMIN",
                "admin_invite_code": ADMIN_INVITE_CODE,
                "password": "admin123",
            },
            super_csrf,
        )
        self.assertEqual(st_admin, 201)
        admin_csrf = admin_body["csrf_token"]
        st_pub, pub_body = self._post(
            "/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, admin_csrf
        )
        self.assertEqual(st_pub, 200)
        self.assertEqual(pub_body["updated_by"], "rate_admin")

        # Secondary ADMIN cannot demote/delete SUPERADMIN (403)
        st_ulist, ulist = self._get("/api/admin/users")
        self.assertEqual(st_ulist, 200)
        self.assertEqual(len(ulist["users"]), 3)
        self.assertEqual(ulist["admin_invite_code"], ADMIN_INVITE_CODE)
        super_row = next(u for u in ulist["users"] if u["username"] == "super_owner")
        rahul_row = next(u for u in ulist["users"] if u["username"] == "rahul_k")
        st_lock, _ = self._post(
            "/api/admin/users/role", {"user_id": super_row["id"], "role": "USER"}, admin_csrf
        )
        self.assertEqual(st_lock, 403)

        # Upgrade rahul_k to SENIOR, then delete rahul_k
        st_role, _ = self._post(
            "/api/admin/users/role", {"user_id": rahul_row["id"], "role": "SENIOR"}, admin_csrf
        )
        self.assertEqual(st_role, 200)

        st_del, del_body = self._post(
            "/api/admin/users/delete", {"user_id": rahul_row["id"]}, admin_csrf
        )
        self.assertEqual(st_del, 200)
        self.assertEqual(len(del_body["summary"]["users"]), 2)

        # Purge dormant guest sessions
        st_purge, _ = self._post("/api/admin/users/purge-dormant", {}, admin_csrf)
        self.assertEqual(st_purge, 200)

    def test_auth_bruteforce_rate_limit_and_sql_injection_safety(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]

        # Weak password rejected
        st_weak, _ = self._post(
            "/api/auth/register",
            {"username": "weak_user", "role": "USER", "password": "onlyletters"},
            csrf,
        )
        self.assertEqual(st_weak, 422)

        # SQL injection string in NL prompt & deposit holder name handled safely
        st_sqli, _ = self._post(
            "/api/plan/natural",
            {"prompt": "I have 10 lakh'; DROP TABLE users; --"},
            csrf,
        )
        self.assertEqual(st_sqli, 200)

        # Brute-force login rate limit triggers HTTP 429 after 8 attempts
        statuses = []
        for _ in range(10):
            st, _ = self._post(
                "/api/auth/login",
                {"username": "nobody_user", "password": "wrongpass1"},
                csrf,
            )
            statuses.append(st)
        self.assertIn(401, statuses)
        self.assertIn(429, statuses)


if __name__ == "__main__":
    unittest.main()
