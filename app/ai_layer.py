"""AI/NLP intent parser, policy advisor narrative, and per-user feedback learning loop."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.config import DB_PATH
from app.db import get_preferences, update_preferences
from app.math_engine import format_inr


def _parse_indian_amount(raw_num: str, unit: str | None) -> float:
    cleaned = raw_num.replace(",", "").strip(".")
    try:
        val = float(cleaned)
    except ValueError:  # a stray "," or "." is not a number
        return 0.0
    if not unit:
        return val
    u = unit.lower()
    if u in ("l", "lac", "lacs", "lakh", "lakhs"):
        return val * 100_000.0
    if u in ("cr", "crore", "crores"):
        return val * 10_000_000.0
    if u in ("k", "thousand"):
        return val * 1_000.0
    return val


# name, keyword regex, default cadence (years), default today's cost, inflation %
_GOAL_CATALOGUE: tuple[tuple[str, str, int, float, float], ...] = (
    ("Annual Travel & Holidays", r"travel|vacation|trip|holiday|holidays|tour", 1, 120_000.0, 6.5),
    ("Jewellery / Gold Milestone", r"jewellery|jewelry|gold|ornaments", 3, 500_000.0, 8.5),
    ("Gadgets", r"gadget|gadgets|phone|mobile|laptop|iphone", 2, 100_000.0, 5.0),
    ("Education", r"education|college|tuition|school|study|studies|fees", 3, 300_000.0, 10.0),
    ("Car / Vehicle", r"car|vehicle|bike|scooter", 5, 800_000.0, 6.0),
    ("Home down payment", r"home|house|flat|property|down\s*payment", 5, 1_000_000.0, 7.0),
    ("Wedding", r"wedding|marriage", 5, 1_000_000.0, 7.0),
)
_MAX_NL_GOALS = 3


def _find_goal_types(lower: str) -> list[str]:
    return [name for name, kw, *_ in _GOAL_CATALOGUE if re.search(rf"\b(?:{kw})\b", lower)]


def _extract_goals(lower: str, savings_span: tuple[int, int] | None) -> list[dict[str, Any]]:
    """One goal per catalogue type mentioned, reading each goal's own amount and cadence from its clause."""
    text = lower
    if savings_span:  # the monthly savings figure is not a goal cost
        text = lower[: savings_span[0]] + " " * (savings_span[1] - savings_span[0]) + lower[savings_span[1] :]
    segments = [seg for seg in re.split(r"\b(?:and|plus|also|then)\b|&|;|\.(?:\s|$)|(?<!\d),(?!\d)", text) if seg.strip()]
    goals: list[dict[str, Any]] = []
    seen: set[str] = set()
    for seg in segments:
        types_here = [(n, c, t, i) for n, kw, c, t, i in _GOAL_CATALOGUE if re.search(rf"\b(?:{kw})\b", seg)]
        for name, cad_default, tgt_default, infl in types_here:
            if name in seen:
                continue
            seen.add(name)
            cad_m = re.search(r"every\s*(?:(\d+)\s*)?years?", seg)
            cadence = int(cad_m.group(1)) if cad_m and cad_m.group(1) else (1 if cad_m else cad_default)
            amt_m = re.search(
                r"(?:worth|budget|of|for|costs?|around|about|rs\.?|₹)\s*(?:rs\.?|₹)?\s*([\d,.]+)\s*(k|thousand|l|lac|lacs|lakh|lakhs|cr|crores?)?\b(?!\s*(?:years?|yrs?|months?))",
                seg,
            ) or re.search(r"([\d,.]+)\s*(k|thousand|l|lac|lacs|lakh|lakhs|cr|crores?)\b", seg)
            target = _parse_indian_amount(amt_m.group(1), amt_m.group(2)) if amt_m else 0.0
            if target < 5_000.0:
                target = tgt_default
            goals.append(
                {
                    "name": name,
                    "target_amount_inr": max(10_000.0, target),
                    "cadence_years": max(1, min(10, cadence)),
                    "inflation_pct": infl,
                }
            )
    return goals[:_MAX_NL_GOALS]



