"""Security utilities: HMAC session signing, CSRF tokens, rate limiting, and validation."""

from __future__ import annotations

import hashlib
import hmac
import html
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import date
from threading import Lock
from typing import Any

from app.config import (
    ADMIN_INVITE_CODE,
    MAX_CORPUS_INR,
    MAX_MONTHLY_SAVINGS_INR,
    MIN_CORPUS_INR,
    MIN_MONTHLY_SAVINGS_INR,
    SESSION_SECRET,
    VALID_TAX_SLABS,
)
from app.rates_policy import SUPPORTED_BANKS

VALID_BANK_TIERS = ("PSU", "PRIVATE", "SFB")
VALID_BANK_IDS = tuple(b["bank_id"] for b in SUPPORTED_BANKS)
VALID_POLICY_STANCES = ("RATE_CUT_EXPECTED", "HOLD_NEUTRAL", "RATE_HIKE_EXPECTED")
VALID_LANGUAGES = ("en", "hi", "kn")
VALID_ROLES = ("USER", "ADMIN", "SUPERADMIN")  # "60+" is a profile flag (users.is_senior), not a role
ADMIN_ROLES = ("ADMIN", "SUPERADMIN")
VALID_DEPOSIT_TYPES = ("FD", "RD")
VALID_NOTIFY_CHANNELS = ("IN_APP", "EMAIL", "WHATSAPP", "SMS", "ALL")


_PBKDF2_ITERATIONS = 310_000
_MIN_PBKDF2_ITERATIONS = 100_000
_COMMON_WEAK_PASSWORDS = frozenset(
    {
        "password1",
        "password123",
        "12345678",
        "123456789",
        "qwerty123",
        "abc12345",
        "welcome1",
        "letmein1",
        "passw0rd",
        "vaultstep123",
    }
)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_RE = re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")


def mask_email(email: str | None) -> str:
    """Mask email local-part for DPDP Act 2023 data minimization in admin views/logs."""
    raw = str(email or "").strip()
    if not raw or "@" not in raw:
        return ""
    local, domain = raw.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def mask_phone(phone: str | None) -> str:
    """Mask mobile number preserving only country prefix and last 4 digits."""
    raw = str(phone or "").strip()
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) <= 4:
        return "****"
    lead = "+91" if raw.startswith("+91") and len(digits) == 12 else ""
    return f"{lead}******{digits[-4:]}"


def contains_sensitive_indian_id(text: str | None) -> bool:
    """Detect accidental PAN or 12-digit UIDAI Aadhaar patterns to block PII storage."""
    raw = str(text or "")
    if not raw:
        return False
    return bool(_PAN_RE.search(raw.upper()) or _AADHAAR_RE.search(raw))


def is_admin_role(role: str | None) -> bool:
    """Return True if the role carries administrative privileges."""
    return str(role or "").upper() in ADMIN_ROLES


# One table decides who may do what. Add a capability here, then guard the endpoint with it.
PERMISSIONS: dict[str, frozenset[str]] = {
    "users.view_directory": frozenset({"ADMIN", "SUPERADMIN"}),
    "users.change_role": frozenset({"SUPERADMIN"}),
    "users.delete": frozenset({"ADMIN", "SUPERADMIN"}),  # ADMIN limited to non-admin targets, see can_delete_user
    "guests.purge": frozenset({"ADMIN", "SUPERADMIN"}),
    "rates.publish": frozenset({"ADMIN", "SUPERADMIN"}),  # ADMIN will additionally need fresh MFA (build step 5)
    "dashboard.view": frozenset({"SUPERADMIN"}),
    "copilot.server_key": frozenset({"SUPERADMIN"}),
    "invites.manage": frozenset({"SUPERADMIN"}),
    "users.approve": frozenset({"SUPERADMIN"}),
    "users.suspend": frozenset({"SUPERADMIN"}),
    "settings.approval_mode": frozenset({"SUPERADMIN"}),
}


def has_permission(role: str | None, permission: str) -> bool:
    """True when the role is allowed the named capability. Unknown permissions are denied."""
    return str(role or "").upper() in PERMISSIONS.get(permission, frozenset())


