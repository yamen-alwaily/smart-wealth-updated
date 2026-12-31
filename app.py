from __future__ import annotations

import csv
import io
import math
import os
import secrets
from datetime import date, timedelta
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_connection, init_db, log_event
from fath_client import (
    FathAuthError,
    FathConnectionError,
    build_authorization_url,
    exchange_code_for_token,
    fetch_accounts,
    fetch_transactions,
    generate_pkce_pair,
    revoke_token,
)
from ml import detect_expense_anomalies, evaluate_classifier, forecast_monthly_expenses
from shariah_score import compute_shariah_credit_score

load_dotenv()

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_NAME="smart_wealth_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
    MAX_CONTENT_LENGTH=1024 * 1024,
)

CATEGORIES = {
    "Food & Coffee": ["starbucks", "shawarma", "panda", "mcdonalds", "hungerstation", "albaik"],
    "Transportation": ["gas station", "uber", "careem"],
    "Bills & Utilities": ["stc", "electricity", "water"],
    "Income": ["salary", "freelance", "transfer"],
    "Education & Electronics": ["jarir", "extra"],
}
CATEGORY_LABELS = {
    "Food & Coffee": "طعام ومقاهي",
    "Transportation": "مواصلات",
    "Bills & Utilities": "فواتير وخدمات",
    "Income": "دخل",
    "Education & Electronics": "تعليم وإلكترونيات",
    "Other": "أخرى",
}
ACCOUNT_TYPE_LABELS = {"checking": "جاري", "savings": "ادخار", "cash": "نقد"}
ENGLISH_CATEGORY_LABELS = {category: category for category in {*CATEGORIES, "Other"}}
ENGLISH_ACCOUNT_TYPE_LABELS = {"checking": "Checking", "savings": "Savings", "cash": "Cash"}
CSV_MAX_BYTES = 512 * 1024
CSV_MAX_ROWS = 1_000
AI_LABELS = {
    "ar": {"title": "تحليلات الذكاء المالي", "subtitle": "نماذج محلية قابلة للتفسير مبنية على معاملاتك فقط.", "dashboard": "لوحة التحكم", "evaluation": "تقييم تصنيف المعاملات", "forecast": "توقع مصروفات الشهر القادم", "anomalies": "العمليات غير المعتادة", "no_forecast": "يلزم وجود مصروفات في شهرين مختلفين على الأقل لإنشاء توقع.", "no_anomalies": "لا توجد عمليات غير معتادة أو لا توجد بيانات كافية للتحليل."},
    "en": {"title": "AI financial insights", "subtitle": "Explainable local models built only from your transactions.", "dashboard": "Dashboard", "evaluation": "Transaction classification evaluation", "forecast": "Next-month expense forecast", "anomalies": "Unusual transactions", "no_forecast": "Expenses from at least two months are required to forecast.", "no_anomalies": "No unusual transactions were found, or there is not enough data."},
}
CREDIT_SCORE_LABELS = {
    "ar": {
        "title": "التقييم الائتماني الشرعي",
        "subtitle": "نموذج تحليلي لقياس الملاءة والانضباط المالي وفق الضوابط الشرعية وسلوك الدفع السعودي.",
        "score_title": "مؤشر الملاءة الشرعية",
        "scale": "من 100",
        "pillars_title": "ركائز التقييم الأربع",
        "factors_title": "العوامل المفسرة للتقييم",
        "recommendations_title": "خطة العمل لتعزيز الملاءة والتصنيف",
        "disclaimer_title": "إخلاء مسؤولية وشفافية النموذج",
        "insufficient_notice_title": "تنبيه: بيانات أولية محدودة",
        "insufficient_notice_body": "سجل الحساب يحتوي على أقل من 3 معاملات أو تاريخ نشط أقل من شهر. التقييم المعروض تقديري أولي وسيتحدث تلقائياً مع تسجيل المزيد من المعاملات الدورية.",
    },
    "en": {
        "title": "Shariah Credit Score",
        "subtitle": "Explainable analytics evaluating Shariah financial alignment and payment reliability in Saudi Arabia.",
        "score_title": "Shariah Credit Index",
        "scale": "out of 100",
        "pillars_title": "The Four Scoring Pillars",
        "factors_title": "Explainability Breakdown",
        "recommendations_title": "Actionable Roadmap for Standing Enhancement",
        "disclaimer_title": "Educational & Model Disclaimer",
        "insufficient_notice_title": "Notice: Provisional Baseline Data",
        "insufficient_notice_body": "Your account contains fewer than 3 transactions or under a month of history. This score is provisional and will refine automatically as more monthly cycles are recorded.",
    },
}

init_db()


def categorize_transaction(description: str) -> str:
    description_lower = description.lower()
    for category, keywords in CATEGORIES.items():
        if any(keyword in description_lower for keyword in keywords):
            return category
    return "Other"


def _csv_value(row: dict[str, str], *names: str) -> str:
    normalized = {str(key).strip().lower(): (value or "").strip() for key, value in row.items() if key}
    for name in names:
        if name.lower() in normalized:
            return normalized[name.lower()]
    return ""


def _parse_csv_import(content: bytes, user_id: int) -> list[dict[str, object]]:
    try:
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError("The file must be a UTF-8 CSV file.") from error
    if not reader.fieldnames:
        raise ValueError("The CSV file must include a header row.")

    rows = []
    seen_keys = set()
    with get_connection() as connection:
        for index, raw_row in enumerate(reader, start=2):
            if len(rows) >= CSV_MAX_ROWS:
                raise ValueError(f"CSV files can contain at most {CSV_MAX_ROWS} transaction rows.")
            transaction_date = _csv_value(raw_row, "date", "transaction_date")
            description = _csv_value(raw_row, "description", "merchant", "details")
            amount_raw = _csv_value(raw_row, "amount")
            external_id = _csv_value(raw_row, "external_id", "transaction_id", "id")
            error = ""
            try:
                amount = float(amount_raw)
                if not math.isfinite(amount) or amount == 0:
                    raise ValueError
                date.fromisoformat(transaction_date)
            except ValueError:
                amount = None
                error = "Date must use YYYY-MM-DD and amount must be a non-zero number."
            if not description or len(description) > 120:
                error = "Description is required and must be at most 120 characters."
            if len(external_id) > 120:
                error = "External transaction ID must be at most 120 characters."

            duplicate = False
            if not error:
                dedupe_key = (external_id,) if external_id else (transaction_date, description.casefold(), amount)
                if dedupe_key in seen_keys:
                    duplicate = True
                elif external_id:
                    duplicate = bool(connection.execute(
                        "SELECT 1 FROM transactions WHERE user_id = ? AND external_id = ?", (user_id, external_id)
                    ).fetchone())
                else:
                    duplicate = bool(connection.execute(
                        """SELECT 1 FROM transactions WHERE user_id = ? AND transaction_date = ?
                        AND description = ? AND amount = ?""",
                        (user_id, transaction_date, description, amount),
                    ).fetchone())
                seen_keys.add(dedupe_key)
            rows.append({
                "row_number": index, "transaction_date": transaction_date, "description": description,
                "amount": amount, "external_id": external_id or None, "error": error or None,
                "is_duplicate": duplicate,
            })
    if not rows:
        raise ValueError("The CSV file does not contain any transaction rows.")
    return rows


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def csrf_token() -> str:
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.context_processor
def inject_csrf_token():
    return {
        "csrf_token": csrf_token,
        "current_username": session.get("username", ""),
        "fath_connected": bool(session.get("fath_access_token")),
    }