def parse_natural_language_goal(prompt: str) -> dict[str, Any]:
    """Extract structured Mode A or Mode B parameters from plain-English Indian saver prompts."""
    from app.planner_guard import normalize_text

    text = prompt.strip()
    lower = normalize_text(text)

    senior = any(k in lower for k in ("senior", "retired", "retirement", "60+", "parents"))
    tax_match = re.search(r"(\d{1,2})\s*%?\s*tax", lower)
    tax_slab = int(tax_match.group(1)) if tax_match and int(tax_match.group(1)) in (0, 5, 10, 15, 20, 30) else 20

    # Detect monthly savings mode ("save 30000 per month", "I can save 20k a month for travel and a car")
    _SAVE = r"(?:save|saving|invest|put\s+aside|set\s+aside|spare|afford|budget)(?:\s+(?:about|around|upto|up\s+to|roughly|approximately|nearly))?"
    _PERIOD = r"(?:per\s*month|/month|/mo|monthly|pm|a\s*month|each\s*month|every\s*month)"
    monthly_match = re.search(
        rf"{_SAVE}\s*(?:rs\.?|₹)?\s*([\d,.]+)\s*(k|thousand|l|lac|lakh|lakhs)?\s*{_PERIOD}",
        lower,
    )
    has_lump_cue = bool(re.search(r"\b(?:i have|lump\s*sum|corpus|got|park|fd)\b", lower))
    goal_hits = _find_goal_types(lower)
    if not monthly_match and goal_hits and not has_lump_cue and not re.search(r"\b(?:income|pension)\b", lower):
        # "20000 a month for travel and jewellery" without a verb
        monthly_match = re.search(
            rf"(?:rs\.?|₹)?\s*([\d,.]+)\s*(k|thousand|l|lac|lakh|lakhs)?\s*{_PERIOD}",
            lower,
        )
    if not monthly_match and goal_hits and not has_lump_cue and not re.search(r"\b(?:income|pension)\b", lower):
        # period before amount ("every month 30000 save", common in Hindi word order)
        monthly_match = re.search(rf"{_PERIOD}\s*(?:rs\.?|₹)?\s*([\d,.]+)\s*(k|thousand|l|lac|lakh|lakhs)?\b", lower)
    is_recurring_cue = bool(monthly_match) or bool(
        re.search(r"\b(?:every\s+\d*\s*year|per\s*month|/month|/mo|increment|step[\s-]*up)\b", lower)
    )
    if monthly_match or (is_recurring_cue and not (has_lump_cue and not monthly_match)):
        monthly_amt = (
            _parse_indian_amount(monthly_match.group(1), monthly_match.group(2))
            if monthly_match
            else 35_000.0
        )
        step_match = re.search(r"(\d{1,2})\s*%?\s*(?:increment|step[\s-]*up|hike)", lower)
        step_up = float(step_match.group(1)) if step_match else 10.0

        goals = _extract_goals(lower, monthly_match.span() if monthly_match else None)
        if not goals:
            goals = [
                {"name": "Annual Travel", "target_amount_inr": 100_000.0, "cadence_years": 1, "inflation_pct": 6.5},
                {"name": "Jewellery Milestone", "target_amount_inr": 400_000.0, "cadence_years": 3, "inflation_pct": 8.5},
            ]

        return {
            "mode": "monthly_goals",
            "payload": {
                "monthly_savings_inr": max(500.0, monthly_amt),
                "annual_step_up_pct": step_up,
                "tax_slab_pct": tax_slab,
                "senior_citizen": senior,
                "adjust_inflation": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "policy_stance": "RATE_CUT_EXPECTED",
                "goals": goals,
            },
        }

    # Otherwise Mode A (Lump Sum)
    corpus = 1_000_000.0
    best_corpus = 0.0
    for m in re.finditer(
        r"(?:rs\.?|₹)?\s*([\d,.]+)\s*(l|lac|lacs|lakh|lakhs|cr|crore|crores|k|thousand)?\b",
        lower,
    ):
        trailing = lower[m.end() : m.end() + 14]
        if re.match(r"\s*(?:year|years|yr|yrs|month|months|mo|mos|%)", trailing):
            continue
        parsed = _parse_indian_amount(m.group(1), m.group(2))
        if parsed >= 5_000.0 and parsed > best_corpus:
            best_corpus = parsed
    if best_corpus >= 5_000.0:
        corpus = best_corpus

    # Horizon in years or months (e.g. "in 3 years", "for 5 yrs", "18 months")
    horizon_months = 36
    yr_m = re.search(r"\b(\d{1,2})\s*(?:year|years|yr|yrs)\b", lower)
    mo_m = re.search(r"\b(\d{1,3})\s*(?:month|months|mo|mos)\b", lower)
    if yr_m:
        horizon_months = max(6, min(120, int(yr_m.group(1)) * 12))
    elif mo_m:
        horizon_months = max(6, min(120, int(mo_m.group(1))))

    wants_income = any(
        k in lower
        for k in (
            "monthly income",
            "constant income",
            "constant monthly",
            "steady income",
            "steady monthly",
            "regular income",
            "fixed income",
            "passive income",
            "monthly payout",
            "pension",
        )
    )
    income_match = re.search(
        r"(?:income|pension)\s*(?:of)?\s*(?:rs\.?|₹)?\s*([\d,.]+)\s*(k|thousand|l|lakh)?\s*(?:/mo|per month|monthly)?",
        lower,
    )
    expected_monthly = 0.0
    if income_match:
        candidate = _parse_indian_amount(income_match.group(1), income_match.group(2))
        if candidate < corpus * 0.2:
            expected_monthly = candidate
    elif re.search(r"(?:₹|rs\.?)?\s*[\d][\d,.]*\s*(?:k|thousand)?\s*(?:a|per|each|every|/)\s*month", lower):
        m2 = re.search(r"(?:₹|rs\.?)?\s*([\d][\d,.]*)\s*(k|thousand)?\s*(?:a|per|each|every|/)\s*month", lower)
        candidate = _parse_indian_amount(m2.group(1), m2.group(2))
        if 1000 <= candidate < corpus * 0.2:
            expected_monthly = candidate
        elif wants_income:
            expected_monthly = round(corpus * 0.0055, -2)
    elif wants_income:
        expected_monthly = round(corpus * 0.0055, -2)  # realistic ~6.6% p.a. expectation cue

    goal_keywords = [
        label
        for kw, label in (
            ("jewellery|jewelry|gold", "Jewellery"),
            ("car|vehicle|bike", "Car"),
            ("house|home|flat|property", "Home"),
            ("travel|vacation|trip", "Travel"),
            ("wedding|marriage", "Wedding"),
            ("education|college|study", "Education"),
        )
        if re.search(rf"\b(?:{kw})\b", lower)
    ]

    return {
        "mode": "lump_sum",
        "payload": {
            "corpus_inr": corpus,
            "expected_monthly_income_inr": expected_monthly,
            "horizon_months": horizon_months,
            "tax_slab_pct": tax_slab,
            "senior_citizen": senior,
            "reinvest_interest": (expected_monthly == 0.0) or ("reinvest" in lower) or ("rd" in lower),
            "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
            "policy_stance": "RATE_CUT_EXPECTED",
            "goal_context": ", ".join(goal_keywords),
        },
    }


