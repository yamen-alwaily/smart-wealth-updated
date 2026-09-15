"""Shariah-Compliant Credit Scoring Engine for Smart Wealth.

Pure-Python, zero-dependency, explainable credit scoring model tailored
for Saudi personal finance. Evaluates financial behavior across four Shariah
and financial discipline pillars:
1. Halal Spending Screen (weights default: 35%)
2. SADAD & Recurring Utility Payment Regularity (weights default: 25%)
3. Monthly Income Stability (CV & cadence) (weights default: 20%)
4. Financial Discipline & Ethical Wealth Building (weights default: 20%)
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
import math
import os
import re
import sqlite3

# --- 1. Shariah Screening Catalog ---
HARAM_CATEGORIES: dict[str, dict[str, object]] = {
    "gambling": {
        "title_ar": "مقامرة ومراهنات",
        "title_en": "Gambling & Betting",
        "keywords": [
            "betting", "gambling", "casino", "poker", "lottery", "slot machine",
            "قمار", "مراهنات", "كازينو", "بوكر", "يانصيب", "ميسر", "رهان",
        ],
    },
    "alcohol": {
        "title_ar": "خمور ومشروبات كحولية",
        "title_en": "Alcohol & Liquor",
        "keywords": [
            "liquor", "alcohol", "wine", "beer", "brewery", "bar", "pub", "duty free liquor",
            "خمور", "كحول", "نبيذ", "بيرة", "مشروبات كحولية", "حانة", "بار",
        ],
    },
    "riba": {
        "title_ar": "فوائد ربوية وغرامات تأخير",
        "title_en": "Conventional Interest & Late Penalties",
        "keywords": [
            "overdue interest", "interest charge", "usury", "finance charge", "loan interest",
            "late interest penalty", "interest fee",
            "ربا", "فوائد ربوية", "فائدة ربوية", "غرامة تأخير ربوية", "فوائد بنكية", "فائدة تأخير",
        ],
    },
    "adult": {
        "title_ar": "أنشطة وترفيه محظور",
        "title_en": "Prohibited Entertainment",
        "keywords": [
            "nightclub", "adult entertainment", "escort",
            "ملهى ليلي", "أنشطة محظورة",
        ],
    },
}

UTILITY_KEYWORDS = [
    "stc", "mobily", "zain", "electricity", "water", "telecom", "utility", "utilities",
    "sadad", "bill", "fiber",
    "سداد", "كهرباء", "مياه", "فاتورة", "اتصالات", "ألياف", "موبايلي", "زين", "الكهرباء", "المياه",
]

ETHICAL_BNPL_KEYWORDS = [
    "tabby", "tamara", "تابي", "تمارا", "قسط تابي", "دفعة تمارا",
]

INCOME_KEYWORDS = [
    "salary", "payroll", "deposit", "freelance", "transfer", "bonus", "dividend",
    "راتب", "أجر", "مكافأة", "إيداع راتب", "دخل", "تحويل وارد", "أرباح",
]

TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)


def _matches_any_keyword(text: str, keywords: Sequence[str]) -> bool:
    """Match keyword against text as a whole token or multi-word phrase to avoid substring collisions."""
    text_folded = text.casefold()
    tokens = set(TOKEN_PATTERN.findall(text_folded))
    for kw in keywords:
        kw_clean = str(kw).strip().casefold()
        if not kw_clean:
            continue
        if " " in kw_clean:
            if kw_clean in text_folded:
                return True
        else:
            if kw_clean in tokens:
                return True
    return False


# --- 2. Configuration & Weights ---
def get_scoring_weights() -> dict[str, float]:
    """Retrieve weights from environment variables and normalize to 100%."""
    raw = {
        "halal": float(os.getenv("SHARIAH_WEIGHT_HALAL", "35")),
        "payment": float(os.getenv("SHARIAH_WEIGHT_PAYMENT", "25")),
        "income": float(os.getenv("SHARIAH_WEIGHT_INCOME", "20")),
        "discipline": float(os.getenv("SHARIAH_WEIGHT_DISCIPLINE", "20")),
    }
    cleaned = {k: max(0.0, v) for k, v in raw.items()}
    total = sum(cleaned.values())
    if total <= 0:
        return {"halal": 35.0, "payment": 25.0, "income": 20.0, "discipline": 20.0}
    return {k: round((v / total) * 100.0, 2) for k, v in cleaned.items()}


# --- 3. Grade Mapping ---
def get_score_grade(score: float) -> dict[str, str]:
    """Map numerical score (0-100) to Shariah credit grade and Apple design color tokens."""
    rounded = round(score, 1)
    if rounded >= 90.0:
        return {
            "grade": "A+",
            "title_ar": "ممتاز (توافق وملاءة عالية)",
            "title_en": "Excellent (Prime Compliance)",
            "color": "#34C759",  # Apple system green
            "badge_class": "badge-success",
            "tier_description_ar": "سجل مالي متوافق تماماً مع الشريعة وانضباط ادخاري استثنائي.",
            "tier_description_en": "Fully Shariah-compliant financial profile with exceptional savings discipline.",
        }
    elif rounded >= 80.0:
        return {
            "grade": "A",
            "title_ar": "جيد جداً (ملاءة قوية)",
            "title_en": "Very Good (Strong Standing)",
            "color": "#30B0C7",  # Apple system teal
            "badge_class": "badge-info",
            "tier_description_ar": "التزام ممتاز بالمعايير الشرعية وسداد مستقر للفواتير والالتزامات.",
            "tier_description_en": "High Shariah alignment with regular bill payment and steady cash flow.",
        }
    elif rounded >= 70.0:
        return {
            "grade": "B",
            "title_ar": "جيد (ملاءة مستقرة)",
            "title_en": "Good (Stable Standing)",
            "color": "#007AFF",  # Apple system blue
            "badge_class": "badge-primary",
            "tier_description_ar": "سلوك مالي سليم مع فرص لتعزيز الادخار وانتظام الفواتير.",
            "tier_description_en": "Sound financial behavior with room to strengthen savings cadence.",
        }
    elif rounded >= 60.0:
        return {
            "grade": "C",
            "title_ar": "مقبول (يحتاج متابعة)",
            "title_en": "Fair (Needs Monitoring)",
            "color": "#FF9500",  # Apple system orange
            "badge_class": "badge-warning",
            "tier_description_ar": "تذبذب في الدخل أو سداد الالتزامات يتطلب خطة مالية منضبطة.",
            "tier_description_en": "Income volatility or uneven payments requiring disciplined budgeting.",
        }
    else:
        return {
            "grade": "D",
            "title_ar": "يحتاج تحسين فوري",
            "title_en": "Needs Immediate Attention",
            "color": "#FF3B30",  # Apple system red
            "badge_class": "badge-danger",
            "tier_description_ar": "وجود معاملات غير متوافقة أو تعثر في الالتزامات المالية.",
            "tier_description_en": "Presence of non-compliant transactions or marked payment distress.",
        }


# --- 4. Sub-Score 1: Halal Spending Screen ---
def screen_halal_spending(transactions: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Scan transactions for prohibited categories, merchants, and interest charges."""
    flagged: list[dict[str, object]] = []
    total_expense = 0.0
    flagged_amount = 0.0

    for tx in transactions:
        amount = float(str(tx.get("amount", 0.0)))
        if amount >= 0 and str(tx.get("type", "")).lower() != "expense":
            continue

        abs_amount = abs(amount)
        total_expense += abs_amount

        search_fields = " ".join([
            str(tx.get("description", "")),
            str(tx.get("merchant", "")),
            str(tx.get("category", "")),
            str(tx.get("notes", "")),
        ]).casefold()

        # Match against haram catalog
        matched_rule = None
        for rule_key, rule in HARAM_CATEGORIES.items():
            if _matches_any_keyword(search_fields, rule["keywords"]):
                matched_rule = rule_key
                break

        if matched_rule:
            flagged_amount += abs_amount
            flagged.append({
                "id": tx.get("id"),
                "date": str(tx.get("transaction_date", "")),
                "description": str(tx.get("description", "")),
                "merchant": str(tx.get("merchant", "")),
                "amount": abs_amount,
                "rule": matched_rule,
                "category_title_ar": HARAM_CATEGORIES[matched_rule]["title_ar"],
                "category_title_en": HARAM_CATEGORIES[matched_rule]["title_en"],
            })

    halal_ratio = 1.0 - (flagged_amount / total_expense) if total_expense > 0 else 1.0
    halal_ratio = max(0.0, min(1.0, halal_ratio))

    if not flagged:
        sub_score = 100.0
        factors = [{
            "pillar": "halal",
            "factor_id": "halal_clean_slate",
            "title_ar": "سجل نقي 100% متوافق مع الشريعة",
            "title_en": "100% Shariah-Compliant Spending Record",
            "reason_ar": "لم يتم رصد أي معاملات مشبوهة، فوائد ربوية، أو أنشطة محظورة في سجلاتك المالية.",
            "reason_en": "Zero flagged transactions, conventional interest, or non-compliant spending detected.",
            "impact": "positive",
            "points": 100.0,
        }]
    else:
        infraction_deduction = len(flagged) * 25.0
        volume_deduction = (1.0 - halal_ratio) * 60.0
        sub_score = max(0.0, 100.0 - infraction_deduction - volume_deduction)
        factors = [{
            "pillar": "halal",
            "factor_id": "halal_flagged_infractions",
            "title_ar": f"رصد {len(flagged)} معاملة غير متوافقة شرعاً",
            "title_en": f"{len(flagged)} Non-Compliant Transaction(s) Flagged",
            "reason_ar": f"إجمالي مبالغ مشبوهة أو ربوية بقيمة {flagged_amount:,.2f} ر.س تؤثر سلباً على التقييم الشرعي.",
            "reason_en": f"Total non-compliant volume of {flagged_amount:,.2f} SAR impacting your Shariah alignment.",
            "impact": "negative",
            "points": round(sub_score, 1),
        }]

    return {
        "pillar": "halal",
        "sub_score": round(sub_score, 1),
        "halal_volume_ratio": round(halal_ratio * 100, 1),
        "flagged_count": len(flagged),
        "flagged_amount": round(flagged_amount, 2),
        "flagged_transactions": flagged,
        "factors": factors,
    }


