"""Unit tests for deterministic Indian FD/RD math and dual-mode strategy solvers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.db import ensure_session, init_db
from app.math_engine import (
    fd_maturity_quarterly,
    fd_monthly_payout_gross,
    format_inr,
    plan_lump_sum_strategy,
    plan_monthly_goals_strategy,
    rd_maturity_quarterly,
    solve_required_monthly_rd,
)
from app.rates_policy import seed_rates_if_empty


class TestMathEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        ensure_session("11111111-1111-4111-8111-111111111111", self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_format_inr_indian_grouping(self) -> None:
        self.assertEqual(format_inr(1_000_000), "₹10,00,000")
        self.assertEqual(format_inr(125_000), "₹1,25,000")
        self.assertEqual(format_inr(-5_500), "-₹5,500")

    def test_fd_and_rd_compounding(self) -> None:
        # ₹1,00,000 @ 8% quarterly for 1 year -> 100000 * (1.02)^4 = 108243.22
        self.assertAlmostEqual(fd_maturity_quarterly(100_000, 8.0, 12), 108_243.22, places=2)
        monthly = fd_monthly_payout_gross(100_000, 8.0)
        self.assertGreater(monthly, 650.0)
        self.assertLess(monthly, 680.0)

        # RD maturity must exceed total principal
        rd_mat = rd_maturity_quarterly(10_000, 7.5, 12)
        self.assertGreater(rd_mat, 120_000.0)

    def test_reverse_rd_solver_meets_post_tax_target(self) -> None:
        solved = solve_required_monthly_rd(500_000, 7.5, 36, tax_slab_pct=20)
        self.assertGreaterEqual(solved["net_maturity_inr"], 500_000.0)
        self.assertGreater(solved["monthly_installment_inr"], 10_000.0)

    def test_lump_sum_dicgc_split_and_yield_ceiling(self) -> None:
        prefs = {
            "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
            "liquidity_weight": 0.5,
            "safety_first": True,
            "split_rd_preference": True,
        }
        # Realistic monthly income expectation
        res_ok = plan_lump_sum_strategy(
            {
                "corpus_inr": 1_000_000,
                "expected_monthly_income_inr": 4_000,
                "horizon_months": 36,
                "tax_slab_pct": 20,
                "senior_citizen": False,
                "reinvest_interest": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "policy_stance": "RATE_CUT_EXPECTED",
            },
            prefs,
            db_path=self.db_path,
        )
        self.assertTrue(res_ok["feasibility"]["feasible_without_principal_drawdown"])
        self.assertTrue(res_ok["guardrails"]["dicgc_all_safe"])
        self.assertGreaterEqual(len(res_ok["instruments"]), 3)

        # Unrealistic expectation on ₹10L (₹18,000/mo pure interest)
        res_high = plan_lump_sum_strategy(
            {
                "corpus_inr": 1_000_000,
                "expected_monthly_income_inr": 18_000,
                "horizon_months": 36,
                "tax_slab_pct": 20,
                "senior_citizen": False,
                "reinvest_interest": False,
                "allowed_bank_tiers": ["PSU", "PRIVATE"],
                "policy_stance": "HOLD_NEUTRAL",
            },
            prefs,
            db_path=self.db_path,
        )
        self.assertFalse(res_high["feasibility"]["feasible_without_principal_drawdown"])
        self.assertIn("Yield Ceiling Alert", res_high["feasibility"]["message"])

    def test_monthly_goals_increment_and_shortfall_rescue(self) -> None:
        prefs = {
            "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
            "liquidity_weight": 0.5,
            "safety_first": True,
            "split_rd_preference": True,
        }
        # Feasible scenario: ₹40,000/mo + 10% step-up
        res = plan_monthly_goals_strategy(
            {
                "monthly_savings_inr": 40_000,
                "annual_step_up_pct": 10,
                "tax_slab_pct": 20,
                "senior_citizen": False,
                "adjust_inflation": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "policy_stance": "RATE_CUT_EXPECTED",
                "goals": [
                    {"name": "Travel", "target_amount_inr": 120_000, "cadence_years": 1, "inflation_pct": 6.5},
                    {"name": "Jewellery", "target_amount_inr": 500_000, "cadence_years": 3, "inflation_pct": 8.5},
                ],
            },
            prefs,
            db_path=self.db_path,
        )
        self.assertTrue(res["summary"]["feasible_year_1"])
        self.assertEqual(
            res["summary"]["total_allocated_monthly_inr"],
            res["summary"]["year1_monthly_savings_inr"],
        )
        self.assertIsNotNone(res["surplus_allocation"])
        self.assertEqual(
            res["summary"]["total_monthly_goal_rd_inr"] + res["surplus_allocation"]["monthly_rd_required_inr"],
            res["summary"]["year1_monthly_savings_inr"],
        )
        self.assertEqual(len(res["yearly_projection"]), 5)
        # Jewellery RD is >= 10k/mo so split-RD liquidity should apply
        jewellery = res["goal_allocations"][1]
        self.assertEqual(len(jewellery["split_rd_amounts_inr"]), 2)

        # Shortfall scenario: only ₹15,000/mo
        res_short = plan_monthly_goals_strategy(
            {
                "monthly_savings_inr": 15_000,
                "annual_step_up_pct": 15,
                "tax_slab_pct": 20,
                "senior_citizen": False,
                "adjust_inflation": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "policy_stance": "HOLD_NEUTRAL",
                "goals": [
                    {"name": "Travel", "target_amount_inr": 120_000, "cadence_years": 1, "inflation_pct": 6.5},
                    {"name": "Jewellery", "target_amount_inr": 500_000, "cadence_years": 3, "inflation_pct": 8.5},
                ],
            },
            prefs,
            db_path=self.db_path,
        )
        self.assertFalse(res_short["summary"]["feasible_year_1"])
        self.assertGreater(len(res_short["rescue_options"]), 0)

    def test_selected_banks_and_localized_execution_steps(self) -> None:
        prefs = {
            "preferred_bank_tiers": ["PSU", "PRIVATE", "SFB"],
            "liquidity_weight": 0.5,
            "safety_first": True,
            "split_rd_preference": True,
        }
        res_hi = plan_lump_sum_strategy(
            {
                "corpus_inr": 800_000,
                "expected_monthly_income_inr": 3_500,
                "horizon_months": 24,
                "tax_slab_pct": 10,
                "senior_citizen": False,
                "reinvest_interest": False,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "selected_banks": ["sbi", "hdfc"],
                "policy_stance": "HOLD_NEUTRAL",
                "lang": "hi",
            },
            prefs,
            db_path=self.db_path,
        )
        for inst in res_hi["instruments"]:
            self.assertIn(inst["bank_id"], ("sbi", "hdfc"))
            self.assertGreaterEqual(len(inst["execution_steps"]), 4)
        self.assertIn("चरण 1", res_hi["action_guide"]["steps"][0])

        res_kn = plan_monthly_goals_strategy(
            {
                "monthly_savings_inr": 30_000,
                "annual_step_up_pct": 10,
                "tax_slab_pct": 10,
                "senior_citizen": False,
                "adjust_inflation": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "selected_banks": ["icici"],
                "policy_stance": "RATE_CUT_EXPECTED",
                "lang": "kn",
                "goals": [
                    {"name": "Travel", "target_amount_inr": 100_000, "cadence_years": 1, "inflation_pct": 6.0}
                ],
            },
            prefs,
            db_path=self.db_path,
        )
        self.assertEqual(res_kn["goal_allocations"][0]["bank_id"], "icici")
        self.assertGreaterEqual(len(res_kn["goal_allocations"][0]["execution_steps"]), 4)
        self.assertIn("ಹಂತ 1", res_kn["action_guide"]["steps"][0])

        # Verify newly added banks (PNB, Canara, Axis, Kotak, Jana SFB, Suryoday SFB)
        from app.rates_policy import SUPPORTED_BANKS, get_all_rates
        self.assertEqual(len(SUPPORTED_BANKS), 12)
        self.assertEqual(len(get_all_rates(db_path=self.db_path)), 72)

        res_new_banks = plan_lump_sum_strategy(
            {
                "corpus_inr": 600_000,
                "expected_monthly_income_inr": 0,
                "horizon_months": 24,
                "tax_slab_pct": 10,
                "senior_citizen": False,
                "reinvest_interest": True,
                "allowed_bank_tiers": ["PSU", "PRIVATE", "SFB"],
                "selected_banks": ["pnb", "kotak", "suryoday"],
                "policy_stance": "HOLD_NEUTRAL",
                "lang": "en",
            },
            prefs,
            db_path=self.db_path,
        )
        for inst in res_new_banks["instruments"]:
            self.assertIn(inst["bank_id"], ("pnb", "kotak", "suryoday"))


if __name__ == "__main__":
    unittest.main()
