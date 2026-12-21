"""Admin audit trail and no per-user money in admin data (RBAC step 3)."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import init_db, superadmin_activity_dashboard, list_admin_audit, record_admin_audit
from tests._helpers import seed_superadmin
from tests.test_portfolio_and_roles import TestPortfolioAndRoles


class AuditStorageTests(unittest.TestCase):
    def test_record_and_list_newest_first_and_reject_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "a.db"
            init_db(db)
            actor = {"id": 1, "username": "owner", "role": "SUPERADMIN"}
            record_admin_audit(actor, "users.delete", "@x", "USER", db_path=db)
            record_admin_audit(actor, "rates.publish", "sbi", "+25 bps", db_path=db)
            rows = list_admin_audit(db_path=db)
            self.assertEqual([r["action"] for r in rows], ["rates.publish", "users.delete"])
            with self.assertRaises(ValueError):
                record_admin_audit(actor, "made.up", db_path=db)

    def test_existing_database_gets_the_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "b.db"
            init_db(db)
            con = sqlite3.connect(db); con.execute("DROP TABLE admin_audit_log"); con.commit(); con.close()
            from app import db as dbmod
            dbmod._INITIALIZED_TARGETS.clear()
            init_db(db)
            record_admin_audit({"id": 1, "username": "o", "role": "ADMIN"}, "guests.purge", db_path=db)
            self.assertEqual(len(list_admin_audit(db_path=db)), 1)

    def test_admin_directory_has_no_rupee_totals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "c.db"
            init_db(db)
            seed_superadmin(db, "boss", "bosspass1")
            summary = superadmin_activity_dashboard(db_path=db)
            self.assertNotIn("deposit_total_inr", str(summary["per_user_activity"]))


class AuditEndpointTests(TestPortfolioAndRoles):
    def test_actions_are_logged_and_visible_to_superadmin_only(self) -> None:
        _, sess = self._get("/api/session")
        _, reg = self._post("/api/auth/register", {"username": "victim_u", "password": "secret123"}, sess["csrf_token"])
        _, lo = self._post("/api/auth/logout", {}, reg["csrf_token"])
        seed_superadmin(self.db_path, "owner_x", "ownerpass1")
        _, li = self._post("/api/auth/login", {"username": "owner_x", "password": "ownerpass1"}, lo["csrf_token"])
        csrf = li["csrf_token"]
        uid = reg["user"]["id"]
        st, _ = self._post("/api/admin/users/role", {"user_id": uid, "role": "ADMIN"}, csrf)
        self.assertEqual(st, 200)
        st, _ = self._post("/api/admin/rates/update", {"bank_id": "sbi", "delta_bps": 25}, csrf)
        self.assertEqual(st, 200)
        st, _ = self._post("/api/admin/users/delete", {"user_id": uid}, csrf)
        self.assertEqual(st, 200)
        st, dash = self._get("/api/superadmin/dashboard")
        self.assertEqual(st, 200)
        actions = [a["action"] for a in dash["audit_log"]]
        self.assertEqual(actions[:3], ["users.delete", "rates.publish", "users.change_role"])
        self.assertEqual(dash["audit_log"][2]["detail"], "USER -> ADMIN")
        self.assertEqual(dash["audit_log"][0]["actor_username"], "owner_x")
        # a refused action leaves no entry
        n = len(list_admin_audit(db_path=self.db_path))
        st, _ = self._post("/api/admin/users/delete", {"user_id": uid}, csrf)
        self.assertEqual(st, 404)
        self.assertEqual(len(list_admin_audit(db_path=self.db_path)), n)


for _n in [n for n in dir(AuditEndpointTests) if n.startswith("test_") and n != "test_actions_are_logged_and_visible_to_superadmin_only"]:
    setattr(AuditEndpointTests, _n, None)

if __name__ == "__main__":
    unittest.main()