# --- 5. Sub-Score 2: SADAD & Utility Regularity ---
def evaluate_payment_regularity(transactions: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Evaluate consistency, coverage, and interval rhythm of utility and SADAD bill payments."""
    utility_txs: list[dict[str, object]] = []
    all_dates: list[date] = []

    for tx in transactions:
        amount = float(str(tx.get("amount", 0.0)))
        tx_date_raw = str(tx.get("transaction_date", ""))
        try:
            d = date.fromisoformat(tx_date_raw)
            all_dates.append(d)
        except ValueError:
            continue

        if amount >= 0 and str(tx.get("type", "")).lower() != "expense":
            continue

        cat = str(tx.get("category", "")).casefold()
        desc = str(tx.get("description", "")).casefold()
        merchant = str(tx.get("merchant", "")).casefold()
        haystack = f"{cat} {desc} {merchant}"

        is_utility = (
            cat in ("bills & utilities", "فواتير وخدمات")
            or _matches_any_keyword(haystack, UTILITY_KEYWORDS)
        )
        if is_utility:
            utility_txs.append({
                "id": tx.get("id"),
                "date": d,
                "description": tx.get("description"),
                "amount": abs(amount),
            })

    factors: list[dict[str, object]] = []

    if not all_dates:
        return {
            "pillar": "payment",
            "sub_score": 50.0,
            "utility_count": 0,
            "coverage_ratio": 0.0,
            "factors": [{
                "pillar": "payment",
                "factor_id": "payment_no_history",
                "title_ar": "لا توجد بيانات معاملات كافية",
                "title_en": "Insufficient Transaction History",
                "reason_ar": "لم يتم العثور على تاريخ معاملات لتقييم انتظام سداد الفواتير.",
                "reason_en": "No transaction history found to evaluate recurring payment cadence.",
                "impact": "neutral",
                "points": 50.0,
            }],
        }

    min_date = min(all_dates)
    max_date = max(all_dates)
    active_span_days = max(1, (max_date - min_date).days)
    active_months = max(1, round(active_span_days / 30.0))

    if not utility_txs:
        sub_score = 45.0 if active_months >= 3 else 60.0
        factors.append({
            "pillar": "payment",
            "factor_id": "payment_no_bills",
            "title_ar": "لم يتم رصد فواتير خدمات أو سداد دورية",
            "title_en": "No Recurring SADAD/Utility Bills Detected",
            "reason_ar": "تسديد فواتير الخدمات (كهرباء، مياه، اتصالات) بانتظام عبر سداد يرفع تصنيفك الائتماني.",
            "reason_en": "Paying regular utility bills via SADAD provides verifiable proof of recurring reliability.",
            "impact": "neutral" if active_months < 2 else "negative",
            "points": sub_score,
        })
        return {
            "pillar": "payment",
            "sub_score": sub_score,
            "utility_count": 0,
            "coverage_ratio": 0.0,
            "factors": factors,
        }

    utility_txs.sort(key=lambda item: item["date"])
    months_with_bills = {f"{item['date'].year}-{item['date'].month:02d}" for item in utility_txs}
    coverage_ratio = min(1.0, len(months_with_bills) / active_months)

    intervals: list[int] = []
    for i in range(1, len(utility_txs)):
        gap = (utility_txs[i]["date"] - utility_txs[i - 1]["date"]).days
        if gap > 10:
            intervals.append(gap)

    coverage_score = coverage_ratio * 65.0

    if intervals:
        mean_interval = sum(intervals) / len(intervals)
        interval_variance = sum((x - mean_interval) ** 2 for x in intervals) / len(intervals)
        interval_std = math.sqrt(interval_variance)
        rhythm_score = 35.0 * max(0.0, min(1.0, 1.0 - (interval_std / 30.0)))
    else:
        rhythm_score = 25.0

    sub_score = min(100.0, max(20.0, coverage_score + rhythm_score))

    if coverage_ratio >= 0.8:
        factors.append({
            "pillar": "payment",
            "factor_id": "payment_excellent_cadence",
            "title_ar": "انتظام مثالي في سداد فواتير سداد والخدمات",
            "title_en": "Consistent SADAD & Utility Payment Cadence",
            "reason_ar": f"تم سداد الفواتير في {len(months_with_bills)} من أصل {active_months} شهراً بمعدل تغطية {coverage_ratio:.0%}.",
            "reason_en": f"Utility bills reliably settled across {len(months_with_bills)} of {active_months} active months ({coverage_ratio:.0%} coverage).",
            "impact": "positive",
            "points": round(sub_score, 1),
        })
    else:
        factors.append({
            "pillar": "payment",
            "factor_id": "payment_gap_detected",
            "title_ar": "فجوات دورية في سداد الفواتير الشهرية",
            "title_en": "Periodic Gaps in Utility Bill Settlements",
            "reason_ar": f"تم رصد فواتير في {len(months_with_bills)} شهراً فقط من أصل {active_months} شهراً من تاريخ الحساب.",
            "reason_en": f"Bills observed in {len(months_with_bills)} of {active_months} active months. Setting up autopay will boost this score.",
            "impact": "neutral" if coverage_ratio >= 0.5 else "negative",
            "points": round(sub_score, 1),
        })

    return {
        "pillar": "payment",
        "sub_score": round(sub_score, 1),
        "utility_count": len(utility_txs),
        "months_covered": len(months_with_bills),
        "active_months": active_months,
        "coverage_ratio": round(coverage_ratio * 100, 1),
        "factors": factors,
    }


# --- 6. Sub-Score 3: Monthly Income Stability ---
def evaluate_income_stability(transactions: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Calculate income stability using coefficient of variation (CV = std_dev / mean) and deposit cadence."""
    monthly_incomes: dict[str, float] = defaultdict(float)
    income_dates: list[date] = []
    total_income = 0.0

    for tx in transactions:
        amount = float(str(tx.get("amount", 0.0)))
        tx_type = str(tx.get("type", "")).lower()
        cat = str(tx.get("category", "")).casefold()
        desc = str(tx.get("description", "")).casefold()
        merchant = str(tx.get("merchant", "")).casefold()
        haystack = f"{cat} {desc} {merchant}"

        is_income = (
            amount > 0
            and (
                tx_type == "income"
                or cat in ("income", "دخل", "راتب")
                or _matches_any_keyword(haystack, INCOME_KEYWORDS)
            )
        )
        if is_income and amount > 0:
            total_income += amount
            tx_date_raw = str(tx.get("transaction_date", ""))
            try:
                d = date.fromisoformat(tx_date_raw)
                income_dates.append(d)
                month_key = f"{d.year}-{d.month:02d}"
                monthly_incomes[month_key] += amount
            except ValueError:
                continue

    factors: list[dict[str, object]] = []

    if not monthly_incomes:
        return {
            "pillar": "income",
            "sub_score": 30.0,
            "mean_income": 0.0,
            "cv": 1.0,
            "months_recorded": 0,
            "factors": [{
                "pillar": "income",
                "factor_id": "income_none_detected",
                "title_ar": "لم يتم رصد إيداعات دخل منتظمة",
                "title_en": "No Regular Income Deposits Detected",
                "reason_ar": "يلزم وجود إيداعات دخل أو رواتب منتظمة لإثبات الملاءة المالية والتدفق النقدي.",
                "reason_en": "Verifiable monthly payroll or regular deposits are essential for financial reliability.",
                "impact": "negative",
                "points": 30.0,
            }],
        }

    income_values = list(monthly_incomes.values())
    months_count = len(income_values)
    mean_income = sum(income_values) / months_count

    if months_count == 1:
        sub_score = 75.0
        factors.append({
            "pillar": "income",
            "factor_id": "income_single_month",
            "title_ar": "بيانات دخل لشهر واحد فقط",
            "title_en": "Single Month Income Baseline",
            "reason_ar": f"تم رصد إيداع بقيمة {mean_income:,.2f} ر.س. سيزداد تقييم الاستقرار مع توالي الأشهر.",
            "reason_en": f"Baseline income of {mean_income:,.2f} SAR registered. Score will strengthen with more monthly cycles.",
            "impact": "neutral",
            "points": sub_score,
        })
        return {
            "pillar": "income",
            "sub_score": sub_score,
            "mean_income": round(mean_income, 2),
            "cv": 0.0,
            "months_recorded": 1,
            "factors": factors,
        }

    variance = sum((x - mean_income) ** 2 for x in income_values) / months_count
    std_dev = math.sqrt(variance)
    cv = (std_dev / mean_income) if mean_income > 0 else 1.0

    if cv <= 0.08:
        sub_score = 98.0
        factors.append({
            "pillar": "income",
            "factor_id": "income_high_stability",
            "title_ar": "استقرار تدفق نقدي ممتاز (راتب ثابت)",
            "title_en": "Exceptional Income Stability (Predictable Payroll)",
            "reason_ar": f"متوسط دخل شهري {mean_income:,.2f} ر.س بمعدل تذبذب طفيف جداً ({cv:.1%}) يعكس أماناً مالياً رفيعاً.",
            "reason_en": f"Average monthly income of {mean_income:,.2f} SAR with negligible variance ({cv:.1%} CV).",
            "impact": "positive",
            "points": sub_score,
        })
    elif cv <= 0.20:
        sub_score = 88.0
        factors.append({
            "pillar": "income",
            "factor_id": "income_good_stability",
            "title_ar": "استقرار دخل شهري جيد جداً",
            "title_en": "Very Good Income Predictability",
            "reason_ar": f"متوسط دخل {mean_income:,.2f} ر.س مع تقلبات طفيفة ضمن النطاق الصحي ({cv:.1%}).",
            "reason_en": f"Monthly average of {mean_income:,.2f} SAR with low variation ({cv:.1%} CV).",
            "impact": "positive",
            "points": sub_score,
        })
    elif cv <= 0.40:
        sub_score = 72.0
        factors.append({
            "pillar": "income",
            "factor_id": "income_moderate_variance",
            "title_ar": "تذبذب معتدل في الدخل (عمولات أو عمل حر)",
            "title_en": "Moderate Income Volatility (Commissions / Freelance)",
            "reason_ar": f"تفاوت في إيداعات الدخل الشهرية بمعدل تذبذب ({cv:.1%}). بناء صندوق طوارئ يعزز الملاءة.",
            "reason_en": f"Monthly income fluctuates moderately ({cv:.1%} CV). An emergency cushion helps offset dry periods.",
            "impact": "neutral",
            "points": sub_score,
        })
    else:
        sub_score = max(35.0, 60.0 - (cv - 0.40) * 40.0)
        factors.append({
            "pillar": "income",
            "factor_id": "income_high_volatility",
            "title_ar": "تذبذب مرتفع في التدفقات النقدية الواردة",
            "title_en": "High Income Volatility",
            "reason_ar": f"تفاوت حاد في مواعيد ومبالغ الدخل بمعدل تذبذب ({cv:.1%}) يرفع من مخاطر السيولة.",
            "reason_en": f"Significant income variance ({cv:.1%} CV) introduces liquidity planning challenges.",
            "impact": "negative",
            "points": round(sub_score, 1),
        })

    return {
        "pillar": "income",
        "sub_score": round(sub_score, 1),
        "mean_income": round(mean_income, 2),
        "cv": round(cv, 3),
        "months_recorded": months_count,
        "factors": factors,
    }


# --- 7. Sub-Score 4: Financial Discipline & Wealth Building ---
def evaluate_financial_discipline(
    transactions: Sequence[Mapping[str, object]],
    savings_goals: Sequence[Mapping[str, object]] | None = None,
    contributions: Sequence[Mapping[str, object]] | None = None,
) -> dict[str, object]:
    """Assess active savings habits, savings rate, and ethical installment management."""
    savings_goals = savings_goals or []
    contributions = contributions or []

    total_income = 0.0
    total_expense = 0.0
    bnpl_payments: list[dict[str, object]] = []

    for tx in transactions:
        amount = float(str(tx.get("amount", 0.0)))
        tx_type = str(tx.get("type", "")).lower()

        if amount > 0 or tx_type == "income":
            total_income += abs(amount)
        else:
            total_expense += abs(amount)

        desc = str(tx.get("description", "")).casefold()
        if _matches_any_keyword(desc, ETHICAL_BNPL_KEYWORDS):
            bnpl_payments.append(dict(tx))

    savings_rate = (total_income - total_expense) / total_income if total_income > 0 else 0.0

    factors: list[dict[str, object]] = []
    score_parts = 0.0

    # 1. Cash flow & Savings Rate (up to 40 pts)
    if savings_rate >= 0.25:
        score_parts += 40.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_strong_savings_rate",
            "title_ar": "فائض مالي ممتاز ونسبة ادخار مرتفعة",
            "title_en": "High Net Savings Rate (>25%)",
            "reason_ar": f"تحقق فائضاً ادخارياً بنسبة {savings_rate:.1%} من إجمالي دخلك، مما يعكس كفاءة إدارة المصروفات.",
            "reason_en": f"You retain {savings_rate:.1%} of income as surplus, demonstrating disciplined expenditure control.",
            "impact": "positive",
            "points": 40.0,
        })
    elif savings_rate >= 0.10:
        score_parts += 30.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_healthy_savings_rate",
            "title_ar": "نسبة ادخار شهرية متوازنة",
            "title_en": "Balanced Savings Rate (10-25%)",
            "reason_ar": f"تحقق نسبة وفر إيجابية تبلغ {savings_rate:.1%} تعزز أمانك المالي.",
            "reason_en": f"Maintaining a positive net savings rate of {savings_rate:.1%}.",
            "impact": "positive",
            "points": 30.0,
        })
    elif savings_rate >= 0.0:
        score_parts += 18.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_breakeven",
            "title_ar": "توازن حذر بين الدخل والمصروف",
            "title_en": "Break-even Cash Flow",
            "reason_ar": "المصروفات تستهلك معظم الدخل المتاح دون عجز، لكن يُنصح بتخصيص 10% للادخار.",
            "reason_en": "Expenses match income closely. Aiming for a 10% savings buffer will strengthen resilience.",
            "impact": "neutral",
            "points": 18.0,
        })
    else:
        score_parts += 5.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_deficit",
            "title_ar": "عجز في التدفق النقدي الشهري",
            "title_en": "Monthly Deficit Spending",
            "reason_ar": f"المصروفات تفوق الدخل المسجل بنسبة {abs(savings_rate):.1%} مما يضغط على السيولة.",
            "reason_en": f"Expenditures exceed recorded income by {abs(savings_rate):.1%}, creating liquidity drag.",
            "impact": "negative",
            "points": 5.0,
        })

    # 2. Savings Goals & Regular Contributions (up to 40 pts)
    active_goals_count = len(savings_goals)
    contributions_count = len(contributions)

    if active_goals_count > 0 and contributions_count >= 3:
        score_parts += 40.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_active_goals_and_contributions",
            "title_ar": "أهداف ادخارية نشطة ومساهمات دورية",
            "title_en": "Active Savings Goals with Regular Contributions",
            "reason_ar": f"لديك {active_goals_count} أهداف ادخار مع {contributions_count} مساهمة مسجلة لبناء الثروة.",
            "reason_en": f"{active_goals_count} active savings goal(s) backed by {contributions_count} periodic contributions.",
            "impact": "positive",
            "points": 40.0,
        })
    elif active_goals_count > 0:
        score_parts += 25.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_goals_created",
            "title_ar": "تم تحديد أهداف ادخارية",
            "title_en": "Savings Goals Established",
            "reason_ar": f"تم إنشاء {active_goals_count} أهداف ادخار. تحويل مساهمات شهرية بانتظام سيزيد من التقييم.",
            "reason_en": f"{active_goals_count} goal(s) created. Adding regular monthly deposits will maximize discipline points.",
            "impact": "neutral",
            "points": 25.0,
        })
    else:
        score_parts += 10.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_no_goals",
            "title_ar": "لم يتم تفعيل أهداف ادخار محددة",
            "title_en": "No Formal Savings Goals Configured",
            "reason_ar": "تخصيص أهداف ادخارية (مثل صندوق الطوارئ أو الحج) يعزز الانضباط المالي طويل المدى.",
            "reason_en": "Configuring dedicated savings goals (emergency fund, Hajj) demonstrates proactive planning.",
            "impact": "neutral",
            "points": 10.0,
        })

    # 3. Ethical Installments / BNPL (up to 20 pts)
    if bnpl_payments:
        score_parts += 20.0
        factors.append({
            "pillar": "discipline",
            "factor_id": "discipline_ethical_bnpl",
            "title_ar": "التزام منظم في تسوية الأقساط الميسرة",
            "title_en": "Disciplined Ethical Installment Management",
            "reason_ar": f"سداد منتظم لـ {len(bnpl_payments)} دفعة بدون فوائد أو غرامات تأخير.",
            "reason_en": f"Consistent fulfillment of {len(bnpl_payments)} interest-free installment payments.",
            "impact": "positive",
            "points": 20.0,
        })
    else:
        score_parts += 15.0

    sub_score = min(100.0, max(0.0, score_parts))

    return {
        "pillar": "discipline",
        "sub_score": round(sub_score, 1),
        "savings_rate": round(savings_rate * 100, 1),
        "active_goals_count": active_goals_count,
        "contributions_count": contributions_count,
        "bnpl_payments_count": len(bnpl_payments),
        "factors": factors,
    }


