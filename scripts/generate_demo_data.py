"""Synthetic data generator for Smart Wealth.

Generates realistic Saudi user profiles with 6-12 months of financial history,
including checking/savings accounts, savings goals, contributions, and transactions.
Uses Faker with ar_SA locale and writes through database.get_connection().
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
import random
import sys
import uuid
from pathlib import Path
from werkzeug.security import generate_password_hash

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from faker import Faker
from database import get_connection, init_db, log_event

fake = Faker("ar_SA")
# Fallback generator for English/ascii slugs and numbers when needed
fake_en = Faker("en_US")

# Merchant catalog matching existing CATEGORIES keywords in app.py + Saudi context
SAUDI_MERCHANTS = {
    "Food & Coffee": [
        {"name": "ستاربكس (Starbucks)", "category": "Food & Coffee", "min": 18.0, "max": 45.0},
        {"name": "أسواق بندة (Panda Hypermarket)", "category": "Food & Coffee", "min": 120.0, "max": 650.0},
        {"name": "أسواق التميمي (Tamimi Markets)", "category": "Food & Coffee", "min": 95.0, "max": 520.0},
        {"name": "مطعم البيك (Albaik)", "category": "Food & Coffee", "min": 24.0, "max": 68.0},
        {"name": "ماكدونالدز (McDonalds)", "category": "Food & Coffee", "min": 28.0, "max": 65.0},
        {"name": "تطبيق هنقرستيشن (Hungerstation)", "category": "Food & Coffee", "min": 45.0, "max": 140.0},
        {"name": "شاورما كلاسك (Shawarma)", "category": "Food & Coffee", "min": 18.0, "max": 52.0},
    ],
    "Transportation": [
        {"name": "محطة الدريس بنزين (Gas Station)", "category": "Transportation", "min": 90.0, "max": 160.0},
        {"name": "أوبر مشوار (Uber)", "category": "Transportation", "min": 22.0, "max": 85.0},
        {"name": "كريم مشوار (Careem)", "category": "Transportation", "min": 25.0, "max": 90.0},
    ],
    "Bills & Utilities": [
        {"name": "فاتورة سداد اتصالات STC (stc bill)", "category": "Bills & Utilities", "min": 250.0, "max": 450.0},
        {"name": "فاتورة سداد الكهرباء السعودية (electricity)", "category": "Bills & Utilities", "min": 180.0, "max": 550.0},
        {"name": "فاتورة سداد المياه الوطنية (water bill)", "category": "Bills & Utilities", "min": 60.0, "max": 180.0},
    ],
    "Education & Electronics": [
        {"name": "مكتبة جرير كتب وإلكترونيات (Jarir)", "category": "Education & Electronics", "min": 85.0, "max": 950.0},
        {"name": "إكسترا إلكترونيات (Extra)", "category": "Education & Electronics", "min": 150.0, "max": 1800.0},
    ],
    "Installments_Ethical": [
        {"name": "قسط تابي الشهري (Tabby installment)", "category": "Other", "min": 150.0, "max": 450.0},
        {"name": "دفعة تمارا بدون فوائد (Tamara payment)", "category": "Other", "min": 120.0, "max": 400.0},
    ],
    "Flagged_Haram_Testing": [
        {"name": "Online Betting Platform (Betting)", "category": "Other", "min": 200.0, "max": 1200.0, "flag": "gambling"},
        {"name": "Duty Free Liquor Store (Alcohol)", "category": "Other", "min": 150.0, "max": 600.0, "flag": "alcohol"},
        {"name": "Overdue Interest Penalty Charge (Riba)", "category": "Other", "min": 50.0, "max": 250.0, "flag": "interest"},
    ],
}

SAVINGS_GOAL_NAMES = [
    "صندوق الطوارئ (Emergency Fund)",
    "رحلة الحج والعمرة (Hajj & Umrah)",
    "دفعة أولى لشراء منزل (Home Down Payment)",
    "صندوق الزواج (Wedding Fund)",
    "تجديد السيارة (Car Upgrade)",
]


def generate_single_user(user_index: int, total_months: int = 9, profile_type: str = "prime") -> dict[str, object]:
    """Generate a single user profile with accounts, goals, contributions, and transactions."""
    raw_name = fake.name()
    username = f"user_{user_index:02d}_{fake_en.user_name()[:6]}"
    password_hash = generate_password_hash("demo1234")

    today = date.today()
    start_date = (today.replace(day=1) - timedelta(days=total_months * 30)).replace(day=1)

    with get_connection() as connection:
        # 1. Insert User
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        user_id = cursor.lastrowid
        log_event(connection, user_id, "demo_user_created", f"profile_type={profile_type}")

        # 2. Insert Accounts
        checking_cents = random.randint(5_000_00, 30_000_00) if profile_type != "stressed" else random.randint(500_00, 3_000_00)
        account_cursor = connection.execute(
            """INSERT INTO accounts (user_id, name, account_type, currency, opening_balance_cents)
            VALUES (?, 'الحساب الجاري الرئيسي (Checking)', 'checking', 'SAR', ?)""",
            (user_id, checking_cents),
        )
        checking_id = account_cursor.lastrowid

        savings_id = None
        if profile_type in {"prime", "average"}:
            savings_cents = random.randint(15_000_00, 70_000_00) if profile_type == "prime" else random.randint(2_000_00, 10_000_00)
            sav_cur = connection.execute(
                """INSERT INTO accounts (user_id, name, account_type, currency, opening_balance_cents)
                VALUES (?, 'محفظة الادخار (Savings)', 'savings', 'SAR', ?)""",
                (user_id, savings_cents),
            )
            savings_id = sav_cur.lastrowid

        # 3. Insert Savings Goals & Contributions
        if profile_type in {"prime", "average"}:
            goal_name = random.choice(SAVINGS_GOAL_NAMES)
            target_amount = random.choice([20_000.0, 35_000.0, 50_000.0])
            target_date = (today + timedelta(days=random.randint(180, 500))).strftime("%Y-%m-%d")
            goal_cur = connection.execute(
                """INSERT INTO savings_goals (user_id, name, target_amount, current_amount, target_date)
                VALUES (?, ?, ?, 0, ?)""",
                (user_id, goal_name, target_amount, target_date),
            )
            goal_id = goal_cur.lastrowid

            # Generate monthly contributions
            cumulative_saved = 0.0
            contrib_months = total_months if profile_type == "prime" else total_months // 2
            for m in range(contrib_months):
                c_date = (start_date + timedelta(days=m * 30 + 28)).strftime("%Y-%m-%d")
                c_amt = round(random.uniform(500.0, 2000.0), 2)
                cumulative_saved += c_amt
                connection.execute(
                    """INSERT INTO savings_goal_contributions (goal_id, user_id, amount, contributed_on)
                    VALUES (?, ?, ?, ?)""",
                    (goal_id, user_id, c_amt, c_date),
                )
            connection.execute(
                "UPDATE savings_goals SET current_amount = ? WHERE id = ?",
                (cumulative_saved, goal_id),
            )

        # 4. Insert Transactions across the timeline
        base_salary = random.choice([14_000.0, 18_500.0, 24_000.0, 32_000.0]) if profile_type != "stressed" else random.choice([4_500.0, 6_000.0])
        tx_rows = []

        current_month_cursor = start_date
        while current_month_cursor <= today:
            month_str = current_month_cursor.strftime("%Y-%m")

            # Monthly Salary Deposit (typically 27th in Saudi Arabia)
            salary_day = 27
            if profile_type == "prime":
                salary_amount = base_salary
            elif profile_type == "average":
                salary_amount = round(base_salary + random.uniform(-400.0, 600.0), 2)
            else:
                # Stressed / volatile income
                salary_amount = round(base_salary * random.uniform(0.6, 1.3), 2) if random.random() > 0.15 else 0.0

            if salary_amount > 0:
                salary_date = f"{month_str}-{salary_day:02d}"
                tx_rows.append((
                    user_id, checking_id, "راتب شهري (Monthly Salary Transfer)",
                    "شركة التقنية المالية", salary_amount, "Income", "income",
                    salary_date, "transfer", "demo", f"demo-sal-{user_id}-{month_str}"
                ))

            # Optional freelance income for prime/average
            if profile_type in {"prime", "average"} and random.random() < 0.35:
                freelance_amt = round(random.uniform(1500.0, 5000.0), 2)
                f_date = f"{month_str}-{random.randint(5, 20):02d}"
                tx_rows.append((
                    user_id, checking_id, "مشروع استشاري تقني (Freelance Transfer)",
                    "عميل مستقل", freelance_amt, "Income", "income",
                    f_date, "transfer", "demo", f"demo-free-{user_id}-{month_str}-{uuid.uuid4().hex[:6]}"
                ))

            # Regular Utility & Bill Payments (SADAD)
            bill_configs = [
                ("فاتورة سداد اتصالات STC (stc bill)", 18, round(random.uniform(220.0, 380.0), 2)),
                ("فاتورة سداد الكهرباء السعودية (electricity)", 22, round(random.uniform(180.0, 420.0), 2)),
                ("فاتورة سداد المياه الوطنية (water bill)", 25, round(random.uniform(50.0, 120.0), 2)),
            ]
            for b_desc, b_day, b_amt in bill_configs:
                # Prime pays every month; average pays 90%; stressed skips 40%
                pay_probability = 1.0 if profile_type == "prime" else (0.90 if profile_type == "average" else 0.60)
                if random.random() <= pay_probability:
                    bill_date = f"{month_str}-{b_day:02d}"
                    tx_rows.append((
                        user_id, checking_id, b_desc, "SADAD", -b_amt, "Bills & Utilities", "expense",
                        bill_date, "sadad", "demo", f"demo-bill-{user_id}-{month_str}-{b_day}"
                    ))

            # Installment / BNPL payments
            if profile_type in {"prime", "average"} and random.random() < 0.70:
                inst_item = random.choice(SAUDI_MERCHANTS["Installments_Ethical"])
                inst_amt = round(random.uniform(inst_item["min"], inst_item["max"]), 2)
                inst_date = f"{month_str}-{random.randint(1, 10):02d}"
                tx_rows.append((
                    user_id, checking_id, inst_item["name"], "Tabby/Tamara", -inst_amt, "Other", "expense",
                    inst_date, "card", "demo", f"demo-inst-{user_id}-{month_str}-{uuid.uuid4().hex[:6]}"
                ))

            # Discretionary Everyday Expenses (Food, Transport, Tech)
            expense_count = random.randint(10, 22) if profile_type != "stressed" else random.randint(6, 14)
            for _ in range(expense_count):
                cat_group = random.choices(
                    ["Food & Coffee", "Transportation", "Education & Electronics"],
                    weights=[0.60, 0.25, 0.15],
                    k=1
                )[0]
                m_info = random.choice(SAUDI_MERCHANTS[cat_group])
                exp_amt = round(random.uniform(m_info["min"], m_info["max"]), 2)
                exp_day = random.randint(1, 28)
                exp_date = f"{month_str}-{exp_day:02d}"
                tx_rows.append((
                    user_id, checking_id, m_info["name"], m_info["name"].split()[0], -exp_amt,
                    m_info["category"], "expense", exp_date, "card", "demo",
                    f"demo-tx-{user_id}-{uuid.uuid4().hex[:10]}"
                ))

            # Flagged synthetic test transactions for testing the Shariah screening engine
            if profile_type == "flagged" and random.random() < 0.50:
                h_info = random.choice(SAUDI_MERCHANTS["Flagged_Haram_Testing"])
                h_amt = round(random.uniform(h_info["min"], h_info["max"]), 2)
                h_date = f"{month_str}-{random.randint(1, 28):02d}"
                tx_rows.append((
                    user_id, checking_id, h_info["name"], "Flagged Merchant", -h_amt, "Other", "expense",
                    h_date, "card", "demo", f"demo-haram-{user_id}-{uuid.uuid4().hex[:10]}"
                ))

            # Advance to next month
            next_month = current_month_cursor.month + 1
            next_year = current_month_cursor.year + (next_month > 12)
            next_month = 1 if next_month > 12 else next_month
            current_month_cursor = date(next_year, next_month, 1)

        # Batch insert transactions
        connection.executemany(
            """INSERT INTO transactions (
                user_id, account_id, description, merchant, amount, category,
                type, transaction_date, payment_method, source, external_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            tx_rows,
        )

        return {
            "user_id": user_id,
            "username": username,
            "profile_type": profile_type,
            "transaction_count": len(tx_rows),
        }


