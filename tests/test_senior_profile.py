"""'60+' is a profile flag, not a role (RBAC step 2)."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import create_user, get_connection, get_user_by_id, init_db, update_user_senior_flag
from app.security import VALID_ROLES
from tests.test_portfolio_and_roles import TestPortfolioAndRoles


class SeniorFlagStorageTests(unittest.TestCase):
    def test_senior_is_not_a_role(self) -> None:
        self.assertNotIn("SENIOR", VALID_ROLES)

    def test_create_update_and_migrate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "s.db"
            init_db(db)
            u = create_user("ravi_s", "Ravi", "USER", "x", is_senior=True, db_path=db)
            self.assertEqual(u["is_senior"], 1)
            u2 = update_user_senior_flag(u["id"], False, db_path=db)
            self.assertEqual(u2["is_senior"], 0)
            self.assertEqual(get_user_by_id(u["id"], db_path=db)["is_senior"], 0)

    def test_existing_database_is_upgraded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "old.db"
            con = sqlite3.connect(db)
            con.executescript(
                """CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'USER', email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '', notify_channel TEXT NOT NULL DEFAULT 'IN_APP',
                password_hash TEXT NOT NULL, totp_secret TEXT NOT NULL DEFAULT '', mfa_enabled INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL);
                INSERT INTO users (username, display_name, role, password_hash, created_at)
                VALUES ('old_senior','Old','SENIOR','x','2024-01-01'), ('plain','P','USER','x','2024-01-01');"""
            )
            con.commit(); con.close()
            init_db(db)
            by = {r["username"]: r for r in [__import__("app.db", fromlist=["x"]).get_user_by_username(n, db_path=db) for n in ("old_senior", "plain")]}
            self.assertEqual((by["old_senior"]["role"], by["old_senior"]["is_senior"]), ("USER", 1))
            self.assertEqual((by["plain"]["role"], by["plain"]["is_senior"]), ("USER", 0))


class SeniorProfileEndpointTests(TestPortfolioAndRoles):
    def test_profile_endpoint(self) -> None:
        _, sess = self._get("/api/session")
        st, body = self._post("/api/account/profile", {"is_senior": True}, sess["csrf_token"])
        self.assertEqual(st, 401)  # guests cannot
        csrf = self.login_as("meena_r", is_senior=True)
        _, me0 = self._get("/api/session")
        self.assertEqual((me0["current_user"]["is_senior"], me0["current_user"]["role"]), (1, "USER"))
        st, _ = self._post("/api/account/profile", {"is_senior": "true"}, csrf)
        self.assertEqual(st, 422)
        st, body = self._post("/api/account/profile", {"is_senior": False}, csrf)
        self.assertEqual((st, body["user"]["is_senior"]), (200, 0))
        _, me = self._get("/api/session")
        self.assertEqual(me["current_user"]["is_senior"], 0)


for _n in [n for n in dir(SeniorProfileEndpointTests) if n.startswith("test_") and n != "test_profile_endpoint"]:
    setattr(SeniorProfileEndpointTests, _n, None)

if __name__ == "__main__":
    unittest.main()
