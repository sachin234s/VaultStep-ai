"""Deterministic Indian FD/RD math engine & multi-goal strategy solver."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from app.config import (
    DB_PATH,
    DICGC_INSURANCE_CAP_INR,
    TDS_THRESHOLD_REGULAR_INR,
    TDS_THRESHOLD_SENIOR_INR,
)
from app.i18n import build_action_guide, build_fd_execution_steps, build_rd_execution_steps
from app.rates_policy import get_best_rate_for_tenure, get_policy_summary


def format_inr(amount: float) -> str:
    """Format number in Indian Rupees with Lakh/Crore grouping."""
    negative = amount < 0
    val = round(abs(amount))
    s = str(val)
    if len(s) <= 3:
        formatted = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted = ",".join(reversed(groups)) + "," + last3
    return f"{'-' if negative else ''}₹{formatted}"


def fd_maturity_quarterly(principal: float, annual_rate_pct: float, months: int) -> float:
    """Standard Indian bank cumulative FD maturity (quarterly compounding)."""
    r = annual_rate_pct / 100.0
    years = months / 12.0
    return round(principal * ((1.0 + r / 4.0) ** (4.0 * years)), 2)


def fd_monthly_payout_gross(principal: float, annual_rate_pct: float) -> float:
    """Non-cumulative monthly interest payout equivalent to quarterly compounding."""
    r = annual_rate_pct / 100.0
    monthly_eff = (1.0 + r / 4.0) ** (1.0 / 3.0) - 1.0
    return round(principal * monthly_eff, 2)


def rd_maturity_quarterly(monthly_installment: float, annual_rate_pct: float, months: int) -> float:
    """Indian bank RD maturity with quarterly compounding applied per monthly installment."""
    r = annual_rate_pct / 100.0
    total = 0.0
    for remaining_months in range(1, months + 1):
        total += monthly_installment * ((1.0 + r / 4.0) ** (4.0 * remaining_months / 12.0))
    return round(total, 2)


def solve_required_monthly_rd(
    net_target_inr: float,
    annual_rate_pct: float,
    months: int,
    tax_slab_pct: int,
) -> dict[str, float]:
    """Binary-search exact monthly RD deposit needed so post-tax maturity meets net_target_inr."""
    tax_rate = tax_slab_pct / 100.0
    low, high = 100.0, max(1000.0, net_target_inr)
    for _ in range(50):
        mid = (low + high) / 2.0
        gross_mat = rd_maturity_quarterly(mid, annual_rate_pct, months)
        principal = mid * months
        interest = max(0.0, gross_mat - principal)
        net_mat = principal + interest * (1.0 - tax_rate)
        if net_mat < net_target_inr:
            low = mid
        else:
            high = mid
    monthly = round(high / 50.0) * 50.0  # clean ₹50 rounding step
    if monthly < high:
        monthly += 50.0
    gross_mat = rd_maturity_quarterly(monthly, annual_rate_pct, months)
    principal = monthly * months
    interest = round(max(0.0, gross_mat - principal), 2)
    tax = round(interest * tax_rate, 2)
    net_mat = round(principal + interest - tax, 2)
    return {
        "monthly_installment_inr": float(monthly),
        "total_principal_inr": float(principal),
        "gross_maturity_inr": gross_mat,
        "gross_interest_inr": interest,
        "estimated_tax_inr": tax,
        "net_maturity_inr": net_mat,
    }


def evaluate_dicgc_and_tds(
    instruments: list[dict[str, Any]],
    senior_citizen: bool,
) -> dict[str, Any]:
    """Aggregate exposure per bank against ₹5L DICGC limit and Section 194A TDS threshold."""
    per_bank_exposure: dict[str, dict[str, Any]] = {}
    tds_limit = TDS_THRESHOLD_SENIOR_INR if senior_citizen else TDS_THRESHOLD_REGULAR_INR

    for item in instruments:
        bank_id = item["bank_id"]
        entry = per_bank_exposure.setdefault(
            bank_id,
            {
                "bank_id": bank_id,
                "bank_name": item["bank_name"],
                "tier": item["tier"],
                "principal_inr": 0.0,
                "projected_total_inr": 0.0,
                "annual_interest_inr": 0.0,
            },
        )
        entry["principal_inr"] += float(item.get("principal_or_annual_outlay_inr", 0.0))
        entry["projected_total_inr"] += float(item.get("projected_maturity_inr", 0.0))
        entry["annual_interest_inr"] += float(item.get("annual_interest_inr", 0.0))

    bank_checks = []
    dicgc_warnings = []
    tds_warnings = []
    for entry in per_bank_exposure.values():
        dicgc_safe = entry["projected_total_inr"] <= DICGC_INSURANCE_CAP_INR
        tds_triggered = entry["annual_interest_inr"] > tds_limit
        if not dicgc_safe:
            dicgc_warnings.append(
                f"{entry['bank_name']} projected exposure ({format_inr(entry['projected_total_inr'])}) "
                f"exceeds ₹5,00,000 DICGC insurance cap per bank."
            )
        if tds_triggered:
            tds_warnings.append(
                f"{entry['bank_name']} estimated annual interest ({format_inr(entry['annual_interest_inr'])}) "
                f"crosses ₹{tds_limit:,.0f} Section 194A TDS threshold (10% TDS with PAN; Form 15G/15H if eligible)."
            )
        bank_checks.append(
            {
                **entry,
                "dicgc_insured": dicgc_safe,
                "tds_applicable": tds_triggered,
            }
        )

    return {
        "bank_checks": bank_checks,
        "dicgc_all_safe": len(dicgc_warnings) == 0,
        "dicgc_warnings": dicgc_warnings,
        "tds_warnings": tds_warnings,
    }


def _prioritize_tiers(allowed_tiers: list[str], prefs: dict[str, Any]) -> list[str]:
    pref_tiers = prefs.get("preferred_bank_tiers") or allowed_tiers
    overlap = [t for t in allowed_tiers if t in pref_tiers]
    return overlap if overlap else allowed_tiers


def plan_lump_sum_strategy(
    payload: dict[str, Any],
    prefs: dict[str, Any],
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Mode A: Allocate lump sum across monthly-income FD, staggered ladder FDs, and optional sweep RD."""
    corpus = float(payload["corpus_inr"])
    expected_monthly = float(payload["expected_monthly_income_inr"])
    horizon_months = int(payload["horizon_months"])
    tax_slab = int(payload["tax_slab_pct"])
    senior = bool(payload["senior_citizen"])
    reinvest = bool(payload["reinvest_interest"])
    policy_stance = payload["policy_stance"]
    selected_banks = payload.get("selected_banks") or None
    lang = payload.get("lang", "en")
    tiers = _prioritize_tiers(payload["allowed_bank_tiers"], prefs)
    safety_first = bool(prefs.get("safety_first", True))
    liquidity_weight = float(prefs.get("liquidity_weight", 0.5))
    tds_limit_fmt = format_inr(TDS_THRESHOLD_SENIOR_INR if senior else TDS_THRESHOLD_REGULAR_INR)

    tax_factor = 1.0 - (tax_slab / 100.0)
    policy_summary = get_policy_summary(policy_stance, senior)

    # Determine core vs ladder tenure based on RBI policy & user liquidity preference
    if policy_stance == "RATE_CUT_EXPECTED":
        core_tenure = max(36, min(60, horizon_months))
        ladder_tenures = [12, 24]
    elif policy_stance == "RATE_HIKE_EXPECTED":
        core_tenure = min(15, horizon_months)
        ladder_tenures = [6, 12]
    else:
        core_tenure = min(36, max(18, horizon_months))
        ladder_tenures = [12, 18]

    best_overall = get_best_rate_for_tenure(
        core_tenure, "FD", tiers, senior, selected_banks=selected_banks, db_path=db_path
    )
    if expected_monthly > 0:
        net_per_rupee = (fd_monthly_payout_gross(1000.0, best_overall["applied_rate"]) / 1000.0) * tax_factor
        needed_share = (expected_monthly / max(1e-9, net_per_rupee)) / corpus
        max_core = 0.85 if liquidity_weight >= 0.7 else 0.92
        core_share = min(max_core, max(0.55, round(needed_share, 2)))
    elif liquidity_weight >= 0.7:
        core_share = 0.40
    else:
        core_share = 0.50

    core_amount = round(corpus * core_share, 2)
    ladder_total = round(corpus - core_amount, 2)

    # Split core across banks to respect DICGC ₹5L cap when safety_first is active
    max_per_bank = 450_000.0 if safety_first else corpus  # leave headroom for accrued interest
    instruments: list[dict[str, Any]] = []
    used_banks: set[str] = set()

    remaining_core = core_amount
    core_idx = 1
    while remaining_core > 0:
        tranche = min(remaining_core, max_per_bank) if remaining_core > max_per_bank else remaining_core
        bank_pick = get_best_rate_for_tenure(
            core_tenure, "FD", tiers, senior, exclude_banks=used_banks, selected_banks=selected_banks, db_path=db_path
        )
        used_banks.add(bank_pick["bank_id"])
        gross_monthly = fd_monthly_payout_gross(tranche, bank_pick["applied_rate"]) if expected_monthly > 0 else 0.0
        net_monthly = round(gross_monthly * tax_factor, 2)
        if expected_monthly > 0:
            maturity_val = tranche
            annual_int = round(gross_monthly * 12.0, 2)
            payout_mode = "Monthly Non-Cumulative Income"
        else:
            maturity_val = fd_maturity_quarterly(tranche, bank_pick["applied_rate"], bank_pick["tenure_months"])
            annual_int = round((maturity_val - tranche) / (bank_pick["tenure_months"] / 12.0), 2)
            payout_mode = "Cumulative (Quarterly Compounding)"

        instruments.append(
            {
                "slot": f"Core FD #{core_idx}",
                "instrument_type": "FD",
                "payout_mode": payout_mode,
                "bank_id": bank_pick["bank_id"],
                "bank_name": bank_pick["bank_name"],
                "tier": bank_pick["tier"],
                "tenure_label": bank_pick["tenure_label"],
                "tenure_months": bank_pick["tenure_months"],
                "rate_pct": bank_pick["applied_rate"],
                "principal_inr": tranche,
                "principal_or_annual_outlay_inr": tranche,
                "monthly_gross_income_inr": gross_monthly,
                "monthly_net_income_inr": net_monthly,
                "projected_maturity_inr": maturity_val,
                "annual_interest_inr": annual_int,
                "execution_steps": build_fd_execution_steps(
                    lang=lang,
                    bank_name=bank_pick["bank_name"],
                    principal_fmt=format_inr(tranche),
                    tenure_label=bank_pick["tenure_label"],
                    rate_pct=bank_pick["applied_rate"],
                    monthly_net_fmt=format_inr(net_monthly),
                    maturity_fmt=format_inr(maturity_val),
                    is_monthly_payout=(expected_monthly > 0),
                    senior=senior,
                    tds_limit_fmt=tds_limit_fmt,
                ),
            }
        )
        remaining_core = round(remaining_core - tranche, 2)
        core_idx += 1

    # Allocate remaining corpus into staggered liquidity ladder FDs
    if ladder_total > 0:
        per_rung = round(ladder_total / len(ladder_tenures), 2)
        for idx, t_months in enumerate(ladder_tenures):
            amount = per_rung if idx < len(ladder_tenures) - 1 else round(ladder_total - per_rung * idx, 2)
            if amount <= 0:
                continue
            bank_pick = get_best_rate_for_tenure(
                t_months, "FD", tiers, senior, exclude_banks=used_banks, selected_banks=selected_banks, db_path=db_path
            )
            used_banks.add(bank_pick["bank_id"])
            maturity_val = fd_maturity_quarterly(amount, bank_pick["applied_rate"], bank_pick["tenure_months"])
            annual_int = round((maturity_val - amount) / (bank_pick["tenure_months"] / 12.0), 2)
            instruments.append(
                {
                    "slot": f"Liquidity Ladder FD #{idx + 1}",
                    "instrument_type": "FD",
                    "payout_mode": "Cumulative (Staggered Liquidity)",
                    "bank_id": bank_pick["bank_id"],
                    "bank_name": bank_pick["bank_name"],
                    "tier": bank_pick["tier"],
                    "tenure_label": bank_pick["tenure_label"],
                    "tenure_months": bank_pick["tenure_months"],
                    "rate_pct": bank_pick["applied_rate"],
                    "principal_inr": amount,
                    "principal_or_annual_outlay_inr": amount,
                    "monthly_gross_income_inr": 0.0,
                    "monthly_net_income_inr": 0.0,
                    "projected_maturity_inr": maturity_val,
                    "annual_interest_inr": annual_int,
                    "execution_steps": build_fd_execution_steps(
                        lang=lang,
                        bank_name=bank_pick["bank_name"],
                        principal_fmt=format_inr(amount),
                        tenure_label=bank_pick["tenure_label"],
                        rate_pct=bank_pick["applied_rate"],
                        monthly_net_fmt="₹0",
                        maturity_fmt=format_inr(maturity_val),
                        is_monthly_payout=False,
                        senior=senior,
                        tds_limit_fmt=tds_limit_fmt,
                    ),
                }
            )

    total_monthly_gross = round(sum(i["monthly_gross_income_inr"] for i in instruments), 2)
    total_monthly_net = round(sum(i["monthly_net_income_inr"] for i in instruments), 2)

    # Optional Interest-to-RD Sweep recommendation when user wants compounding or partial reinvestment
    rd_sweep = None
    if total_monthly_net >= 1000 and (reinvest or expected_monthly == 0 or total_monthly_net > expected_monthly):
        sweep_amount = (
            round(total_monthly_net - expected_monthly, 2)
            if (expected_monthly > 0 and total_monthly_net > expected_monthly)
            else round(total_monthly_net * 0.5, 2)
        )
        if sweep_amount >= 500:
            rd_pick = get_best_rate_for_tenure(12, "RD", tiers, senior, selected_banks=selected_banks, db_path=db_path)
            rd_mat = rd_maturity_quarterly(sweep_amount, rd_pick["applied_rate"], 12)
            rd_int = round(rd_mat - sweep_amount * 12, 2)
            rd_net = round(sweep_amount * 12 + rd_int * tax_factor, 2)
            rd_sweep = {
                "slot": "Interest-Sweep Recurring Deposit",
                "instrument_type": "RD",
                "bank_id": rd_pick["bank_id"],
                "bank_name": rd_pick["bank_name"],
                "tier": rd_pick["tier"],
                "tenure_months": 12,
                "rate_pct": rd_pick["applied_rate"],
                "monthly_installment_inr": sweep_amount,
                "projected_maturity_inr": rd_mat,
                "net_maturity_inr": rd_net,
            }

    # Check maximum pure-interest monthly yield across entire corpus
    best_overall = get_best_rate_for_tenure(
        core_tenure, "FD", tiers, senior, selected_banks=selected_banks, db_path=db_path
    )
    max_possible_gross = fd_monthly_payout_gross(corpus, best_overall["applied_rate"])
    max_possible_net = round(max_possible_gross * tax_factor, 2)

    feasibility = {
        "requested_monthly_inr": expected_monthly,
        "strategy_monthly_gross_inr": total_monthly_gross,
        "strategy_monthly_net_inr": total_monthly_net,
        "max_pure_interest_net_inr": max_possible_net,
        "feasible_without_principal_drawdown": expected_monthly <= max_possible_net,
        "message": (
            f"Your strategy generates {format_inr(total_monthly_net)}/mo post-tax while keeping "
            f"{format_inr(ladder_total)} compounding in staggered FDs."
            if expected_monthly <= max_possible_net
            else (
                f"Yield Ceiling Alert: Even putting 100% of {format_inr(corpus)} at {best_overall['applied_rate']:.2f}% "
                f"yields max {format_inr(max_possible_net)}/mo post-tax without touching principal. "
                f"To hit {format_inr(expected_monthly)}/mo, combine {format_inr(max_possible_net)}/mo interest "
                f"with {format_inr(expected_monthly - max_possible_net)}/mo from maturing ladder FDs."
            )
        ),
    }

    weighted_rate = round(
        sum(i["principal_inr"] * i["rate_pct"] for i in instruments) / corpus, 2
    )
    total_projected_maturity = round(sum(i["projected_maturity_inr"] for i in instruments), 2)
    guardrails = evaluate_dicgc_and_tds(instruments, senior)

    result = {
        "mode": "lump_sum",
        "lang": lang,
        "selected_banks": selected_banks or [],
        "summary": {
            "corpus_inr": corpus,
            "weighted_avg_rate_pct": weighted_rate,
            "monthly_net_income_inr": total_monthly_net,
            "monthly_gross_income_inr": total_monthly_gross,
            "total_projected_maturity_inr": total_projected_maturity,
            "tax_slab_pct": tax_slab,
            "senior_citizen": senior,
        },
        "feasibility": feasibility,
        "instruments": instruments,
        "rd_sweep": rd_sweep,
        "policy": policy_summary,
        "guardrails": guardrails,
    }
    result["action_guide"] = build_action_guide(result, lang, format_inr)
    return result


