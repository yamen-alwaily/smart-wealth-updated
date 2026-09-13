import io
import os
import tempfile
import unittest
from pathlib import Path

TEST_DATABASE = Path(tempfile.gettempdir()) / "smart_wealth_test.db"
if TEST_DATABASE.exists():
    TEST_DATABASE.unlink()
os.environ["SMART_WEALTH_DATABASE"] = str(TEST_DATABASE)
os.environ["SECRET_KEY"] = "test-secret-key"

from app import app  # noqa: E402
from database import get_connection  # noqa: E402
from ml import classification_metrics  # noqa: E402


class SmartWealthTestCase(unittest.TestCase):
    def setUp(self):
        with get_connection() as connection:
            connection.execute("DELETE FROM users")
        self.client = app.test_client()
        self.username = f"test-{abs(hash(self._testMethodName)) % 10_000_000}"

    def _csrf_token(self, path="/register"):
        self.client.get(path)
        with self.client.session_transaction() as session:
            return session["csrf_token"]

    def _register_and_login(self):
        token = self._csrf_token("/register")
        response = self.client.post(
            "/register", data={"username": self.username, "password": "secure-password", "csrf_token": token}
        )
        self.assertEqual(response.status_code, 302)
        token = self._csrf_token("/login")
        response = self.client.post(
            "/login", data={"username": self.username, "password": "secure-password", "csrf_token": token}
        )
        self.assertEqual(response.status_code, 302)

    def test_dashboard_language_can_be_switched_and_persists_in_session(self):
        self._register_and_login()
        token = self._csrf_token("/")
        response = self.client.post("/language/en", data={"csrf_token": token})
        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/")
        self.assertIn(b'<html lang="en" dir="ltr">', dashboard.data)
        self.assertIn(b"Welcome,", dashboard.data)
        self.assertIn(b"AI financial insights", self.client.get("/ai-insights").data)
        self.assertIn(b"Financial Insights", self.client.get("/insights").data)
        self.assertIn(b"Monthly Financial Report", self.client.get("/reports/monthly").data)
        response = self.client.post("/language/ar", data={"csrf_token": token})
        self.assertEqual(response.status_code, 302)
        dashboard = self.client.get("/")
        self.assertIn(b'<html lang="ar" dir="rtl">', dashboard.data)

    def test_health_check_is_available_without_authentication(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})

    def test_user_can_add_a_dated_transaction(self):
        self._register_and_login()
        token = self._csrf_token("/")
        response = self.client.post(
            "/",
            data={
                "description": "Uber Trip Riyadh",
                "amount": "-42.50",
                "transaction_date": "2026-09-05",
                "csrf_token": token,
            },
        )
        self.assertEqual(response.status_code, 302)
        with get_connection() as connection:
            transaction = connection.execute(
                "SELECT * FROM transactions WHERE description = ?", ("Uber Trip Riyadh",)
            ).fetchone()
        self.assertEqual(transaction["category"], "Transportation")
        self.assertEqual(transaction["transaction_date"], "2026-09-05")

    def test_mock_sync_is_idempotent(self):
        self._register_and_login()
        token = self._csrf_token("/")
        headers = {"X-CSRF-Token": token}
        first_sync = self.client.post("/api/sync-bank", headers=headers)
        second_sync = self.client.post("/api/sync-bank", headers=headers)
        self.assertEqual(first_sync.get_json(), {"status": "success", "imported": 3, "skipped": 0})
        self.assertEqual(second_sync.get_json(), {"status": "success", "imported": 0, "skipped": 3})

    def test_user_can_manage_accounts_budgets_and_goals(self):
        self._register_and_login()
        token = self._csrf_token("/")
        account = self.client.post(
            "/accounts",
            data={
                "name": "Main Account", "account_type": "checking", "opening_balance": "1200", "csrf_token": token,
            },
        )
        budget = self.client.post(
            "/budgets",
            data={
                "category": "Food & Coffee", "amount": "900", "period_start": "2026-09-01", "csrf_token": token,
            },
        )
        goal = self.client.post(
            "/goals",
            data={
                "name": "Emergency Fund", "target_amount": "10000", "current_amount": "1500",
                "target_date": "2027-01-01", "csrf_token": token,
            },
        )
        self.assertEqual(account.status_code, 302)
        self.assertEqual(budget.status_code, 302)
        self.assertEqual(goal.status_code, 302)
        with get_connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM accounts WHERE name = 'Main Account'").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM budgets WHERE category = 'Food & Coffee'").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM savings_goals WHERE name = 'Emergency Fund'").fetchone()[0], 1)
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("إضافة معاملة مالية".encode(), dashboard.data)
        self.assertIn("ميزانية هذا الشهر".encode(), dashboard.data)

    def test_user_can_edit_and_delete_financial_data(self):
        self._register_and_login()
        token = self._csrf_token("/")
        self.client.post(
            "/accounts",
            data={"name": "Old account", "account_type": "checking", "opening_balance": "100", "csrf_token": token},
        )
        with get_connection() as connection:
            account_id = connection.execute("SELECT id FROM accounts WHERE name = 'Old account'").fetchone()[0]
        updated_account = self.client.post(
            f"/accounts/{account_id}",
            data={"name": "Updated account", "account_type": "savings", "opening_balance": "250", "csrf_token": token},
        )
        self.assertEqual(updated_account.status_code, 302)

        self.client.post(
            "/budgets",
            data={"category": "Food & Coffee", "amount": "900", "period_start": "2026-09-01", "csrf_token": token},
        )
        with get_connection() as connection:
            budget_id = connection.execute("SELECT id FROM budgets WHERE category = 'Food & Coffee'").fetchone()[0]
        self.assertEqual(
            self.client.post(
                f"/budgets/{budget_id}", data={"category": "Transportation", "amount": "500", "csrf_token": token}
            ).status_code,
            302,
        )

        self.client.post(
            "/goals",
            data={"name": "Emergency Fund", "target_amount": "1000", "target_date": "2027-01-01", "csrf_token": token},
        )
        with get_connection() as connection:
            goal_id = connection.execute("SELECT id FROM savings_goals WHERE name = 'Emergency Fund'").fetchone()[0]
        self.assertEqual(
            self.client.post(f"/goals/{goal_id}/contributions", data={"amount": "125", "csrf_token": token}).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                f"/goals/{goal_id}",
                data={"name": "Updated Fund", "target_amount": "1500", "target_date": "2027-06-01", "csrf_token": token},
            ).status_code,
            302,
        )
        with get_connection() as connection:
            account = connection.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
            budget = connection.execute("SELECT * FROM budgets WHERE id = ?", (budget_id,)).fetchone()
            goal = connection.execute("SELECT * FROM savings_goals WHERE id = ?", (goal_id,)).fetchone()
        self.assertEqual((account["name"], account["account_type"], account["opening_balance_cents"]), ("Updated account", "savings", 25000))
        self.assertEqual((budget["category"], budget["amount"]), ("Transportation", 500))
        self.assertEqual((goal["name"], goal["current_amount"], goal["target_amount"]), ("Updated Fund", 125, 1500))

        self.assertEqual(self.client.post(f"/accounts/{account_id}/delete", data={"csrf_token": token}).status_code, 302)
        self.assertEqual(self.client.post(f"/budgets/{budget_id}/delete", data={"csrf_token": token}).status_code, 302)
        self.assertEqual(self.client.post(f"/goals/{goal_id}/delete", data={"csrf_token": token}).status_code, 302)
        with get_connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM accounts WHERE id = ?", (account_id,)).fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM budgets WHERE id = ?", (budget_id,)).fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM savings_goals WHERE id = ?", (goal_id,)).fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM savings_goal_contributions WHERE goal_id = ?", (goal_id,)).fetchone()[0], 0)

    def test_monthly_summary_and_budget_warning(self):
        self._register_and_login()
        token = self._csrf_token("/")
        for description, amount in (("Salary", "1000"), ("Lunch", "-90")):
            self.client.post(
                "/",
                data={
                    "description": description, "amount": amount, "transaction_date": "2026-09-05",
                    "category": "Food & Coffee" if amount.startswith("-") else "Income", "csrf_token": token,
                },
            )
        self.client.post(
            "/budgets",
            data={"category": "Food & Coffee", "amount": "100", "period_start": "2026-09-01", "csrf_token": token},
        )
        response = self.client.get("/")
        self.assertIn("ملخص هذا الشهر".encode(), response.data)
        self.assertIn("1000.00".encode(), response.data)
        self.assertIn("90.00".encode(), response.data)
        self.assertIn("910.00".encode(), response.data)
        self.assertIn("اقتربت من حد".encode(), response.data)

    def test_csv_import_previews_invalid_and_duplicate_rows_before_confirmation(self):
        self._register_and_login()
        token = self._csrf_token("/")
        statement = (
            "Date,Description,Amount,External ID\n"
            "2026-09-01,Salary,5000,salary-001\n"
            "bad-date,Invalid row,-20,invalid-001\n"
            "2026-09-01,Salary,5000,salary-001\n"
        )
        response = self.client.post(
            "/imports/csv",
            data={"csrf_token": token, "statement": (io.BytesIO(statement.encode()), "statement.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        preview = self.client.get(response.headers["Location"])
        self.assertEqual(preview.status_code, 200)
        self.assertIn("جاهزة للاستيراد: 1".encode(), preview.data)
        with get_connection() as connection:
            batch = connection.execute("SELECT * FROM import_batches WHERE source = 'csv_import'").fetchone()
            self.assertEqual((batch["total_rows"], batch["invalid_count"], batch["skipped_count"], batch["status"]), (3, 1, 1, "pending"))
        confirmed = self.client.post(f"/imports/csv/{batch['id']}/confirm", data={"csrf_token": token})
        self.assertEqual(confirmed.status_code, 302)
        with get_connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM transactions WHERE source = 'csv_import'").fetchone()[0], 1)
            batch = connection.execute("SELECT * FROM import_batches WHERE id = ?", (batch["id"],)).fetchone()
        self.assertEqual((batch["imported_count"], batch["skipped_count"], batch["status"]), (1, 2, "completed"))
        self.assertEqual(self.client.post(f"/imports/csv/{batch['id']}/confirm", data={"csrf_token": token}).status_code, 302)

    def test_open_banking_endpoints_require_consent_and_scope_data_to_account(self):
        self._register_and_login()
        token = self._csrf_token("/")
        self.client.post(
            "/accounts",
            data={"name": "Bank account", "account_type": "checking", "opening_balance": "0", "csrf_token": token},
        )
        with get_connection() as connection:
            account_id = connection.execute("SELECT id FROM accounts WHERE name = 'Bank account'").fetchone()[0]
        self.client.post(
            "/",
            data={"description": "Account payment", "amount": "-25", "transaction_date": "2026-09-05", "account_id": account_id, "csrf_token": token},
        )
        self.assertEqual(self.client.get("/api/open-banking/accounts").status_code, 403)
        consent = self.client.post("/api/open-banking/consents", data={"csrf_token": token})
        self.assertEqual(consent.status_code, 201)
        self.assertEqual(consent.get_json()["status"], "authorized")
        accounts = self.client.get("/api/open-banking/accounts").get_json()["accounts"]
        self.assertEqual(accounts[0]["id"], account_id)
        transactions = self.client.get(f"/api/open-banking/accounts/{account_id}/transactions").get_json()["transactions"]
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0]["description"], "Account payment")

    def test_insights_compare_months_detect_recurring_payments_and_calculate_what_if(self):
        self._register_and_login()
        token = self._csrf_token("/")
        transactions = (
            ("Streaming Service", "-50", "2026-08-05", "Bills & Utilities"),
            ("Streaming Service", "-50", "2026-09-05", "Bills & Utilities"),
            ("Groceries", "-200", "2026-09-06", "Food & Coffee"),
        )
        for description, amount, transaction_date, category in transactions:
            self.client.post(
                "/", data={"description": description, "amount": amount, "transaction_date": transaction_date,
                             "category": category, "csrf_token": token},
            )
        response = self.client.get("/insights")
        self.assertEqual(response.status_code, 200)
        self.assertIn("250.00".encode(), response.data)
        self.assertIn("50.00".encode(), response.data)
        self.assertIn("Streaming Service".encode(), response.data)
        scenario = self.client.post(
            "/insights/what-if",
            data={"category": "Food & Coffee", "reduction_percent": "20", "monthly_contribution": "100", "months": "12", "csrf_token": token},
        )
        self.assertEqual(scenario.status_code, 200)
        self.assertIn("1680.00".encode(), scenario.data)

    def test_monthly_report_can_select_a_month(self):
        self._register_and_login()
        token = self._csrf_token("/")
        self.client.post(
            "/", data={"description": "September income", "amount": "1000", "transaction_date": "2026-09-04",
                         "category": "Income", "csrf_token": token},
        )
        response = self.client.get("/reports/monthly?month=2026-09")
        self.assertEqual(response.status_code, 200)
        self.assertIn("التقرير المالي الشهري".encode(), response.data)
        self.assertIn("1000.00".encode(), response.data)

    def test_ai_insights_evaluate_forecast_and_explain_anomalies(self):
        self._register_and_login()
        token = self._csrf_token("/")
        transactions = (
            ("Salary", "3000", "2026-05-01", "Income"),
            ("Coffee", "-10", "2026-05-03", "Food & Coffee"),
            ("Coffee", "-12", "2026-06-03", "Food & Coffee"),
            ("Coffee", "-11", "2026-07-03", "Food & Coffee"),
            ("Coffee", "-13", "2026-08-03", "Food & Coffee"),
            ("Coffee", "-10", "2026-09-03", "Food & Coffee"),
            ("Large appliance", "-1000", "2026-09-05", "Education & Electronics"),
        )
        for description, amount, transaction_date, category in transactions:
            self.client.post(
                "/", data={"description": description, "amount": amount, "transaction_date": transaction_date,
                             "category": category, "csrf_token": token},
            )
        response = self.client.get("/ai-insights")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Naive Bayes".encode(), response.data)
        self.assertIn("811.50".encode(), response.data)
        self.assertIn("Large appliance".encode(), response.data)
        metrics = classification_metrics(["Food", "Bills"], ["Food", "Food"])
        self.assertEqual(metrics["accuracy"], 0.5)

    def test_protected_post_requires_csrf_token(self):
        self._register_and_login()
        response = self.client.post("/api/sync-bank")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
