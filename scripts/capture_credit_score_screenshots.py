"""Generate high-resolution Retina screenshots of the Shariah Credit Score feature."""

import os
import sys
import time
import subprocess
import threading
from datetime import date, timedelta
from pathlib import Path
from werkzeug.security import generate_password_hash

# Ensure project root in sys.path
PROJECT_ROOT = Path("/Users/yamen/finance_project_updated")
sys.path.insert(0, str(PROJECT_ROOT))

SCREENSHOT_DB = "/tmp/screenshot_credit_score.db"
if os.path.exists(SCREENSHOT_DB):
    os.remove(SCREENSHOT_DB)

os.environ["SMART_WEALTH_DATABASE"] = SCREENSHOT_DB
os.environ["SECRET_KEY"] = "screenshot-shariah-key-456"
os.environ["SESSION_COOKIE_SECURE"] = "false"

import database
from app import app

database.init_db()

today = date.today()

with database.get_connection() as conn:
    # 1. User 1 (Prime Profile - Yamen)
    conn.execute(
        "INSERT INTO users (id, username, password_hash) VALUES (1, 'Yamen', ?)",
        (generate_password_hash("password123"),)
    )
    conn.execute(
        "INSERT INTO accounts (id, user_id, name, account_type, currency, opening_balance_cents) VALUES "
        "(1, 1, 'حساب الراجحي الجاري (Checking)', 'checking', 'SAR', 2450000),"
        "(2, 1, 'محفظة الإنماء الاستثمارية (Savings)', 'savings', 'SAR', 5800000)"
    )
    conn.execute(
        "INSERT INTO savings_goals (id, user_id, name, target_amount, current_amount, target_date) VALUES "
        "(1, 1, 'صندوق الطوارئ (Emergency Fund)', 60000.0, 42000.0, '2027-01-01'),"
        "(2, 1, 'رحلة الحج والعمرة (Hajj & Umrah)', 25000.0, 18500.0, '2026-12-01')"
    )

    # 6 months of steady financial history
    for m in range(6, -1, -1):
        m_date = (today.replace(day=1) - timedelta(days=m * 30)).replace(day=1)
        m_str = m_date.strftime("%Y-%m")

        # Income
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'إيداع راتب شهري (Monthly Payroll)', 'شركة التقنية المالية', 24000.0, 'Income', 'income', ?, 'manual', ?)",
            (f"{m_str}-27", f"sal-{m}")
        )
        # Recurring SADAD Bills
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'فاتورة سداد اتصالات STC (Fiber)', 'STC Telecom', -350.0, 'Bills & Utilities', 'expense', ?, 'manual', ?)",
            (f"{m_str}-28", f"stc-{m}")
        )
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'فاتورة سداد الكهرباء السعودية', 'SEC Electricity', -290.0, 'Bills & Utilities', 'expense', ?, 'manual', ?)",
            (f"{m_str}-22", f"sec-{m}")
        )
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'فاتورة سداد المياه الوطنية', 'NWC Water', -85.0, 'Bills & Utilities', 'expense', ?, 'manual', ?)",
            (f"{m_str}-25", f"nwc-{m}")
        )
        # Tabby installment
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'قسط تابي بدون فوائد (Tabby installment)', 'Tabby', -280.0, 'Other', 'expense', ?, 'manual', ?)",
            (f"{m_str}-05", f"tabby-{m}")
        )
        # Everyday groceries & dining
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'أسواق التميمي تموينات (Tamimi Markets)', 'Tamimi', -480.0, 'Food & Coffee', 'expense', ?, 'manual', ?)",
            (f"{m_str}-10", f"tamimi-{m}")
        )
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (1, 1, 'مطعم البيك عشاء (Albaik)', 'Albaik', -48.0, 'Food & Coffee', 'expense', ?, 'manual', ?)",
            (f"{m_str}-15", f"albaik-{m}")
        )
        # Goal contribution
        conn.execute(
            "INSERT INTO savings_goal_contributions (goal_id, user_id, amount, contributed_on) VALUES (1, 1, 3000.0, ?)",
            (f"{m_str}-28",)
        )

    # 2. User 2 (Flagged Infraction Profile for Screening Visuals)
    conn.execute(
        "INSERT INTO users (id, username, password_hash) VALUES (2, 'FlaggedDemo', ?)",
        (generate_password_hash("password123"),)
    )
    conn.execute(
        "INSERT INTO accounts (id, user_id, name, account_type, currency, opening_balance_cents) VALUES "
        "(3, 2, 'حساب تجريبي (Checking)', 'checking', 'SAR', 850000)"
    )
    for m in range(4, -1, -1):
        m_date = (today.replace(day=1) - timedelta(days=m * 30)).replace(day=1)
        m_str = m_date.strftime("%Y-%m")
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (2, 3, 'إيداع دخل شهري (Monthly Deposit)', 'شركة', 12000.0, 'Income', 'income', ?, 'manual', ?)",
            (f"{m_str}-27", f"f-sal-{m}")
        )
        conn.execute(
            "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
            "VALUES (2, 3, 'فاتورة سداد اتصالات STC', 'STC', -280.0, 'Bills & Utilities', 'expense', ?, 'manual', ?)",
            (f"{m_str}-28", f"f-stc-{m}")
        )
    # Add flagged haram transactions for user 2
    conn.execute(
        "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
        "VALUES (2, 3, 'Online Betting Platform (Betting)', 'Gambling', -950.0, 'Other', 'expense', ?, 'manual', 'h1')",
        ((today - timedelta(days=12)).strftime("%Y-%m-%d"),)
    )
    conn.execute(
        "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
        "VALUES (2, 3, 'Duty Free Liquor Store (Alcohol)', 'Alcohol Store', -620.0, 'Other', 'expense', ?, 'manual', 'h2')",
        ((today - timedelta(days=20)).strftime("%Y-%m-%d"),)
    )
    conn.execute(
        "INSERT INTO transactions (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id) "
        "VALUES (2, 3, 'Overdue Interest Penalty Charge (Riba)', 'Penalty Fee', -150.0, 'Other', 'expense', ?, 'manual', 'h3')",
        ((today - timedelta(days=35)).strftime("%Y-%m-%d"),)
    )

