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
from tests._helpers import seed_superadmin, seed_user, sign_in_cookie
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

    def login_as(self, username: str, role: str = "USER", **kwargs) -> str:
        """Sign the test browser in as this (created if needed) account; returns the new CSRF token."""
        self._get("/api/session")
        user = seed_user(self.db_path, username, role, **kwargs)
        self.cookies["vaultstep_sid"], csrf = sign_in_cookie(self.db_path, self.cookies["vaultstep_sid"], user["id"])
        return csrf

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

    def test_sign_in_migrates_guest_deposits_and_superadmin_rbac(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]

        # Create sample deposit as guest first
        st_sample, _ = self._post("/api/portfolio/sample", {}, csrf)
        self.assertEqual(st_sample, 201)

        # Signing in as a regular USER rotates the session and migrates the guest deposits
        user_csrf = self.login_as("rahul_k", display_name="Rahul K")
        self.assertNotEqual(user_csrf, csrf)
        _, port_after = self._get("/api/portfolio")
        self.assertEqual(port_after["portfolio"]["summary"]["total_deposits"], 3)

        # A non-admin is blocked from official rate publishing and the user directory
        self.assertEqual(self._post("/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, user_csrf)[0], 403)
        self.assertEqual(self._get("/api/admin/users")[0], 403)

        # Retired routes no longer exist
        for gone in ("/api/auth/register", "/api/auth/login", "/api/admin/users/role", "/api/superadmin/invites"):
            self.assertEqual(self._post(gone, {}, user_csrf)[0], 404, gone)

        # Logout rotates session and CSRF; the SuperAdmin signs in and can publish
        _, lo = self._post("/api/auth/logout", {}, user_csrf)
        self.assertIsNotNone(lo["csrf_token"])
        super_csrf = self.login_as("super_owner", "SUPERADMIN")
        from tests._helpers import mark_reauth
        mark_reauth(self.db_path, self.cookies["vaultstep_sid"])
        st_pub, pub_body = self._post("/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, super_csrf)
        self.assertEqual(st_pub, 200)
        self.assertEqual(pub_body["updated_by"], "super_owner")

        st_ulist, ulist = self._get("/api/admin/users")
        self.assertEqual(st_ulist, 200)
        self.assertEqual(len(ulist["users"]), 2)
        self.assertNotIn("admin_invite_code", ulist)
        rahul_row = next(u for u in ulist["users"] if u["username"] == "rahul_k")
        super_row = next(u for u in ulist["users"] if u["username"] == "super_owner")

        # The SuperAdmin cannot delete their own account from the admin table, but can delete a member
        self.assertEqual(self._post("/api/admin/users/delete", {"user_id": super_row["id"]}, super_csrf)[0], 422)
        st_del, del_body = self._post("/api/admin/users/delete", {"user_id": rahul_row["id"]}, super_csrf)
        self.assertEqual(st_del, 200)
        self.assertEqual(len(del_body["summary"]["users"]), 1)

        # Purge dormant guest sessions
        self.assertEqual(self._post("/api/admin/users/purge-dormant", {}, super_csrf)[0], 200)

    def test_logged_in_user_planner_persistence_and_superadmin_dashboard(self) -> None:
        _, sess0 = self._get("/api/session")
        csrf0 = sess0["csrf_token"]

        # Sign in as a USER, create a plan, rate alert & feedback preference
        user_csrf = self.login_as("alice_saver", display_name="Alice Saver")

        st_plan, plan_body = self._post(
            "/api/plan/natural",
            {"prompt": "I have 10 lakh and need constant monthly income for 3 years"},
            user_csrf,
        )
        self.assertEqual(st_plan, 200)
        strat_id = plan_body["strategy"]["strategy_id"]

        st_alert, _ = self._post(
            "/api/alerts", {"bank_id": "sbi", "direction": "ABOVE_OR_EQUAL", "target_rate": 7.5}, user_csrf
        )
        self.assertEqual(st_alert, 201)

        st_fb, _ = self._post(
            "/api/feedback",
            {"strategy_id": strat_id, "rating": "adjust", "reason_tag": "prefer_psu", "comment": "Prefer PSU"},
            user_csrf,
        )
        self.assertEqual(st_fb, 201)

        # Logout isolates back to clean guest session
        st_out, out_body = self._post("/api/auth/logout", {}, user_csrf)
        self.assertEqual(st_out, 200)
        _, guest_sess = self._get("/api/session")
        self.assertIsNone(guest_sess["current_user"])
        self.assertEqual(len(guest_sess["history"]), 0)
        self.assertEqual(len(guest_sess["alerts"]), 0)
        self.assertEqual(guest_sess["preferences"]["preferred_bank_tiers"], ["PSU", "PRIVATE", "SFB"])

        # Simulate completely brand-new browser session & login again -> data must restore
        self.cookies.clear()
        in_csrf = self.login_as("alice_saver")
        _, restored = self._get("/api/session")
        self.assertEqual(restored["current_user"]["username"], "alice_saver")
        self.assertEqual(len(restored["history"]), 1)
        self.assertEqual(len(restored["alerts"]), 1)
        self.assertEqual(restored["preferences"]["preferred_bank_tiers"], ["PSU", "PRIVATE"])
        self.assertEqual(len(restored["feedback_history"]), 1)

        # Logout alice, sign in the SUPERADMIN and read the dashboard
        self._post("/api/auth/logout", {}, in_csrf)
        self.cookies.clear()
        self.login_as("super_boss", "SUPERADMIN")

        st_dash, dash = self._get("/api/superadmin/dashboard")
        self.assertEqual(st_dash, 200)
        self.assertGreaterEqual(dash["summary"]["total_plans"], 1)
        alice_stats = next(u for u in dash["per_user_activity"] if u["username"] == "alice_saver")
        self.assertEqual(alice_stats["plans_count"], 1)
        self.assertEqual(alice_stats["alerts_count"], 1)
        self.assertEqual(alice_stats["feedback_count"], 1)
        self.assertGreater(len(dash["recent_activities"]), 0)

        # A regular signed-in user gets 403 on the SuperAdmin dashboard
        self.cookies.clear()
        self.login_as("regular_user")
        self.assertEqual(self._get("/api/superadmin/dashboard")[0], 403)

    def test_multichannel_notifications_email_whatsapp_sms_on_maturity_and_rate_alerts(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]

        ucSRF = self.login_as("notify_user", display_name="Notify User", email="notify@example.com")

        # Alerts can only go to the Google account email, never to a third party
        st_other, _ = self._post("/api/account/notifications", {"email": "victim@example.org", "phone": "", "notify_channel": "EMAIL"}, ucSRF)
        self.assertEqual(st_other, 422)

        # Reject an invalid phone number
        st_bad_phone, _ = self._post(
            "/api/account/notifications", {"email": "", "phone": "123", "notify_channel": "WHATSAPP"}, ucSRF
        )
        self.assertEqual(st_bad_phone, 422)

        # Email + 10-digit Indian mobile -> phone normalised to +91, channel ALL
        st_reg, reg_body = self._post(
            "/api/account/notifications",
            {"email": "Notify@Example.COM", "phone": "9876543210", "notify_channel": "ALL"},
            ucSRF,
        )
        self.assertEqual(st_reg, 200)
        self.assertEqual(reg_body["user"]["email"], "notify@example.com")
        self.assertEqual(reg_body["user"]["phone"], "+919876543210")
        self.assertEqual(reg_body["user"]["notify_channel"], "ALL")

        # Add an FD maturing in 3 days (URGENT_5_DAY) -> triggers EMAIL, WHATSAPP, SMS notifications cleanly
        today = date.today()
        st_dep, dep_body = self._post(
            "/api/portfolio",
            {
                "holder_name": "Self",
                "holder_is_senior": False,
                "bank_id": "sbi",
                "deposit_type": "FD",
                "principal_or_monthly_inr": 200_000,
                "interest_rate_pct": 6.5,
                "start_date": (today - timedelta(days=362)).isoformat(),
                "maturity_date": (today + timedelta(days=3)).isoformat(),
                "auto_renew": False,
            },
            ucSRF,
        )
        self.assertEqual(st_dep, 201)
        self.assertEqual(len(dep_body["dispatched_notifications"]), 3)
        channels = {n["channel"] for n in dep_body["dispatched_notifications"]}
        self.assertEqual(channels, {"EMAIL", "WHATSAPP", "SMS"})

        # Refreshing portfolio / session is idempotent (does not duplicate the 3 maturity alerts)
        self._get("/api/portfolio")
        st_notifs, notifs = self._get("/api/notifications")
        self.assertEqual(st_notifs, 200)
        self.assertEqual(len(notifs["notifications"]), 3)

        # Create a rate alert & trigger rate shift -> dispatches RATE_ALERT across EMAIL/WHATSAPP/SMS
        st_al, _ = self._post(
            "/api/alerts",
            {"bank_id": "sbi", "direction": "ABOVE_OR_EQUAL", "target_rate": 7.0},
            ucSRF,
        )
        self.assertEqual(st_al, 201)
        # Guest what-if simulation is read-only: it must not notify anyone.
        st_sim, _ = self._post("/api/rates/simulate", {"bank_id": "sbi", "delta_bps": 50}, ucSRF)
        self.assertEqual(st_sim, 200)
        _, notifs_after_sim = self._get("/api/notifications")
        self.assertEqual(len(notifs_after_sim["notifications"]), 3)

        # An official (admin) publish persists the change and dispatches the RATE_ALERT x 3 channels.
        from app.notifications import dispatch_triggered_rate_alerts
        from app.rates_policy import simulate_rate_change

        published = simulate_rate_change("sbi", 50, db_path=self.db_path)
        dispatch_triggered_rate_alerts(published.pop("triggered_alerts", []), db_path=self.db_path)

        _, notifs_after_rate = self._get("/api/notifications")
        self.assertEqual(len(notifs_after_rate["notifications"]), 6)

        # Switch preference to WHATSAPP only & send manual Test Alert -> adds 1 WHATSAPP notification
        st_upd, upd_body = self._post(
            "/api/account/notifications",
            {"email": "notify@example.com", "phone": "9876543210", "notify_channel": "WHATSAPP"},
            ucSRF,
        )
        self.assertEqual(st_upd, 200)
        self.assertEqual(upd_body["user"]["notify_channel"], "WHATSAPP")

        st_test, test_body = self._post("/api/notifications/test", {}, ucSRF)
        self.assertEqual(st_test, 201)
        self.assertEqual(len(test_body["sent"]), 1)
        self.assertEqual(test_body["sent"][0]["channel"], "WHATSAPP")

    def test_sql_injection_safety(self) -> None:
        _, sess = self._get("/api/session")
        csrf = sess["csrf_token"]
        # SQL injection string in NL prompt is refused by the planner guard; nothing is executed either way.
        st_sqli, _ = self._post("/api/plan/natural", {"prompt": "I have 10 lakh'; DROP TABLE users; --"}, csrf)
        self.assertEqual(st_sqli, 422)
        self.assertEqual(self._get("/api/session")[0], 200)


if __name__ == "__main__":
    unittest.main()