def csrf_protected(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return view(*args, **kwargs)
        token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not token or not secrets.compare_digest(token, session.get("csrf_token", "")):
            abort(400, "Your session token is invalid. Please refresh the page and try again.")
        return view(*args, **kwargs)

    return wrapped_view


def _dashboard_data(user_id: int):
    with get_connection() as connection:
        transactions = connection.execute(
            """
            SELECT t.*, a.name AS account_name
            FROM transactions t
            LEFT JOIN accounts a ON a.id = t.account_id
            WHERE t.user_id = ?
            ORDER BY t.transaction_date DESC, t.id DESC
            """,
            (user_id,),
        ).fetchall()
        goals = connection.execute(
            "SELECT * FROM savings_goals WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        ).fetchall()

    balance = sum(row["amount"] for row in transactions)
    expenses_by_category: dict[str, float] = {}
    for row in transactions:
        if row["amount"] < 0:
            expenses_by_category[row["category"]] = expenses_by_category.get(row["category"], 0) + abs(row["amount"])

    primary_goal = goals[0] if goals else None
    goal_amount = primary_goal["target_amount"] if primary_goal else 5000.0
    saved_amount = primary_goal["current_amount"] if primary_goal else max(balance, 0)
    progress = min((saved_amount / goal_amount) * 100, 100) if goal_amount else 0
    return transactions, balance, expenses_by_category, goal_amount, progress


def _cashflow_series(transactions, language: str = "en") -> dict[str, list[dict[str, object]]]:
    """Build grouped monthly income vs expense series for the Overview Cashflow chart."""
    en_months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    ar_months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
    month_names = ar_months if language == "ar" else en_months

    monthly: dict[str, dict[str, float]] = {}
    for row in transactions:
        raw_date = str(row["transaction_date"] or "")
        if len(raw_date) < 7:
            continue
        ym = raw_date[:7]
        bucket = monthly.setdefault(ym, {"income": 0.0, "expenses": 0.0})
        amount = float(row["amount"])
        if amount > 0:
            bucket["income"] += amount
        else:
            bucket["expenses"] += abs(amount)

    today_month = date.today().replace(day=1)
    recent_keys: list[str] = []
    cursor_month = today_month
    for _ in range(6):
        recent_keys.append(cursor_month.strftime("%Y-%m"))
        cursor_month = (cursor_month - timedelta(days=1)).replace(day=1)
    recent_keys.reverse()

    if monthly:
        all_sorted = sorted(monthly.keys())
        last_6_keys = all_sorted[-6:] if len(all_sorted) >= 2 else recent_keys
        last_12_keys = all_sorted[-12:]
    else:
        last_6_keys = recent_keys
        last_12_keys = recent_keys
        all_sorted = recent_keys

    def _build_points(keys: list[str], include_year: bool = False) -> list[dict[str, object]]:
        points = []
        for idx, ym in enumerate(keys):
            try:
                year_str, month_str = ym.split("-")
                label = month_names[int(month_str) - 1]
                if include_year:
                    label = f"{label} {year_str[2:]}"
            except (ValueError, IndexError):
                label = ym
            vals = monthly.get(ym, {"income": 0.0, "expenses": 0.0})
            inc = round(vals["income"], 2)
            exp = round(vals["expenses"], 2)
            points.append({
                "key": ym,
                "label": label,
                "income": inc,
                "expenses": exp,
                "net": round(inc - exp, 2),
                "highlight": idx == len(keys) - 1,
            })
        return points

    return {
        "6M": _build_points(last_6_keys),
        "1Y": _build_points(last_12_keys, include_year=len(last_12_keys) > 6),
        "All": _build_points(all_sorted, include_year=len(all_sorted) > 6),
    }


def _finance_management_data(user_id: int):
    """Return accounts, current-month budgets, and goals for the dashboard."""
    month_start, next_month = _month_bounds(date.today().replace(day=1))
    with get_connection() as connection:
        accounts = connection.execute(
            """
            SELECT a.*, a.opening_balance_cents / 100.0 + COALESCE(SUM(t.amount), 0) AS balance
            FROM accounts a
            LEFT JOIN transactions t ON t.account_id = a.id
            WHERE a.user_id = ?
            GROUP BY a.id
            ORDER BY a.created_at DESC
            """,
            (user_id,),
        ).fetchall()
        budgets = connection.execute(
            """
            SELECT b.*, COALESCE(SUM(CASE WHEN t.amount < 0 THEN ABS(t.amount) ELSE 0 END), 0) AS spent
            FROM budgets b
            LEFT JOIN transactions t ON t.user_id = b.user_id
                AND t.category = b.category
                AND substr(t.transaction_date, 1, 7) = substr(b.period_start, 1, 7)
            WHERE b.user_id = ? AND b.period_start = ?
            GROUP BY b.id
            ORDER BY b.category
            """,
            (user_id, month_start),
        ).fetchall()
        goals = connection.execute(
            "SELECT * FROM savings_goals WHERE user_id = ? ORDER BY target_date IS NULL, target_date, created_at DESC",
            (user_id,),
        ).fetchall()
        monthly_totals = connection.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END), 0) AS income,
                COALESCE(SUM(CASE WHEN amount < 0 THEN ABS(amount) ELSE 0 END), 0) AS expenses
            FROM transactions
            WHERE user_id = ? AND transaction_date >= ? AND transaction_date < ?
            """,
            (user_id, month_start, next_month),
        ).fetchone()

    monthly_summary = {
        "income": monthly_totals["income"],
        "expenses": monthly_totals["expenses"],
        "net_savings": monthly_totals["income"] - monthly_totals["expenses"],
    }
    budget_warnings = []
    for budget in budgets:
        percent = (budget["spent"] / budget["amount"]) * 100
        if percent >= 100:
            budget_warnings.append({"category": budget["category"], "percent": percent, "level": "over"})
        elif percent >= 80:
            budget_warnings.append({"category": budget["category"], "percent": percent, "level": "near"})
    return accounts, budgets, goals, month_start, monthly_summary, budget_warnings


def _month_bounds(month_start: date) -> tuple[str, str]:
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return month_start.isoformat(), next_month.isoformat()


def _financial_insights_data(user_id: int, report_month: date | None = None):
    current_month = (report_month or date.today()).replace(day=1)
    current_start, next_month = _month_bounds(current_month)
    previous_month = (current_month - timedelta(days=1)).replace(day=1)
    previous_start, previous_next = _month_bounds(previous_month)
    with get_connection() as connection:
        totals = connection.execute(
            """SELECT
            COALESCE(SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END), 0) AS income,
            COALESCE(SUM(CASE WHEN amount < 0 THEN ABS(amount) ELSE 0 END), 0) AS expenses
            FROM transactions WHERE user_id = ? AND transaction_date >= ? AND transaction_date < ?""",
            (user_id, current_start, next_month),
        ).fetchone()
        previous_expenses = connection.execute(
            """SELECT COALESCE(SUM(ABS(amount)), 0) FROM transactions
            WHERE user_id = ? AND amount < 0 AND transaction_date >= ? AND transaction_date < ?""",
            (user_id, previous_start, previous_next),
        ).fetchone()[0]
        categories = connection.execute(
            """SELECT category, SUM(ABS(amount)) AS spent FROM transactions
            WHERE user_id = ? AND amount < 0 AND transaction_date >= ? AND transaction_date < ?
            GROUP BY category ORDER BY spent DESC""",
            (user_id, current_start, next_month),
        ).fetchall()
        recurring = connection.execute(
            """SELECT MAX(description) AS description, COUNT(DISTINCT substr(transaction_date, 1, 7)) AS months,
            ROUND(AVG(ABS(amount)), 2) AS average_amount, MAX(transaction_date) AS last_date
            FROM transactions WHERE user_id = ? AND amount < 0
            GROUP BY lower(description)
            HAVING COUNT(DISTINCT substr(transaction_date, 1, 7)) >= 2
            ORDER BY last_date DESC, average_amount DESC""",
            (user_id,),
        ).fetchall()
        budgets = connection.execute(
            """SELECT b.category, b.amount, COALESCE(SUM(CASE WHEN t.amount < 0 THEN ABS(t.amount) ELSE 0 END), 0) AS spent
            FROM budgets b LEFT JOIN transactions t ON t.user_id = b.user_id AND t.category = b.category
                AND substr(t.transaction_date, 1, 7) = substr(b.period_start, 1, 7)
            WHERE b.user_id = ? AND b.period_start = ? GROUP BY b.id ORDER BY b.category""",
            (user_id, current_start),
        ).fetchall()

    expense_change = totals["expenses"] - previous_expenses
    comparison = {
        "current_expenses": totals["expenses"], "previous_expenses": previous_expenses,
        "difference": expense_change,
        "percent": (expense_change / previous_expenses * 100) if previous_expenses else None,
    }
    budget_warnings = []
    for budget in budgets:
        percent = budget["spent"] / budget["amount"] * 100
        if percent >= 80:
            budget_warnings.append({"category": budget["category"], "percent": percent, "over": percent >= 100})
    summary = {"income": totals["income"], "expenses": totals["expenses"], "net_savings": totals["income"] - totals["expenses"]}
    return {
        "month_start": current_start, "summary": summary, "comparison": comparison, "categories": categories,
        "recurring": recurring, "budgets": budgets, "budget_warnings": budget_warnings,
    }


@app.route("/language/<language>", methods=["POST"])
@csrf_protected
def set_language(language: str):
    if language not in {"ar", "en"}:
        abort(404)
    session["language"] = language
    return redirect(url_for("dashboard") if "user_id" in session else url_for("login"))


@app.route("/health")
def health_check():
    try:
        with get_connection() as connection:
            connection.execute("SELECT 1").fetchone()
    except Exception:
        return jsonify({"status": "unhealthy"}), 503
    return jsonify({"status": "ok"})


@app.route("/register", methods=["GET", "POST"])
@csrf_protected
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not 3 <= len(username) <= 50 or not 8 <= len(password) <= 128:
            flash("Username must be 3-50 characters and password must be at least 8 characters.", "error")
            return render_template("register.html"), 400

        with get_connection() as connection:
            try:
                cursor = connection.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                log_event(connection, cursor.lastrowid, "user_registered")
            except Exception as error:
                err_msg = str(error).lower()
                if "unique constraint failed" in err_msg or "duplicate key value violates unique constraint" in err_msg:
                    flash("That username is already in use.", "error")
                    return render_template("register.html"), 409
                raise
        flash("Account created. Please log in.", "success")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
@csrf_protected
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with get_connection() as connection:
            user = connection.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ?", (username,)
            ).fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                csrf_token()
                log_event(connection, user["id"], "user_logged_in")
                return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
@csrf_protected
def logout():
    with get_connection() as connection:
        log_event(connection, session["user_id"], "user_logged_out")
    session.clear()
    return redirect(url_for("login"))


@app.route("/", methods=["GET", "POST"])
@login_required
@csrf_protected
def dashboard():
    user_id = session["user_id"]
    if request.method == "POST":
        description = request.form.get("description", "").strip()
        amount_raw = request.form.get("amount", "")
        transaction_date = request.form.get("transaction_date") or date.today().isoformat()
        account_raw = request.form.get("account_id", "")
        selected_category = request.form.get("category", "auto")
        try:
            amount = float(amount_raw)
            date.fromisoformat(transaction_date)
        except ValueError:
            flash("Enter a valid amount and transaction date.", "error")
            return redirect(url_for("dashboard"))
        if not description or len(description) > 120 or amount == 0:
            flash("Description is required, must be under 120 characters, and amount cannot be zero.", "error")
            return redirect(url_for("dashboard"))

        account_id = None
        if account_raw:
            try:
                account_id = int(account_raw)
            except ValueError:
                flash("Choose a valid account.", "error")
                return redirect(url_for("dashboard"))
        category = selected_category if selected_category in {*CATEGORIES, "Other"} else categorize_transaction(description)
        transaction_type = "income" if amount > 0 else "expense"
        with get_connection() as connection:
            if account_id and not connection.execute(
                "SELECT 1 FROM accounts WHERE id = ? AND user_id = ?", (account_id, user_id)
            ).fetchone():
                abort(404)
            connection.execute(
                """
                INSERT INTO transactions
                    (user_id, account_id, description, merchant, amount, category, type, transaction_date, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'manual')
                """,
                (user_id, account_id, description, description, amount, category, transaction_type, transaction_date),
            )
            log_event(connection, user_id, "transaction_created", description)
        flash("Transaction added.", "success")
        return redirect(url_for("dashboard"))

    transactions, balance, chart_data, goal, progress = _dashboard_data(user_id)
    accounts, budgets, goals, month_start, monthly_summary, budget_warnings = _finance_management_data(user_id)
    language = session.get("language", "ar")
    shariah_score = compute_shariah_credit_score(user_id=user_id)
    cashflow_series = _cashflow_series(transactions, language)
    primary_goal = goals[0] if goals else None
    goal_saved = primary_goal["current_amount"] if primary_goal else max(balance, 0.0)
    goal_remaining = max(0.0, goal - goal_saved)
    primary_goal_name = (
        primary_goal["name"]
        if primary_goal
        else ("صندوق الطوارئ" if language == "ar" else "Emergency Fund")
    )
    en_full_months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    ar_full_months = [
        "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
        "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
    ]
    today_obj = date.today()
    period_label = (
        f"{ar_full_months[today_obj.month - 1]} {today_obj.year}"
        if language == "ar"
        else f"{en_full_months[today_obj.month - 1]} {today_obj.year}"
    )
    return render_template(
        "index_en.html" if language == "en" else "index.html",
        balance=balance,
        goal=goal,
        goal_saved=goal_saved,
        goal_remaining=goal_remaining,
        primary_goal_name=primary_goal_name,
        progress=progress,
        transactions=transactions,
        chart_data=chart_data,
        cashflow_series=cashflow_series,
        shariah_score=shariah_score,
        period_label=period_label,
        username=session["username"],
        today=today_obj.isoformat(),
        accounts=accounts,
        budgets=budgets,
        goals=goals,
        month_start=month_start,
        categories=sorted({*CATEGORIES, "Other"}),
        category_labels=ENGLISH_CATEGORY_LABELS if language == "en" else CATEGORY_LABELS,
        account_type_labels=ENGLISH_ACCOUNT_TYPE_LABELS if language == "en" else ACCOUNT_TYPE_LABELS,
        language=language,
        monthly_summary=monthly_summary,
        budget_warnings=budget_warnings,
    )


def _current_language() -> str:
    return session.get("language", "ar")


def _localized_template(template: str) -> str:
    if _current_language() == "en":
        stem, extension = template.rsplit(".", 1)
        return f"{stem}_en.{extension}"
    return template


def _ai_insights_data(user_id: int):
    with get_connection() as connection:
        transactions = connection.execute(
            """SELECT id, description, amount, category, transaction_date FROM transactions
            WHERE user_id = ? ORDER BY transaction_date, id""",
            (user_id,),
        ).fetchall()
    records = [dict(transaction) for transaction in transactions]
    return {
        "evaluation": evaluate_classifier(records, categorize_transaction),
        "forecast": forecast_monthly_expenses(records),
        "anomalies": detect_expense_anomalies(records),
        "transaction_count": len(records),
    }


@app.route("/ai-insights")
@login_required
def ai_insights():
    language = _current_language()
    return render_template("ai_insights.html", language=language, labels=AI_LABELS[language], **_ai_insights_data(session["user_id"]))


@app.route("/credit-score")
@login_required
def credit_score():
    language = _current_language()
    user_id = session["user_id"]
    with get_connection() as connection:
        log_event(connection, user_id, "credit_score_viewed", f"language={language}")
    score_data = compute_shariah_credit_score(user_id=user_id)
    return render_template(
        _localized_template("credit_score.html"),
        language=language,
        labels=CREDIT_SCORE_LABELS[language],
        score_data=score_data,
    )


@app.route("/insights")
@login_required
def insights():
    data = _financial_insights_data(session["user_id"])
    labels = ENGLISH_CATEGORY_LABELS if _current_language() == "en" else CATEGORY_LABELS
    return render_template(_localized_template("insights.html"), category_labels=labels, what_if=None, **data)


@app.route("/insights/what-if", methods=["POST"])
@login_required
@csrf_protected
def what_if():
    category = request.form.get("category", "")
    try:
        reduction_percent = float(request.form.get("reduction_percent", "0"))
        monthly_contribution = float(request.form.get("monthly_contribution", "0"))
        months = int(request.form.get("months", "0"))
    except ValueError:
        reduction_percent = monthly_contribution = months = -1
    if category not in {*CATEGORIES, "Other"} or not 0 <= reduction_percent <= 100 or monthly_contribution < 0 or not 1 <= months <= 120:
        flash("Enter a valid category, reduction percentage, monthly amount, and duration.", "error")
        return redirect(url_for("insights"))
    data = _financial_insights_data(session["user_id"])
    category_spending = next((row["spent"] for row in data["categories"] if row["category"] == category), 0)
    saved_from_reduction = category_spending * reduction_percent / 100
    monthly_total = saved_from_reduction + monthly_contribution
    what_if_result = {
        "category": category, "reduction_percent": reduction_percent, "saved_from_reduction": saved_from_reduction,
        "monthly_contribution": monthly_contribution, "months": months, "monthly_total": monthly_total,
        "projected_total": monthly_total * months,
    }
    labels = ENGLISH_CATEGORY_LABELS if _current_language() == "en" else CATEGORY_LABELS
    return render_template(_localized_template("insights.html"), category_labels=labels, what_if=what_if_result, **data)


@app.route("/reports/monthly")
@login_required
def monthly_report():
    requested_month = request.args.get("month", "")
    try:
        report_month = date.fromisoformat(f"{requested_month}-01") if requested_month else date.today().replace(day=1)
    except ValueError:
        abort(400, "Month must use YYYY-MM format.")
    if report_month.day != 1:
        abort(400, "Month must use YYYY-MM format.")
    data = _financial_insights_data(session["user_id"], report_month)
    labels = ENGLISH_CATEGORY_LABELS if _current_language() == "en" else CATEGORY_LABELS
    return render_template(_localized_template("monthly_report.html"), category_labels=labels, selected_month=report_month.strftime("%Y-%m"), **data)


@app.route("/accounts", methods=["POST"])
@login_required
@csrf_protected
def add_account():
    name = request.form.get("name", "").strip()
    account_type = request.form.get("account_type", "checking")
    opening_balance_raw = request.form.get("opening_balance", "0")
    allowed_types = {"checking", "savings", "cash"}
    try:
        opening_balance = float(opening_balance_raw)
    except ValueError:
        opening_balance = None
    if not name or len(name) > 60 or opening_balance is None or account_type not in allowed_types:
        flash("Enter a valid account name, type, and opening balance.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO accounts (user_id, name, account_type, opening_balance_cents) VALUES (?, ?, ?, ?)",
            (session["user_id"], name, account_type, round(opening_balance * 100)),
        )
        log_event(connection, session["user_id"], "account_created", name)
    flash("Account added.", "success")
    return redirect(url_for("dashboard"))


@app.route("/accounts/<int:account_id>", methods=["POST"])
@login_required
@csrf_protected
def update_account(account_id: int):
    name = request.form.get("name", "").strip()
    account_type = request.form.get("account_type", "")
    try:
        opening_balance = float(request.form.get("opening_balance", ""))
    except ValueError:
        opening_balance = None
    if not name or len(name) > 60 or account_type not in ACCOUNT_TYPE_LABELS or opening_balance is None:
        flash("Enter a valid account name, type, and opening balance.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        cursor = connection.execute(
            """UPDATE accounts SET name = ?, account_type = ?, opening_balance_cents = ?
            WHERE id = ? AND user_id = ?""",
            (name, account_type, round(opening_balance * 100), account_id, session["user_id"]),
        )
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "account_updated", str(account_id))
    flash("Account updated.", "success")
    return redirect(url_for("dashboard"))


@app.route("/accounts/<int:account_id>/delete", methods=["POST"])
@login_required
@csrf_protected
def delete_account(account_id: int):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM accounts WHERE id = ? AND user_id = ?", (account_id, session["user_id"])
        )
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "account_deleted", str(account_id))
    flash("Account deleted. Its transactions are kept without an account.", "success")
    return redirect(url_for("dashboard"))


@app.route("/budgets", methods=["POST"])
@login_required
@csrf_protected
def save_budget():
    category = request.form.get("category", "")
    period_start = request.form.get("period_start", "")
    try:
        amount = float(request.form.get("amount", ""))
        date.fromisoformat(period_start)
    except ValueError:
        amount = 0
    if category not in {*CATEGORIES, "Other"} or amount <= 0:
        flash("Choose a category and a budget above zero.", "error")
        return redirect(url_for("dashboard"))
    period_start = date.fromisoformat(period_start).replace(day=1).isoformat()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO budgets (user_id, category, amount, period_start) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, category, period_start) DO UPDATE SET amount = excluded.amount
            """,
            (session["user_id"], category, amount, period_start),
        )
        log_event(connection, session["user_id"], "budget_saved", f"{category}:{amount}")
    flash("Monthly budget saved.", "success")
    return redirect(url_for("dashboard"))


