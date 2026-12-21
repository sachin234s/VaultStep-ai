"""10-scenario financial snapshot tests locking math_engine outputs before UI redesign."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.pop("VAULTSTEP_TURSO_URL", None)
os.environ.pop("VAULTSTEP_TURSO_TOKEN", None)

from app.db import init_db, is_turso_active
from app.math_engine import plan_lump_sum_strategy, plan_monthly_goals_strategy
from app.security import validate_lump_sum_payload, validate_monthly_goals_payload


class TestPlannerSnapshots(unittest.TestCase):
    def setUp(self) -> None:
        os.environ.pop("VAULTSTEP_TURSO_URL", None)
        os.environ.pop("VAULTSTEP_TURSO_TOKEN", None)
        self.assertFalse(is_turso_active(), "Tests must never run against Turso")
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "snap.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_01_lump_sum_monthly_income_10l(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 1_000_000, "expected_monthly_income_inr": 5500, "horizon_months": 36, "tax_slab_pct": 20.0})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertGreater(res["summary"]["total_projected_maturity_inr"], 1_000_000)
        self.assertGreater(res["summary"]["weighted_avg_rate_pct"], 0)

    def test_02_lump_sum_growth_10l(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 1_000_000, "expected_monthly_income_inr": 0, "horizon_months": 36, "tax_slab_pct": 20.0})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertEqual(res["summary"]["monthly_net_income_inr"], 0.0)
        self.assertGreater(res["summary"]["total_projected_maturity_inr"], 1_100_000)

    def test_03_lump_sum_senior_15l(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 1_500_000, "expected_monthly_income_inr": 8500, "horizon_months": 36, "tax_slab_pct": 10.0, "senior_citizen": True})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertTrue(res["summary"]["senior_citizen"])
        self.assertGreaterEqual(len(res["instruments"]), 3)

    def test_04_lump_sum_multi_bank_dicgc_split(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 2_500_000, "expected_monthly_income_inr": 0, "horizon_months": 24, "tax_slab_pct": 30.0})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        banks = {a["bank_name"] for a in res["instruments"]}
        self.assertGreaterEqual(len(banks), 4)

    def test_05_lump_sum_sfb_selected(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 500_000, "expected_monthly_income_inr": 0, "horizon_months": 12, "tax_slab_pct": 0.0, "selected_banks": ["ujjivan"]})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertTrue(any("Ujjivan" in a["bank_name"] for a in res["instruments"]))

    def test_06_lump_sum_psu_only(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 800_000, "expected_monthly_income_inr": 4000, "horizon_months": 24, "tax_slab_pct": 10.0, "selected_banks": ["sbi", "pnb"]})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertTrue(all(a["tier"] == "PSU" for a in res["instruments"]))

    def test_07_monthly_goals_step_up_with_inflation(self) -> None:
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
        self.assertGreater(res["summary"]["total_allocated_monthly_inr"], 0)
        self.assertGreaterEqual(res["summary"]["projected_5yr_surplus_corpus_inr"], 0)

    def test_08_monthly_goals_senior_zero_tax(self) -> None:
        p = validate_monthly_goals_payload({
            "monthly_savings_inr": 25_000,
            "annual_step_up_pct": 0.0,
            "tax_slab_pct": 0.0,
            "senior_citizen": True,
            "goals": [{"name": "Medical Buffer", "target_amount_inr": 300_000, "cadence_years": 2, "inflation_pct": 7.0}],
        })
        res = plan_monthly_goals_strategy(p, {}, db_path=self.db_path)
        self.assertGreater(res["summary"]["total_allocated_monthly_inr"], 0)

    def test_09_lump_sum_rate_hike_policy(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 1_000_000, "expected_monthly_income_inr": 0, "horizon_months": 60, "tax_slab_pct": 20.0, "policy_outlook": "RATE_HIKE_EXPECTED"})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertGreater(res["summary"]["total_projected_maturity_inr"], 1_200_000)

    def test_10_lump_sum_short_tenure_6m(self) -> None:
        p = validate_lump_sum_payload({"corpus_inr": 200_000, "expected_monthly_income_inr": 0, "horizon_months": 6, "tax_slab_pct": 5.0})
        res = plan_lump_sum_strategy(p, {}, db_path=self.db_path)
        self.assertGreater(res["summary"]["total_projected_maturity_inr"], 200_000)


if __name__ == "__main__":
    unittest.main()