def can_delete_user(actor_role: str | None, target_role: str | None) -> bool:
    """SUPERADMIN may delete anyone (the last-SuperAdmin rule is enforced elsewhere); ADMIN only ordinary accounts."""
    actor = str(actor_role or "").upper()
    target = str(target_role or "").upper()
    if actor == "SUPERADMIN":
        return True
    return actor == "ADMIN" and target in ("USER", "SENIOR")  # SENIOR kept for unmigrated rows


def is_valid_admin_invite(code: Any) -> bool:
    """Verify secondary admin invite code in constant time."""
    invite = sanitize_text(code or "", max_len=100)
    return bool(invite) and hmac.compare_digest(invite, ADMIN_INVITE_CODE)


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 (310k iterations) and random 16-byte salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${dk}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored PBKDF2 hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iters = int(parts[1])
    except ValueError:
        return False
    if iters < _MIN_PBKDF2_ITERATIONS or iters > 2_000_000:
        return False
    salt, expected = parts[2], parts[3]
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iters).hex()
    return hmac.compare_digest(dk, expected)


DUMMY_PBKDF2_HASH = hash_password("VaultStep-Timing-Guard-123")


class ValidationError(ValueError):
    """Structured validation error carrying per-field messages."""

    def __init__(self, field_errors: dict[str, str], message: str = "Invalid input provided."):
        if message == "Invalid input provided." and field_errors:
            message = " ".join(str(v) for v in field_errors.values())
        super().__init__(message)
        self.field_errors = field_errors
        self.message = message