@app.route("/budgets/<int:budget_id>", methods=["POST"])
@login_required
@csrf_protected
def update_budget(budget_id: int):
    category = request.form.get("category", "")
    try:
        amount = float(request.form.get("amount", ""))
    except ValueError:
        amount = 0
    if category not in {*CATEGORIES, "Other"} or amount <= 0:
        flash("Choose a category and a budget above zero.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        try:
            cursor = connection.execute(
                "UPDATE budgets SET category = ?, amount = ? WHERE id = ? AND user_id = ?",
                (category, amount, budget_id, session["user_id"]),
            )
        except Exception as error:
            err_msg = str(error).lower()
            if "unique constraint failed" in err_msg or "duplicate key value violates unique constraint" in err_msg:
                flash("A budget for that category already exists this month.", "error")
                return redirect(url_for("dashboard"))
            raise
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "budget_updated", str(budget_id))
    flash("Monthly budget updated.", "success")
    return redirect(url_for("dashboard"))


@app.route("/budgets/<int:budget_id>/delete", methods=["POST"])
@login_required
@csrf_protected
def delete_budget(budget_id: int):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM budgets WHERE id = ? AND user_id = ?", (budget_id, session["user_id"])
        )
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "budget_deleted", str(budget_id))
    flash("Monthly budget deleted.", "success")
    return redirect(url_for("dashboard"))


