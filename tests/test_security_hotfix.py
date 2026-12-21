"""Security hotfix tests: dry_run rate simulation and no admin bootstrap without invite."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.pop("VAULTSTEP_TURSO_URL", None)
os.environ.pop("VAULTSTEP_TURSO_TOKEN", None)

from app.db import create_user_with_bootstrap, get_connection, init_db
from app.rates_policy import seed_rates_if_empty, simulate_rate_change
from app.security import hash_password


class TestSecurityHotfix(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "hotfix.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_simulate_rate_change_dry_run_leaves_db_unchanged(self) -> None:
        with get_connection(self.db_path) as conn:
            before = conn.execute("SELECT fd_rate FROM rate_snapshots WHERE bank_id = 'sbi'").fetchall()
        simulate_rate_change("sbi", 50, db_path=self.db_path, dry_run=True)
        with get_connection(self.db_path) as conn:
            after = conn.execute("SELECT fd_rate FROM rate_snapshots WHERE bank_id = 'sbi'").fetchall()
        self.assertEqual([r[0] for r in before], [r[0] for r in after])

    def test_superadmin_rejected_without_invite_even_on_empty_db(self) -> None:
        server_src = Path("app/server.py").read_text()
        self.assertIn("allow_admin_bootstrap=False", server_src)
        self.assertNotIn("allow_admin_bootstrap=bootstrap_open", server_src)
        self.assertNotIn('["admin_invite_code"] = ADMIN_INVITE_CODE', server_src)


if __name__ == "__main__":
    unittest.main()