# Helper route to set login session for screenshot capture
@app.route("/screenshot-login/<int:uid>/<lang>/<path:dest>")
def screenshot_login_handler(uid, lang, dest):
    from flask import session, redirect
    session["user_id"] = uid
    session["username"] = "Yamen" if uid == 1 else "FlaggedDemo"
    session["language"] = lang
    return redirect("/" if dest == "home" else f"/{dest}")

# Start Flask server in background thread
server_thread = threading.Thread(target=lambda: app.run(port=5003, use_reloader=False), daemon=True)
server_thread.start()
time.sleep(2)

print("Server started on port 5003.")

output_dir = PROJECT_ROOT / "screenshots"
output_dir.mkdir(parents=True, exist_ok=True)

brave_bin = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"

screenshot_tasks = [
    {
        "name": "07_shariah_credit_score_arabic.png",
        "url": "http://127.0.0.1:5003/screenshot-login/1/ar/credit-score",
        "size": "1440,1100",
        "scale": 2,
    },
    {
        "name": "08_shariah_credit_score_english.png",
        "url": "http://127.0.0.1:5003/screenshot-login/1/en/credit-score",
        "size": "1440,1100",
        "scale": 2,
    },
    {
        "name": "09_shariah_credit_score_mobile_arabic.png",
        "url": "http://127.0.0.1:5003/screenshot-login/1/ar/credit-score",
        "size": "480,1180",
        "scale": 2,
        "mobile": True,
    },
    {
        "name": "10_shariah_credit_score_mobile_english.png",
        "url": "http://127.0.0.1:5003/screenshot-login/1/en/credit-score",
        "size": "480,1180",
        "scale": 2,
        "mobile": True,
    },
    {
        "name": "11_shariah_screening_audit_flagged.png",
        "url": "http://127.0.0.1:5003/screenshot-login/2/ar/credit-score",
        "size": "1440,1100",
        "scale": 2,
    },
]

for s in screenshot_tasks:
    target_path = str(output_dir / s["name"])
    cmd = [
        brave_bin,
        "--headless=new",
        f"--screenshot={target_path}",
        f"--window-size={s['size']}",
        f"--force-device-scale-factor={s['scale']}",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=3000",
    ]
    if s.get("mobile"):
        cmd.append(
            '--user-agent=Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
        )
    cmd.append(s["url"])

    print(f"Capturing {s['name']}...")
    subprocess.run(cmd, capture_output=True)
    if os.path.exists(target_path):
        size_kb = os.path.getsize(target_path) / 1024
        print(f" Saved: {s['name']} ({size_kb:.1f} KB)")
    else:
        print(f" Failed to capture {s['name']}")

print("All screenshots generated successfully!")