@app.route("/goals", methods=["POST"])
@login_required
@csrf_protected
def add_goal():
    name = request.form.get("name", "").strip()
    target_date = request.form.get("target_date") or None
    try:
        target_amount = float(request.form.get("target_amount", ""))
        current_amount = float(request.form.get("current_amount", "0"))
        if target_date:
            date.fromisoformat(target_date)
    except ValueError:
        target_amount = current_amount = 0
    if not name or len(name) > 80 or target_amount <= 0 or current_amount < 0 or current_amount > target_amount:
        flash("Enter a valid goal, target amount, and saved amount.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO savings_goals (user_id, name, target_amount, current_amount, target_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session["user_id"], name, target_amount, current_amount, target_date),
        )
        log_event(connection, session["user_id"], "goal_created", name)
    flash("Savings goal added.", "success")
    return redirect(url_for("dashboard"))


@app.route("/goals/<int:goal_id>", methods=["POST"])
@login_required
@csrf_protected
def update_goal(goal_id: int):
    name = request.form.get("name", "").strip()
    target_date = request.form.get("target_date") or None
    try:
        target_amount = float(request.form.get("target_amount", ""))
        if target_date:
            date.fromisoformat(target_date)
    except ValueError:
        target_amount = 0
    if not name or len(name) > 80 or target_amount <= 0:
        flash("Enter a valid goal name and target amount.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        goal = connection.execute(
            "SELECT current_amount FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, session["user_id"])
        ).fetchone()
        if not goal:
            abort(404)
        if target_amount < goal["current_amount"]:
            flash("The target amount cannot be below the amount already saved.", "error")
            return redirect(url_for("dashboard"))
        connection.execute(
            "UPDATE savings_goals SET name = ?, target_amount = ?, target_date = ? WHERE id = ?",
            (name, target_amount, target_date, goal_id),
        )
        log_event(connection, session["user_id"], "goal_updated", str(goal_id))
    flash("Savings goal updated.", "success")
    return redirect(url_for("dashboard"))


