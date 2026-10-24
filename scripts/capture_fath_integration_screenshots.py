"""Generate high-resolution Retina LinkedIn screenshots of the Smart Wealth × Fath Open Banking integration."""

import os
import subprocess
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from werkzeug.security import generate_password_hash

PROJECT_ROOT = Path("/Users/yamen/finance_project_updated")
sys.path.insert(0, str(PROJECT_ROOT))

SCREENSHOT_DB = str(PROJECT_ROOT / "screenshots" / "_temp_fath_screenshot.db")
if os.path.exists(SCREENSHOT_DB):
    os.remove(SCREENSHOT_DB)

os.environ["SMART_WEALTH_DATABASE"] = SCREENSHOT_DB
os.environ["SECRET_KEY"] = "screenshot-fath-integration-key"
os.environ["SESSION_COOKIE_SECURE"] = "false"

import database
from app import app
from fath_client import build_authorization_url, generate_pkce_pair

database.init_db()

today = date.today()
m_str = today.strftime("%Y-%m")

with database.get_connection() as conn:
    conn.execute(
        "INSERT INTO users (id, username, password_hash) VALUES (1, 'Yamen', ?)",
        (generate_password_hash("password123"),),
    )
    conn.execute(
        "INSERT INTO accounts (id, user_id, name, account_type, currency, opening_balance_cents) VALUES "
        "(1, 1, 'مصرف الراجحي (7519)', 'checking', 'SAR', 2450000),"
        "(2, 1, 'البنك الأهلي السعودي (4402)', 'savings', 'SAR', 5800000)"
    )
    conn.execute(
        "INSERT INTO budgets (user_id, category, amount, period_start) VALUES "
        "(1, 'Food & Coffee', 1800.0, ?),"
        "(1, 'Bills & Utilities', 1200.0, ?),"
        "(1, 'Transportation', 900.0, ?)",
        (today.replace(day=1).isoformat(), today.replace(day=1).isoformat(), today.replace(day=1).isoformat()),
    )
    conn.execute(
        "INSERT INTO savings_goals (id, user_id, name, target_amount, current_amount, target_date) VALUES "
        "(1, 1, 'صندوق الطوارئ (Emergency Fund)', 60000.0, 42000.0, '2027-01-01'),"
        "(2, 1, 'محفظة الأسهم الشرعية (Halal ETF)', 35000.0, 24500.0, '2026-12-15')"
    )

    sample_txs = [
        ("إيداع راتب شهري — أرامكو (Monthly Payroll)", "Saudi Aramco", 24500.0, "Income", "income", f"{m_str}-01", "fath-tx-1"),
        ("تموينات أسواق التميمي (Tamimi Markets)", "Tamimi Markets", -485.0, "Food & Coffee", "expense", f"{m_str}-02", "fath-tx-2"),
        ("فاتورة سداد الكهرباء السعودية (SEC Bill)", "SEC", -320.0, "Bills & Utilities", "expense", f"{m_str}-03", "fath-tx-3"),
        ("فاتورة سداد الاتصالات STC Fiber", "STC", -345.0, "Bills & Utilities", "expense", f"{m_str}-04", "fath-tx-4"),
        ("مكتبة جرير — ملحقات تقنية (Jarir Bookstore)", "Jarir", -499.0, "Education & Electronics", "expense", f"{m_str}-05", "fath-tx-5"),
        ("أوبر — مشوار المطار (Uber Ride)", "Uber", -115.0, "Transportation", "expense", f"{m_str}-06", "fath-tx-6"),
        ("قهوة مختصة — خطوة جمل (Camel Step Coffee)", "Camel Step", -38.0, "Food & Coffee", "expense", f"{m_str}-07", "fath-tx-7"),
    ]
    for desc, merch, amt, cat, ttype, tdate, ext_id in sample_txs:
        conn.execute(
            """
            INSERT INTO transactions
                (user_id, account_id, description, merchant, amount, category, type, transaction_date, source, external_id)
            VALUES (1, 1, ?, ?, ?, ?, ?, ?, 'fath_open_banking', ?)
            """,
            (desc, merch, amt, cat, ttype, tdate, ext_id),
        )


@app.route("/screenshot-fath/<lang>/<state_mode>")
def screenshot_fath_state(lang: str, state_mode: str):
    from flask import flash, redirect, session

    session.clear()
    session["user_id"] = 1
    session["username"] = "Yamen"
    session["language"] = lang

    if state_mode == "connected":
        session["fath_access_token"] = "fath_at_live_demo_token_smart_wealth"
        flash(
            "تم ربط حسابك البنكي وجلب المعاملات بنجاح"
            if lang == "ar"
            else "Bank account linked and transactions synced successfully",
            "success",
        )
    return redirect("/")


server_thread = threading.Thread(
    target=lambda: app.run(port=5004, use_reloader=False),
    daemon=True,
)
server_thread.start()
time.sleep(2)

output_dir = PROJECT_ROOT / "screenshots"
output_dir.mkdir(parents=True, exist_ok=True)

_, challenge = generate_pkce_pair()
fath_consent_url_ar = build_authorization_url(challenge, state="smart_wealth_pkce_demo") + "&lang=ar"
fath_consent_url_en = build_authorization_url(challenge, state="smart_wealth_pkce_demo") + "&lang=en"

brave_bin = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"

screenshot_tasks = [
    {
        "name": "12_fath_integration_unconnected_ar.png",
        "url": "http://127.0.0.1:5004/screenshot-fath/ar/unconnected",
        "size": "1440,1850",
        "scale": 2,
    },
    {
        "name": "13_fath_integration_unconnected_en.png",
        "url": "http://127.0.0.1:5004/screenshot-fath/en/unconnected",
        "size": "1440,1850",
        "scale": 2,
    },
    {
        "name": "14_fath_oauth_consent_smart_wealth_ar.png",
        "url": fath_consent_url_ar,
        "size": "1440,1020",
        "scale": 2,
    },
    {
        "name": "15_fath_oauth_consent_smart_wealth_en.png",
        "url": fath_consent_url_en,
        "size": "1440,1020",
        "scale": 2,
    },
    {
        "name": "16_fath_integration_connected_synced_ar.png",
        "url": "http://127.0.0.1:5004/screenshot-fath/ar/connected",
        "size": "1440,1850",
        "scale": 2,
    },
    {
        "name": "17_fath_integration_connected_synced_en.png",
        "url": "http://127.0.0.1:5004/screenshot-fath/en/connected",
        "size": "1440,1850",
        "scale": 2,
    },
]

for task in screenshot_tasks:
    target_path = str(output_dir / task["name"])
    cmd = [
        brave_bin,
        "--headless=new",
        f"--screenshot={target_path}",
        f"--window-size={task['size']}",
        f"--force-device-scale-factor={task['scale']}",
        "--hide-scrollbars",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=3000",
        task["url"],
    ]
    print(f"Capturing {task['name']}...")
    subprocess.run(cmd, capture_output=True)
    if os.path.exists(target_path):
        size_kb = os.path.getsize(target_path) / 1024
        print(f"  Saved: {task['name']} ({size_kb:.1f} KB)")
    else:
        print(f"  Failed: {task['name']}")

if os.path.exists(SCREENSHOT_DB):
    os.remove(SCREENSHOT_DB)
print("Done!")