def generate_strategy_narrative(strategy: dict[str, Any], prefs: dict[str, Any], goal_context: str = "") -> dict[str, Any]:
    """Create plain-English explanation + personalized reasoning based on learned preferences."""
    mode = strategy["mode"]
    policy = strategy["policy"]
    pref_notes = prefs.get("notes_summary", "Default balanced Indian saver profile")

    if mode == "lump_sum":
        s = strategy["summary"]
        bullets = [
            f"Allocated {format_inr(s['corpus_inr'])} at a weighted average yield of {s['weighted_avg_rate_pct']:.2f}% p.a. across {len(strategy['instruments'])} deposit buckets.",
            (
                f"Expected post-tax monthly payout: {format_inr(s['monthly_net_income_inr'])}/mo (after {s['tax_slab_pct']}% tax slab)."
                if s["monthly_net_income_inr"] > 0
                else f"Pure Growth / Compounding Mode: Zero monthly payout taken so all interest compounds to {format_inr(s['total_projected_maturity_inr'])}."
            ),
            f"Macro Timing ({policy['label']}): {policy['strategy_bias']}",
        ]
        if goal_context:
            bullets.insert(0, f"Goal Target: Growing your corpus toward {goal_context}.")
        if strategy.get("rd_sweep"):
            rd = strategy["rd_sweep"]
            bullets.append(
                f"Interest-to-RD Sweep: Routing {format_inr(rd['monthly_installment_inr'])}/mo into a 1Y RD at {rd['bank_name']} ({rd['rate_pct']:.2f}%) builds {format_inr(rd['net_maturity_inr'])} net."
            )
    else:
        s = strategy["summary"]
        bullets = [
            f"Allocated {format_inr(s['total_monthly_goal_rd_inr'])}/mo out of {format_inr(s['year1_monthly_savings_inr'])}/mo Year-1 savings across {len(strategy['goal_allocations'])} recurring goal(s).",
            f"With {s['annual_step_up_pct']:.0f}% annual salary/income increments, your 5-year surplus sweep accumulates ~{format_inr(s['projected_5yr_surplus_corpus_inr'])} net.",
            f"Macro Timing ({policy['label']}): {policy['strategy_bias']}",
        ]
        if not s["feasible_year_1"]:
            bullets.append(f"Shortfall Alert: Year-1 monthly commitment exceeds savings by {format_inr(s['year1_shortfall_inr'])}; see increment rescue options below.")

    return {
        "headline": "AI Strategy Rationale & Personalization",
        "learned_profile_applied": pref_notes,
        "bullets": bullets,
    }