@app.route("/goals/<int:goal_id>/contributions", methods=["POST"])
@login_required
@csrf_protected
def add_goal_contribution(goal_id: int):
    try:
        amount = float(request.form.get("amount", ""))
    except ValueError:
        amount = 0
    if amount <= 0:
        flash("Enter a contribution amount above zero.", "error")
        return redirect(url_for("dashboard"))
    with get_connection() as connection:
        goal = connection.execute(
            "SELECT current_amount, target_amount FROM savings_goals WHERE id = ? AND user_id = ?",
            (goal_id, session["user_id"]),
        ).fetchone()
        if not goal:
            abort(404)
        if goal["current_amount"] + amount > goal["target_amount"]:
            flash("This contribution exceeds the goal target.", "error")
            return redirect(url_for("dashboard"))
        connection.execute(
            "INSERT INTO savings_goal_contributions (goal_id, user_id, amount) VALUES (?, ?, ?)",
            (goal_id, session["user_id"], amount),
        )
        connection.execute(
            "UPDATE savings_goals SET current_amount = current_amount + ? WHERE id = ?", (amount, goal_id)
        )
        log_event(connection, session["user_id"], "goal_contribution_added", f"{goal_id}:{amount}")
    flash("Contribution added to your savings goal.", "success")
    return redirect(url_for("dashboard"))


