"""Shared test helpers (no network, no Turso)."""

from __future__ import annotations

from pathlib import Path

from app.db import create_user_with_bootstrap
from app.security import hash_password


def seed_superadmin(
    db_path: Path, username: str, password: str, email: str = "", phone: str = "", notify_channel: str = "IN_APP"
) -> None:
    """Create the first SuperAdmin directly in the temp DB.

    Public registration can no longer claim ADMIN/SUPERADMIN, so tests seed the owner
    the same way an operator would (out of band) and then log in normally.
    """
    user, err = create_user_with_bootstrap(
        username, username, "SUPERADMIN", hash_password(password), invite_ok=False,
        email=email, phone=phone, notify_channel=notify_channel, db_path=db_path
    )
    assert err is None and user is not None, err


def seed_admin(db_path: Path, username: str, password: str) -> None:
    """Create an ADMIN directly (public registration and invites are the only runtime routes)."""
    from app.db import create_user
    create_user(username, username, "ADMIN", hash_password(password), db_path=db_path)
