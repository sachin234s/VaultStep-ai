"""Application configuration and Indian banking/tax policy constants."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
DATA_DIR = Path("/tmp/vaultstep_data") if IS_VERCEL else (BASE_DIR / "data")
STATIC_DIR = BASE_DIR / "static"

DB_PATH = Path(os.environ.get("VAULTSTEP_DB_PATH", str(DATA_DIR / "vaultstep.db")))
TURSO_URL = os.environ.get("VAULTSTEP_TURSO_URL", "").strip()
TURSO_TOKEN = os.environ.get("VAULTSTEP_TURSO_TOKEN", "").strip()

# Server-side logging & OpenTelemetry configuration
LOG_LEVEL = os.environ.get("VAULTSTEP_LOG_LEVEL", "INFO").strip().upper()
LOG_FORMAT = os.environ.get("VAULTSTEP_LOG_FORMAT", "json" if IS_VERCEL else "text").strip().lower()
OTEL_ENABLED = os.environ.get("VAULTSTEP_OTEL_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
OTEL_SERVICE_NAME = os.environ.get("OTEL_SERVICE_NAME", "vaultstep-ai").strip() or "vaultstep-ai"
OTEL_ENDPOINT = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()


def _load_or_create_secret() -> bytes:
    """Return a stable HMAC secret from env or local data directory."""
    env_secret = os.environ.get("VAULTSTEP_SESSION_SECRET")
    if env_secret:
        return env_secret.encode("utf-8")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    secret_file = DATA_DIR / ".session_secret"
    if secret_file.exists():
        return secret_file.read_bytes().strip()
    generated = secrets.token_hex(32).encode("utf-8")
    secret_file.write_bytes(generated)
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated


SESSION_SECRET: bytes = _load_or_create_secret()
SESSION_COOKIE_NAME = "vaultstep_sid"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30  # 30 days
TRUST_PROXY = IS_VERCEL or (os.environ.get("VAULTSTEP_TRUST_PROXY", "false").strip().lower() in {"1", "true", "yes"})


def _load_or_create_admin_code() -> str:
    """Load VAULTSTEP_ADMIN_CODE or generate a cryptographically random invite code."""
    env_code = os.environ.get("VAULTSTEP_ADMIN_CODE", "").strip()
    if env_code:
        return env_code
    if IS_VERCEL:
        return secrets.token_urlsafe(18)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    code_file = DATA_DIR / ".admin_invite_code"
    if code_file.exists():
        existing = code_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    generated = f"VS-{secrets.token_urlsafe(16)}"
    code_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(code_file, 0o600)
    except OSError:
        pass
    return generated


ADMIN_INVITE_CODE = _load_or_create_admin_code()

# Indian Banking & Tax Guardrails
DICGC_INSURANCE_CAP_INR = 500_000.0  # ₹5,00,000 per bank (principal + interest)
TDS_THRESHOLD_REGULAR_INR = 50_000.0  # Section 194A (bank regular citizens)
TDS_THRESHOLD_SENIOR_INR = 100_000.0  # Section 194A (senior citizens 60+)
TDS_THRESHOLD_NBFC_INR = 10_000.0
TDS_RATE_WITH_PAN = 0.10
VALID_TAX_SLABS = (0, 5, 10, 15, 20, 30)

# Input validation bounds
MIN_CORPUS_INR = 5_000.0
MAX_CORPUS_INR = 100_000_000.0  # ₹10 Crore
MIN_MONTHLY_SAVINGS_INR = 500.0
MAX_MONTHLY_SAVINGS_INR = 10_000_000.0  # ₹1 Crore/month

# Contact & Brand Metadata (for Privacy, Terms, Footer)
APP_NAME = "VaultStep"
APP_TAGLINE = "Real-Time Indian Bank FD & RD AI Investment Strategy Planner"
CONTACT_EMAIL = os.environ.get("VAULTSTEP_CONTACT_EMAIL", "support@vaultstep.example.in").strip()
CONTACT_ADDRESS = os.environ.get(
    "VAULTSTEP_CONTACT_ADDRESS",
    "VaultStep FinTech Lab, 4th Floor, Indiranagar 100 Feet Rd, Bengaluru, Karnataka 560038, India",
).strip()
if os.environ.get("VERCEL_ENV") == "production" and "example.in" in CONTACT_EMAIL:
    # Loud, but never take the whole site down: pages show the placeholder until this is set.
    import logging as _logging

    _logging.getLogger("vaultstep.config").error(
        "VAULTSTEP_CONTACT_EMAIL is not set to a real address; the public footer and DPDP grievance contact show a placeholder."
    )
GRIEVANCE_OFFICER = "Grievance & Data Protection Desk (DPDP Act 2023)"

# Optional Live Notification Gateways (falls back to POC Outbox when unset)
SMTP_HOST = os.environ.get("VAULTSTEP_SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("VAULTSTEP_SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("VAULTSTEP_SMTP_USER", "").strip()
SMTP_PASS = os.environ.get("VAULTSTEP_SMTP_PASS", "").strip()
SMTP_FROM = os.environ.get("VAULTSTEP_SMTP_FROM", CONTACT_EMAIL).strip()
WHATSAPP_WEBHOOK_URL = os.environ.get("VAULTSTEP_WHATSAPP_WEBHOOK_URL", "").strip()
WHATSAPP_TOKEN = os.environ.get("VAULTSTEP_WHATSAPP_TOKEN", "").strip()
SMS_WEBHOOK_URL = os.environ.get("VAULTSTEP_SMS_WEBHOOK_URL", "").strip()
SMS_TOKEN = os.environ.get("VAULTSTEP_SMS_TOKEN", "").strip()

# Optional Gemini Interactions API Configuration (falls back to deterministic multi-agent engine when unset)
GEMINI_API_KEY = (
    os.environ.get("VAULTSTEP_GEMINI_API_KEY", "").strip()
    or os.environ.get("GEMINI_API_KEY", "").strip()
)
GEMINI_MODEL = os.environ.get("VAULTSTEP_GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