@app.route("/goals/<int:goal_id>/delete", methods=["POST"])
@login_required
@csrf_protected
def delete_goal(goal_id: int):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM savings_goals WHERE id = ? AND user_id = ?", (goal_id, session["user_id"])
        )
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "goal_deleted", str(goal_id))
    flash("Savings goal deleted.", "success")
    return redirect(url_for("dashboard"))


@app.route("/delete/<int:transaction_id>", methods=["POST"])
@login_required
@csrf_protected
def delete_transaction(transaction_id: int):
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM transactions WHERE id = ? AND user_id = ?", (transaction_id, session["user_id"])
        )
        if not cursor.rowcount:
            abort(404)
        log_event(connection, session["user_id"], "transaction_deleted", str(transaction_id))
    flash("Transaction deleted.", "success")
    return redirect(url_for("dashboard"))


@app.route("/imports/csv", methods=["POST"])
@login_required
@csrf_protected
def preview_csv_import():
    uploaded_file = request.files.get("statement")
    if not uploaded_file or not uploaded_file.filename:
        flash("Choose a CSV bank statement to import.", "error")
        return redirect(url_for("dashboard"))
    if not uploaded_file.filename.lower().endswith(".csv"):
        flash("Only CSV bank statements are supported.", "error")
        return redirect(url_for("dashboard"))
    content = uploaded_file.read(CSV_MAX_BYTES + 1)
    if len(content) > CSV_MAX_BYTES:
        flash("The CSV file is too large (maximum 512 KB).", "error")
        return redirect(url_for("dashboard"))
    try:
        rows = _parse_csv_import(content, session["user_id"])
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("dashboard"))

    invalid_count = sum(bool(row["error"]) for row in rows)
    duplicate_count = sum(bool(row["is_duplicate"]) for row in rows)
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO import_batches
            (user_id, source, filename, total_rows, invalid_count, skipped_count, status)
            VALUES (?, 'csv_import', ?, ?, ?, ?, 'pending')""",
            (session["user_id"], uploaded_file.filename, len(rows), invalid_count, duplicate_count),
        )
        batch_id = cursor.lastrowid
        connection.executemany(
            """INSERT INTO import_preview_rows
            (batch_id, row_number, transaction_date, description, amount, external_id, error, is_duplicate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (batch_id, row["row_number"], row["transaction_date"], row["description"], row["amount"],
                 row["external_id"], row["error"], row["is_duplicate"])
                for row in rows
            ],
        )
        log_event(connection, session["user_id"], "csv_import_previewed", f"batch={batch_id}, rows={len(rows)}")
    return redirect(url_for("show_csv_import_preview", batch_id=batch_id))


@app.route("/imports/csv/<int:batch_id>")
@login_required
def show_csv_import_preview(batch_id: int):
    with get_connection() as connection:
        batch = connection.execute(
            "SELECT * FROM import_batches WHERE id = ? AND user_id = ? AND source = 'csv_import'",
            (batch_id, session["user_id"]),
        ).fetchone()
        if not batch:
            abort(404)
        rows = connection.execute(
            "SELECT * FROM import_preview_rows WHERE batch_id = ? ORDER BY id", (batch_id,)
        ).fetchall()
    importable_count = sum(not row["error"] and not row["is_duplicate"] for row in rows)
    return render_template(_localized_template("import_preview.html"), batch=batch, rows=rows, importable_count=importable_count)


@app.route("/imports/csv/<int:batch_id>/confirm", methods=["POST"])
@login_required
@csrf_protected
def confirm_csv_import(batch_id: int):
    imported = skipped = 0
    with get_connection() as connection:
        batch = connection.execute(
            "SELECT * FROM import_batches WHERE id = ? AND user_id = ? AND source = 'csv_import'",
            (batch_id, session["user_id"]),
        ).fetchone()
        if not batch:
            abort(404)
        if batch["status"] != "pending":
            flash("This import has already been finalized.", "error")
            return redirect(url_for("dashboard"))
        rows = connection.execute(
            "SELECT * FROM import_preview_rows WHERE batch_id = ?", (batch_id,)
        ).fetchall()
        for row in rows:
            if row["error"] or row["is_duplicate"]:
                skipped += 1
                continue
            external_id = row["external_id"] or f"csv-{batch_id}-{row['id']}"
            cursor = connection.execute(
                """INSERT OR IGNORE INTO transactions
                (user_id, description, merchant, amount, category, type, transaction_date, source, external_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'csv_import', ?)""",
                (session["user_id"], row["description"], row["description"], row["amount"],
                 categorize_transaction(row["description"]), "income" if row["amount"] > 0 else "expense",
                 row["transaction_date"], external_id),
            )
            if cursor.rowcount:
                imported += 1
            else:
                skipped += 1
        connection.execute(
            """UPDATE import_batches SET imported_count = ?, skipped_count = ?, status = 'completed'
            WHERE id = ?""",
            (imported, skipped, batch_id),
        )
        log_event(connection, session["user_id"], "csv_import_confirmed", f"batch={batch_id}, imported={imported}, skipped={skipped}")
    flash(f"Imported {imported} transaction(s); skipped {skipped}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/api/open-banking/consents", methods=["POST"])
