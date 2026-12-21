"""Email verification and per-person, email-bound admin invites (RBAC step 4)."""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.db import (
    check_email_verification, create_admin_invite, create_email_verification, create_user, get_connection,
    get_user_by_id, init_db, list_admin_audit, list_pending_invites, redeem_admin_invite, revoke_admin_invite,
)
from tests._helpers import seed_superadmin
from tests.test_portfolio_and_roles import TestPortfolioAndRoles


def _mk(db: Path, name: str, email: str, verified: bool = True) -> int:
    u = create_user(name, name, "USER", "x", email=email, db_path=db)
    if verified:
        with get_connection(db) as conn:
            conn.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (u["id"],))
    return int(u["id"])


class EmailCodeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "e.db"
        init_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_good_code_verifies_and_is_single_use(self) -> None:
        uid = _mk(self.db, "asha", "asha@example.com", verified=False)
        code, _ = create_email_verification(uid, "asha@example.com", db_path=self.db)
        self.assertRegex(code, r"^\d{6}$")
        self.assertEqual(check_email_verification(uid, "asha@example.com", code, db_path=self.db), "ok")
        self.assertEqual(get_user_by_id(uid, db_path=self.db)["email_verified"], 1)
        self.assertEqual(check_email_verification(uid, "asha@example.com", code, db_path=self.db), "expired")

    def test_cooldown_and_lockout(self) -> None:
        uid = _mk(self.db, "ravi", "ravi@example.com", verified=False)
        code, _ = create_email_verification(uid, "ravi@example.com", db_path=self.db)
        again, wait = create_email_verification(uid, "ravi@example.com", db_path=self.db)
        self.assertIsNone(again)
        self.assertGreater(wait, 0)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(check_email_verification(uid, "ravi@example.com", wrong, db_path=self.db), "invalid")
        self.assertEqual(check_email_verification(uid, "ravi@example.com", code, db_path=self.db), "locked")
        self.assertEqual(get_user_by_id(uid, db_path=self.db)["email_verified"], 0)

    def test_code_for_another_email_is_rejected(self) -> None:
        uid = _mk(self.db, "meena", "meena@example.com", verified=False)
        code, _ = create_email_verification(uid, "meena@example.com", db_path=self.db)
        self.assertEqual(check_email_verification(uid, "other@example.com", code, db_path=self.db), "expired")

    def test_expired_code(self) -> None:
        uid = _mk(self.db, "old", "old@example.com", verified=False)
        code, _ = create_email_verification(uid, "old@example.com", db_path=self.db)
        with get_connection(self.db) as conn:
            conn.execute("UPDATE email_verifications SET expires_at = '2000-01-01T00:00:00Z'")
        self.assertEqual(check_email_verification(uid, "old@example.com", code, db_path=self.db), "expired")


class InviteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "i.db"
        init_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_happy_path_promotes_once(self) -> None:
        uid = _mk(self.db, "kiran", "Kiran@Example.com")
        tok = create_admin_invite("kiran@example.com", 1, db_path=self.db)
        self.assertEqual(redeem_admin_invite(uid, tok, db_path=self.db), "ok")
        self.assertEqual(get_user_by_id(uid, db_path=self.db)["role"], "ADMIN")
        self.assertEqual(redeem_admin_invite(uid, tok, db_path=self.db), "not_user")
        self.assertEqual(list_pending_invites(db_path=self.db), [])

    def test_token_is_hashed_at_rest(self) -> None:
        tok = create_admin_invite("a@example.com", 1, db_path=self.db)
        with get_connection(self.db) as conn:
            blob = str([dict(r) for r in conn.execute("SELECT * FROM admin_invites").fetchall()])
        self.assertNotIn(tok, blob)

    def test_wrong_person_unverified_wrong_token_revoked_expired(self) -> None:
        tok = create_admin_invite("good@example.com", 1, db_path=self.db)
        thief = _mk(self.db, "thief", "thief@example.com")
        self.assertEqual(redeem_admin_invite(thief, tok, db_path=self.db), "invalid")
        unver = _mk(self.db, "unver", "good@example.com", verified=False)
        self.assertEqual(redeem_admin_invite(unver, tok, db_path=self.db), "unverified")
        owner = _mk(self.db, "owner", "good2@example.com")
        self.assertEqual(redeem_admin_invite(owner, "not-a-token", db_path=self.db), "invalid")
        t2 = create_admin_invite("good2@example.com", 1, db_path=self.db)
        inv_id = list_pending_invites(db_path=self.db)[0]["id"]
        self.assertIsNotNone(revoke_admin_invite(inv_id, db_path=self.db))
        self.assertEqual(redeem_admin_invite(owner, t2, db_path=self.db), "invalid")
        t3 = create_admin_invite("good2@example.com", 1, db_path=self.db)
        with get_connection(self.db) as conn:
            conn.execute("UPDATE admin_invites SET expires_at = '2000-01-01T00:00:00Z'")
        self.assertEqual(redeem_admin_invite(owner, t3, db_path=self.db), "invalid")

    def test_new_invite_replaces_old_for_same_email(self) -> None:
        old = create_admin_invite("x@example.com", 1, db_path=self.db)
        new = create_admin_invite("x@example.com", 1, db_path=self.db)
        uid = _mk(self.db, "xx", "x@example.com")
        self.assertEqual(redeem_admin_invite(uid, old, db_path=self.db), "invalid")
        self.assertEqual(redeem_admin_invite(uid, new, db_path=self.db), "ok")

    def test_email_change_resets_verification(self) -> None:
        from app.db import update_user_notification_settings
        uid = _mk(self.db, "chg", "chg@example.com")
        update_user_notification_settings(uid, "chg@example.com", "", "IN_APP", db_path=self.db)
        self.assertEqual(get_user_by_id(uid, db_path=self.db)["email_verified"], 1)
        update_user_notification_settings(uid, "new@example.com", "", "IN_APP", db_path=self.db)
        self.assertEqual(get_user_by_id(uid, db_path=self.db)["email_verified"], 0)


