"""Validation for the consent + basic-details step after Google sign-in (data minimisation: DPDP Act 2023)."""
from __future__ import annotations

import re
from typing import Any

from app.security import ValidationError, sanitize_text

LANGUAGES = ("en", "hi", "kn")
TAX_SLABS = (0, 5, 10, 20, 30)
_PHONE_RE = re.compile(r"^\+?[0-9]{10,13}$")


def validate_consent_payload(data: dict[str, Any]) -> dict[str, Any]:
    errors: dict[str, str] = {}
    if data.get("consent") is not True:
        errors["consent"] = "Please accept the privacy notice to continue."
    name = sanitize_text(str(data.get("display_name", "")), max_len=60).strip()
    if len(name) < 2:
        errors["display_name"] = "Enter your name (at least 2 characters)."
    language = str(data.get("language", "en")).strip().lower()
    if language not in LANGUAGES:
        errors["language"] = "Choose English, Hindi or Kannada."
    slab = data.get("tax_slab")
    if slab in ("", None):
        slab = None
    elif isinstance(slab, bool) or not isinstance(slab, int) or slab not in TAX_SLABS:
        errors["tax_slab"] = "Choose a valid tax rate."
    senior = data.get("is_senior", False)
    if not isinstance(senior, bool):
        errors["is_senior"] = "is_senior must be true or false."
    phone = re.sub(r"[ -]", "", str(data.get("phone", "") or "").strip())
    if phone and not _PHONE_RE.match(phone):
        errors["phone"] = "Enter a valid mobile number or leave it empty."
    if errors:
        raise ValidationError(errors)
    return {
        "display_name": name,
        "language": language,
        "tax_slab": slab,
        "is_senior": bool(senior),
        "phone": phone,
    }