@login_required
@csrf_protected
def create_open_banking_consent():
    consent_id = secrets.token_urlsafe(16)
    session["open_banking_consent"] = consent_id
    with get_connection() as connection:
        log_event(connection, session["user_id"], "open_banking_consent_created", consent_id)
    return jsonify({"consent_id": consent_id, "status": "authorized"}), 201


def _open_banking_consent_required():
    if not session.get("open_banking_consent"):
        abort(403, "Create an Open Banking consent before accessing bank data.")


@app.route("/api/open-banking/accounts")
@login_required
def open_banking_accounts():
    _open_banking_consent_required()
    with get_connection() as connection:
        accounts = connection.execute(
            """SELECT a.id, a.name, a.account_type, a.currency,
            a.opening_balance_cents / 100.0 + COALESCE(SUM(t.amount), 0) AS balance
            FROM accounts a LEFT JOIN transactions t ON t.account_id = a.id
            WHERE a.user_id = ? GROUP BY a.id ORDER BY a.created_at DESC""",
            (session["user_id"],),
        ).fetchall()
    return jsonify({"accounts": [dict(account) for account in accounts]})


@app.route("/api/open-banking/accounts/<int:account_id>/transactions")
@login_required
def open_banking_account_transactions(account_id: int):
    _open_banking_consent_required()
    with get_connection() as connection:
        account = connection.execute(
            "SELECT id FROM accounts WHERE id = ? AND user_id = ?", (account_id, session["user_id"])
        ).fetchone()
        if not account:
            abort(404)
        transactions = connection.execute(
            """SELECT id, transaction_date, description, merchant, amount, category, type, source, external_id
            FROM transactions WHERE user_id = ? AND account_id = ? ORDER BY transaction_date DESC, id DESC""",
            (session["user_id"], account_id),
        ).fetchall()
    return jsonify({"account_id": account_id, "transactions": [dict(transaction) for transaction in transactions]})


