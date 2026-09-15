"""Comprehensive test suite for the Shariah-Compliant Credit Score engine and routes."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

TEST_DATABASE = Path(tempfile.gettempdir()) / "smart_wealth_shariah_test.db"
if TEST_DATABASE.exists():
    TEST_DATABASE.unlink()
os.environ["SMART_WEALTH_DATABASE"] = str(TEST_DATABASE)
os.environ["SECRET_KEY"] = "test-secret-key-shariah"

from app import app
from database import get_connection, init_db
from shariah_score import (
    compute_shariah_credit_score,
    evaluate_financial_discipline,
    evaluate_income_stability,
    evaluate_payment_regularity,
    get_score_grade,
    get_scoring_weights,
    screen_halal_spending,
)


class ShariahScoreEngineTestCase(unittest.TestCase):
    """Unit tests for pure-Python Shariah credit scoring algorithms."""

    def test_perfect_prime_profile_achieves_top_grade(self):
        """A user with steady salary, recurring SADAD payments, active savings, and zero haram txs."""
        transactions = [
            {"id": 1, "description": "إيداع راتب شهري (Salary)", "amount": 18000.0, "type": "income", "category": "Income", "transaction_date": "2026-01-27"},
            {"id": 2, "description": "إيداع راتب شهري (Salary)", "amount": 18000.0, "type": "income", "category": "Income", "transaction_date": "2026-02-27"},
            {"id": 3, "description": "إيداع راتب شهري (Salary)", "amount": 18000.0, "type": "income", "category": "Income", "transaction_date": "2026-03-27"},
            {"id": 4, "description": "فاتورة سداد اتصالات STC", "amount": -350.0, "type": "expense", "category": "Bills & Utilities", "transaction_date": "2026-01-28"},
            {"id": 5, "description": "فاتورة سداد الكهرباء السعودية", "amount": -280.0, "type": "expense", "category": "Bills & Utilities", "transaction_date": "2026-02-28"},
            {"id": 6, "description": "فاتورة سداد المياه الوطنية", "amount": -95.0, "type": "expense", "category": "Bills & Utilities", "transaction_date": "2026-03-28"},
            {"id": 7, "description": "أسواق التميمي تموينات", "amount": -650.0, "type": "expense", "category": "Food & Coffee", "transaction_date": "2026-02-14"},
            {"id": 8, "description": "قسط تابي بدون فوائد (Tabby)", "amount": -250.0, "type": "expense", "category": "Other", "transaction_date": "2026-02-20"},
        ]
        goals = [
            {"id": 1, "name": "صندوق الطوارئ", "target_amount": 30000.0, "current_amount": 12000.0},
        ]
        contributions = [
            {"id": 1, "goal_id": 1, "amount": 2000.0, "contributed_on": "2026-01-28"},
            {"id": 2, "goal_id": 1, "amount": 2000.0, "contributed_on": "2026-02-28"},
            {"id": 3, "goal_id": 1, "amount": 2000.0, "contributed_on": "2026-03-28"},
        ]

        result = compute_shariah_credit_score(
            transactions=transactions,
            savings_goals=goals,
            contributions=contributions,
        )

        self.assertGreaterEqual(result["overall_score"], 90.0)
        self.assertEqual(result["grade"], "A+")
        self.assertEqual(result["sub_scores"]["halal"], 100.0)
        self.assertGreaterEqual(result["sub_scores"]["payment"], 85.0)
        self.assertGreaterEqual(result["sub_scores"]["income"], 90.0)
        self.assertGreaterEqual(result["sub_scores"]["discipline"], 90.0)
        self.assertFalse(result["is_insufficient_data"])

    def test_haram_spending_penalizes_score_sharply(self):
        """Transactions containing gambling, liquor, or riba drop the Halal score drastically."""
        transactions = [
            {"id": 1, "description": "Salary Deposit", "amount": 10000.0, "type": "income", "transaction_date": "2026-01-27"},
            {"id": 2, "description": "Online Betting Casino Platform", "amount": -1200.0, "type": "expense", "transaction_date": "2026-01-29"},
            {"id": 3, "description": "Duty Free Liquor Alcohol Store", "amount": -650.0, "type": "expense", "transaction_date": "2026-02-10"},
            {"id": 4, "description": "Overdue Interest Penalty Charge (Riba)", "amount": -180.0, "type": "expense", "transaction_date": "2026-02-15"},
        ]

        screen_res = screen_halal_spending(transactions)
        self.assertEqual(screen_res["flagged_count"], 3)
        self.assertLessEqual(screen_res["sub_score"], 25.0)
        self.assertEqual(screen_res["factors"][0]["impact"], "negative")

        full_score = compute_shariah_credit_score(transactions=transactions)
        self.assertLess(full_score["overall_score"], 60.0)
        self.assertIn(full_score["grade"], ("C", "D"))

    def test_income_stability_coefficient_of_variation(self):
        """Low CV indicates stable salary; high CV indicates high volatility."""
        steady_txs = [
            {"id": 1, "amount": 15000.0, "type": "income", "transaction_date": "2026-01-27"},
            {"id": 2, "amount": 15000.0, "type": "income", "transaction_date": "2026-02-27"},
            {"id": 3, "amount": 15000.0, "type": "income", "transaction_date": "2026-03-27"},
        ]
        steady_res = evaluate_income_stability(steady_txs)
        self.assertLessEqual(steady_res["cv"], 0.01)
        self.assertGreaterEqual(steady_res["sub_score"], 95.0)

        volatile_txs = [
            {"id": 1, "amount": 3000.0, "type": "income", "transaction_date": "2026-01-27"},
            {"id": 2, "amount": 18000.0, "type": "income", "transaction_date": "2026-02-15"},
            {"id": 3, "amount": 4000.0, "type": "income", "transaction_date": "2026-03-05"},
        ]
        volatile_res = evaluate_income_stability(volatile_txs)
        self.assertGreater(volatile_res["cv"], 0.5)
        self.assertLess(volatile_res["sub_score"], 65.0)

    def test_payment_regularity_detects_sadad_and_utilities(self):
        """SADAD bills across multiple months produce high coverage."""
        txs = [
            {"id": 1, "description": "فاتورة سداد STC", "amount": -300.0, "transaction_date": "2026-01-25"},
            {"id": 2, "description": "فاتورة سداد الكهرباء", "amount": -250.0, "transaction_date": "2026-02-25"},
            {"id": 3, "description": "فاتورة سداد المياه", "amount": -80.0, "transaction_date": "2026-03-25"},
        ]
        res = evaluate_payment_regularity(txs)
        self.assertGreaterEqual(res["coverage_ratio"], 90.0)
        self.assertGreaterEqual(res["sub_score"], 80.0)

    def test_insufficient_data_handling(self):
        """Profiles with fewer than 3 transactions return provisional status."""
        txs = [
            {"id": 1, "description": "Single Grocery Trip", "amount": -120.0, "type": "expense", "transaction_date": "2026-03-01"},
        ]
        res = compute_shariah_credit_score(transactions=txs)
        self.assertTrue(res["is_insufficient_data"])
        self.assertIn("overall_score", res)
        self.assertIn("grade", res)

    def test_custom_environment_weights_sum_to_100(self):
        """Scoring weights from env are normalized to sum to 100%."""
        os.environ["SHARIAH_WEIGHT_HALAL"] = "50"
        os.environ["SHARIAH_WEIGHT_PAYMENT"] = "20"
        os.environ["SHARIAH_WEIGHT_INCOME"] = "15"
        os.environ["SHARIAH_WEIGHT_DISCIPLINE"] = "15"

        weights = get_scoring_weights()
        self.assertAlmostEqual(sum(weights.values()), 100.0, places=1)
        self.assertEqual(weights["halal"], 50.0)

        # Restore default weights
        os.environ["SHARIAH_WEIGHT_HALAL"] = "35"
        os.environ["SHARIAH_WEIGHT_PAYMENT"] = "25"
        os.environ["SHARIAH_WEIGHT_INCOME"] = "20"
        os.environ["SHARIAH_WEIGHT_DISCIPLINE"] = "20"

    def test_grade_mapping_boundaries(self):
        """Check proper grade assignments across thresholds."""
        self.assertEqual(get_score_grade(95)["grade"], "A+")
        self.assertEqual(get_score_grade(82)["grade"], "A")
        self.assertEqual(get_score_grade(75)["grade"], "B")
        self.assertEqual(get_score_grade(64)["grade"], "C")
        self.assertEqual(get_score_grade(45)["grade"], "D")


class ShariahScoreRouteTestCase(unittest.TestCase):
    """Integration tests for the Flask /credit-score view and audit logging."""

    def setUp(self):
        init_db()
        with get_connection() as connection:
            connection.execute("DELETE FROM users")
        self.client = app.test_client()
        self.username = f"user_score_{abs(hash(self._testMethodName)) % 100_000}"

    def _csrf_token(self, path="/register"):
        self.client.get(path)
        with self.client.session_transaction() as session:
            return session["csrf_token"]

    def _register_and_login(self):
        token = self._csrf_token("/register")
        self.client.post(
            "/register",
            data={"username": self.username, "password": "secure-password", "csrf_token": token},
        )
        token = self._csrf_token("/login")
        self.client.post(
            "/login",
            data={"username": self.username, "password": "secure-password", "csrf_token": token},
        )

    def test_credit_score_route_requires_authentication(self):
        response = self.client.get("/credit-score")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_credit_score_route_renders_arabic_and_english_templates(self):
        self._register_and_login()

        # 1. Arabic template check (default)
        response_ar = self.client.get("/credit-score")
        self.assertEqual(response_ar.status_code, 200)
        content_ar = response_ar.data.decode("utf-8")
        self.assertIn("التقييم الائتماني الشرعي", content_ar)
        self.assertIn('dir="rtl"', content_ar)
        self.assertIn("ركائز التقييم الأربع", content_ar)
        self.assertIn("إخلاء مسؤولية", content_ar)

        # 2. Switch language to English and check English template
        token = self._csrf_token("/")
        self.client.post("/language/en", data={"csrf_token": token})

        response_en = self.client.get("/credit-score")
        self.assertEqual(response_en.status_code, 200)
        content_en = response_en.data.decode("utf-8")
        self.assertIn("Shariah Credit Score", content_en)
        self.assertIn('dir="ltr"', content_en)
        self.assertIn("The Four Scoring Pillars", content_en)
        self.assertIn("Disclaimer", content_en)

    def test_credit_score_access_creates_audit_log(self):
        self._register_and_login()
        self.client.get("/credit-score")

        with get_connection() as connection:
            log_row = connection.execute(
                "SELECT event_type FROM audit_logs WHERE event_type = 'credit_score_viewed'"
            ).fetchone()
            self.assertIsNotNone(log_row)
            self.assertEqual(log_row["event_type"], "credit_score_viewed")


if __name__ == "__main__":
    unittest.main()
