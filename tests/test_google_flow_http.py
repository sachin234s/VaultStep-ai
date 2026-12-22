"""HTTP-level tests of Google sign-in, consent, approval gate and user-level isolation (UBAC)."""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import date, timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

from app import google_auth as ga
from tests.test_portfolio_and_roles import TestPortfolioAndRoles
from tests.test_security_and_api import _InMemoryHandler, _parse_raw_http_response

OWNER_EMAIL = "owner@example.com"
ENV = {
    "VAULTSTEP_GOOGLE_CLIENT_ID": "cid.apps.googleusercontent.com",
    "VAULTSTEP_GOOGLE_CLIENT_SECRET": "shh",
    "VAULTSTEP_PUBLIC_URL": "https://staging.example.com",
    "VAULTSTEP_SUPERADMIN_EMAIL": OWNER_EMAIL,
}


def _id_token(sub: str, email: str, nonce: str, **over) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com", "aud": ENV["VAULTSTEP_GOOGLE_CLIENT_ID"], "sub": sub, "email": email,
        "email_verified": True, "name": email.split("@")[0].title(), "nonce": nonce, "iat": now, "exp": now + 3600,
    }
    claims.update(over)
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


class Browser:
    """One cookie jar = one browser, talking to the shared in-memory server object."""

    def __init__(self, test: TestPortfolioAndRoles) -> None:
        self.t = test
        self.cookies: dict[str, str] = {}

    def _cookie(self) -> str:
        return "Cookie: " + "; ".join(f"{k}={v}" for k, v in self.cookies.items()) + "\r\n" if self.cookies else ""

    def _absorb(self, sc: list[str]) -> None:
        for c in sc:
            k, v = c.split(";", 1)[0].split("=", 1)
            self.cookies[k.strip()] = v.strip()

    def raw_get(self, path: str):
        raw = f"GET {path} HTTP/1.1\r\nHost: localhost\r\n{self._cookie()}\r\n".encode()
        h = _InMemoryHandler(raw, self.t.server_obj)
        status, headers, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        self._absorb(sc)
        return status, headers, body

    def get(self, path: str):
        status, _, body = self.raw_get(path)
        return status, json.loads(body.decode())

    def post(self, path: str, payload: dict, csrf: str):
        b = json.dumps(payload).encode()
        raw = (
            f"POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(b)}\r\nX-CSRF-Token: {csrf}\r\n{self._cookie()}\r\n"
        ).encode() + b
        h = _InMemoryHandler(raw, self.t.server_obj)
        status, _, sc, body = _parse_raw_http_response(h.wfile.getvalue())
        self._absorb(sc)
        return status, json.loads(body.decode())

    def csrf(self) -> str:
        return self.get("/api/session")[1]["csrf_token"]

    def google_login(self, sub: str, email: str, fresh: bool = False, **claim_over):
        """Runs start -> (mocked Google) -> callback. Returns the callback redirect Location."""
        self.get("/api/session")  # establish the browser session first
        st, headers, _ = self.raw_get("/auth/google/start" + ("?fresh=1" if fresh else ""))
        assert st == 302, st
        q = parse_qs(urlparse(headers["Location"]).query)
        state, nonce = q["state"][0], q["nonce"][0]
        over = dict(claim_over)
        use_nonce = over.pop("nonce", nonce)
        fake = lambda code, verifier, http_post=None: {"id_token": _id_token(sub, email, use_nonce, **over)}  # noqa: E731
        with mock.patch("app.google_auth.exchange_code", fake):
            st2, headers2, _ = self.raw_get(f"/auth/google/callback?code=abc&state={state}")
        assert st2 == 302, st2
        return headers2["Location"], state

    def consent(self, **over):
        payload = {"consent": True, "display_name": "Test Person", "language": "en", "tax_slab": 20, "is_senior": False, "phone": ""}
        payload.update(over)
        return self.post("/api/account/consent", payload, self.csrf())