@app.route("/api/sync-bank", methods=["POST"])
@login_required
@csrf_protected
def sync_bank():
    mock_bank_data = [
        {"id": "mock-001", "desc": "HungerStation Order", "amount": -85.50, "date": "2026-08-01"},
        {"id": "mock-002", "desc": "Jarir Bookstore", "amount": -249.00, "date": "2026-08-02"},
        {"id": "mock-003", "desc": "SAUDI ELECTRICITY", "amount": -320.00, "date": "2026-08-03"},
    ]
    imported = skipped = 0
    with get_connection() as connection:
        for item in mock_bank_data:
            existing = connection.execute(
                "SELECT 1 FROM transactions WHERE user_id = ? AND source = 'mock_bank' AND external_id = ?",
                (session["user_id"], item["id"]),
            ).fetchone()
            if existing:
                skipped += 1
                continue
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO transactions
                    (user_id, description, merchant, amount, category, type, transaction_date, source, external_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'mock_bank', ?)
                """,
                (
                    session["user_id"], item["desc"], item["desc"], item["amount"],
                    categorize_transaction(item["desc"]), "income" if item["amount"] > 0 else "expense",
                    item["date"], item["id"],
                ),
            )
            if cursor.rowcount:
                imported += 1
            else:
                skipped += 1
        connection.execute(
            "INSERT INTO import_batches (user_id, source, imported_count, skipped_count) VALUES (?, ?, ?, ?)",
            (session["user_id"], "mock_bank", imported, skipped),
        )
        log_event(connection, session["user_id"], "mock_bank_synced", f"imported={imported}, skipped={skipped}")
    return jsonify({"status": "success", "imported": imported, "skipped": skipped})


@app.route("/connect/fath")
@login_required
def connect_fath():
    code_verifier, code_challenge = generate_pkce_pair()
    session["fath_code_verifier"] = code_verifier
    return redirect(build_authorization_url(code_challenge))


@app.route("/oauth/fath/callback")
@login_required
def oauth_fath_callback():
    language = _current_language()
    if request.args.get("error"):
        flash(
            "تم رفض أو إلغاء تفويض الربط البنكي عبر فتح."
            if language == "ar"
            else "Bank account authorization via Fath was denied or cancelled.",
            "error",
        )
        return redirect(url_for("dashboard"))

    code = request.args.get("code", "").strip()
    code_verifier = session.pop("fath_code_verifier", None)
    if not code or not code_verifier:
        flash(
            "رمز التفويض غير صالح أو مفقود. يرجى إعادة المحاولة."
            if language == "ar"
            else "Authorization code or PKCE verifier is missing. Please try again.",
            "error",
        )
        return redirect(url_for("dashboard"))

    try:
        access_token = exchange_code_for_token(code, code_verifier)
    except FathConnectionError:
        flash(
            "تعذر الاتصال بخادم فتح. تأكد من تشغيله على المنفذ 5001"
            if language == "ar"
            else "Could not connect to Fath server. Make sure it is running on port 5001",
            "error",
        )
        return redirect(url_for("dashboard"))
    except FathAuthError:
        session.pop("fath_access_token", None)
        return redirect(url_for("connect_fath"))

    session["fath_access_token"] = access_token
    with get_connection() as connection:
        log_event(connection, session["user_id"], "fath_oauth_connected", "smart_wealth_client")
    return redirect(url_for("sync_fath"))


@app.route("/connect/fath/sync")
@login_required
def sync_fath():
    language = _current_language()
    access_token = session.get("fath_access_token")
    if not access_token:
        return redirect(url_for("connect_fath"))

    try:
        fath_accounts = fetch_accounts(access_token)
        account_txns_pairs: list[tuple[dict[str, object], list[dict[str, object]]]] = []
        for fath_acc in fath_accounts:
            fath_acc_id = fath_acc.get("accountId") or fath_acc.get("id")
            txns = fetch_transactions(access_token, fath_acc_id) if fath_acc_id is not None else []
            account_txns_pairs.append((fath_acc, txns))
    except FathConnectionError:
        flash(
            "تعذر الاتصال بخادم فتح. تأكد من تشغيله على المنفذ 5001"
            if language == "ar"
            else "Could not connect to Fath server. Make sure it is running on port 5001",
            "error",
        )
        return redirect(url_for("dashboard"))
    except FathAuthError:
        session.pop("fath_access_token", None)
        return redirect(url_for("connect_fath"))

    user_id = session["user_id"]
    imported = skipped = 0

    with get_connection() as connection:
        for fath_acc, fath_txns in account_txns_pairs:
            bank_obj = fath_acc.get("bankName")
            if isinstance(bank_obj, dict):
                bank_name = bank_obj.get(language) or bank_obj.get("en") or bank_obj.get("ar") or "Fath Bank"
            else:
                bank_name = str(bank_obj or fath_acc.get("name") or "Fath Bank")

            iban = str(fath_acc.get("iban") or "").strip()
            iban_suffix = f" ({iban[-4:]})" if len(iban) >= 4 else ""
            account_name = f"{bank_name}{iban_suffix}"[:60]

            raw_type = str(fath_acc.get("accountType") or "checking").lower()
            sw_account_type = raw_type if raw_type in {"checking", "savings", "cash"} else "checking"
            currency = str(fath_acc.get("currency") or "SAR")

            existing_acc = None
            if iban_suffix:
                existing_acc = connection.execute(
                    "SELECT id FROM accounts WHERE user_id = ? AND (name = ? OR name LIKE ?)",
                    (user_id, account_name, f"%{iban_suffix}"),
                ).fetchone()
            if not existing_acc:
                existing_acc = connection.execute(
                    "SELECT id FROM accounts WHERE user_id = ? AND name = ?",
                    (user_id, account_name),
                ).fetchone()

            if existing_acc:
                sw_account_id = existing_acc["id"]
            else:
                acc_cursor = connection.execute(
                    """
                    INSERT INTO accounts (user_id, name, account_type, currency, opening_balance_cents)
                    VALUES (?, ?, ?, ?, 0)
                    """,
                    (user_id, account_name, sw_account_type, currency),
                )
                sw_account_id = acc_cursor.lastrowid

            for txn in fath_txns:
                try:
                    raw_amount = float(txn.get("amount", 0))
                except (TypeError, ValueError):
                    skipped += 1
                    continue
                if not math.isfinite(raw_amount) or raw_amount == 0:
                    skipped += 1
                    continue

                indicator = str(txn.get("creditDebitIndicator") or txn.get("type") or "Debit").strip().lower()
                if indicator == "credit" or (indicator not in {"debit", "credit"} and raw_amount > 0):
                    signed_amount = abs(raw_amount)
                    tx_type = "income"
                else:
                    signed_amount = -abs(raw_amount)
                    tx_type = "expense"

                desc_obj = txn.get("description")
                if isinstance(desc_obj, dict):
                    description = (desc_obj.get(language) or desc_obj.get("en") or desc_obj.get("ar") or "").strip()
                    search_desc = f"{desc_obj.get('en', '')} {desc_obj.get('ar', '')}".strip()
                else:
                    description = str(desc_obj or "").strip()
                    search_desc = description
                description = (description or "Fath Open Banking Transaction")[:120]

                merch_obj = txn.get("merchant")
                if isinstance(merch_obj, dict):
                    merchant = (merch_obj.get(language) or merch_obj.get("en") or merch_obj.get("ar") or description).strip()
                else:
                    merchant = str(merch_obj or description).strip()
                merchant = (merchant or description)[:120]

                raw_date = str(txn.get("bookingDateTime") or txn.get("transaction_date") or date.today().isoformat())[:10]
                try:
                    date.fromisoformat(raw_date)
                except ValueError:
                    raw_date = date.today().isoformat()

                fath_cat = str(txn.get("category") or "")
                if fath_cat in CATEGORIES:
                    category = fath_cat
                else:
                    category = categorize_transaction(f"{search_desc} {merchant}")
                    if category == "Other" and tx_type == "income":
                        category = "Income"

                txn_id = txn.get("transactionId") or txn.get("id") or ""
                external_id = str(txn.get("referenceNumber") or txn.get("external_id") or f"fath-{txn_id}")[:120]

                existing_tx = connection.execute(
                    "SELECT 1 FROM transactions WHERE user_id = ? AND external_id = ?",
                    (user_id, external_id),
                ).fetchone()
                if existing_tx:
                    skipped += 1
                    continue

                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO transactions
                        (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'fath_open_banking', ?)
                    """,
                    (
                        user_id,
                        sw_account_id,
                        description,
                        merchant,
                        signed_amount,
                        category,
                        tx_type,
                        raw_date,
                        external_id,
                    ),
                )
                if cursor.rowcount:
                    imported += 1
                else:
                    skipped += 1

        connection.execute(
            """
            INSERT INTO import_batches (user_id, source, total_rows, imported_count, skipped_count, status)
            VALUES (?, 'fath_open_banking', ?, ?, ?, 'completed')
            """,
            (user_id, imported + skipped, imported, skipped),
        )
        log_event(
            connection,
            user_id,
            "fath_bank_synced",
            f"accounts={len(account_txns_pairs)}, imported={imported}, skipped={skipped}",
        )

    flash(
        "تم ربط حسابك البنكي وجلب المعاملات بنجاح"
        if language == "ar"
        else "Bank account linked and transactions synced successfully",
        "success",
    )
    return redirect(url_for("dashboard"))


@app.route("/connect/fath/disconnect", methods=["POST"])
@login_required
@csrf_protected
def disconnect_fath():
    access_token = session.pop("fath_access_token", None)
    session.pop("fath_code_verifier", None)
    if access_token:
        revoke_token(access_token)
    with get_connection() as connection:
        log_event(connection, session["user_id"], "fath_oauth_disconnected", "smart_wealth_client")
    language = _current_language()
    flash(
        "تم فصل الحساب البنكي المرتبط عبر فتح."
        if language == "ar"
        else "Fath bank account disconnected.",
        "success",
    )
    return redirect(url_for("dashboard"))


@app.route("/export")
@login_required
def export_csv():
    with get_connection() as connection:
        transactions = connection.execute(
            """
            SELECT transaction_date, description, merchant, amount, category, type, source
            FROM transactions WHERE user_id = ? ORDER BY transaction_date DESC, id DESC
            """,
            (session["user_id"],),
        ).fetchall()
        log_event(connection, session["user_id"], "csv_exported")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Description", "Merchant", "Amount", "Category", "Type", "Source"])
    writer.writerows([tuple(transaction) for transaction in transactions])
    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=smart_wealth_transactions.csv"},
    )


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5002)))