# --- 8. Actionable Recommendations Engine ---
def generate_recommendations(
    sub_scores: dict[str, float],
    halal_details: dict[str, object],
    payment_details: dict[str, object],
    income_details: dict[str, object],
    discipline_details: dict[str, object],
) -> list[dict[str, str]]:
    """Generate prioritized, actionable advice in Arabic and English."""
    recommendations: list[dict[str, str]] = []

    if sub_scores["halal"] < 100.0:
        recommendations.append({
            "pillar": "halal",
            "priority": "high",
            "title_ar": "تطهير المعاملات غير المتوافقة شرعاً",
            "title_en": "Eliminate Non-Compliant Spending",
            "action_ar": "احرص على تجنب المنصات التي تفرض غرامات تأخير ربوية أو أنشطة محظورة للحفاظ على نقاء درجاتك الشرعية.",
            "action_en": "Avoid platforms charging conventional late penalties or prohibited items to maintain pristine compliance.",
        })

    if sub_scores["payment"] < 80.0:
        recommendations.append({
            "pillar": "payment",
            "priority": "high",
            "title_ar": "تفعيل السداد التلقائي لفواتير سداد",
            "title_en": "Automate SADAD Utility Payments",
            "action_ar": "قم بربط فواتير الاتصالات والكهرباء بالدفع التلقائي عبر بطاقة مدى لسدادها فور صدورها شهرياً.",
            "action_en": "Set up auto-debit for telecom and utility bills via Mada to ensure unbroken monthly payment streaks.",
        })

    if sub_scores["income"] < 80.0:
        recommendations.append({
            "pillar": "income",
            "priority": "medium",
            "title_ar": "بناء وسادة أمان لتجاوز تقلبات الدخل",
            "title_en": "Buffer Cash Flow Volatility",
            "action_ar": "خصص صندوق طوارئ يغطي 3 إلى 6 أشهر من المصاريف الأساسية لامتصاص التفاوت في مواعيد التدفقات.",
            "action_en": "Maintain a 3-6 month emergency fund to cushion against variable deposit schedules.",
        })

    if sub_scores["discipline"] < 85.0:
        recommendations.append({
            "pillar": "discipline",
            "priority": "medium",
            "title_ar": "أتمتة الاستقطاع الشهري لأهداف الادخار",
            "title_en": "Automate Monthly Savings Goal Deposits",
            "action_ar": "حدد أمراً مستديماً لتحويل 15% من راتبك فور نزوله إلى حساب الادخار الخاص بأهدافك.",
            "action_en": "Set a standing transfer of 15% on payday directly into your designated savings goals.",
        })

    if not recommendations:
        recommendations.append({
            "pillar": "discipline",
            "priority": "low",
            "title_ar": "الاستمرار في المحافظة على التميز المالي",
            "title_en": "Maintain Your Prime Standing",
            "action_ar": "سجلك المالي نموذجي ومثالي؛ حافظ على نفس وتيرة الادخار وسداد الالتزامات الدورية.",
            "action_en": "Your profile demonstrates textbook Shariah discipline; maintain your savings habits and payment regularity.",
        })

    return recommendations


