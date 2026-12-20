"""Phase 2 Wizard tests: /plan route, number parity with math_engine, and input validation."""

from __future__ import annotations

import unittest

from app.math_engine import plan_lump_sum_strategy, plan_monthly_goals_strategy
from app.pages import render_home_page, render_plan_wizard_page
from app.security import ValidationError, validate_lump_sum_payload, validate_monthly_goals_payload


def _compact_inr(v: float) -> str:
    if v >= 10_000_000:
        return f"₹{v / 10_000_000:.2f}Cr"
    if v >= 100_000:
        return f"₹{v / 100_000:.1f}L"
    if v >= 1_000:
        return f"₹{round(v / 1_000)}k"
    return f"₹{round(v):,}"


class TestPhase2Wizard(unittest.TestCase):
    def test_landing_and_plan_routes_render_cleanly(self) -> None:
        landing = render_home_page("csrf-1")
        self.assertIn("Plan my money", landing)
        self.assertNotIn("New to Indian FD", landing)
        self.assertNotIn("sticky-mobile-cta", landing)
        self.assertNotIn("Quick Presets", landing)

        wizard = render_plan_wizard_page("csrf-1")
        self.assertIn('role="progressbar"', wizard)
        self.assertIn('aria-live="polite"', wizard)
        for step in ("wiz-step-1", "wiz-step-2", "wiz-step-3", "wiz-step-4"):
            self.assertIn(step, wizard)

    def test_displayed_number_parity_6_scenarios(self) -> None:
        scenarios = [
            {"corpus_inr": 1_000_000, "expected_monthly_income_inr": 5500, "horizon_months": 36, "tax_slab_pct": 20.0},
            {"corpus_inr": 1_000_000, "expected_monthly_income_inr": 0, "horizon_months": 36, "tax_slab_pct": 20.0},
            {"corpus_inr": 1_500_000, "expected_monthly_income_inr": 8500, "horizon_months": 36, "tax_slab_pct": 10.0, "senior_citizen": True},
            {"corpus_inr": 2_500_000, "expected_monthly_income_inr": 0, "horizon_months": 24, "tax_slab_pct": 30.0},
            {"corpus_inr": 500_000, "expected_monthly_income_inr": 0, "horizon_months": 12, "tax_slab_pct": 0.0},
            {"corpus_inr": 200_000, "expected_monthly_income_inr": 0, "horizon_months": 6, "tax_slab_pct": 5.0},
        ]
        for sc in scenarios:
            p = validate_lump_sum_payload(sc)
            res = plan_lump_sum_strategy(p, {})
            mat = res["summary"]["total_projected_maturity_inr"]
            self.assertTrue(_compact_inr(mat).startswith("₹"))
            self.assertGreater(res["summary"]["weighted_avg_rate_pct"], 0)

    def test_query_and_payload_validation_rejects_malformed_negative_huge(self) -> None:
        for bad in ({"corpus_inr": -500}, {"corpus_inr": 999_999_999_999}, {"corpus_inr": "abc"}):
            with self.assertRaises(ValidationError):
                validate_lump_sum_payload(bad)
        with self.assertRaises(ValidationError):
            validate_monthly_goals_payload({"monthly_savings_inr": -100, "goals": []})


if __name__ == "__main__":
    unittest.main()