class InviteEndpointTests(TestPortfolioAndRoles):
    def test_full_flow_over_http(self) -> None:
        sent: list[tuple[str, str, str]] = []

        def fake(channel: str, to: str, subject: str, body: str):
            sent.append((to, subject, body))
            return "SENT_LIVE", "ok"

        with mock.patch("app.server.dispatch_via_channel", fake):
            _, sess = self._get("/api/session")
            _, reg = self._post(
                "/api/auth/register",
                {"username": "newadmin", "password": "secret123", "email": "newadmin@example.com"},
                sess["csrf_token"],
            )
            csrf = reg["csrf_token"]
            # cannot redeem before verifying email; non-superadmin cannot invite
            self.assertEqual(self._post("/api/account/redeem-invite", {"token": "x" * 20}, csrf)[0], 422)
            self.assertEqual(self._post("/api/superadmin/invites", {"email": "a@b.co"}, csrf)[0], 403)
            # verify email using the emailed code (never returned in the response)
            st, body = self._post("/api/account/email/send-code", {}, csrf)
            self.assertEqual(st, 200)
            self.assertNotIn("code", str(body).lower().replace("email_unavailable", ""))
            code = re.search(r"code is (\d{6})", sent[-1][2]).group(1)
            self.assertEqual(self._post("/api/account/email/verify", {"code": "12"}, csrf)[0], 422)
            st, _ = self._post("/api/account/email/verify", {"code": code}, csrf)
            self.assertEqual(st, 200)
            _, me = self._get("/api/session")
            self.assertEqual(me["current_user"]["email_verified"], 1)
            _, lo = self._post("/api/auth/logout", {}, csrf)
            # superadmin invites that email
            seed_superadmin(self.db_path, "boss_i", "bosspass1")
            _, li = self._post("/api/auth/login", {"username": "boss_i", "password": "bosspass1"}, lo["csrf_token"])
            sc = li["csrf_token"]
            st, _ = self._post("/api/superadmin/invites", {"email": "newadmin@example.com"}, sc)
            self.assertEqual(st, 201)
            token = re.search(r"code under '[^']+': (\S+)", sent[-1][2]).group(1)
            _, dash = self._get("/api/superadmin/dashboard")
            self.assertEqual([i["email"] for i in dash["pending_invites"]], ["newadmin@example.com"])
            self.assertNotIn(token, str(dash))
            _, lo2 = self._post("/api/auth/logout", {}, sc)
            _, li2 = self._post("/api/auth/login", {"username": "newadmin", "password": "secret123"}, lo2["csrf_token"])
            c2 = li2["csrf_token"]
            self.assertEqual(self._post("/api/account/redeem-invite", {"token": "wrong-token-value"}, c2)[0], 403)
            st, ok = self._post("/api/account/redeem-invite", {"token": token}, c2)
            self.assertEqual((st, ok["role"]), (200, "ADMIN"))
            self.assertEqual(self._post("/api/account/redeem-invite", {"token": token}, c2)[0], 403)
        actions = [a["action"] for a in list_admin_audit(db_path=self.db_path)]
        self.assertIn("invite.create", actions)
        self.assertIn("invite.redeem", actions)
        self.assertIn("invite.redeem_failed", actions)
        self.assertNotIn(token, str(list_admin_audit(db_path=self.db_path)))

    def test_no_invite_when_email_cannot_be_sent(self) -> None:
        with mock.patch("app.server.dispatch_via_channel", lambda *a: ("LOGGED_POC", "no smtp")):
            _, sess = self._get("/api/session")
            _, lo = self._post("/api/auth/logout", {}, sess["csrf_token"])
            seed_superadmin(self.db_path, "boss_j", "bosspass1")
            _, li = self._post("/api/auth/login", {"username": "boss_j", "password": "bosspass1"}, lo["csrf_token"])
            st, body = self._post("/api/superadmin/invites", {"email": "z@example.com"}, li["csrf_token"])
            self.assertEqual((st, body["code"]), (503, "email_unavailable"))
            self.assertEqual(list_pending_invites(db_path=self.db_path), [])


for _n in [n for n in dir(InviteEndpointTests) if n.startswith("test_") and n not in ("test_full_flow_over_http", "test_no_invite_when_email_cannot_be_sent")]:
    setattr(InviteEndpointTests, _n, None)

if __name__ == "__main__":
    unittest.main()
