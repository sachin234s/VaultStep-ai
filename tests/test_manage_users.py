"""Operator tool for SuperAdmin recovery."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import manage_users as mu  # noqa: E402

from app.db import get_connection, init_db  # noqa: E402
from app.security import ValidationError, verify_password  # noqa: E402


class ManageUsersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "m.db"
        init_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_create_list_and_duplicate(self) -> None:
        mu.create_superadmin("Owner_One", "StrongPass12", db_path=self.db)
        self.assertEqual([a["username"] for a in mu.list_accounts(self.db)], ["owner_one"])
        with self.assertRaises(ValueError):
            mu.create_superadmin("owner_one", "StrongPass12", db_path=self.db)

    def test_weak_password_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            mu.create_superadmin("owner_two", "short", db_path=self.db)

    def test_reset_changes_password_clears_mfa_and_sessions(self) -> None:
        mu.create_superadmin("owner_three", "StrongPass12", db_path=self.db)
        with get_connection(self.db) as conn:
            uid = conn.execute("SELECT id FROM users WHERE username='owner_three'").fetchone()["id"]
            conn.execute("UPDATE users SET mfa_enabled=1, totp_secret='ABC' WHERE id=?", (uid,))
            conn.execute("INSERT INTO sessions (session_id, user_id, created_at, last_seen_at) VALUES ('s1', ?, 'x', 'x')", (uid,))
        mu.reset_password("owner_three", "BrandNewPass34", db_path=self.db)
        with get_connection(self.db) as conn:
            row = conn.execute("SELECT password_hash, mfa_enabled, totp_secret FROM users WHERE id=?", (uid,)).fetchone()
            self.assertTrue(verify_password("BrandNewPass34", row["password_hash"]))
            self.assertEqual((row["mfa_enabled"], row["totp_secret"]), (0, ""))
            self.assertIsNone(conn.execute("SELECT 1 FROM sessions WHERE user_id=?", (uid,)).fetchone())
        with self.assertRaises(ValueError):
            mu.reset_password("nobody", "BrandNewPass34", db_path=self.db)


if __name__ == "__main__":
    unittest.main()
