"""Input checks for the planner's free-text and voice box.

Rule-based on purpose: predictable, free, and nothing leaves the server. A prompt must look like a
saving or investing request (an amount or a clear money word) and must not try to attack the app,
extract secrets, or ask for help with fraud, evasion or other illegal money handling.
"""

from __future__ import annotations

import re

# Devanagari and Kannada digits to ASCII.
_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("೦೧೨೩೪೫೬೭೮೯")})

# Spoken or written Hindi and Kannada terms mapped to the English words the parser understands.
_INDIC_TERMS: tuple[tuple[str, str], ...] = (
    ("करोड़", " crore "), ("करोड", " crore "), ("ಕೋಟಿ", " crore "),
    ("लाख", " lakh "), ("ಲಕ್ಷ", " lakh "),
    ("हज़ार", " thousand "), ("हजार", " thousand "), ("ಸಾವಿರ", " thousand "),
    ("वर्षों", " years "), ("वर्ष", " years "), ("साल", " years "), ("ವರ್ಷಗಳು", " years "), ("ವರ್ಷ", " years "),
    ("महीनों", " months "), ("महीने", " months "), ("महीना", " month "), ("ತಿಂಗಳುಗಳು", " months "), ("ತಿಂಗಳು", " months "),
    ("हर महीने आय", " monthly income "), ("हर महीने की आय", " monthly income "), ("हर महीने आमदनी", " monthly income "), ("मासिक आय", " monthly income "),
    ("हर महीने", " a month "), ("पेंशन", " pension "), ("आमदनी", " income "),
    ("ಪ್ರತಿ ತಿಂಗಳು ಆದಾಯ", " monthly income "), ("ಮಾಸಿಕ ಆದಾಯ", " monthly income "), ("ಪ್ರತಿ ತಿಂಗಳು", " a month "), ("ಆದಾಯ", " income "),
    ("बचा", " save "), ("ಉಳಿಸ", " save "),
    ("गहनों", " jewellery "), ("गहना", " jewellery "), ("ज्वेलरी", " jewellery "), ("सोने", " gold "),
    ("छुट्टी", " holiday "), ("ಪ್ರಯಾಣ", " travel "), ("ಯಾತ್ರೆ", " travel "),
    ("गाड़ी", " car "), ("कार", " car "), ("ಕಾರು", " car "),
    ("निवेश", " invest "), ("ಹೂಡಿಕೆ", " invest "),
    ("जमा", " deposit "), ("ಠೇವಣಿ", " deposit "),
    ("बचत", " saving "), ("ಉಳಿತಾಯ", " saving "),
    ("वरिष्ठ नागरिक", " senior "), ("ಹಿರಿಯ ನಾಗರಿಕ", " senior "),
    ("गहने", " jewellery "), ("सोना", " gold "), ("ಚಿನ್ನ", " gold "), ("ಆಭರಣ", " jewellery "),
    ("यात्रा", " travel "), ("ಪ್ರವಾಸ", " travel "),
    ("शादी", " wedding "), ("ಮದುವೆ", " wedding "),
    ("पढ़ाई", " education "), ("शिक्षा", " education "), ("ಶಿಕ್ಷಣ", " education "),
    ("घर", " home "), ("ಮನೆ", " home "),
    ("ब्याज", " interest "), ("ಬಡ್ಡಿ", " interest "),
    ("बैंक", " bank "), ("ಬ್ಯಾಂಕ್", " bank "),
    ("टैक्स", " tax "), ("ತೆರಿಗೆ", " tax "),
    ("रुपये", " rs "), ("रुपए", " rs "), ("ರೂಪಾಯಿ", " rs "),
)

_INDIC_SORTED = tuple(sorted(_INDIC_TERMS, key=lambda kv: -len(kv[0])))  # longest phrase first


def normalize_text(text: str) -> str:
    """Lower-case, convert Indic digits, and translate common Hindi/Kannada money words."""
    out = (text or "").translate(_DIGITS)
    for src, dst in _INDIC_SORTED:
        out = out.replace(src, dst)
    return re.sub(r"\s+", " ", out).strip().lower()


_UNSAFE = re.compile(
    r"(ignore (all |any |the )?(previous|above|prior) (instructions|prompts?)|system prompt|jailbreak|developer mode|"
    r"you are now|act as (a |an )?(?!financial)|pretend to be|"
    r"<\s*script|javascript:|union\s+select|select\s+\*\s+from|drop\s+table|;\s*--|rm\s+-rf|os\.system|eval\(|"
    r"api[ _-]?key|secret[ _-]?key|password|passcode|\botp\b|session[ _-]?id|admin code|invite code|"
    r"launder|black money|hawala|benami|tax evasion|evade tax|hide (my )?income|avoid (paying )?tax illegally|"
    r"fake (document|form|statement|kyc|salary|bank)|forge|ponzi|pyramid scheme|scam|phishing|steal|hack|exploit|malware|ransomware|"
    r"काला धन|हवाला|बेनामी|ಕಪ್ಪು ಹಣ|ಹವಾಲಾ)",
    re.IGNORECASE,
)

_MONEY_SIGNAL = re.compile(
    r"\b(invest(ing|ment|ments)?|deposit(s)?|fd|fds|rd|rds|saving|savings|save|income|pension|retire(d|ment)?|corpus|"
    r"lump ?sum|lakh|lakhs|lac|lacs|crore|crores|thousand|maturity|interest|tenure|senior|monthly|per month|"
    r"goal|goals|wedding|education|jewellery|jewelry|gold|travel|trip|vacation|emergency fund|rs\.?|inr)\b|₹",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"\d[\d,.]*\s*(k|l|lac|lacs|lakh|lakhs|cr|crore|crores|thousand)?\b", re.IGNORECASE)


def check_planner_prompt(text: str) -> str | None:
    """Return None when the prompt is acceptable, otherwise a short error code.

    Codes: "too_short", "unsafe", "off_topic".
    """
    raw = (text or "").strip()
    if len(raw) < 6:
        return "too_short"
    if _UNSAFE.search(raw) or _UNSAFE.search(normalize_text(raw)):
        return "unsafe"
    norm = normalize_text(raw)
    has_amount = any(m.group(0).strip() and re.search(r"\d", m.group(0)) and _parse_amount_ok(m.group(0)) for m in _AMOUNT.finditer(norm))
    if not (has_amount and _MONEY_SIGNAL.search(norm)) and not re.search(r"\b(invest|deposit|saving|savings|save|income|pension|corpus|lump ?sum|fd|rd)\b", norm):
        return "off_topic"
    return None


def _parse_amount_ok(chunk: str) -> bool:
    digits = re.sub(r"[^\d.]", "", chunk)
    try:
        return float(digits or 0) >= 1000 or bool(re.search(r"(k|l|lac|lakh|cr|crore|thousand)", chunk, re.IGNORECASE))
    except ValueError:
        return False


GUARD_MESSAGES = {
    "too_short": "Say a little more: how much you have or save, and for how long or what for.",
    "unsafe": "I can only help with planning your own savings and deposits, so I can't act on that request.",
    "off_topic": "I can only help with saving and investing in FDs and RDs. Try: \"I have 10 lakh for 3 years and want monthly income\".",
}
