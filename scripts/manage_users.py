"""Operator break-glass tool for the Google sign-in model (no passwords exist).

Runs against whatever database the environment points to (local SQLite by default, or Turso when
VAULTSTEP_TURSO_URL / VAULTSTEP_TURSO_TOKEN are exported). It never prints or accepts secrets.

    python3 scripts/manage_users.py list                 # accounts with status and role
    python3 scripts/manage_users.py approve USER_ID      # let a waiting sign-up in
    python3 scripts/manage_users.py reinstate USER_ID    # undo a suspension
    python3 scripts/manage_users.py approval on|off      # new sign-ups need the owner's approval, or not
    python3 scripts/manage_users.py restore-owner EMAIL  # give the SuperAdmin role back to that Google account

The owner normally regains the SuperAdmin role simply by signing in with the email set in
VAULTSTEP_SUPERADMIN_EMAIL; this tool exists for the case where the Google account itself changed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import DB_PATH, get_connection, init_db, set_approval_required, utc_now_iso  # noqa: E402


def list_accounts(db_path: Path = DB_PATH) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, display_name, email, role, status, created_at FROM users WHERE status != 'RETIRED' ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]


def set_status(user_id: int, status: str, db_path: Path = DB_PATH) -> None:
    if status not in ("ACTIVE",):
        raise ValueError("Only ACTIVE can be set from this tool.")
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("No such user id.")
        if row["status"] == "RETIRED":
            raise ValueError("Retired accounts cannot be reactivated; the person signs in with Google to start fresh.")
        conn.execute("UPDATE users SET status = 'ACTIVE', approved_at = ?, approved_by = NULL WHERE id = ?", (utc_now_iso(), user_id))


def restore_owner(email: str, db_path: Path = DB_PATH) -> None:
    email = email.strip().lower()
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT id FROM users WHERE lower(email) = ? AND google_sub IS NOT NULL", (email,)).fetchone()
        if not row:
            raise ValueError("No Google account with that email has signed in yet. Sign in once, then run this again.")
        conn.execute("UPDATE users SET role = 'SUPERADMIN', status = 'ACTIVE' WHERE id = ?", (row["id"],))


def _target_label() -> str:
    url = os.environ.get("VAULTSTEP_TURSO_URL", "").strip()
    return f"Turso database {urlparse(url).hostname}" if url else f"local file {DB_PATH}"


def main(argv: list[str]) -> int:
    commands = {"list": 0, "approve": 1, "reinstate": 1, "approval": 1, "restore-owner": 1}
    if not argv or argv[0] not in commands or len(argv) - 1 != commands[argv[0]]:
        print(__doc__)
        return 2
    print(f"Target: {_target_label()}")
    if input("Type YES to continue with this database: ").strip() != "YES":
        print("Cancelled.")
        return 1
    init_db()
    cmd = argv[0]
    try:
        if cmd == "list":
            for a in list_accounts():
                print(f"{a['id']:>4}  {a['role']:<10} {a['status']:<17} {a['email']}  ({a['display_name']})")
        elif cmd in ("approve", "reinstate"):
            set_status(int(argv[1]), "ACTIVE")
            print("Done.")
        elif cmd == "approval":
            if argv[1] not in ("on", "off"):
                print(__doc__)
                return 2
            set_approval_required(argv[1] == "on")
            print(f"Approval is now {argv[1]}.")
        elif cmd == "restore-owner":
            restore_owner(argv[1])
            print("Done. Sign in with that Google account.")
    except (ValueError, TypeError) as exc:
        print(f"Not done: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
