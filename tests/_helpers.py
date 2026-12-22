"""Shared test helpers (no network, no Turso).

Every account in VaultStep is a Google account, so tests create users directly in the temporary DB and attach
them to a session exactly as the Google callback does (``attach_user_to_session``).
"""

from __future__ import annotations

from pathlib import Path

from app.db import attach_user_to_session, create_user, get_user_by_username
from app.security import generate_csrf_token, sign_session_id, verify_session_token


def seed_user(
    db_path: Path, username: str, role: str = "USER", email: str = "", phone: str = "",
    notify_channel: str = "IN_APP", is_senior: bool = False, display_name: str = "",
) -> dict:
    """Return the account with this username, creating an ACTIVE one if it does not exist yet."""
    existing = get_user_by_username(username, db_path=db_path)
    if existing:
        return existing
    return create_user(
        username, display_name or username, role, "!", email=email, phone=phone,
        notify_channel=notify_channel, is_senior=is_senior, db_path=db_path,
    )


def seed_superadmin(db_path: Path, username: str, password: str = "", email: str = "", phone: str = "", notify_channel: str = "IN_APP") -> None:
    """Create the SuperAdmin directly (password argument kept for old call sites and ignored)."""
    seed_user(db_path, username, "SUPERADMIN", email=email, phone=phone, notify_channel=notify_channel)


def sign_in_cookie(db_path: Path, signed_cookie: str, user_id: int) -> tuple[str, str]:
    """Attach the user to the browser session behind ``signed_cookie``.

    Returns (new signed cookie value, new CSRF token). The session id rotates, as it does in production.
    """
    sid = verify_session_token(signed_cookie)
    assert sid, "browser has no valid session cookie yet; call GET /api/session first"
    new_sid = attach_user_to_session(sid, int(user_id), db_path=db_path)
    return sign_session_id(new_sid), generate_csrf_token(new_sid)


def login_cookie_jar(db_path: Path, cookies: dict, ensure_session, username: str, role: str = "USER", **kwargs) -> str:
    """Generic sign-in for harnesses that keep a plain ``cookies`` dict. Returns the new CSRF token."""
    ensure_session()
    user = seed_user(db_path, username, role, **kwargs)
    cookies["vaultstep_sid"], csrf = sign_in_cookie(db_path, cookies["vaultstep_sid"], user["id"])
    return csrf


def mark_reauth(db_path: Path, signed_cookie: str) -> None:
    """Pretend the person behind this browser just completed a fresh Google re-login."""
    from app.db import mark_session_reauthenticated
    sid = verify_session_token(signed_cookie)
    assert sid
    mark_session_reauthenticated(sid, db_path=db_path)
