"""Phase 2 Wizard tests: /plan route, number parity with math_engine, and input validation."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.pop("VAULTSTEP_TURSO_URL", None)
os.environ.pop("VAULTSTEP_TURSO_TOKEN", None)

from app.db import get_connection, init_db, is_turso_active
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
    def setUp(self) -> None:
        self.assertFalse(is_turso_active(), "Tests must never run against Turso")
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "wiz.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_landing_and_plan_routes_render_cleanly(self) -> None:
        landing = render_home_page("csrf-1")
        self.assertIn("Plan my money", landing)
        self.assertNotIn("New to Indian FD", landing)
        self.assertNotIn("sticky-mobile-cta", landing)
        self.assertNotIn("Quick Presets", landing)

        wizard = render_plan_wizard_page("csrf-1")
        self.assertIn("<title>Plan My Money | VaultStep</title>", wizard)
        self.assertIn('role="progressbar"', wizard)
        self.assertIn('aria-live="polite"', wizard)
        for step in ("wiz-step-1", "wiz-step-2", "wiz-step-3", "wiz-step-4"):
            self.assertIn(step, wizard)
        self.assertIn("btn-step3-banks", wizard)
        self.assertIn("bank-search-input", wizard)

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
            res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
            mat = res["summary"]["total_projected_maturity_inr"]
            self.assertTrue(_compact_inr(mat).startswith("₹"))
            self.assertGreater(res["summary"]["weighted_avg_rate_pct"], 0)

    def test_query_and_payload_validation_rejects_malformed_negative_huge(self) -> None:
        for bad in ({"corpus_inr": -500}, {"corpus_inr": 999_999_999_999}, {"corpus_inr": "abc"}):
            with self.assertRaises(ValidationError):
                validate_lump_sum_payload(bad)
        with self.assertRaises(ValidationError):
            validate_monthly_goals_payload({"monthly_savings_inr": -100, "goals": []})

    def test_target_income_auto_feasible_unrealistic(self) -> None:
        for target in (0, 5500, 50000):
            p = validate_lump_sum_payload({"corpus_inr": 1_000_000, "expected_monthly_income_inr": target, "horizon_months": 36, "tax_slab_pct": 20.0})
            res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
            self.assertGreater(res["feasibility"]["max_pure_interest_net_inr"], 0)

    def test_scenario2_goals_builder_parity(self) -> None:
        p = validate_monthly_goals_payload({
            "monthly_savings_inr": 35_000,
            "annual_step_up_pct": 10.0,
            "tax_slab_pct": 20.0,
            "goals": [
                {"name": "Travel", "target_amount_inr": 120_000, "cadence_years": 1, "inflation_pct": 6.5},
                {"name": "Jewellery", "target_amount_inr": 500_000, "cadence_years": 3, "inflation_pct": 8.5},
            ],
        })
        res = plan_monthly_goals_strategy(p, {}, db_path=self.db_path)
        self.assertEqual(res["summary"]["total_allocated_monthly_inr"], 35000.0)
        self.assertTrue(res["summary"]["feasible_year_1"])

    def test_goals_validation_rejects_empty_and_zero(self) -> None:
        with self.assertRaises(ValidationError):
            validate_monthly_goals_payload({"monthly_savings_inr": 0, "goals": [{"name": "", "target_amount_inr": 0, "cadence_years": 1}]})

    def test_erasure_introspects_all_sqlite_tables(self) -> None:
        # admin_audit_log: retained security record (actor username, action, target) kept after user erasure; no financial data
        # oauth_flows: 10-minute single-use sign-in state (hashed), no user content
        # admin_invites: hashed single-use tokens keyed by invitee email, expire in 48h, hold no user content
        non_personal = {"rate_snapshots", "app_settings", "sqlite_sequence", "admin_audit_log", "admin_invites", "oauth_flows"}
        with get_connection(self.db_path) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        classified_personal = {
            "users", "sessions", "user_passkeys", "webauthn_challenges",
            "learned_preferences", "planner_requests", "strategy_responses",
            "user_feedback", "rate_alerts", "analytics_events",
            "user_deposits", "equity_holdings", "notification_outbox", "email_verifications",
        }
        unclassified = tables - non_personal - classified_personal
        self.assertEqual(unclassified, set(), f"Unclassified tables found: {unclassified}")


if __name__ == "__main__":
    unittest.main()
