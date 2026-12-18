"""Tests for stdlib TOTP MFA, SuperAdmin MFA policy toggle, and inactivity auto-logout."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from app.db import (
    attach_user_to_session,
    create_user_with_bootstrap,
    ensure_session,
    get_connection,
    get_mfa_policy,
    init_db,
    resolve_owner_key,
    set_mfa_policy,
    set_user_mfa_enabled,
    set_user_totp_secret,
)
from app.security import build_totp_uri, generate_totp_code, generate_totp_secret, hash_password, verify_totp_code


class TestMfaAndIdle(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "mfa_test.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_totp_generation_and_verification(self) -> None:
        secret = generate_totp_secret()
        self.assertGreaterEqual(len(secret), 32)
        code = generate_totp_code(secret)
        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())
        self.assertTrue(verify_totp_code(secret, code))
        self.assertFalse(verify_totp_code(secret, "000000" if code != "000000" else "111111"))
        uri = build_totp_uri(secret, "sachin")
        self.assertIn("otpauth://totp/VaultStep%3Asachin", uri)

    def test_mfa_policy_and_inactivity_auto_logout(self) -> None:
        self.assertEqual(get_mfa_policy(self.db_path), "off")
        self.assertEqual(set_mfa_policy("required", self.db_path), "required")
        self.assertEqual(get_mfa_policy(self.db_path), "required")

        user, _ = create_user_with_bootstrap(
            username="mfa_user",
            display_name="MFA User",
            role="USER",
            password_hash=hash_password("StrongPass!99"),
            invite_ok=False,
            db_path=self.db_path,
        )
        sess = ensure_session("sess-mfa-1", self.db_path)
        sid = sess["session_id"] if isinstance(sess, dict) else sess
        new_sid = attach_user_to_session(sid, int(user["id"]), db_path=self.db_path)
        owner_key, current_user = resolve_owner_key(new_sid, self.db_path)
        self.assertEqual(owner_key, f"user:{user['id']}")
        self.assertIsNotNone(current_user)

        secret = generate_totp_secret()
        set_user_totp_secret(int(user["id"]), secret, db_path=self.db_path)
        set_user_mfa_enabled(int(user["id"]), True, db_path=self.db_path)

        # Simulate idle session older than 60s
        stale_ts = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
        with get_connection(self.db_path) as conn:
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE session_id = ?", (stale_ts, new_sid))
        with patch.dict(os.environ, {"VAULTSTEP_IDLE_TIMEOUT_SECONDS": "60"}):
            expired_owner, expired_user = resolve_owner_key(new_sid, self.db_path)
        self.assertEqual(expired_owner, f"sess:{new_sid}")
        self.assertIsNone(expired_user)


if __name__ == "__main__":
    unittest.main()
