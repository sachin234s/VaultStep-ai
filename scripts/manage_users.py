"""Operator tool: list accounts, create a SuperAdmin, or reset a password.

Runs against whatever database the environment points to (local SQLite by default, or Turso when
VAULTSTEP_TURSO_URL / VAULTSTEP_TURSO_TOKEN are exported). Passwords are typed at a hidden prompt:
never pass them as arguments, never paste them into chat, never commit them.

    python3 scripts/manage_users.py list
    python3 scripts/manage_users.py create-superadmin NEWNAME
    python3 scripts/manage_users.py reset-password EXISTINGNAME
"""
from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import DB_PATH, create_user, get_connection, get_user_by_username, init_db  # noqa: E402
from app.security import ValidationError, hash_password, validate_register_payload  # noqa: E402


def check_password(username: str, password: str) -> None:
    """Same strength rules as registration. Raises ValidationError."""
    validate_register_payload({"username": username, "password": password})


def list_accounts(db_path: Path = DB_PATH) -> list[dict]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT username, role, email_verified, created_at FROM users ORDER BY role DESC, id").fetchall()
        return [dict(r) for r in rows if r["role"] in ("ADMIN", "SUPERADMIN")]


def create_superadmin(username: str, password: str, db_path: Path = DB_PATH) -> None:
    username = username.strip().lower()
    check_password(username, password)
    if get_user_by_username(username, db_path=db_path):
        raise ValueError("That username already exists. Use reset-password instead.")
    create_user(username, username, "SUPERADMIN", hash_password(password), db_path=db_path)


def reset_password(username: str, password: str, db_path: Path = DB_PATH) -> None:
    username = username.strip().lower()
    check_password(username, password)
    if not get_user_by_username(username, db_path=db_path):
        raise ValueError("No such username.")
    with get_connection(db_path) as conn:
        # a reset also turns off MFA and signs the account out everywhere
        conn.execute("UPDATE users SET password_hash = ?, mfa_enabled = 0, totp_secret = '' WHERE username = ?", (hash_password(password), username))
        conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)", (username,))


def _target_label() -> str:
    url = os.environ.get("VAULTSTEP_TURSO_URL", "").strip()
    return f"Turso database {urlparse(url).hostname}" if url else f"local file {DB_PATH}"


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("list", "create-superadmin", "reset-password"):
        print(__doc__)
        return 2
    print(f"Target: {_target_label()}")
    if input("Type YES to continue with this database: ").strip() != "YES":
        print("Cancelled.")
        return 1
    init_db()
    cmd = argv[0]
    if cmd == "list":
        for a in list_accounts():
            print(f"{a['role']:<11} {a['username']}  (email verified: {bool(a['email_verified'])})")
        return 0
    if len(argv) < 2:
        print("Give a username.")
        return 2
    pw1 = getpass.getpass("New password (hidden): ")
    if pw1 != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    try:
        (create_superadmin if cmd == "create-superadmin" else reset_password)(argv[1], pw1)
    except (ValidationError, ValueError) as exc:
        print("Not done:", getattr(exc, "message", exc))
        return 1
    print("Done. Sign in with that username and password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
