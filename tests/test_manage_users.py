"""Break-glass operator tool."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.db import get_user_full, get_approval_required, init_db, set_approval_required, upsert_google_user
from scripts.manage_users import list_accounts, restore_owner, set_status


class ManageUsersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "m.db"
        init_db(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_list_approve_and_restore_owner(self) -> None:
        owner, _ = upsert_google_user("sub-o", "o@example.com", "Owner", "o@example.com", db_path=self.db)
        member, _ = upsert_google_user("sub-m", "m@example.com", "Member", "o@example.com", db_path=self.db)
        self.assertEqual({a["email"] for a in list_accounts(self.db)}, {"o@example.com", "m@example.com"})
        self.assertEqual(member["status"], "PENDING_CONSENT")
        set_status(int(member["id"]), "ACTIVE", self.db)
        self.assertEqual(get_user_full(int(member["id"]), db_path=self.db)["status"], "ACTIVE")
        # demote and restore the owner
        from app.db import get_connection
        with get_connection(self.db) as conn:
            conn.execute("UPDATE users SET role = 'USER' WHERE id = ?", (owner["id"],))
        restore_owner("O@Example.com", self.db)
        self.assertEqual(get_user_full(int(owner["id"]), db_path=self.db)["role"], "SUPERADMIN")
        with self.assertRaises(ValueError):
            restore_owner("nobody@example.com", self.db)
        with self.assertRaises(ValueError):
            set_status(9999, "ACTIVE", self.db)

    def test_approval_switch(self) -> None:
        set_approval_required(False, self.db)
        self.assertFalse(get_approval_required(self.db))


if __name__ == "__main__":
    unittest.main()
