"""Google sign-in (OpenID Connect authorization-code flow with PKCE).

Design choices (see docs/AUTH_REDESIGN.md):
- Server-side flow: no Google scripts on our pages, so the strict CSP stays unchanged.
- The ID token is received directly from Google's token endpoint over TLS (OIDC Core 3.1.3.7), so we
  validate its claims instead of shipping a JWT/crypto dependency. We never accept a token from the browser.
- Users are keyed by Google's stable ``sub``, never by email. ``email_verified`` must be true.
- The redirect base comes from configuration (VAULTSTEP_PUBLIC_URL), never from the Host header.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
VALID_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
CLOCK_SKEW_SECONDS = 120
CALLBACK_PATH = "/auth/google/callback"


class GoogleAuthError(Exception):
    """Sign-in could not be completed. ``code`` is safe to show; details are logged, not shown."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


def client_id() -> str:
    return os.environ.get("VAULTSTEP_GOOGLE_CLIENT_ID", "").strip()


def client_secret() -> str:
    return os.environ.get("VAULTSTEP_GOOGLE_CLIENT_SECRET", "").strip()


def public_base_url() -> str:
    return os.environ.get("VAULTSTEP_PUBLIC_URL", "").strip().rstrip("/")


def superadmin_email() -> str:
    return os.environ.get("VAULTSTEP_SUPERADMIN_EMAIL", "").strip().lower()


def is_configured() -> bool:
    base = public_base_url()
    return bool(client_id() and client_secret() and base.startswith(("https://", "http://127.0.0.1", "http://localhost")))


def redirect_uri() -> str:
    return public_base_url() + CALLBACK_PATH


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def new_flow() -> dict[str, str]:
    """Fresh single-use values for one sign-in attempt."""
    verifier = _b64url(secrets.token_bytes(48))
    return {
        "state": _b64url(secrets.token_bytes(24)),
        "nonce": _b64url(secrets.token_bytes(24)),
        "verifier": verifier,
        "challenge": _b64url(hashlib.sha256(verifier.encode("ascii")).digest()),
    }


def build_auth_url(flow: dict[str, str], fresh: bool = False) -> str:
    params = {
        "client_id": client_id(),
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": flow["state"],
        "nonce": flow["nonce"],
        "code_challenge": flow["challenge"],
        "code_challenge_method": "S256",
        # a fresh re-login (used before publishing rates) must show Google's sign-in again
        "prompt": "login" if fresh else "select_account",
    }
    if fresh:
        params["max_age"] = "0"
        # Google only puts auth_time in the ID token when it is asked for explicitly through `claims`
        # (and "Session age claims" is enabled for the OAuth client in Google Auth Platform settings).
        params["claims"] = json.dumps({"id_token": {"auth_time": {"essential": True}}}, separators=(",", ":"))
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def _default_post(url: str, form: dict[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 - fixed https URL
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise GoogleAuthError("token_rejected", f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise GoogleAuthError("google_unreachable", type(exc).__name__) from exc


def exchange_code(code: str, verifier: str, http_post: Callable[[str, dict[str, str]], dict[str, Any]] | None = None) -> dict[str, Any]:
    form = {
        "code": code,
        "client_id": client_id(),
        "client_secret": client_secret(),
        "redirect_uri": redirect_uri(),
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }
    result = (http_post or _default_post)(TOKEN_URL, form)
    if not isinstance(result, dict) or not isinstance(result.get("id_token"), str):
        raise GoogleAuthError("token_rejected", "no id_token in response")
    return result


FRESH_LOGIN_MAX_AGE_SECONDS = 300


def is_fresh_login(claims: dict[str, Any], now: float | None = None) -> bool:
    """True when Google says the person typed their sign-in just now (auth_time, sent because we asked max_age=0)."""
    now = time.time() if now is None else now
    try:
        auth_time = float(claims.get("auth_time"))
    except (TypeError, ValueError):
        return False
    return -CLOCK_SKEW_SECONDS <= now - auth_time <= FRESH_LOGIN_MAX_AGE_SECONDS


def decode_id_token_claims(id_token: str) -> dict[str, Any]:
    """Reads the payload only. Safe solely because the token came straight from Google's token endpoint."""
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
    except (IndexError, ValueError, UnicodeError) as exc:
        raise GoogleAuthError("bad_token", "undecodable id_token") from exc
    if not isinstance(claims, dict):
        raise GoogleAuthError("bad_token", "claims not an object")
    return claims


def validate_claims(claims: dict[str, Any], nonce: str, now: float | None = None) -> dict[str, str]:
    """Returns the minimal identity we keep: sub, email, name. Raises GoogleAuthError otherwise."""
    now = time.time() if now is None else now
    if claims.get("iss") not in VALID_ISSUERS:
        raise GoogleAuthError("bad_issuer")
    aud = claims.get("aud")
    if aud != client_id() and not (isinstance(aud, list) and client_id() in aud):
        raise GoogleAuthError("bad_audience")
    try:
        exp = float(claims.get("exp", 0))
        iat = float(claims.get("iat", 0))
    except (TypeError, ValueError) as exc:
        raise GoogleAuthError("bad_token", "non-numeric times") from exc
    if exp + CLOCK_SKEW_SECONDS < now:
        raise GoogleAuthError("token_expired")
    if iat - CLOCK_SKEW_SECONDS > now:
        raise GoogleAuthError("bad_token", "issued in the future")
    if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
        raise GoogleAuthError("bad_nonce")
    sub = str(claims.get("sub", "")).strip()
    email = str(claims.get("email", "")).strip().lower()
    if not sub or not email or "@" not in email:
        raise GoogleAuthError("missing_identity")
    if claims.get("email_verified") is not True:
        raise GoogleAuthError("email_not_verified")
    name = str(claims.get("name", "")).strip()[:80]
    return {"sub": sub[:64], "email": email[:120], "name": name}
