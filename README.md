# Smart Wealth | الذكاء المالي

[![Tests](https://github.com/yamen-alwaily/smart-wealth/actions/workflows/tests.yml/badge.svg)](https://github.com/yamen-alwaily/smart-wealth/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue.svg)
![Framework](https://img.shields.io/badge/framework-Flask%203.1-black.svg)
![Database](https://img.shields.io/badge/database-PostgreSQL%2016%20%7C%20SQLite-336791.svg)
![UI](https://img.shields.io/badge/design-Apple%20Human%20Interface-0071e3.svg)
![Bilingual](https://img.shields.io/badge/i18n-Arabic%20(RTL)%20%7C%20English%20(LTR)-success.svg)
![Docker](https://img.shields.io/badge/docker-ready-2496ED.svg)

A full-stack, production-grade personal finance dashboard engineered with **Flask**, **PostgreSQL 16 & SQLite (Dual-Engine)**, and an **Apple-inspired Human Interface Design system**. Features complete **bilingual parity (Arabic RTL & English LTR)**, live **SAMA Open Banking OAuth 2.0 + PKCE integration**, local privacy-first machine learning models, bank statement imports with preview validation, automated categorization, and responsive mobile-first views.

> **Open Banking Ecosystem & Standalone Ready:** Smart Wealth integrates directly as a registered **OAuth 2.0 + PKCE (RFC 7636) AISP client** with **[Fath (فتح) — Saudi Open Banking Sandbox](https://github.com/yamen-alwaily/fath)** over SAMA AIS endpoints (`accounts:read`, `balances:read`, `transactions:read`), while also remaining **100% functional standalone** via CSV statement imports and manual ledger entry.

---

## Highlights & Key Features

### 🔗 Live SAMA Open Banking Integration (Fath AISP Client)
- **RFC 7636 PKCE (`S256`) Handshake**: Cryptographic `code_verifier` and `code_challenge` generation in `fath_client.py` with CSRF `state` verification and isolated session cookie scoping (`smart_wealth_session` on port `5002` vs. Fath on port `5001`).
- **Granular SAMA Consent & Token Lifecycle**: Redirects users to Fath's bilingual authorization portal (`/oauth/authorize`) to approve `accounts:read`, `balances:read`, and `transactions:read` scopes for any Saudi customer archetype, exchanging the single-use authorization code for a scoped Bearer token and supporting instant token revocation (`/oauth/revoke`).
- **Idempotent Ledger & Balance Synchronization**: Pulls live Saudi bank accounts (IBAN, bank name, account type, booked balance) and up to 100 transactions per account, enforcing `UNIQUE(user_id, source, external_id)` (`source='fath_open_banking'`) so repeated syncs never duplicate entries.
- **End-to-End Analytics Pipeline**: Automatically maps Fath's `Credit`/`Debit` indicators into signed ledger amounts (`+` income / `-` expense) and runs Smart Wealth's keyword categorization engine so synced bank activity immediately feeds the **Shariah Credit Score Engine** and **Local ML Insights**.

### 🎨 Apple Human Interface Design & Mobile Responsiveness
- **Tactile Glassmorphism**: Translucent frosted-glass headers (`backdrop-filter: blur(20px)`), subtle borders, soft pastels, and refined light-mode depth.
- **Bilingual RTL / LTR Parity**: Seamless instant language switching between Arabic (with Tajawal typography) and English (San Francisco display typography) with persistent session state.
- **Mobile Native Feel**: Dynamic 2-row navigation with a horizontal swipeable tab bar, zero horizontal overflow (`max-width: 100vw`), and responsive stacked touch targets.
- **Progressive Disclosure Ledger**: Recent transactions list displays the 8 most recent entries by default, with smooth Apple-style expand/collapse toggling and momentum scrolling.
- **Interactive Analytics**: Proportional category doughnut charts powered by Chart.js with animated segments and tabular currency figures (`font-variant-numeric: tabular-nums`).

### 🔒 Enterprise-Grade Security & Reliability
- **OWASP-Hardened**: CSRF token validation on all state-changing endpoints, HTTP-only SameSite cookies, session rotation on login, and strict user-scoped query isolation.
- **Zero Raw Secrets**: Enforced environment configuration with random fallback tokens and `.gitignore` hygiene preventing data leaks.
- **Parameterized SQL**: 100% prepared SQL queries guarded against SQL injection vulnerabilities across both PostgreSQL 16 and SQLite.
- **Container Hardening**: Multi-stage production Docker container running Gunicorn with a non-root `app` user, Docker health checks, and persistent named volume storage backed by PostgreSQL 16 (`postgres:16-alpine`).

### 🧠 Private, Local Machine Learning
- **Zero Third-Party Data Leakage**: All ML and statistical modeling executes 100% locally on the user's machine.
- **Naive Bayes Categorization**: Compares keyword rule classification against a probabilistic Naive Bayes classifier evaluated via an 80/20 train/test split.
- **Linear Expense Forecasting**: Projects upcoming month expenses based on historical spending velocity.
- **Explainable Anomaly Detection**: Flags unusual transactions using localized z-score statistical variance with clear explanation factors.

### 💼 Comprehensive Wealth Operations
- **Multi-Account Tracking**: Checking, savings, and cash portfolios with automatic balance updates.
- **Budgeting & Visual Alerts**: Monthly spending limits with dynamic color-coded threshold warnings (`Good`, `Warning`, `Danger`).
- **Savings Goals & Milestone History**: Target deadlines, contribution histories, and animated progress bars.
- **Statement CSV Import**: 2-stage upload with interactive validation, duplicate detection, invalid row flagging, and idempotent batch confirmation.
- **Printable Monthly Reports**: Print-optimized CSS layout for tax preparation and monthly audits.

### 🕌 Shariah-Compliant Credit Score Engine
- **Pure-Python & Explainable**: Implemented from scratch without external ML/stats dependencies, providing 100% auditable and explainable credit scoring tailored to Saudi banking practices.
- **Four Analytical Pillars**:
  1. **Halal Spending Screen (35% default)**: Strict scanning against prohibited activities (gambling, alcohol, prohibited services) and conventional interest / late penalties (riba).
  2. **SADAD & Utility Regularity (25% default)**: Evaluates monthly bill settlement consistency (STC, electricity, water) across active monthly cycles.
  3. **Monthly Income Stability (20% default)**: Quantifies cash flow predictability using coefficient of variation ($CV = \sigma / \mu$) and payday deposit cadence.
  4. **Financial Discipline & Wealth Building (20% default)**: Rates net savings surplus, active savings goal progress, contribution streaks, and interest-free BNPL (Tabby/Tamara) fulfillment.
- **Apple-Style Visual Scorecard**: Circular radial progress gauge (0–100), color-coded tier cards (A+ Mumtaz to D Needs Attention), and bidirectional Arabic RTL / English LTR layouts.
- **Actionable Roadmap**: Plain-language recommendations and factor traceability for each scoring dimension.
- **Synthetic Saudi Data Generator**: Includes `scripts/generate_demo_data.py` generating 50 Saudi user profiles with realistic financial transactions across 4 archetypes (`prime`, `average`, `stressed`, `flagged`).

---

## Screenshots & Visual Preview

| Arabic Dashboard (RTL) | English Dashboard (LTR) |
| :---: | :---: |
| ![Arabic Dashboard](screenshots/01_dashboard_desktop_arabic.png) | ![English Dashboard](screenshots/02_dashboard_desktop_english.png) |

| Mobile Arabic View | Mobile English View |
| :---: | :---: |
| <img src="screenshots/03_dashboard_mobile_arabic.png" width="300" alt="Mobile Arabic View" /> | <img src="screenshots/04_dashboard_mobile_english.png" width="300" alt="Mobile English View" /> |

| Explainable Local AI Insights | Apple Minimalist Sign In |
| :---: | :---: |
| ![AI Insights](screenshots/05_ai_financial_insights.png) | ![Sign In Screen](screenshots/06_apple_signin_screen.png) |

| Shariah Credit Score (Arabic RTL) | Shariah Credit Score (English LTR) |
| :---: | :---: |
| ![Shariah Score Arabic](screenshots/07_shariah_credit_score_arabic.png) | ![Shariah Score English](screenshots/08_shariah_credit_score_english.png) |

| Shariah Score Mobile (Arabic RTL) | Strict Shariah Screening Infraction Audit |
| :---: | :---: |
| <img src="screenshots/09_shariah_credit_score_mobile_arabic.png" width="300" alt="Shariah Score Mobile Arabic" /> | ![Shariah Screening Audit](screenshots/11_shariah_screening_audit_flagged.png) |

### 🔗 Fath (فتح) Open Banking OAuth 2.0 + PKCE Flow

| Unconnected Dashboard Card (Arabic RTL) | Unconnected Dashboard Card (English LTR) |
| :---: | :---: |
| ![Fath Unconnected AR](screenshots/12_fath_integration_unconnected_ar.png) | ![Fath Unconnected EN](screenshots/13_fath_integration_unconnected_en.png) |

| Fath OAuth 2.0 Consent Screen (Arabic RTL) | Fath OAuth 2.0 Consent Screen (English LTR) |
| :---: | :---: |
| ![Fath OAuth Consent AR](screenshots/14_fath_oauth_consent_smart_wealth_ar.png) | ![Fath OAuth Consent EN](screenshots/15_fath_oauth_consent_smart_wealth_en.png) |

| Connected & Synced Ledger (Arabic RTL) | Connected & Synced Ledger (English LTR) |
| :---: | :---: |
| ![Fath Connected Synced AR](screenshots/16_fath_integration_connected_synced_ar.png) | ![Fath Connected Synced EN](screenshots/17_fath_integration_connected_synced_en.png) |

---

## Architecture

```mermaid
graph TD
    User([User Device - Mobile / Desktop]) -->|Bilingual RTL / LTR| WebApp[Apple Human Interface UI]
    WebApp -->|CSRF & Session Hardening| AppRoutes[Flask Application Layer - Port 5002]
    FathSandbox([Fath Open Banking Sandbox - Port 5001]) <-->|OAuth 2.0 PKCE & SAMA AIS| FathClient[fath_client.py AISP Bridge]
    AppRoutes <--> FathClient
    AppRoutes --> Auth[Authentication & User Isolation]
    AppRoutes --> FinanceSvc[Financial Calculations & Budget Engine]
    AppRoutes --> ShariahSvc[Shariah Credit Engine: 4 Pillars & Explainability]
    AppRoutes --> ImportSvc[CSV Validation & Batch Engine]
    AppRoutes --> LocalML[Local ML Engine: Naive Bayes, Z-Score, Forecast]
    AppRoutes --> DB[(PostgreSQL 16 & SQLite Dual-Engine Layer)]
```

The application uses additive schema upgrades in `database.py`, preserving existing data across both **PostgreSQL 16** and **SQLite** deployments.

## Run locally

```sh
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open `http://127.0.0.1:5002` (or `http://localhost:5002`).

For local HTTP development, keep `SESSION_COOKIE_SECURE=false`. Set it to `true` in an HTTPS deployment.

## Run with Docker

1. Create `.env` from `.env.example` and replace `SECRET_KEY` with a long random value.
2. Build and start the standalone service (with **PostgreSQL 16**):

```sh
docker compose up --build
```

Open `http://127.0.0.1:5002`. The `postgres` service (`postgres:16-alpine`) stores relational data in the persistent `postgres-data` volume and passes health checks via `pg_isready` before `smart-wealth` starts. The production container uses Gunicorn, a non-root user, secure cookies, and `/health` for health checks.

To stop the container without deleting financial data:

```sh
docker compose down
```

### Launch Unified Ecosystem (Fath ASPSP + Smart Wealth AISP + PostgreSQL 16)

To launch **PostgreSQL 16**, **Fath** (`http://localhost:5001`), and **Smart Wealth** (`http://localhost:5002`) together on a shared bridge network (`openbanking_net`):

```sh
docker compose -f docker-compose.root.yml up --build
```

## CSV import format

Upload UTF-8 CSV files of up to 512 KB and 1,000 transaction rows.

```csv
Date,Description,Amount,External ID
2026-09-01,Salary,8500,salary-sep-2026
2026-09-02,Coffee shop,-18.50,card-0001
```

`Date`, `Description`, and `Amount` are required. `External ID` is optional but recommended. Without it, duplicate detection uses date, description, and amount. Invalid and duplicate rows are visible in the preview and skipped when the batch is confirmed.

## AI insights and privacy

AI analysis runs locally in Python using only the signed-in user's saved transactions. No finance data is sent to an external AI provider.

- Classifier evaluation requires at least five categorized transactions from two categories.
- Forecasting requires expense data from two months.
- Anomaly detection requires at least five expenses.

The model metrics are a deterministic 80/20 holdout comparison and should be interpreted as an educational indicator, not as a production model-quality guarantee.

## Shariah Credit Scoring Methodology & Disclaimer

> [!NOTE]
> **Educational & Personal Finance Disclaimer**: The Shariah Credit Score module is an experimental personal finance intelligence tool designed for user awareness, budgeting discipline, and Shariah alignment. It is **not** an official credit report issued by a licensed credit bureau (such as SIMAH in Saudi Arabia), nor does it constitute a certified or legally binding fatwa.

### Configurable Weights & Pillars
Scoring weights can be customized via environment variables and are automatically normalized to 100%:
- `SHARIAH_WEIGHT_HALAL`: Weight for Halal spending screen (default: `35%`)
- `SHARIAH_WEIGHT_PAYMENT`: Weight for SADAD & recurring utility payments (default: `25%`)
- `SHARIAH_WEIGHT_INCOME`: Weight for monthly income stability (default: `20%`)
- `SHARIAH_WEIGHT_DISCIPLINE`: Weight for financial discipline & ethical wealth building (default: `20%`)

### Demo Data Generation
Generate synthetic Saudi user profiles with 6–12 months of transactions:
```sh
python scripts/generate_demo_data.py --users 50
```

## Testing and CI

```sh
python -m unittest discover -s tests -v
python -m compileall -q app.py database.py ml.py shariah_score.py scripts tests
```

Tests use a temporary database and do not modify `finance.db`. GitHub Actions runs both commands on Python 3.12 and 3.13 for pushes to `main` and pull requests; see `.github/workflows/tests.yml`.

## Deployment checklist

- Set a unique, secret `SECRET_KEY` through your hosting platform's secret manager.
- Configure `DATABASE_URL` (`postgresql://...`) for production PostgreSQL 16 persistence.
- Deploy behind HTTPS and set `SESSION_COOKIE_SECURE=true`.
- Configure a health check against `GET /health`.
- Back up the persistent PostgreSQL database volume before upgrades.

### 🗄️ Dual-Engine Database Architecture (PostgreSQL 16 + SQLite)

Smart Wealth implements a transparent **Dual-Engine Database Adapter** in `database.py`:
- **PostgreSQL 16 in Production & Docker**: When `DATABASE_URL` starts with `postgresql://` or `postgres://`, `get_connection()` connects via `psycopg2` (`DictCursor`) wrapped in `PostgresConnectionWrapper` and `HybridRow`—providing 100% compatibility with `row["column"]`, `row[0]`, `dict(row)`, `tuple(row)`, and `cursor.lastrowid` (via `RETURNING id`). It automatically translates `?` placeholders to `%s`, `INSERT OR IGNORE INTO` to `INSERT INTO ... ON CONFLICT DO NOTHING`, and SQLite DDL (`INTEGER PRIMARY KEY AUTOINCREMENT`) to PostgreSQL 16 DDL (`SERIAL PRIMARY KEY`, `DOUBLE PRECISION`, `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`).
- **Zero-Config SQLite Fallback**: When `DATABASE_URL` is unset, `get_connection()` falls back seamlessly to local **SQLite** (`finance.db` or `SMART_WEALTH_DATABASE`), enabling instant local development and fast, isolated CI unit testing without external service dependencies.

## Technology

Python, Flask, PostgreSQL 16, psycopg2, SQLite, Jinja, JavaScript, Chart.js, Faker, Werkzeug, python-dotenv, Gunicorn, Docker, Docker Compose, and GitHub Actions.

