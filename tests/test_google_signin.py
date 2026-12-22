"""Google sign-in building blocks: claim validation, PKCE flow, user lifecycle, approval."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import google_auth as ga
from app.db import (
    complete_consent_and_profile, consume_oauth_flow, decide_user_approval, get_approval_required, get_connection,
    init_db, list_pending_users, save_oauth_flow, set_approval_required, set_user_suspended, upsert_google_user,
)

ENV = {
    "VAULTSTEP_GOOGLE_CLIENT_ID": "cid.apps.googleusercontent.com",
    "VAULTSTEP_GOOGLE_CLIENT_SECRET": "shh",
    "VAULTSTEP_PUBLIC_URL": "https://staging.example.com/",
}


def _token(claims: dict) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


def good_claims(**over):
    now = int(time.time())
    base = {
        "iss": "https://accounts.google.com", "aud": ENV["VAULTSTEP_GOOGLE_CLIENT_ID"], "sub": "1234567890",
        "email": "Asha@Example.com", "email_verified": True, "name": "Asha K", "nonce": "N1",
        "iat": now, "exp": now + 3600,
    }
    base.update(over)
    return base


class EnvMixin:
    def setUp(self) -> None:
        self._old = {k: os.environ.get(k) for k in ENV}
        os.environ.update(ENV)

    def tearDown(self) -> None:
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class ClaimTests(EnvMixin, unittest.TestCase):
    def test_valid_token_gives_minimal_identity(self) -> None:
        ident = ga.validate_claims(good_claims(), "N1")
        self.assertEqual(ident, {"sub": "1234567890", "email": "asha@example.com", "name": "Asha K"})

    def test_each_defect_is_rejected(self) -> None:
        cases = {
            "bad_issuer": good_claims(iss="https://evil.example"),
            "bad_audience": good_claims(aud="other-client"),
            "token_expired": good_claims(exp=int(time.time()) - 3600),
            "bad_nonce": good_claims(nonce="other"),
            "email_not_verified": good_claims(email_verified=False),
            "missing_identity": good_claims(sub=""),
        }
        for code, claims in cases.items():
            with self.assertRaises(ga.GoogleAuthError, msg=code) as cm:
                ga.validate_claims(claims, "N1")
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(ga.GoogleAuthError):  # "true" string is not True
            ga.validate_claims(good_claims(email_verified="true"), "N1")

    def test_decode_and_exchange_use_injected_transport(self) -> None:
        seen = {}

        def fake(url, form):
            seen.update(form, url=url)
            return {"id_token": _token(good_claims())}

        res = ga.exchange_code("CODE", "VER", http_post=fake)
        self.assertEqual((seen["code_verifier"], seen["grant_type"], seen["url"]), ("VER", "authorization_code", ga.TOKEN_URL))
        self.assertEqual(seen["redirect_uri"], "https://staging.example.com/auth/google/callback")
        self.assertEqual(ga.decode_id_token_claims(res["id_token"])["sub"], "1234567890")
        with self.assertRaises(ga.GoogleAuthError):
            ga.exchange_code("C", "V", http_post=lambda u, f: {"error": "invalid_grant"})
        with self.assertRaises(ga.GoogleAuthError):
            ga.decode_id_token_claims("not.a.jwt")

    def test_auth_url_has_pkce_state_nonce_and_fresh_login(self) -> None:
        flow = ga.new_flow()
        q = parse_qs(urlparse(ga.build_auth_url(flow)).query)
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual((q["state"], q["nonce"]), ([flow["state"]], [flow["nonce"]]))
        self.assertEqual(q["prompt"], ["select_account"])
        self.assertNotIn("max_age", q)
        q2 = parse_qs(urlparse(ga.build_auth_url(flow, fresh=True)).query)
        self.assertEqual((q2["prompt"], q2["max_age"]), (["login"], ["0"]))
        self.assertTrue(ga.is_configured())
        os.environ["VAULTSTEP_PUBLIC_URL"] = "http://evil.example.com"
        self.assertFalse(ga.is_configured())


class LifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "g.db"
        init_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_oauth_flow_is_single_use_and_bound_to_session(self) -> None:
        save_oauth_flow("st1", "sess-A", "n", "v", False, db_path=self.db)
        self.assertIsNone(consume_oauth_flow("st1", "sess-B", db_path=self.db))  # other browser: login CSRF blocked
        self.assertIsNone(consume_oauth_flow("st1", "sess-A", db_path=self.db))  # and now burned
        save_oauth_flow("st2", "sess-A", "n", "v", True, db_path=self.db)
        row = consume_oauth_flow("st2", "sess-A", db_path=self.db)
        self.assertEqual((row["nonce"], row["fresh"]), ("n", 1))
        self.assertIsNone(consume_oauth_flow("st2", "sess-A", db_path=self.db))
        save_oauth_flow("st3", "sess-A", "n", "v", False, db_path=self.db)
        with get_connection(self.db) as conn:
            conn.execute("UPDATE oauth_flows SET expires_at = '2000-01-01T00:00:00Z'")
        self.assertIsNone(consume_oauth_flow("st3", "sess-A", db_path=self.db))

    def test_superadmin_only_for_configured_verified_email_and_only_once(self) -> None:
        owner, created = upsert_google_user("s-owner", "Owner@Gmail.com", "Owner", "owner@gmail.com", db_path=self.db)
        self.assertEqual((owner["role"], owner["status"], created), ("SUPERADMIN", "PENDING_CONSENT", True))
        again, created2 = upsert_google_user("s-owner", "owner@gmail.com", "Owner", "owner@gmail.com", db_path=self.db)
        self.assertEqual((again["id"], created2), (owner["id"], False))
        # a different Google identity with the same email text cannot become a second SuperAdmin
        clone, _ = upsert_google_user("s-other", "owner@gmail.com", "Clone", "owner@gmail.com", db_path=self.db)
        self.assertEqual(clone["role"], "USER")
        user, _ = upsert_google_user("s-user", "asha@example.com", "Asha", "owner@gmail.com", db_path=self.db)
        self.assertEqual(user["role"], "USER")
        self.assertNotEqual(user["username"], clone["username"])

    def test_email_change_at_google_updates_same_account(self) -> None:
        u, _ = upsert_google_user("s1", "old@example.com", "A", db_path=self.db)
        u2, created = upsert_google_user("s1", "new@example.com", "A", db_path=self.db)
        self.assertEqual((u2["id"], u2["email"], created), (u["id"], "new@example.com", False))

    def test_consent_then_approval_flow(self) -> None:
        u, _ = upsert_google_user("s2", "ravi@example.com", "Ravi", db_path=self.db)
        self.assertEqual(get_approval_required(self.db), True)
        done = complete_consent_and_profile(u["id"], "Ravi S", "hi", 30, True, "9876543210", True, db_path=self.db)
        self.assertEqual((done["status"], done["language"], done["tax_slab"], done["is_senior"]), ("PENDING_APPROVAL", "hi", 30, 1))
        self.assertIsNone(complete_consent_and_profile(u["id"], "x", "en", None, False, "", True, db_path=self.db))  # not twice
        self.assertEqual([p["email"] for p in list_pending_users(db_path=self.db)], ["ravi@example.com"])
        self.assertIsNone(decide_user_approval(9999, True, 1, db_path=self.db))
        ok = decide_user_approval(u["id"], True, 1, db_path=self.db)
        self.assertEqual(ok["status"], "ACTIVE")
        self.assertIsNone(decide_user_approval(u["id"], False, 1, db_path=self.db))  # already decided
        self.assertEqual(list_pending_users(db_path=self.db), [])

    def test_decline_and_auto_approve_and_owner_skips_queue(self) -> None:
        a, _ = upsert_google_user("s3", "a@example.com", "A", db_path=self.db)
        complete_consent_and_profile(a["id"], "A", "en", None, False, "", True, db_path=self.db)
        self.assertEqual(decide_user_approval(a["id"], False, 1, db_path=self.db)["status"], "DECLINED")
        set_approval_required(False, self.db)
        self.assertFalse(get_approval_required(self.db))
        b, _ = upsert_google_user("s4", "b@example.com", "B", db_path=self.db)
        self.assertEqual(complete_consent_and_profile(b["id"], "B", "kn", None, False, "", get_approval_required(self.db), db_path=self.db)["status"], "ACTIVE")
        set_approval_required(True, self.db)
        o, _ = upsert_google_user("s5", "me@example.com", "Me", "me@example.com", db_path=self.db)
        self.assertEqual(complete_consent_and_profile(o["id"], "Me", "en", None, False, "", True, db_path=self.db)["status"], "ACTIVE")

    def test_suspend_and_reinstate_but_never_the_owner(self) -> None:
        o, _ = upsert_google_user("s6", "me@example.com", "Me", "me@example.com", db_path=self.db)
        complete_consent_and_profile(o["id"], "Me", "en", None, False, "", True, db_path=self.db)
        self.assertIsNone(set_user_suspended(o["id"], True, db_path=self.db))
        u, _ = upsert_google_user("s7", "u@example.com", "U", db_path=self.db)
        self.assertIsNone(set_user_suspended(u["id"], True, db_path=self.db))  # not active yet
        set_approval_required(False, self.db)
        complete_consent_and_profile(u["id"], "U", "en", None, False, "", False, db_path=self.db)
        self.assertEqual(set_user_suspended(u["id"], True, db_path=self.db)["status"], "SUSPENDED")
        self.assertEqual(set_user_suspended(u["id"], False, db_path=self.db)["status"], "ACTIVE")

    def test_legacy_accounts_are_retired_on_upgrade(self) -> None:
        import sqlite3
        old = Path(self.tmp.name) / "old.db"
        con = sqlite3.connect(old)
        con.executescript(
            """CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'USER', email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
            notify_channel TEXT NOT NULL DEFAULT 'IN_APP', password_hash TEXT NOT NULL, totp_secret TEXT NOT NULL DEFAULT '',
            mfa_enabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            INSERT INTO users (username, display_name, role, password_hash, created_at) VALUES ('legacy','L','ADMIN','x','2024-01-01');"""
        )
        con.commit(); con.close()
        init_db(old)
        with get_connection(old) as conn:
            self.assertEqual(conn.execute("SELECT status FROM users WHERE username='legacy'").fetchone()["status"], "RETIRED")
        init_db(old)  # idempotent: a second start does not retire new accounts
        u, _ = upsert_google_user("s9", "z@example.com", "Z", db_path=old)
        init_db(old)
        with get_connection(old) as conn:
            self.assertEqual(conn.execute("SELECT status FROM users WHERE id=?", (u["id"],)).fetchone()["status"], "PENDING_CONSENT")


if __name__ == "__main__":
    unittest.main()