def generate_dataset(num_users: int = 50, months: int = 9) -> list[dict[str, object]]:
    """Generate 50 diverse synthetic profiles."""
    init_db()
    profiles = []

    # Distribution:
    # 25 Prime profiles (Halal, high regularity, consistent savings)
    # 15 Average profiles (Halal, moderate consistency)
    # 5 Stressed profiles (Volatile income, irregular payments)
    # 5 Flagged profiles (Synthetic test cases with flagged transactions for Shariah screen verification)
    archetypes = (
        ["prime"] * 25
        + ["average"] * 15
        + ["stressed"] * 5
        + ["flagged"] * 5
    )
    # Adjust count if user requested different number
    if len(archetypes) != num_users:
        archetypes = [archetypes[i % len(archetypes)] for i in range(num_users)]

    for idx, p_type in enumerate(archetypes, start=1):
        m_span = random.randint(max(6, months - 2), min(12, months + 2))
        res = generate_single_user(user_index=idx, total_months=m_span, profile_type=p_type)
        profiles.append(res)
        print(f"[{idx:02d}/{num_users}] Created {res['username']} ({res['profile_type']}) with {res['transaction_count']} transactions over {m_span} months.")

    return profiles


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic Saudi financial profiles for Smart Wealth")
    parser.add_argument("--users", type=int, default=50, help="Number of profiles to generate (default: 50)")
    parser.add_argument("--months", type=int, default=9, help="Average month history per profile (default: 9)")
    args = parser.parse_args()

    print(f"Starting synthetic data generation: {args.users} profiles with ~{args.months} months of history...")
    results = generate_dataset(num_users=args.users, months=args.months)
    total_tx = sum(int(str(r["transaction_count"])) for r in results)
    print(f"\nSuccessfully generated {len(results)} profiles and {total_tx} total transactions in the database.")