class GoogleFlowTests(TestPortfolioAndRoles):
    def setUp(self) -> None:
        super().setUp()
        self._old = {k: os.environ.get(k) for k in ENV}
        os.environ.update(ENV)
        self.sent: list[tuple[str, str, str]] = []
        self._p = mock.patch("app.server.dispatch_via_channel", lambda ch, to, sub, body: (self.sent.append((to, sub, body)) or ("SENT_LIVE", "ok")))
        self._p.start()

    def tearDown(self) -> None:
        self._p.stop()
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def _owner(self) -> Browser:
        b = Browser(self)
        loc, _ = b.google_login("sub-owner", OWNER_EMAIL)
        self.assertEqual(loc, "/account")
        st, body = b.consent(display_name="Owner")
        self.assertEqual((st, body["status"]), (200, "ACTIVE"))  # the owner skips the approval queue
        return b

    def test_start_redirects_to_google_with_pkce(self) -> None:
        b = Browser(self)
        b.get("/api/session")
        st, headers, _ = b.raw_get("/auth/google/start")
        loc = urlparse(headers["Location"])
        q = parse_qs(loc.query)
        self.assertEqual((st, loc.netloc), (302, "accounts.google.com"))
        self.assertEqual(q["redirect_uri"], ["https://staging.example.com/auth/google/callback"])
        self.assertEqual(q["code_challenge_method"], ["S256"])

    def test_fresh_re_login_asks_google_for_auth_time(self) -> None:
        b = Browser(self)
        b.get("/api/session")
        _, headers, _ = b.raw_get("/auth/google/start?fresh=1")
        q = parse_qs(urlparse(headers["Location"]).query)
        self.assertEqual((q["prompt"][0], q["max_age"][0]), ("login", "0"))
        self.assertEqual(json.loads(q["claims"][0]), {"id_token": {"auth_time": {"essential": True}}})
        _, headers, _ = b.raw_get("/auth/google/start")
        self.assertNotIn("claims", parse_qs(urlparse(headers["Location"]).query))

    def test_not_configured_redirects_with_error(self) -> None:
        os.environ["VAULTSTEP_GOOGLE_CLIENT_ID"] = ""
        b = Browser(self)
        b.get("/api/session")
        st, headers, _ = b.raw_get("/auth/google/start")
        self.assertEqual((st, headers["Location"]), (302, "/account?signin_error=not_configured"))

    def test_new_user_is_gated_until_consent_and_approval(self) -> None:
        owner = self._owner()
        user = Browser(self)
        loc, _ = user.google_login("sub-asha", "asha@example.com")
        self.assertEqual(loc, "/account")
        _, sess = user.get("/api/session")
        self.assertIsNone(sess["current_user"])
        self.assertEqual((sess["pending_user"]["status"], sess["google_enabled"]), ("PENDING_CONSENT", True))
        csrf = sess["csrf_token"]
        # waiting accounts are guests everywhere: every signed-in endpoint refuses them
        for path, body in (("/api/account/profile", {"is_senior": True}), ("/api/account/notifications", {"email": "a@b.co"})):
            self.assertEqual(user.post(path, body, csrf)[0], 401, path)
        self.assertEqual(user.post("/api/superadmin/users/decision", {"user_id": 1, "approve": True}, csrf)[0], 403)
        # consent validation
        self.assertEqual(user.consent(consent=False)[0], 422)
        self.assertEqual(user.consent(language="fr")[0], 422)
        self.assertEqual(user.consent(tax_slab=17)[0], 422)
        self.assertEqual(user.consent(phone="12ab")[0], 422)
        st, body = user.consent(display_name="Asha K", language="hi", is_senior=True, phone="98765 43210")
        self.assertEqual((st, body["status"]), (200, "PENDING_APPROVAL"))
        self.assertEqual(user.consent()[0], 409)
        mail = [m for m in self.sent if m[0] == OWNER_EMAIL]
        self.assertEqual(len(mail), 1)
        self.assertIn("asha@example.com", mail[0][2])
        self.assertNotIn("/approve", mail[0][2])  # no one-click approve link
        # still a guest while waiting
        self.assertIsNone(user.get("/api/session")[1]["current_user"])
        # owner sees the queue and approves
        dash = owner.get("/api/superadmin/dashboard")[1]
        self.assertEqual([p["email"] for p in dash["pending_users"]], ["asha@example.com"])
        pid = dash["pending_users"][0]["id"]
        self.assertEqual(owner.post("/api/superadmin/users/decision", {"user_id": pid, "approve": True}, owner.csrf())[0], 200)
        self.assertTrue(any(m[0] == "asha@example.com" and "approved" in m[1] for m in self.sent))
        # the waiting browser is promoted on its next request
        cu = user.get("/api/session")[1]["current_user"]
        self.assertEqual((cu["email"], cu["role"]), ("asha@example.com", "USER"))
        self.assertEqual(user.post("/api/account/profile", {"is_senior": False}, user.csrf())[0], 200)
        audit = owner.get("/api/superadmin/dashboard")[1]["audit_log"]
        self.assertEqual(audit[0]["action"], "users.approve")

    def test_decline_keeps_user_out(self) -> None:
        owner = self._owner()
        user = Browser(self)
        user.google_login("sub-d", "d@example.com")
        user.consent()
        pid = owner.get("/api/superadmin/dashboard")[1]["pending_users"][0]["id"]
        owner.post("/api/superadmin/users/decision", {"user_id": pid, "approve": False}, owner.csrf())
        self.assertIsNone(user.get("/api/session")[1]["current_user"])
        self.assertEqual(user.get("/api/session")[1]["pending_user"]["status"], "DECLINED")
        # signing in again does not reopen the door
        user2 = Browser(self)
        user2.google_login("sub-d", "d@example.com")
        self.assertEqual(user2.get("/api/session")[1]["pending_user"]["status"], "DECLINED")
        self.assertEqual(user2.consent()[0], 409)

    def test_approval_switch_and_suspend(self) -> None:
        owner = self._owner()
        self.assertEqual(owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())[0], 200)
        user = Browser(self)
        user.google_login("sub-s", "s@example.com")
        st, body = user.consent()
        self.assertEqual(body["status"], "ACTIVE")
        self.assertEqual(user.get("/api/session")[1]["current_user"]["email"], "s@example.com")
        uid = user.get("/api/session")[1]["current_user"]["id"]
        self.assertEqual(owner.post("/api/superadmin/users/suspend", {"user_id": uid, "suspended": True}, owner.csrf())[0], 200)
        self.assertIsNone(user.get("/api/session")[1]["current_user"])  # session ended at once
        again = Browser(self)
        again.google_login("sub-s", "s@example.com")
        self.assertEqual(again.get("/api/session")[1]["pending_user"]["status"], "SUSPENDED")
        self.assertEqual(owner.post("/api/superadmin/users/suspend", {"user_id": uid, "suspended": False}, owner.csrf())[0], 200)
        back = Browser(self)
        back.google_login("sub-s", "s@example.com")
        self.assertEqual(back.get("/api/session")[1]["current_user"]["email"], "s@example.com")
        # nobody can suspend the owner
        oid = owner.get("/api/session")[1]["current_user"]["id"]
        self.assertEqual(owner.post("/api/superadmin/users/suspend", {"user_id": oid, "suspended": True}, owner.csrf())[0], 404)

    def test_login_attacks_are_rejected(self) -> None:
        # state from another browser (login CSRF)
        victim, attacker = Browser(self), Browser(self)
        victim.get("/api/session"); attacker.get("/api/session")
        _, headers, _ = attacker.raw_get("/auth/google/start")
        state = parse_qs(urlparse(headers["Location"]).query)["state"][0]
        st, h, _ = victim.raw_get(f"/auth/google/callback?code=x&state={state}")
        self.assertEqual(h["Location"], "/account?signin_error=session_mismatch")
        # replayed state
        b = Browser(self)
        loc, state = b.google_login("sub-r", "r@example.com")
        _, h2, _ = b.raw_get(f"/auth/google/callback?code=x&state={state}")
        self.assertEqual(h2["Location"], "/account?signin_error=session_mismatch")
        # wrong nonce, unverified email, wrong audience: nothing is created
        for over, code in ((dict(nonce="evil"), "bad_nonce"), (dict(email_verified=False), "email_not_verified"), (dict(aud="other"), "bad_audience")):
            x = Browser(self)
            loc, _ = x.google_login("sub-bad", "bad@example.com", **over)
            self.assertEqual(loc, f"/account?signin_error={code}")
            self.assertIsNone(x.get("/api/session")[1]["pending_user"])
        # user denied consent at Google
        y = Browser(self)
        y.get("/api/session")
        self.assertEqual(y.raw_get("/auth/google/callback?error=access_denied&state=s")[1]["Location"], "/account?signin_error=access_denied")

    def test_second_identity_with_owner_email_is_not_superadmin(self) -> None:
        self._owner()
        clone = Browser(self)
        clone.google_login("sub-clone", OWNER_EMAIL)
        self.assertEqual(clone.get("/api/session")[1]["pending_user"]["role"], "USER")

    def test_roles_cannot_be_changed_and_owner_regains_role_on_sign_in(self) -> None:
        import sqlite3
        owner = self._owner()
        oid = owner.get("/api/session")[1]["current_user"]["id"]
        self.assertEqual(owner.post("/api/admin/users/role", {"user_id": oid, "role": "USER"}, owner.csrf())[0], 404)  # route retired
        # even if the role were damaged some other way, a fresh Google sign-in by the owner email restores it
        con = sqlite3.connect(self.db_path)
        con.execute("UPDATE users SET role = 'USER' WHERE id = ?", (oid,))
        con.commit()
        con.close()
        again = Browser(self)
        again.google_login("sub-owner", OWNER_EMAIL)
        self.assertEqual(again.get("/api/session")[1]["current_user"]["role"], "SUPERADMIN")

    def test_superadmin_can_delete_a_member(self) -> None:
        owner = self._owner()
        owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())
        u = Browser(self)
        u.google_login("sub-del", "del@example.com")
        u.consent()
        uid = u.get("/api/session")[1]["current_user"]["id"]
        st, body = owner.post("/api/admin/users/delete", {"user_id": uid}, owner.csrf())
        self.assertEqual((st, body.get("deleted")), (200, True))
        self.assertIsNone(u.get("/api/session")[1]["current_user"])
        # a signed-out browser gets a clear message, not a role error
        guest = Browser(self)
        st, body = guest.post("/api/admin/users/delete", {"user_id": uid}, guest.csrf())
        self.assertEqual(st, 403)
        self.assertIn("session has ended", body["error"])

    def test_password_mfa_passkey_and_invite_routes_no_longer_exist(self) -> None:
        b = Browser(self)
        csrf = b.csrf()
        for path in (
            "/api/auth/register", "/api/auth/login", "/api/auth/mfa/setup", "/api/auth/passkey/login-verify",
            "/api/account/email/send-code", "/api/account/redeem-invite", "/api/superadmin/invites", "/api/superadmin/mfa-policy",
        ):
            self.assertEqual(b.post(path, {}, csrf)[0], 404, path)
        session = b.get("/api/session")[1]
        for gone in ("mfa_policy", "has_admin", "has_superadmin"):
            self.assertNotIn(gone, session)

    def test_users_cannot_touch_each_others_data(self) -> None:
        owner = self._owner()
        owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())
        a, c = Browser(self), Browser(self)
        for br, sub in ((a, "sub-a"), (c, "sub-c")):
            br.google_login(sub, f"{sub}@example.com")
            br.consent()
        today = date.today()
        dep = {
            "holder_name": "Self", "holder_is_senior": False, "bank_id": "sbi", "deposit_type": "FD",
            "principal_or_monthly_inr": 100_000, "interest_rate_pct": 6.5,
            "start_date": (today - timedelta(days=100)).isoformat(), "maturity_date": (today + timedelta(days=200)).isoformat(),
            "auto_renew": False,
        }
        st, created = a.post("/api/portfolio", dep, a.csrf())
        self.assertEqual(st, 201)
        dep_id = created["portfolio"]["deposits"][0]["id"]
        self.assertEqual(len(c.get("/api/portfolio")[1]["portfolio"]["deposits"]), 0)
        self.assertEqual(len(a.get("/api/portfolio")[1]["portfolio"]["deposits"]), 1)
        st, _ = c.post("/api/portfolio/delete", {"deposit_id": dep_id}, c.csrf())
        self.assertIn(st, (404, 422))
        self.assertEqual(len(a.get("/api/portfolio")[1]["portfolio"]["deposits"]), 1)
        # an ordinary user cannot reach admin data or actions
        self.assertEqual(c.get("/api/superadmin/dashboard")[0], 403)
        self.assertEqual(c.get("/api/admin/users")[0], 403)
        self.assertEqual(c.post("/api/superadmin/settings/approval", {"required": True}, c.csrf())[0], 403)

    def test_every_kind_of_personal_data_stays_with_its_owner(self) -> None:
        """UBAC sweep: deposits, alerts, plans, feedback, equity, notifications and preferences."""
        owner = self._owner()
        owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())
        a, c = Browser(self), Browser(self)
        for br, sub in ((a, "sub-a"), (c, "sub-c")):
            br.google_login(sub, f"{sub}@example.com")
            br.consent()
        today = date.today()
        dep = {
            "holder_name": "Asha", "holder_is_senior": False, "bank_id": "sbi", "deposit_type": "FD",
            "principal_or_monthly_inr": 250_000, "interest_rate_pct": 6.5,
            "start_date": (today - timedelta(days=360)).isoformat(), "maturity_date": (today + timedelta(days=3)).isoformat(),
            "auto_renew": False,
        }
        st, created = a.post("/api/portfolio", dep, a.csrf())
        self.assertEqual(st, 201)
        dep_id = created["portfolio"]["deposits"][0]["id"]
        self.assertEqual(a.post("/api/alerts", {"bank_id": "sbi", "direction": "ABOVE_OR_EQUAL", "target_rate": 7.5}, a.csrf())[0], 201)
        st, plan = a.post("/api/plan/natural", {"prompt": "I can save 35000 per month to buy jewellery every 3 years worth 5 lakh"}, a.csrf())
        self.assertEqual(st, 200)
        a_strategy = plan["strategy"]["strategy_id"]
        self.assertEqual(a.post("/api/feedback", {"strategy_id": a_strategy, "rating": "adjust", "reason_tag": "prefer_psu", "comment": "PSU only"}, a.csrf())[0], 201)
        self.assertIn(a.post("/api/equity/sample", {}, a.csrf())[0], (200, 201))
        a_sess = a.get("/api/session")[1]
        self.assertTrue(a_sess["history"] and a_sess["alerts"])

        # Another member sees none of it, through any read endpoint.
        c_sess = c.get("/api/session")[1]
        for key in ("history", "alerts", "maturity_alerts"):
            self.assertFalse(c_sess.get(key), key)
        self.assertNotIn("Asha", json.dumps(c_sess))
        self.assertEqual(c.get("/api/portfolio")[1]["portfolio"]["deposits"], [])
        self.assertEqual(c.get("/api/equity")[1]["analysis"]["summary"]["holdings_count"], 0)
        self.assertNotIn("Asha", json.dumps(c.get("/api/notifications")[1]))
        self.assertNotEqual(c_sess["preferences"], a_sess["preferences"])

        # ...and cannot change it: delete by id, clear equity, or attach feedback to A's plan.
        self.assertIn(c.post("/api/portfolio/delete", {"deposit_id": dep_id}, c.csrf())[0], (404, 422))
        c.post("/api/equity/clear", {}, c.csrf())
        c.post("/api/feedback", {"strategy_id": a_strategy, "rating": "helpful"}, c.csrf())
        from app.db import get_connection
        with get_connection(self.db_path) as conn:
            tagged = conn.execute("SELECT owner_key FROM user_feedback WHERE strategy_id = ?", (a_strategy,)).fetchall()
        self.assertEqual({r["owner_key"] for r in tagged}, {a_sess["current_user"] and f"user:{a_sess['current_user']['id']}"})
        self.assertEqual(len(a.get("/api/portfolio")[1]["portfolio"]["deposits"]), 1)
        self.assertGreater(a.get("/api/equity")[1]["analysis"]["summary"]["holdings_count"], 0)

        # Signing out leaves nothing behind for the next person on that browser.
        a.post("/api/auth/logout", {}, a.csrf())
        after = a.get("/api/session")[1]
        self.assertIsNone(after["current_user"])
        self.assertFalse(after["history"] or after["alerts"])
        self.assertEqual(a.get("/api/portfolio")[1]["portfolio"]["deposits"], [])
        # Signing back in (any browser) brings it back.
        a2 = Browser(self)
        a2.google_login("sub-a", "sub-a@example.com")
        self.assertEqual(len(a2.get("/api/portfolio")[1]["portfolio"]["deposits"]), 1)

    def test_dashboard_failure_still_shows_approvals(self) -> None:
        owner = self._owner()
        member = Browser(self)
        member.google_login("sub-p", "p@example.com")
        member.consent()
        with mock.patch("app.server.superadmin_activity_dashboard", side_effect=RuntimeError("boom")):
            with self.assertLogs("vaultstep", level="ERROR") as logs:
                st, dash = owner.get("/api/superadmin/dashboard")
        self.assertEqual(st, 200)
        self.assertTrue(dash["degraded"])
        self.assertEqual([p["email"] for p in dash["pending_users"]], ["p@example.com"])
        self.assertTrue(any("dashboard failed" in line for line in logs.output))
        # Ordinary members still get nothing.
        self.assertEqual(member.get("/api/superadmin/dashboard")[0], 403)

    def test_members_can_download_only_their_own_data(self) -> None:
        owner = self._owner()
        owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())
        a, c = Browser(self), Browser(self)
        for br, sub in ((a, "sub-a"), (c, "sub-c")):
            br.google_login(sub, f"{sub}@example.com")
            br.consent(display_name=f"Person {sub}", phone="9876543210" if sub == "sub-a" else "")
        today = date.today()
        a.post("/api/portfolio", {
            "holder_name": "Asha", "holder_is_senior": False, "bank_id": "sbi", "deposit_type": "FD",
            "principal_or_monthly_inr": 120_000, "interest_rate_pct": 6.5,
            "start_date": (today - timedelta(days=30)).isoformat(), "maturity_date": (today + timedelta(days=300)).isoformat(),
            "auto_renew": False,
        }, a.csrf())
        st, headers, body = a.raw_get("/api/account/export")
        self.assertEqual(st, 200)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        self.assertIn("no-store", headers.get("Cache-Control", ""))
        data = json.loads(body.decode())
        self.assertEqual(data["profile"]["email"], "sub-a@example.com")
        self.assertEqual(data["sign_in"]["google_account_id"], "sub-a")
        self.assertEqual([d["holder_name"] for d in data["deposits"]], ["Asha"])
        text = body.decode()
        for internal in ("owner_key", "session_id", "password_hash", "sub-c"):
            self.assertNotIn(internal, text, internal)
        # The other member's download holds none of A's data; guests get nothing.
        other = json.loads(c.raw_get("/api/account/export")[2].decode())
        self.assertEqual(other["deposits"], [])
        self.assertNotIn("Asha", json.dumps(other))
        self.assertEqual(Browser(self).raw_get("/api/account/export")[0], 401)

    def test_publishing_rates_needs_a_fresh_google_re_login(self) -> None:
        owner = self._owner()
        pub = {"bank_id": "sbi", "delta_bps": 25}
        st, body = owner.post("/api/admin/rates/update", pub, owner.csrf())
        self.assertEqual((st, body.get("code")), (401, "reauth_required"))
        self.assertFalse(owner.get("/api/session")[1]["reauth_fresh"])

        # Re-login whose Google sign-in is old (no fresh auth_time) does not count.
        loc, _ = owner.google_login("sub-owner", OWNER_EMAIL, fresh=True, auth_time=int(time.time()) - 3600)
        self.assertEqual(loc, "/rates?reauth=failed")
        self.assertEqual(owner.post("/api/admin/rates/update", pub, owner.csrf())[0], 401)
        loc, _ = owner.google_login("sub-owner", OWNER_EMAIL, fresh=True)  # no auth_time claim at all
        self.assertEqual(loc, "/rates?reauth=failed")

        # A genuine fresh re-login unlocks publishing for this browser only.
        loc, _ = owner.google_login("sub-owner", OWNER_EMAIL, fresh=True, auth_time=int(time.time()))
        self.assertEqual(loc, "/rates?reauth=ok")
        self.assertTrue(owner.get("/api/session")[1]["reauth_fresh"])
        self.assertEqual(owner.post("/api/admin/rates/update", pub, owner.csrf())[0], 200)

        # ...and only for 10 minutes.
        from app.db import get_connection
        with get_connection(self.db_path) as conn:
            conn.execute("UPDATE sessions SET reauth_at = '2000-01-01T00:00:00Z' WHERE reauth_at IS NOT NULL")
        self.assertEqual(owner.post("/api/admin/rates/update", pub, owner.csrf())[0], 401)

        # A fresh re-login does not give an ordinary member any publishing power.
        member = Browser(self)
        member.google_login("sub-m", "m@example.com")
        member.consent()
        pid = owner.get("/api/superadmin/dashboard")[1]["pending_users"][0]["id"]
        owner.post("/api/superadmin/users/decision", {"user_id": pid, "approve": True}, owner.csrf())
        loc, _ = member.google_login("sub-m", "m@example.com", fresh=True, auth_time=int(time.time()))
        self.assertEqual(loc, "/rates?reauth=ok")
        self.assertFalse(member.get("/api/session")[1]["reauth_fresh"])
        self.assertEqual(member.post("/api/admin/rates/update", pub, member.csrf())[0], 403)

    def test_google_account_erasure_needs_typed_email(self) -> None:
        owner = self._owner()
        owner.post("/api/superadmin/settings/approval", {"required": False}, owner.csrf())
        u = Browser(self)
        u.google_login("sub-e", "e@example.com")
        u.consent()
        self.assertEqual(u.post("/api/account/delete", {"confirm_email": "wrong@example.com"}, u.csrf())[0], 401)
        self.assertEqual(u.post("/api/account/delete", {"confirm_email": "E@Example.com"}, u.csrf())[0], 200)
        self.assertIsNone(u.get("/api/session")[1]["current_user"])
        again = Browser(self)
        again.google_login("sub-e", "e@example.com")
        self.assertEqual(again.get("/api/session")[1]["pending_user"]["status"], "PENDING_CONSENT")  # a fresh account
        # a waiting account can erase itself too
        self.assertEqual(again.post("/api/account/delete", {"confirm_email": "e@example.com"}, again.csrf())[0], 200)


for _n in [n for n in dir(GoogleFlowTests) if n.startswith("test_") and n not in GoogleFlowTests.__dict__]:
    setattr(GoogleFlowTests, _n, None)

if __name__ == "__main__":
    import unittest
    unittest.main()
