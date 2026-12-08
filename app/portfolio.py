"""Existing FD/RD portfolio tracker, 5-day/1-month maturity alerts, and AI reinvestment planner."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from app.config import DB_PATH, DICGC_INSURANCE_CAP_INR
from app.math_engine import fd_maturity_quarterly, format_inr, rd_maturity_quarterly
from app.rates_policy import get_all_rates, get_best_rate_for_tenure


def _estimate_months_between(start_dt: date, end_dt: date) -> int:
    days = max(30, (end_dt - start_dt).days)
    return max(1, round(days / 30.4375))


def _maturity_alert_stage(days_left: int) -> tuple[str, str]:
    if days_left <= 0:
        return "MATURED", "Matured — take action now so funds do not sit idle at ~3% savings interest."
    if days_left <= 5:
        return "URGENT_5_DAY", f"Urgent 5-Day Alert: Matures in {days_left} day(s) — disable auto-renew or pick a higher-rate rollover now."
    if days_left <= 30:
        return "NOTICE_1_MONTH", f"1-Month Maturity Notice: Matures in {days_left} day(s) — compare rates and plan reinvestment."
    return "ACTIVE", f"{days_left} days remaining until maturity."


def _build_reinvestment_suggestion(
    deposit: dict[str, Any],
    estimated_maturity_value: float,
    policy_stance: str,
    lang: str,
    db_path: Path,
) -> dict[str, Any]:
    is_senior = bool(deposit["holder_is_senior"])
    old_rate = float(deposit["interest_rate_pct"])

    if policy_stance == "RATE_CUT_EXPECTED":
        target_months = 36
    elif policy_stance == "RATE_HIKE_EXPECTED":
        target_months = 12
    else:
        target_months = 18

    best_all = get_best_rate_for_tenure(
        target_months, "FD", ["PSU", "PRIVATE", "SFB"], is_senior, db_path=db_path
    )
    # Also compute safest PSU/PRIVATE alternative
    best_safe = get_best_rate_for_tenure(
        target_months, "FD", ["PSU", "PRIVATE"], is_senior, db_path=db_path
    )

    new_rate = float(best_all["applied_rate"])
    rate_diff = round(new_rate - old_rate, 2)
    extra_annual = round(estimated_maturity_value * max(0.0, rate_diff) / 100.0, 2)
    projected_reinvest_maturity = fd_maturity_quarterly(
        estimated_maturity_value, new_rate, best_all["tenure_months"]
    )

    if lang == "hi":
        summary = (
            f"परिपक्व होने पर {format_inr(estimated_maturity_value)} को {best_all['bank_name']} के '{best_all['tenure_label']}' FD ({new_rate:.2f}% p.a.) में दोबारा निवेश करें"
            + (f" (+{rate_diff:.2f}% अधिक दर, सालाना ~{format_inr(extra_annual)} अतिरिक्त ब्याज)।" if rate_diff > 0 else "।")
        )
        steps = [
            f"1. परिपक्वता तिथि ({deposit['maturity_date']}) से पहले अपने वर्तमान बैंक ऐप में 'Auto-Renew' बंद करें।",
            f"2. परिपक्व राशि ({format_inr(estimated_maturity_value)}) को {best_all['bank_name']} में '{best_all['tenure_label']}' ({new_rate:.2f}%) FD में लगाएँ — अनुमानित नया मूल्य: {format_inr(projected_reinvest_maturity)}।",
            f"3. यदि आप केवल PSU/बड़े प्राइवेट बैंक चाहते हैं, तो {best_safe['bank_name']} ({best_safe['applied_rate']:.2f}%) चुनें।",
        ]
    elif lang == "kn":
        summary = (
            f"ಮೆಚ್ಯೂರಿಟಿ ನಂತರ {format_inr(estimated_maturity_value)} ಅನ್ನು {best_all['bank_name']} ನ '{best_all['tenure_label']}' FD ({new_rate:.2f}% p.a.) ನಲ್ಲಿ ಮರುಹೂಡಿಕೆ ಮಾಡಿ"
            + (f" (+{rate_diff:.2f}% ಹೆಚ್ಚಿನ ಬಡ್ಡಿ, ವಾರ್ಷಿಕ ~{format_inr(extra_annual)} ಹೆಚ್ಚುವರಿ ಆದಾಯ)." if rate_diff > 0 else ".")
        )
        steps = [
            f"1. ಮೆಚ್ಯೂರಿಟಿ ದಿನಾಂಕ ({deposit['maturity_date']}) ಕ್ಕೂ ಮುನ್ನ ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಬ್ಯಾಂಕ್ ಆ್ಯಪ್‌ನಲ್ಲಿ 'Auto-Renew' ಆಫ್ ಮಾಡಿ.",
            f"2. ಬಂದ ಹಣ ({format_inr(estimated_maturity_value)}) ಅನ್ನು {best_all['bank_name']} ನಲ್ಲಿ '{best_all['tenure_label']}' ({new_rate:.2f}%) FD ಯಲ್ಲಿ ಇಡಿ — ಅಂದಾಜು ಮೌಲ್ಯ: {format_inr(projected_reinvest_maturity)}.",
            f"3. ಕೇವಲ PSU/ಪ್ರಮುಖ ಪ್ರೈವೇಟ್ ಬ್ಯಾಂಕ್ ಬೇಕಾದರೆ {best_safe['bank_name']} ({best_safe['applied_rate']:.2f}%) ಆಯ್ಕೆ ಮಾಡಿ.",
        ]
    else:
        summary = (
            f"Roll over {format_inr(estimated_maturity_value)} into {best_all['bank_name']} '{best_all['tenure_label']}' FD at {new_rate:.2f}% p.a."
            + (
                f" (+{rate_diff:.2f}% vs your current {old_rate:.2f}%, adding ~{format_inr(extra_annual)}/year)."
                if rate_diff > 0
                else f" (aligned with {policy_stance.replace('_', ' ').title()} outlook)."
            )
        )
        steps = [
            f"1. Before {deposit['maturity_date']}, log into {deposit['bank_name']} and switch maturity instruction from 'Auto-Renew' to 'Credit to Savings Account'.",
            f"2. Reinvest {format_inr(estimated_maturity_value)} into {best_all['bank_name']} ({best_all['tenure_label']} @ {new_rate:.2f}% p.a.) — projected maturity: {format_inr(projected_reinvest_maturity)}.",
            f"3. Prefer Tier-1 PSU/Private only? Alternative: {best_safe['bank_name']} ({best_safe['tenure_label']} @ {best_safe['applied_rate']:.2f}% p.a.).",
        ]

    return {
        "recommended_bank_name": best_all["bank_name"],
        "recommended_bank_id": best_all["bank_id"],
        "recommended_tenure_label": best_all["tenure_label"],
        "recommended_rate_pct": new_rate,
        "rate_delta_pct": rate_diff,
        "estimated_maturity_corpus_inr": estimated_maturity_value,
        "projected_reinvest_maturity_inr": projected_reinvest_maturity,
        "safe_alternative": f"{best_safe['bank_name']} ({best_safe['applied_rate']:.2f}%)",
        "summary": summary,
        "steps": steps,
    }


def enrich_portfolio(
    deposits: list[dict[str, Any]],
    policy_stance: str = "RATE_CUT_EXPECTED",
    lang: str = "en",
    today: date | None = None,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Compute maturity countdowns, 5-day/1-month alerts, per-holder DICGC checks & reinvestment plans."""
    ref_today = today or date.today()
    enriched: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    dicgc_exposure: dict[tuple[str, str], float] = defaultdict(float)
    total_estimated_value = 0.0

    for dep in deposits:
        start_dt = date.fromisoformat(dep["start_date"])
        mat_dt = date.fromisoformat(dep["maturity_date"])
        days_left = (mat_dt - ref_today).days
        tenure_months = _estimate_months_between(start_dt, mat_dt)

        amt = float(dep["principal_or_monthly_inr"])
        rate = float(dep["interest_rate_pct"])
        if dep["deposit_type"] == "RD":
            est_maturity = rd_maturity_quarterly(amt, rate, tenure_months)
        else:
            est_maturity = fd_maturity_quarterly(amt, rate, tenure_months)

        total_estimated_value += est_maturity
        dicgc_exposure[(dep["holder_name"], dep["bank_name"])] += est_maturity

        stage, alert_msg = _maturity_alert_stage(days_left)
        reinvest = _build_reinvestment_suggestion(dep, est_maturity, policy_stance, lang, db_path)

        item = {
            **dep,
            "days_to_maturity": days_left,
            "alert_stage": stage,
            "alert_message": alert_msg,
            "estimated_maturity_inr": est_maturity,
            "reinvestment_plan": reinvest,
        }
        enriched.append(item)

        if stage in ("MATURED", "URGENT_5_DAY", "NOTICE_1_MONTH"):
            alerts.append(
                {
                    "deposit_id": dep["id"],
                    "holder_name": dep["holder_name"],
                    "bank_name": dep["bank_name"],
                    "deposit_type": dep["deposit_type"],
                    "maturity_date": dep["maturity_date"],
                    "days_to_maturity": days_left,
                    "stage": stage,
                    "message": f"{dep['holder_name']} • {dep['bank_name']} {dep['deposit_type']} ({format_inr(est_maturity)}): {alert_msg}",
                }
            )

    dicgc_warnings = []
    for (holder, bank_name), total_exp in dicgc_exposure.items():
        if total_exp > DICGC_INSURANCE_CAP_INR:
            dicgc_warnings.append(
                f"{holder} at {bank_name}: combined maturity exposure ({format_inr(total_exp)}) exceeds ₹5,00,000 DICGC limit."
            )

    return {
        "deposits": enriched,
        "maturity_alerts": alerts,
        "dicgc_warnings": dicgc_warnings,
        "summary": {
            "total_deposits": len(enriched),
            "urgent_5_day_count": sum(1 for a in alerts if a["stage"] in ("URGENT_5_DAY", "MATURED")),
            "notice_1_month_count": sum(1 for a in alerts if a["stage"] == "NOTICE_1_MONTH"),
            "total_estimated_maturity_inr": round(total_estimated_value, 2),
        },
    }


def get_bank_name_map(db_path: Path = DB_PATH) -> dict[str, str]:
    return {r["bank_id"]: r["bank_name"] for r in get_all_rates(db_path=db_path)}
