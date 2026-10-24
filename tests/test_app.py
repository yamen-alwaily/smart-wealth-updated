import base64
import hashlib
import io
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

TEST_DATABASE = Path(tempfile.gettempdir()) / "smart_wealth_test.db"
if TEST_DATABASE.exists():
    TEST_DATABASE.unlink()
os.environ["SMART_WEALTH_DATABASE"] = str(TEST_DATABASE)
os.environ["SECRET_KEY"] = "test-secret-key"

from app import app  # noqa: E402
from database import get_connection  # noqa: E402
from fath_client import (  # noqa: E402
    FathAuthError,
    FathConnectionError,
    build_authorization_url,
    exchange_code_for_token,
    fetch_accounts,
    fetch_transactions,
    generate_pkce_pair,
)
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
        month_start = date.today().replace(day=1).isoformat()
        tx_date = date.today().replace(day=5).isoformat()
        for description, amount in (("Salary", "1000"), ("Lunch", "-90")):
            self.client.post(
                "/",
                data={
                    "description": description, "amount": amount, "transaction_date": tx_date,
                    "category": "Food & Coffee" if amount.startswith("-") else "Income", "csrf_token": token,
                },
            )
        self.client.post(
            "/budgets",
            data={"category": "Food & Coffee", "amount": "100", "period_start": month_start, "csrf_token": token},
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
        curr_first = date.today().replace(day=1)
        prev_first = (curr_first - timedelta(days=1)).replace(day=1)
        prev_day5 = prev_first.replace(day=5).isoformat()
        curr_day5 = curr_first.replace(day=5).isoformat()
        curr_day6 = curr_first.replace(day=6).isoformat()
        transactions = (
            ("Streaming Service", "-50", prev_day5, "Bills & Utilities"),
            ("Streaming Service", "-50", curr_day5, "Bills & Utilities"),
            ("Groceries", "-200", curr_day6, "Food & Coffee"),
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

    def test_fath_pkce_generation_and_authorization_url(self):
        verifier, challenge = generate_pkce_pair()
        expected_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
            .decode("ascii")
            .rstrip("=")
        )
        self.assertEqual(challenge, expected_challenge)
        self.assertNotIn("=", challenge)

        auth_url = build_authorization_url(challenge, state="demo_state")
        self.assertIn("http://localhost:5001/oauth/authorize?", auth_url)
        self.assertIn("client_id=smart_wealth_client", auth_url)
        self.assertIn("redirect_uri=http%3A%2F%2Flocalhost%3A5002%2Foauth%2Ffath%2Fcallback", auth_url)
        self.assertIn("scope=accounts%3Aread+balances%3Aread+transactions%3Aread", auth_url)
        self.assertIn(f"code_challenge={challenge}", auth_url)
        self.assertIn("code_challenge_method=S256", auth_url)

    def test_fath_connect_callback_and_idempotent_sync_flow(self):
        self._register_and_login()

        # 1. Start PKCE OAuth flow at /connect/fath
        connect_res = self.client.get("/connect/fath")
        self.assertEqual(connect_res.status_code, 302)
        self.assertIn("/oauth/authorize", connect_res.headers["Location"])
        with self.client.session_transaction() as sess:
            self.assertIn("fath_code_verifier", sess)

        mock_accounts_payload = {
            "data": [
                {
                    "accountId": 101,
                    "bankName": {"ar": "مصرف الراجحي", "en": "Al Rajhi Bank"},
                    "iban": "SA4480000000608010167519",
                    "accountType": "checking",
                    "currency": "SAR",
                }
            ]
        }
        mock_txns_payload = {
            "data": [
                {
                    "transactionId": 5001,
                    "accountId": 101,
                    "amount": 15000.0,
                    "creditDebitIndicator": "Credit",
                    "bookingDateTime": "2026-09-27",
                    "description": {"ar": "إيداع راتب شهري", "en": "Monthly Salary Deposit"},
                    "merchant": {"ar": "أرامكو السعودية", "en": "Saudi Aramco"},
                    "category": "Income",
                    "referenceNumber": "FATH-REF-5001",
                },
                {
                    "transactionId": 5002,
                    "accountId": 101,
                    "amount": 85.5,
                    "creditDebitIndicator": "Debit",
                    "bookingDateTime": "2026-09-28",
                    "description": {"ar": "طلب هنقرستيشن", "en": "HungerStation Order"},
                    "merchant": {"ar": "هنقرستيشن", "en": "HungerStation"},
                    "category": "Food & Coffee",
                    "referenceNumber": "FATH-REF-5002",
                },
            ]
        }

        mock_token_resp = MagicMock(status_code=200)
        mock_token_resp.json.return_value = {"access_token": "fath_at_test_token_123"}

        mock_acc_resp = MagicMock(status_code=200)
        mock_acc_resp.json.return_value = mock_accounts_payload

        mock_tx_resp = MagicMock(status_code=200)
        mock_tx_resp.json.return_value = mock_txns_payload

        with patch("fath_client.requests.post", return_value=mock_token_resp) as mock_post, patch(
            "fath_client.requests.get", side_effect=[mock_acc_resp, mock_tx_resp, mock_acc_resp, mock_tx_resp]
        ):
            # 2. Callback exchanges auth_code for token and redirects to /connect/fath/sync
            cb_res = self.client.get("/oauth/fath/callback?code=valid_auth_code_xyz")
            self.assertEqual(cb_res.status_code, 302)
            self.assertEqual(cb_res.headers["Location"], "/connect/fath/sync")
            mock_post.assert_called_once()

            # 3. First sync imports 2 transactions (1 positive Credit, 1 negative Debit)
            sync_res_1 = self.client.get("/connect/fath/sync", follow_redirects=True)
            self.assertEqual(sync_res_1.status_code, 200)
            self.assertIn("تم ربط حسابك البنكي وجلب المعاملات بنجاح".encode(), sync_res_1.data)
            self.assertIn("مرتبط ✓".encode(), sync_res_1.data)

            with get_connection() as connection:
                txs = connection.execute(
                    "SELECT * FROM transactions WHERE source = 'fath_open_banking' ORDER BY transaction_date ASC"
                ).fetchall()
                self.assertEqual(len(txs), 2)
                self.assertEqual(txs[0]["amount"], 15000.0)
                self.assertEqual(txs[0]["type"], "income")
                self.assertEqual(txs[1]["amount"], -85.5)
                self.assertEqual(txs[1]["type"], "expense")

            # 4. Second sync is idempotent (0 duplicates inserted)
            sync_res_2 = self.client.get("/connect/fath/sync", follow_redirects=True)
            self.assertEqual(sync_res_2.status_code, 200)
            with get_connection() as connection:
                count_after = connection.execute(
                    "SELECT COUNT(*) FROM transactions WHERE source = 'fath_open_banking'"
                ).fetchone()[0]
                self.assertEqual(count_after, 2)

            # 5. Disconnect clears session token
            csrf = self._csrf_token("/")
            disc_res = self.client.post("/connect/fath/disconnect", data={"csrf_token": csrf}, follow_redirects=True)
            self.assertEqual(disc_res.status_code, 200)
            self.assertIn("ربط حساب عبر فتح ←".encode(), disc_res.data)

    def test_fath_error_handling_connection_and_expired_token(self):
        self._register_and_login()
        with self.client.session_transaction() as sess:
            sess["fath_access_token"] = "expired_or_offline_token"

        # 1. Connection error flashes bilingual warning and redirects to dashboard
        with patch("app.fetch_accounts", side_effect=FathConnectionError("Fath offline")):
            res = self.client.get("/connect/fath/sync", follow_redirects=True)
            self.assertEqual(res.status_code, 200)
            self.assertIn("تعذر الاتصال بخادم فتح. تأكد من تشغيله على المنفذ 5001".encode(), res.data)

        # 2. Expired token (401 FathAuthError) clears token and redirects to /connect/fath
        with patch("app.fetch_accounts", side_effect=FathAuthError("Token expired")):
            res_auth = self.client.get("/connect/fath/sync")
            self.assertEqual(res_auth.status_code, 302)
            self.assertEqual(res_auth.headers["Location"], "/connect/fath")
            with self.client.session_transaction() as sess:
                self.assertNotIn("fath_access_token", sess)

    def test_postgres_query_translator_and_ddl_generation(self):
        from database import (
            SQLITE_SCHEMA_SQL,
            is_postgres_url,
            normalize_postgres_url,
            translate_ddl_for_postgres,
            translate_sql_for_postgres,
        )

        # 1. URL detection and scheme normalization
        self.assertTrue(is_postgres_url("postgresql://smartwealth:secret@postgres:5432/smartwealth"))
        self.assertTrue(is_postgres_url("postgres://smartwealth:secret@localhost:5432/smartwealth"))
        self.assertFalse(is_postgres_url("sqlite:///finance.db"))
        self.assertFalse(is_postgres_url(""))
        self.assertEqual(
            normalize_postgres_url("postgres://user:pass@host:5432/db"),
            "postgresql://user:pass@host:5432/db",
        )

        # 2. Placeholder translation (? -> %s) while preserving ? inside string literals
        q_sql = "SELECT * FROM transactions WHERE user_id = ? AND description = 'Why?' AND amount < ?"
        self.assertEqual(
            translate_sql_for_postgres(q_sql),
            "SELECT * FROM transactions WHERE user_id = %s AND description = 'Why?' AND amount < %s",
        )

        # 3. INSERT OR IGNORE -> INSERT INTO ... ON CONFLICT DO NOTHING
        ignore_sql = (
            "INSERT OR IGNORE INTO transactions (user_id, description, amount, source, external_id) "
            "VALUES (?, ?, ?, 'fath_open_banking', ?)"
        )
        translated_ignore = translate_sql_for_postgres(ignore_sql)
        self.assertEqual(
            translated_ignore,
            "INSERT INTO transactions (user_id, description, amount, source, external_id) "
            "VALUES (%s, %s, %s, 'fath_open_banking', %s) ON CONFLICT DO NOTHING",
        )

        # 4. Plain INSERT appends RETURNING id when requested
        insert_sql = "INSERT INTO users (username, password_hash) VALUES (?, ?)"
        self.assertEqual(
            translate_sql_for_postgres(insert_sql, append_returning_id=True),
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id",
        )

        # 5. PRAGMA statements are ignored on PostgreSQL
        self.assertEqual(translate_sql_for_postgres("PRAGMA foreign_keys = ON"), "")

        # 6. strftime('%Y-%m', col) -> substr(col, 1, 7)
        date_sql = "SELECT strftime('%Y-%m', transaction_date) AS ym FROM transactions WHERE user_id = ?"
        self.assertEqual(
            translate_sql_for_postgres(date_sql),
            "SELECT substr(transaction_date, 1, 7) AS ym FROM transactions WHERE user_id = %s",
        )

        # 7. PostgreSQL DDL syntax generation
        pg_ddl = translate_ddl_for_postgres(SQLITE_SCHEMA_SQL)
        self.assertNotIn("AUTOINCREMENT", pg_ddl)
        self.assertIn("SERIAL PRIMARY KEY", pg_ddl)
        self.assertIn("DOUBLE PRECISION", pg_ddl)
        self.assertIn("UNIQUE(user_id, source, external_id)", pg_ddl)
        self.assertIn("UNIQUE(user_id, category, period_start)", pg_ddl)

    def test_postgres_connection_wrapper_and_hybrid_row_semantics(self):
        from database import HybridRow, PostgresConnectionWrapper

        # Verify HybridRow supports dict key, positional index, dict(row), and tuple(row)
        row = HybridRow(["id", "username", "balance"], [42, "abdullah", 15000.50])
        self.assertEqual(row["id"], 42)
        self.assertEqual(row["username"], "abdullah")
        self.assertEqual(row[0], 42)
        self.assertEqual(row[2], 15000.50)
        self.assertEqual(dict(row), {"id": 42, "username": "abdullah", "balance": 15000.50})
        self.assertEqual(tuple(row), (42, "abdullah", 15000.50))

        # Verify PostgresConnectionWrapper translates SQL, populates lastrowid, and commits in with-block
        mock_raw_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.rowcount = 1
        mock_cursor.fetchone.return_value = (99,)
        mock_raw_conn.cursor.return_value = mock_cursor

        with PostgresConnectionWrapper(mock_raw_conn) as pg_conn:
            cur = pg_conn.execute(
                "INSERT INTO accounts (user_id, name, is_duplicate) VALUES (?, ?, ?)",
                (1, "Al Rajhi Checking", True),
            )
            self.assertEqual(cur.lastrowid, 99)
            self.assertEqual(cur.rowcount, 1)
            mock_cursor.execute.assert_called_once_with(
                "INSERT INTO accounts (user_id, name, is_duplicate) VALUES (%s, %s, %s) RETURNING id",
                (1, "Al Rajhi Checking", 1),
            )
            # PRAGMA is a no-op
            noop_cur = pg_conn.execute("PRAGMA foreign_keys = ON")
            self.assertEqual(noop_cur.rowcount, 0)

        mock_raw_conn.commit.assert_called_once()
        mock_raw_conn.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()