def plan_monthly_goals_strategy(
    payload: dict[str, Any],
    prefs: dict[str, Any],
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    """Mode B: Monthly savings + annual step-up allocated across multi-cadence recurring goals."""
    monthly_savings = float(payload["monthly_savings_inr"])
    step_up_pct = float(payload["annual_step_up_pct"])
    tax_slab = int(payload["tax_slab_pct"])
    senior = bool(payload["senior_citizen"])
    adjust_inflation = bool(payload["adjust_inflation"])
    policy_stance = payload["policy_stance"]
    selected_banks = payload.get("selected_banks") or None
    lang = payload.get("lang", "en")
    tiers = _prioritize_tiers(payload["allowed_bank_tiers"], prefs)
    split_pref = bool(prefs.get("split_rd_preference", True))
    policy_summary = get_policy_summary(policy_stance, senior)
    tax_factor = 1.0 - (tax_slab / 100.0)

    allocations: list[dict[str, Any]] = []
    guardrail_instruments: list[dict[str, Any]] = []
    used_banks: set[str] = set()

    for idx, goal in enumerate(payload["goals"]):
        cadence_years = int(goal["cadence_years"])
        months = cadence_years * 12
        base_target = float(goal["target_amount_inr"])
        inf_pct = float(goal["inflation_pct"])
        adjusted_target = (
            round(base_target * ((1.0 + inf_pct / 100.0) ** cadence_years), 2)
            if adjust_inflation
            else base_target
        )

        # Policy-aware tenure choice: if rate-hike expected and goal > 1Y, still allow rolling 1Y RD option note
        bank_pick = get_best_rate_for_tenure(
            months, "RD", tiers, senior, exclude_banks=used_banks, selected_banks=selected_banks, db_path=db_path
        )
        used_banks.add(bank_pick["bank_id"])

        solved = solve_required_monthly_rd(adjusted_target, bank_pick["applied_rate"], months, tax_slab)
        m_installment = solved["monthly_installment_inr"]

        # Liquidity trick: split large RDs (>= ₹10,000/mo) into 2 parallel RDs
        split_buckets = (
            [round(m_installment * 0.6 / 50.0) * 50.0, round(m_installment - round(m_installment * 0.6 / 50.0) * 50.0, 2)]
            if (split_pref and m_installment >= 10_000.0)
            else [m_installment]
        )

        allocations.append(
            {
                "goal_name": goal["name"],
                "cadence_years": cadence_years,
                "cadence_months": months,
                "today_target_inr": base_target,
                "inflation_pct": inf_pct,
                "future_target_inr": adjusted_target,
                "bank_id": bank_pick["bank_id"],
                "bank_name": bank_pick["bank_name"],
                "tier": bank_pick["tier"],
                "rd_rate_pct": bank_pick["applied_rate"],
                "monthly_rd_required_inr": m_installment,
                "split_rd_amounts_inr": split_buckets,
                "projected_gross_maturity_inr": solved["gross_maturity_inr"],
                "projected_net_maturity_inr": solved["net_maturity_inr"],
                "estimated_tax_inr": solved["estimated_tax_inr"],
                "liquidity_tip": (
                    f"Split into 2 RDs ({format_inr(split_buckets[0])} + {format_inr(split_buckets[1])}) "
                    "so an emergency only breaks one RD."
                    if len(split_buckets) == 2
                    else "Single dedicated goal RD."
                ),
                "execution_steps": build_rd_execution_steps(
                    lang=lang,
                    goal_name=goal["name"],
                    bank_name=bank_pick["bank_name"],
                    monthly_fmt=format_inr(m_installment),
                    split_fmt_list=[format_inr(x) for x in split_buckets],
                    cadence_months=months,
                    rate_pct=bank_pick["applied_rate"],
                    future_target_fmt=format_inr(adjusted_target),
                    net_maturity_fmt=format_inr(solved["net_maturity_inr"]),
                ),
            }
        )

        guardrail_instruments.append(
            {
                "bank_id": bank_pick["bank_id"],
                "bank_name": bank_pick["bank_name"],
                "tier": bank_pick["tier"],
                "principal_or_annual_outlay_inr": m_installment * 12,
                "projected_maturity_inr": solved["gross_maturity_inr"],
                "annual_interest_inr": round(
                    (solved["gross_maturity_inr"] - solved["total_principal_inr"]) / cadence_years, 2
                ),
            }
        )

    total_required_monthly = round(sum(a["monthly_rd_required_inr"] for a in allocations), 2)
    feasible_year_1 = total_required_monthly <= monthly_savings
    shortfall_year_1 = round(max(0.0, total_required_monthly - monthly_savings), 2)

    # 5-Year Increment Cashflow Projection
    yearly_projection = []
    cumulative_wealth_fd = 0.0
    surplus_bank = get_best_rate_for_tenure(
        12, "RD", tiers, senior, selected_banks=selected_banks, db_path=db_path
    )
    for year in range(1, 6):
        capacity = round(monthly_savings * ((1.0 + step_up_pct / 100.0) ** (year - 1)), 2)
        surplus = round(capacity - total_required_monthly, 2)
        if surplus > 0:
            surplus_rd = rd_maturity_quarterly(surplus, surplus_bank["applied_rate"], 12)
            surplus_int = max(0.0, surplus_rd - surplus * 12)
            cumulative_wealth_fd = round(
                cumulative_wealth_fd * (1.0 + (surplus_bank["applied_rate"] / 100.0) * tax_factor)
                + surplus * 12
                + surplus_int * tax_factor,
                2,
            )
        due_goals = [a["goal_name"] for a in allocations if year % a["cadence_years"] == 0]
        yearly_projection.append(
            {
                "year": year,
                "monthly_savings_capacity_inr": capacity,
                "goal_rd_commitment_inr": total_required_monthly,
                "monthly_surplus_or_deficit_inr": surplus,
                "goals_maturing": due_goals,
                "cumulative_surplus_corpus_inr": cumulative_wealth_fd,
            }
        )

    rescue_options: list[str] = []
    if not feasible_year_1:
        rescue_options.append(
            f"Year-1 Shortfall is {format_inr(shortfall_year_1)}/mo. With your {step_up_pct:.0f}% annual increment, "
            "your savings capacity crosses this commitment automatically in "
            + next(
                (f"Year {y['year']} ({format_inr(y['monthly_savings_capacity_inr'])}/mo)"
                 for y in yearly_projection if y["monthly_surplus_or_deficit_inr"] >= 0),
                "later years (consider increasing step-up %)",
            )
            + "."
        )
        # Find longest-cadence goal to suggest extending by +1 year
        longest = max(allocations, key=lambda x: x["cadence_years"])
        rescue_options.append(
            f"Extending '{longest['goal_name']}' cadence from {longest['cadence_years']}Y to "
            f"{longest['cadence_years'] + 1}Y lowers immediate monthly RD pressure."
        )

    guardrail_instruments_surplus: dict[str, Any] | None = None
    year1_surplus = round(max(0.0, monthly_savings - total_required_monthly), 2)
    surplus_allocation: dict[str, Any] | None = None
    if year1_surplus > 0:
        s_gross = rd_maturity_quarterly(year1_surplus, surplus_bank["applied_rate"], 12)
        s_principal = year1_surplus * 12
        s_int = round(max(0.0, s_gross - s_principal), 2)
        s_net = round(s_principal + s_int * tax_factor, 2)
        surplus_allocation = {
            "goal_name": "Surplus Wealth & Emergency Buffer RD",
            "cadence_years": 1,
            "cadence_months": 12,
            "today_target_inr": s_net,
            "future_target_inr": s_net,
            "bank_id": surplus_bank["bank_id"],
            "bank_name": surplus_bank["bank_name"],
            "tier": surplus_bank["tier"],
            "rd_rate_pct": surplus_bank["applied_rate"],
            "monthly_rd_required_inr": year1_surplus,
            "split_rd_amounts_inr": [year1_surplus],
            "projected_gross_maturity_inr": s_gross,
            "projected_net_maturity_inr": s_net,
            "liquidity_tip": "1-year rolling wealth & emergency sweep using remaining monthly budget.",
            "execution_steps": build_rd_execution_steps(
                lang=lang,
                goal_name="Surplus Wealth & Emergency Buffer",
                bank_name=surplus_bank["bank_name"],
                monthly_fmt=format_inr(year1_surplus),
                split_fmt_list=[format_inr(year1_surplus)],
                cadence_months=12,
                rate_pct=surplus_bank["applied_rate"],
                future_target_fmt=format_inr(s_net),
                net_maturity_fmt=format_inr(s_net),
            ),
        }
        guardrail_instruments.append(
            {
                "bank_id": surplus_bank["bank_id"],
                "bank_name": surplus_bank["bank_name"],
                "tier": surplus_bank["tier"],
                "principal_or_annual_outlay_inr": s_principal,
                "projected_maturity_inr": s_gross,
                "annual_interest_inr": s_int,
            }
        )

    guardrails = evaluate_dicgc_and_tds(guardrail_instruments, senior)

    result = {
        "mode": "monthly_goals",
        "lang": lang,
        "selected_banks": selected_banks or [],
        "summary": {
            "year1_monthly_savings_inr": monthly_savings,
            "annual_step_up_pct": step_up_pct,
            "total_monthly_goal_rd_inr": total_required_monthly,
            "year1_surplus_inr": year1_surplus,
            "total_allocated_monthly_inr": round(total_required_monthly + year1_surplus, 2),
            "year1_shortfall_inr": shortfall_year_1,
            "feasible_year_1": feasible_year_1,
            "projected_5yr_surplus_corpus_inr": cumulative_wealth_fd,
            "tax_slab_pct": tax_slab,
            "senior_citizen": senior,
        },
        "goal_allocations": allocations,
        "surplus_allocation": surplus_allocation,
        "yearly_projection": yearly_projection,
        "rescue_options": rescue_options,
        "surplus_sweep_bank": {
            "bank_name": surplus_bank["bank_name"],
            "tier": surplus_bank["tier"],
            "rd_rate_pct": surplus_bank["applied_rate"],
        },
        "policy": policy_summary,
        "guardrails": guardrails,
    }
    result["action_guide"] = build_action_guide(result, lang, format_inr)
    return result