# --- 9. Master Orchestrator: compute_shariah_credit_score ---
def compute_shariah_credit_score(
    user_id: int | None = None,
    transactions: Sequence[Mapping[str, object]] | None = None,
    accounts: Sequence[Mapping[str, object]] | None = None,
    savings_goals: Sequence[Mapping[str, object]] | None = None,
    contributions: Sequence[Mapping[str, object]] | None = None,
    connection: sqlite3.Connection | None = None,
) -> dict[str, object]:
    """Calculate the complete Shariah credit score with 4 pillars, grades, factors, and advice."""
    if transactions is None and user_id is not None:
        from database import get_connection

        owns_connection = connection is None
        conn = connection or get_connection()
        try:
            tx_rows = conn.execute(
                """SELECT id, user_id, account_id, description, merchant, amount, category,
                          type, transaction_date, payment_method, notes, source, external_id
                   FROM transactions
                   WHERE user_id = ?
                   ORDER BY transaction_date ASC, id ASC""",
                (user_id,),
            ).fetchall()
            transactions = [dict(r) for r in tx_rows]

            acc_rows = conn.execute(
                "SELECT id, name, account_type, currency, opening_balance_cents FROM accounts WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            accounts = [dict(r) for r in acc_rows]

            goal_rows = conn.execute(
                "SELECT id, name, target_amount, current_amount, target_date FROM savings_goals WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            savings_goals = [dict(r) for r in goal_rows]

            contrib_rows = conn.execute(
                "SELECT id, goal_id, amount, contributed_on FROM savings_goal_contributions WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            contributions = [dict(r) for r in contrib_rows]
        finally:
            if owns_connection:
                conn.close()

    transactions = transactions or []
    accounts = accounts or []
    savings_goals = savings_goals or []
    contributions = contributions or []

    all_dates: list[date] = []
    for tx in transactions:
        try:
            all_dates.append(date.fromisoformat(str(tx.get("transaction_date", ""))))
        except ValueError:
            pass

    date_span_days = (max(all_dates) - min(all_dates)).days if len(all_dates) >= 2 else 0
    is_insufficient_data = len(transactions) < 3 or (len(transactions) < 5 and date_span_days < 20)

    halal_res = screen_halal_spending(transactions)
    payment_res = evaluate_payment_regularity(transactions)
    income_res = evaluate_income_stability(transactions)
    discipline_res = evaluate_financial_discipline(transactions, savings_goals, contributions)

    sub_scores = {
        "halal": float(halal_res["sub_score"]),
        "payment": float(payment_res["sub_score"]),
        "income": float(income_res["sub_score"]),
        "discipline": float(discipline_res["sub_score"]),
    }

    weights = get_scoring_weights()

    overall_score = sum((sub_scores[k] * weights[k]) / 100.0 for k in ("halal", "payment", "income", "discipline"))
    overall_score = max(0.0, min(100.0, overall_score))
    overall_score_rounded = round(overall_score, 1)

    grade_info = get_score_grade(overall_score_rounded)

    factors: list[dict[str, object]] = []
    for part in (halal_res, payment_res, income_res, discipline_res):
        factors.extend(part.get("factors", []))

    recommendations = generate_recommendations(sub_scores, halal_res, payment_res, income_res, discipline_res)

    disclaimer = {
        "ar": "تنبيه إخلاء مسؤولية: هذا التقييم مبني على نموذج تحليلي مالي تجريبي ولا يُعد تقريراً ائتمانياً رسمياً صادراً من سمة (SIMAH) ولا يمثل فتوى شرعية رسمية ملزمة. الغرض منه هو التوعية المالية الشخصية وتعزيز الانضباط.",
        "en": "Disclaimer: This Shariah credit score is an experimental educational analytics model for personal finance. It is not an official credit report from a licensed credit bureau (such as SIMAH) nor a formal legal/religious fatwa.",
    }

    return {
        "overall_score": overall_score_rounded,
        "grade": grade_info["grade"],
        "grade_info": grade_info,
        "is_insufficient_data": is_insufficient_data,
        "data_summary": {
            "transaction_count": len(transactions),
            "date_span_days": date_span_days,
            "accounts_count": len(accounts),
            "goals_count": len(savings_goals),
        },
        "weights": weights,
        "sub_scores": sub_scores,
        "pillars": {
            "halal": {
                "name_ar": "الفحص الشرعي للمصروفات",
                "name_en": "Halal Spending Screen",
                "weight": weights["halal"],
                "score": sub_scores["halal"],
                "details": halal_res,
            },
            "payment": {
                "name_ar": "انتظام سداد فواتير سداد والخدمات",
                "name_en": "SADAD & Utility Regularity",
                "weight": weights["payment"],
                "score": sub_scores["payment"],
                "details": payment_res,
            },
            "income": {
                "name_ar": "استقرار الدخل والتدفقات النقدية",
                "name_en": "Monthly Income Stability",
                "weight": weights["income"],
                "score": sub_scores["income"],
                "details": income_res,
            },
            "discipline": {
                "name_ar": "الانضباط الادخاري والالتزامات الأخلاقية",
                "name_en": "Financial Discipline & Ethical Commitments",
                "weight": weights["discipline"],
                "score": sub_scores["discipline"],
                "details": discipline_res,
            },
        },
        "factors": factors,
        "recommendations": recommendations,
        "disclaimer": disclaimer,
    }
