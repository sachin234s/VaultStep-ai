"""Tests for NLP goal parsing, feedback preference learning, and rate-change alerts."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.ai_layer import apply_feedback_learning, parse_natural_language_goal
from app.db import ensure_session, get_preferences, get_rate_alerts, init_db, save_rate_alert
from app.rates_policy import seed_rates_if_empty, simulate_rate_change


class TestFeedbackAndNLP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.sid = "22222222-2222-4222-8222-222222222222"
        init_db(self.db_path)
        seed_rates_if_empty(self.db_path)
        ensure_session(self.sid, self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_nl_parser_handles_both_modes(self) -> None:
        lump = parse_natural_language_goal("I have 10 lakh and need constant monthly income")
        self.assertEqual(lump["mode"], "lump_sum")
        self.assertEqual(lump["payload"]["corpus_inr"], 1_000_000.0)
        self.assertGreater(lump["payload"]["expected_monthly_income_inr"], 0.0)

        steady = parse_natural_language_goal("I have 10 lakh and need steady income in 3 years")
        self.assertEqual(steady["mode"], "lump_sum")
        self.assertEqual(steady["payload"]["corpus_inr"], 1_000_000.0)
        self.assertEqual(steady["payload"]["horizon_months"], 36)
        self.assertGreater(steady["payload"]["expected_monthly_income_inr"], 0.0)
        self.assertFalse(steady["payload"]["reinvest_interest"])

        goals = parse_natural_language_goal(
            "I can save 35000 per month with 10% increment to buy jewellery every 3 years worth 5 lakh and travel every 1 year budget 1.2 lakh"
        )
        self.assertEqual(goals["mode"], "monthly_goals")
        self.assertEqual(goals["payload"]["monthly_savings_inr"], 35_000.0)
        self.assertEqual(goals["payload"]["annual_step_up_pct"], 10.0)
        self.assertEqual(len(goals["payload"]["goals"]), 2)
        self.assertEqual(goals["payload"]["goals"][0]["cadence_years"], 3)
        self.assertEqual(goals["payload"]["goals"][0]["target_amount_inr"], 500_000.0)
        self.assertEqual(goals["payload"]["goals"][1]["cadence_years"], 1)
        self.assertEqual(goals["payload"]["goals"][1]["target_amount_inr"], 120_000.0)

        lump_goal = parse_natural_language_goal(
            "i have 10lakh and i need to make substantiave gain in 3 years to be able to buy jewellery and buy a car"
        )
        self.assertEqual(lump_goal["mode"], "lump_sum")
        self.assertEqual(lump_goal["payload"]["corpus_inr"], 1_000_000.0)
        self.assertEqual(lump_goal["payload"]["horizon_months"], 36)
        self.assertEqual(lump_goal["payload"]["expected_monthly_income_inr"], 0.0)
        self.assertIn("Jewellery", lump_goal["payload"]["goal_context"])
        self.assertIn("Car", lump_goal["payload"]["goal_context"])

    def test_feedback_learning_updates_bank_tier_and_liquidity(self) -> None:
        res = apply_feedback_learning(
            self.sid,
            rating="adjust",
            reason_tag="prefer_psu",
            comment="Avoid SFBs, keep it safe in PSU banks and higher liquidity",
            db_path=self.db_path,
        )
        prefs = get_preferences(self.sid, self.db_path)
        self.assertEqual(prefs["preferred_bank_tiers"], ["PSU", "PRIVATE"])
        self.assertGreater(prefs["liquidity_weight"], 0.5)
        self.assertGreater(len(res["learned_actions"]), 0)

    def test_rate_alert_triggers_on_rate_simulation(self) -> None:
        save_rate_alert(
            self.sid,
            bank_id="sbi",
            bank_name="State Bank of India (SBI)",
            direction="ABOVE_OR_EQUAL",
            target_rate=7.40,
            db_path=self.db_path,
        )
        sim = simulate_rate_change("sbi", 25, db_path=self.db_path)
        self.assertGreaterEqual(sim["new_peak_fd_rate"], 7.50)
        self.assertEqual(sim["alerts_triggered"], 1)

        alerts = get_rate_alerts(self.sid, db_path=self.db_path)
        self.assertEqual(alerts[0]["status"], "TRIGGERED")
        self.assertIn("7.50%", alerts[0]["triggered_message"])


if __name__ == "__main__":
    unittest.main()