def apply_feedback_learning(
    session_id: str,
    rating: str,
    reason_tag: str,
    comment: str,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Analyze user feedback and update per-session learned preferences for future suggestions."""
    prefs = get_preferences(session_id, db_path)
    tiers = list(prefs["preferred_bank_tiers"])
    liquidity = float(prefs["liquidity_weight"])
    safety_first = bool(prefs["safety_first"])
    split_rd = bool(prefs["split_rd_preference"])
    learned_actions: list[str] = []

    text = f"{reason_tag} {comment}".lower()

    if rating == "helpful":
        learned_actions.append("Reinforced current bank-tier & liquidity balance for your upcoming plans.")
    else:
        if any(k in text for k in ("psu", "safe", "safety", "avoid sfb", "govt", "sbi")):
            tiers = ["PSU", "PRIVATE"]
            safety_first = True
            learned_actions.append("Prioritized PSU & Large Private banks only (excluded SFBs for lower credit risk).")
        elif any(k in text for k in ("high_yield", "higher_yield", "higher yield", "higher return", "higher interest", "more yield", "boost yield")):
            if "SFB" not in tiers:
                tiers.append("SFB")
            learned_actions.append("Enabled DICGC-insured Small Finance Banks (capped ≤₹5L/bank) to boost yield.")
        if any(k in text for k in ("liquid", "liquidity", "emergency", "lock", "tenure", "flexible")):
            liquidity = min(0.95, round(liquidity + 0.2, 2))
            split_rd = True
            learned_actions.append("Increased liquidity weight & enabled Split-RD buckets for partial emergency exit.")
        if any(k in text for k in ("income", "monthly", "payout")):
            liquidity = max(0.2, round(liquidity - 0.15, 2))
            learned_actions.append("Shifted weight toward core non-cumulative monthly-payout FDs.")

    summary = (
        f"Tiers: {'/'.join(tiers)} | Liquidity bias: {int(liquidity * 100)}% | "
        f"DICGC ₹5L split: {'On' if safety_first else 'Off'} | Split-RD: {'On' if split_rd else 'Off'}"
    )
    updated = {
        "preferred_bank_tiers": tiers,
        "liquidity_weight": liquidity,
        "safety_first": safety_first,
        "split_rd_preference": split_rd,
        "notes_summary": summary,
    }
    update_preferences(session_id, updated, db_path)
    return {
        "updated_preferences": updated,
        "learned_actions": learned_actions or ["Logged your feedback to refine future explanations and rankings."],
    }


def understand_natural_goal(prompt: str) -> dict[str, Any]:
    """Say what the parser read from the text and what it had to assume, without building a plan."""
    from app.planner_guard import normalize_text

    lower = normalize_text(prompt)
    parsed = parse_natural_language_goal(prompt)
    payload = parsed["payload"]
    items: list[dict[str, Any]] = []

    def add(key: str, value: Any, assumed: bool) -> None:
        items.append({"key": key, "value": value, "assumed": assumed})

    explicit_tax = bool(re.search(r"(\d{1,2})\s*%?\s*tax", lower))
    explicit_senior = any(k in lower for k in ("senior", "retired", "retirement", "60+", "parents"))
    if parsed["mode"] == "monthly_goals":
        explicit_amt = bool(
            re.search(r"(?:save|saving|invest)(?:\s+\w+)?\s*(?:rs\.?|₹)?\s*[\d,.]+", lower)
            or re.search(r"\d\s*(?:k|thousand)?\s*(?:a|per|each|every|/)\s*month|(?:a|per|each|every)\s*month\s*(?:rs\.?|₹)?\s*\d", lower)
        )
        add("monthly_savings", payload["monthly_savings_inr"], not explicit_amt)
        add("step_up", payload["annual_step_up_pct"], not re.search(r"(?:increment|step[\s-]*up|hike)", lower))
        defaults = {n: t for n, _kw, _c, t, _i in _GOAL_CATALOGUE}
        goals_assumed = any(abs(g["target_amount_inr"] - defaults.get(g["name"], -1)) < 1 for g in payload["goals"])
        add("goals", [{"name": g["name"], "target": g["target_amount_inr"], "every_years": g["cadence_years"]} for g in payload["goals"]], goals_assumed)
    else:
        corpus_explicit = any(
            float(re.sub(r"[^\d.]", "", m.group(1)) or 0) * (100000 if m.group(2) and m.group(2).startswith("l") else 10000000 if m.group(2) and m.group(2).startswith("c") else 1000 if m.group(2) and m.group(2) in ("k", "thousand") else 1) >= 5000
            for m in re.finditer(r"([\d,.]+)\s*(l|lac|lacs|lakh|lakhs|cr|crore|crores|k|thousand)?\b(?!\s*(?:year|month|%))", lower)
            if re.search(r"\d", m.group(1))
        )
        add("amount", payload["corpus_inr"], not corpus_explicit)
        add("months", payload["horizon_months"], not re.search(r"\b\d{1,3}\s*(?:year|years|yr|yrs|month|months|mo|mos)\b", lower))
        if payload.get("expected_monthly_income_inr", 0) > 0:
            add("income", payload["expected_monthly_income_inr"], not (re.search(r"(?:income|pension)\s*(?:of)?\s*(?:rs\.?|₹)?\s*\d", lower) or re.search(r"\d\s*(?:k|thousand)?\s*(?:a|per|each|every|/)\s*month", lower)))
        if payload.get("goal_context"):
            add("purpose", payload["goal_context"], False)
    add("tax", payload["tax_slab_pct"], not explicit_tax)
    add("senior", bool(payload["senior_citizen"]), not explicit_senior and not payload["senior_citizen"])
    return {"mode": parsed["mode"], "items": items}