def sign_session_id(session_id: str) -> str:
    """Create a signed token `<session_id>.<hmac_hex>`."""
    sig = hmac.new(SESSION_SECRET, session_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{session_id}.{sig}"


def verify_session_token(token: str | None) -> str | None:
    """Verify signed session cookie and return session_id if valid."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    session_id, provided_sig = parts
    try:
        uuid.UUID(session_id)
    except ValueError:
        return None
    expected_sig = hmac.new(SESSION_SECRET, session_id.encode("utf-8"), hashlib.sha256).hexdigest()
    if hmac.compare_digest(provided_sig, expected_sig):
        return session_id
    return None


def generate_csrf_token(session_id: str) -> str:
    """Derive deterministic per-session CSRF token bound via HMAC."""
    return hmac.new(
        SESSION_SECRET, f"csrf:{session_id}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def verify_csrf_token(session_id: str, token: str | None) -> bool:
    """Constant-time check for X-CSRF-Token."""
    if not token:
        return False
    expected = generate_csrf_token(session_id)
    return hmac.compare_digest(token.strip(), expected)


class SlidingWindowRateLimiter:
    """Thread-safe bounded in-memory sliding-window rate limiter per client key."""

    def __init__(self, max_requests: int = 90, window_seconds: int = 60, max_keys: int = 10_000):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max(100, int(max_keys))
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _evict_if_full(self, cutoff: float) -> None:
        if len(self._hits) < self.max_keys:
            return
        stale = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
        for k in stale:
            del self._hits[k]
        while len(self._hits) >= self.max_keys:
            oldest_key = next(iter(self._hits))
            del self._hits[oldest_key]

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._hits:
                self._evict_if_full(cutoff)
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0


def sanitize_text(value: Any, max_len: int = 300) -> str:
    """Strip control & Bidi spoofing characters, collapse whitespace, and cap length."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def escape_html(value: str) -> str:
    """HTML-escape text for safe rendering."""
    return html.escape(value, quote=True)


def parse_number(value: Any, field: str, minimum: float, maximum: float, errors: dict[str, str]) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        errors[field] = f"Enter a valid number between {minimum:,.0f} and {maximum:,.0f}."
        return None
    if num != num or num < minimum or num > maximum:  # catches NaN too
        errors[field] = f"Value must be between ₹{minimum:,.0f} and ₹{maximum:,.0f}."
        return None
    return num


def validate_lump_sum_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Validate Mode A (Lump-Sum Income/Ladder) request payload."""
    errors: dict[str, str] = {}
    corpus = parse_number(data.get("corpus_inr"), "corpus_inr", MIN_CORPUS_INR, MAX_CORPUS_INR, errors)

    expected_monthly = data.get("expected_monthly_income_inr", 0)
    if expected_monthly in (None, ""):
        expected_monthly_val = 0.0
    else:
        expected_monthly_val = parse_number(
            expected_monthly, "expected_monthly_income_inr", 0.0, MAX_CORPUS_INR / 10, errors
        )

    horizon_months = data.get("horizon_months", 36)
    try:
        horizon_int = int(horizon_months)
        if horizon_int < 6 or horizon_int > 120:
            errors["horizon_months"] = "Horizon must be between 6 and 120 months."
    except (TypeError, ValueError):
        errors["horizon_months"] = "Horizon must be a whole number of months."
        horizon_int = 36

    tax_slab = data.get("tax_slab_pct", 20)
    try:
        tax_slab_int = int(tax_slab)
        if tax_slab_int not in VALID_TAX_SLABS:
            errors["tax_slab_pct"] = f"Tax slab must be one of {VALID_TAX_SLABS}."
    except (TypeError, ValueError):
        errors["tax_slab_pct"] = "Select a valid Indian income tax slab."
        tax_slab_int = 20

    senior_citizen = bool(data.get("senior_citizen", False))
    reinvest_interest = bool(data.get("reinvest_interest", False))

    tiers_raw = data.get("allowed_bank_tiers") or list(VALID_BANK_TIERS)
    if not isinstance(tiers_raw, list) or not tiers_raw:
        errors["allowed_bank_tiers"] = "Select at least one bank tier (PSU, PRIVATE, or SFB)."
        tiers = list(VALID_BANK_TIERS)
    else:
        tiers = [t for t in tiers_raw if t in VALID_BANK_TIERS]
        if not tiers:
            errors["allowed_bank_tiers"] = "Invalid bank tier selected."

    policy_stance = data.get("policy_stance", "RATE_CUT_EXPECTED")
    if policy_stance not in VALID_POLICY_STANCES:
        errors["policy_stance"] = "Select a valid RBI monetary policy stance."

    banks_raw = data.get("selected_banks") or []
    selected_banks: list[str] = []
    if isinstance(banks_raw, list):
        selected_banks = [b for b in banks_raw if b in VALID_BANK_IDS]
        if banks_raw and not selected_banks:
            errors["selected_banks"] = "Select valid bank institutions."

    lang = data.get("lang", "en")
    if lang not in VALID_LANGUAGES:
        lang = "en"

    if errors or corpus is None or expected_monthly_val is None:
        raise ValidationError(errors)

    return {
        "corpus_inr": corpus,
        "expected_monthly_income_inr": expected_monthly_val,
        "horizon_months": horizon_int,
        "tax_slab_pct": tax_slab_int,
        "senior_citizen": senior_citizen,
        "reinvest_interest": reinvest_interest,
        "allowed_bank_tiers": tiers,
        "selected_banks": selected_banks,
        "policy_stance": policy_stance,
        "lang": lang,
    }


def validate_monthly_goals_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Validate Mode B (Monthly Step-Up Multi-Goal Sinking-Fund) request payload."""
    errors: dict[str, str] = {}
    monthly_savings = parse_number(
        data.get("monthly_savings_inr"),
        "monthly_savings_inr",
        MIN_MONTHLY_SAVINGS_INR,
        MAX_MONTHLY_SAVINGS_INR,
        errors,
    )

    try:
        step_up = float(data.get("annual_step_up_pct", 10))
        if step_up != step_up or step_up < 0 or step_up > 50:
            errors["annual_step_up_pct"] = "Annual step-up must be between 0% and 50%."
    except (TypeError, ValueError):
        errors["annual_step_up_pct"] = "Enter a valid step-up percentage."
        step_up = 10.0

    try:
        tax_slab_int = int(data.get("tax_slab_pct", 20))
        if tax_slab_int not in VALID_TAX_SLABS:
            errors["tax_slab_pct"] = f"Tax slab must be one of {VALID_TAX_SLABS}."
    except (TypeError, ValueError):
        errors["tax_slab_pct"] = "Select a valid tax slab."
        tax_slab_int = 20

    senior_citizen = bool(data.get("senior_citizen", False))
    adjust_inflation = bool(data.get("adjust_inflation", True))

    tiers_raw = data.get("allowed_bank_tiers") or list(VALID_BANK_TIERS)
    tiers = [t for t in tiers_raw if t in VALID_BANK_TIERS] if isinstance(tiers_raw, list) else []
    if not tiers:
        errors["allowed_bank_tiers"] = "Select at least one bank tier."

    policy_stance = data.get("policy_stance", "RATE_CUT_EXPECTED")
    if policy_stance not in VALID_POLICY_STANCES:
        errors["policy_stance"] = "Select a valid RBI policy stance."

    banks_raw = data.get("selected_banks") or []
    selected_banks: list[str] = []
    if isinstance(banks_raw, list):
        selected_banks = [b for b in banks_raw if b in VALID_BANK_IDS]
        if banks_raw and not selected_banks:
            errors["selected_banks"] = "Select valid bank institutions."

    lang = data.get("lang", "en")
    if lang not in VALID_LANGUAGES:
        lang = "en"

    goals_raw = data.get("goals")
    if not isinstance(goals_raw, list) or len(goals_raw) == 0:
        errors["goals"] = "Add at least one recurring goal (e.g., Travel or Jewellery)."
        goals_raw = []
    elif len(goals_raw) > 8:
        errors["goals"] = "Maximum 8 recurring goals supported per plan."

    cleaned_goals: list[dict[str, Any]] = []
    for idx, g in enumerate(goals_raw[:8]):
        if not isinstance(g, dict):
            errors[f"goals.{idx}"] = "Invalid goal format."
            continue
        name = sanitize_text(g.get("name", ""), max_len=60)
        if not name:
            errors[f"goals.{idx}.name"] = f"Goal #{idx + 1} needs a name."
        target = parse_number(
            g.get("target_amount_inr"), f"goals.{idx}.target_amount_inr", 5_000.0, 50_000_000.0, errors
        )
        try:
            cadence_years = int(g.get("cadence_years", 1))
            if cadence_years < 1 or cadence_years > 10:
                errors[f"goals.{idx}.cadence_years"] = "Cadence must be 1 to 10 years."
        except (TypeError, ValueError):
            errors[f"goals.{idx}.cadence_years"] = "Enter cadence in whole years."
            cadence_years = 1

        try:
            inf_pct = float(g.get("inflation_pct", 6.5))
            if inf_pct != inf_pct or inf_pct < 0 or inf_pct > 20:
                errors[f"goals.{idx}.inflation_pct"] = "Inflation must be 0% to 20%."
        except (TypeError, ValueError):
            errors[f"goals.{idx}.inflation_pct"] = "Enter a valid inflation percentage."
            inf_pct = 6.5

        if target is not None and name:
            cleaned_goals.append(
                {
                    "name": name,
                    "target_amount_inr": target,
                    "cadence_years": cadence_years,
                    "inflation_pct": inf_pct,
                }
            )

    if errors or monthly_savings is None:
        raise ValidationError(errors)

    return {
        "monthly_savings_inr": monthly_savings,
        "annual_step_up_pct": step_up,
        "tax_slab_pct": tax_slab_int,
        "senior_citizen": senior_citizen,
        "adjust_inflation": adjust_inflation,
        "allowed_bank_tiers": tiers,
        "selected_banks": selected_banks,
        "policy_stance": policy_stance,
        "lang": lang,
        "goals": cleaned_goals,
    }


def _validate_contact_fields(data: dict[str, Any], errors: dict[str, str]) -> tuple[str, str, str]:
    """Validate optional email, mobile number (WhatsApp/SMS), and notification channel."""
    email = sanitize_text(data.get("email", ""), max_len=120).lower()
    if email and not re.match(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", email):
        errors["email"] = "Enter a valid email address (e.g. name@example.com)."

    raw_phone = sanitize_text(data.get("phone", ""), max_len=24)
    phone = re.sub(r"[\s\-()]+", "", raw_phone)
    if phone:
        if re.match(r"^[6-9]\d{9}$", phone):
            phone = f"+91{phone}"
        elif not re.match(r"^\+[1-9]\d{8,14}$", phone):
            errors["phone"] = "Enter a valid 10-digit Indian mobile (e.g. 9876543210) or E.164 number (+919876543210)."

    raw_channel = sanitize_text(data.get("notify_channel", ""), max_len=20).upper()
    if not raw_channel:
        notify_channel = "ALL" if (email or phone) else "IN_APP"
    elif raw_channel not in VALID_NOTIFY_CHANNELS:
        errors["notify_channel"] = f"Channel must be one of {VALID_NOTIFY_CHANNELS}."
        notify_channel = "IN_APP"
    else:
        notify_channel = raw_channel

    if notify_channel == "EMAIL" and not email and "email" not in errors:
        errors["email"] = "Provide an email address to receive Email notifications."
    elif notify_channel in ("WHATSAPP", "SMS") and not phone and "phone" not in errors:
        errors["phone"] = f"Provide a mobile number to receive {notify_channel} notifications."
    elif notify_channel == "ALL" and not email and not phone:
        errors["notify_channel"] = "Enter an email or mobile number for notifications, or choose In-App Only."

    return email, phone, notify_channel


def validate_notification_settings_payload(data: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    email, phone, notify_channel = _validate_contact_fields(data, errors)
    if errors:
        raise ValidationError(errors)
    return {"email": email, "phone": phone, "notify_channel": notify_channel}


def validate_register_payload(
    data: dict[str, Any],
    allow_admin_bootstrap: bool = False,
    allow_superadmin_with_invite: bool = False,
) -> dict[str, Any]:
    errors: dict[str, str] = {}
    username = sanitize_text(data.get("username", ""), max_len=32).lower()
    if not re.match(r"^[a-z0-9_.-]{3,32}$", username):
        errors["username"] = "Username must be 3–32 characters (letters, numbers, ., _, -)."
    display_name = sanitize_text(data.get("display_name", ""), max_len=60) or username
    password = data.get("password", "")
    if (
        not isinstance(password, str)
        or len(password) < 8
        or len(password) > 128
        or not re.search(r"[A-Za-z]", password)
        or not re.search(r"\d", password)
    ):
        errors["password"] = "Password must be 8–128 characters with at least 1 letter and 1 number."
    elif password.lower() in _COMMON_WEAK_PASSWORDS or (username and password.lower() == username):
        errors["password"] = "Choose a stronger password that is not a common default or equal to your username."
    role = sanitize_text(data.get("role", "USER"), max_len=20).upper()
    is_senior = bool(data.get("is_senior")) is True
    if role == "SENIOR":  # legacy clients: map to USER + senior flag
        role, is_senior = "USER", True
    if role not in VALID_ROLES:
        errors["role"] = f"Role must be one of {VALID_ROLES}."
    invite_ok = is_valid_admin_invite(data.get("admin_invite_code", ""))
    if role == "SUPERADMIN":
        if allow_admin_bootstrap:
            pass
        elif allow_superadmin_with_invite:
            if not invite_ok:
                errors["admin_invite_code"] = "Enter your Admin Invite Code to claim the initial SuperAdmin role."
        else:
            errors["role"] = (
                "A SuperAdmin already exists on this instance. Please Sign In on the left, "
                "or register as a normal user and ask your SuperAdmin to promote you."
            )
    elif role == "ADMIN" and not allow_admin_bootstrap:
        errors["role"] = "Admin accounts are created by a SuperAdmin invite. Register as a normal user first."
    email, phone, notify_channel = _validate_contact_fields(data, errors)
    if errors:
        raise ValidationError(errors)
    return {
        "username": username,
        "display_name": display_name,
        "password": password,
        "role": role,
        "is_senior": is_senior,
        "email": email,
        "phone": phone,
        "notify_channel": notify_channel,
    }


def validate_login_payload(data: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    username = sanitize_text(data.get("username", ""), max_len=32).lower()
    password = data.get("password", "")
    if not username:
        errors["username"] = "Enter your username."
    if not isinstance(password, str) or not password:
        errors["password"] = "Enter your password."
    if errors:
        raise ValidationError(errors)
    return {"username": username, "password": password}


def validate_deposit_payload(data: dict[str, Any]) -> dict[str, Any]:
    errors: dict[str, str] = {}
    holder_name = sanitize_text(data.get("holder_name", "Self"), max_len=50) or "Self"
    holder_is_senior = bool(data.get("holder_is_senior", False))
    bank_id = sanitize_text(data.get("bank_id", ""), max_len=30).lower()
    if bank_id not in VALID_BANK_IDS:
        errors["bank_id"] = "Select a supported Indian bank."
    deposit_type = sanitize_text(data.get("deposit_type", "FD"), max_len=10).upper()
    if deposit_type not in VALID_DEPOSIT_TYPES:
        errors["deposit_type"] = "Deposit type must be FD or RD."
    amount = parse_number(
        data.get("principal_or_monthly_inr"),
        "principal_or_monthly_inr",
        500.0,
        100_000_000.0,
        errors,
    )
    rate = parse_number(data.get("interest_rate_pct"), "interest_rate_pct", 2.0, 15.0, errors)

    start_raw = sanitize_text(data.get("start_date", ""), max_len=20)
    mat_raw = sanitize_text(data.get("maturity_date", ""), max_len=20)
    try:
        start_dt = date.fromisoformat(start_raw)
    except ValueError:
        errors["start_date"] = "Enter a valid start date (YYYY-MM-DD)."
        start_dt = None
    try:
        mat_dt = date.fromisoformat(mat_raw)
    except ValueError:
        errors["maturity_date"] = "Enter a valid maturity date (YYYY-MM-DD)."
        mat_dt = None
    if start_dt and mat_dt and mat_dt < start_dt:
        errors["maturity_date"] = "Maturity date cannot be earlier than start date."

    auto_renew = bool(data.get("auto_renew", False))
    notes = sanitize_text(data.get("notes", ""), max_len=160)
    if contains_sensitive_indian_id(notes) or contains_sensitive_indian_id(holder_name):
        errors["notes"] = "Do not enter PAN or Aadhaar numbers in deposit notes or holder names (DPDP Act 2023)."

    if errors or amount is None or rate is None or start_dt is None or mat_dt is None:
        raise ValidationError(errors)

    return {
        "holder_name": holder_name,
        "holder_is_senior": holder_is_senior,
        "bank_id": bank_id,
        "deposit_type": deposit_type,
        "principal_or_monthly_inr": round(float(amount), 2),
        "interest_rate_pct": round(float(rate), 2),
        "start_date": start_dt.isoformat(),
        "maturity_date": mat_dt.isoformat(),
        "auto_renew": auto_renew,
        "notes": notes,
    }


def is_same_origin_request(headers: Any) -> bool:
    """Verify Fetch metadata (`Sec-Fetch-Site`) and `Origin` match `Host` when supplied."""
    fetch_site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if fetch_site == "cross-site":
        return False
    origin = (headers.get("Origin") or "").strip().lower()
    if not origin:
        return True
    if origin == "null":
        return False
    host = (headers.get("X-Forwarded-Host") or headers.get("Host") or "").split(",", 1)[0].strip().lower()
    if not host:
        return False
    # Strip scheme (`http://` or `https://`) and trailing path
    if "://" not in origin:
        return False
    origin_host = origin.split("://", 1)[1].split("/", 1)[0]
    return origin_host == host


def security_headers() -> dict[str, str]:
    """Standard defensive HTTP security headers."""
    return {
        "Content-Security-Policy": (
            "default-src 'self'; "
            "img-src 'self' data:; "
            "style-src 'self'; "
            "script-src 'self'; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        ),
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "geolocation=(), camera=(), microphone=(self), payment=(), usb=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Permitted-Cross-Domain-Policies": "none",
    }


def generate_totp_secret() -> str:
    """Generate a 160-bit Base32 TOTP secret (RFC 6238)."""
    import base64
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def generate_totp_code(secret: str, for_time: int | None = None, step: int = 30, digits: int = 6) -> str:
    """Compute an RFC 6238 6-digit TOTP code using HMAC-SHA1."""
    import base64
    import struct
    clean = (secret or "").strip().upper().replace(" ", "")
    if not clean:
        return ""
    pad = (-len(clean)) % 8
    key = base64.b32decode(clean + ("=" * pad), casefold=True)
    counter = int((for_time if for_time is not None else time.time()) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_code(secret: str, code: str, window: int = 1, step: int = 30) -> bool:
    """Verify a 6-digit TOTP code with ±window time-step tolerance (constant-time)."""
    clean_code = re.sub(r"\s+", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", clean_code):
        return False
    now = int(time.time())
    for delta in range(-window, window + 1):
        expected = generate_totp_code(secret, for_time=now + delta * step, step=step)
        if expected and hmac.compare_digest(expected, clean_code):
            return True
    return False


def build_totp_uri(secret: str, username: str, issuer: str = "VaultStep") -> str:
    """Build an otpauth://totp/... URI compatible with Google Authenticator / Authy."""
    from urllib.parse import quote

    label = quote(f"{issuer}:{username}")
    return f"otpauth://totp/{label}?secret={quote(secret)}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
