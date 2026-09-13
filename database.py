"""Database access and schema migrations for Smart Wealth."""

from __future__ import annotations

import sqlite3
import os
from pathlib import Path

DATABASE_PATH = Path(os.getenv("SMART_WEALTH_DATABASE", Path(__file__).with_name("finance.db")))


class DatabaseConnection(sqlite3.Connection):
    """SQLite connection that commits or rolls back, then always closes in a with block."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with row access and foreign keys enabled."""
    connection = sqlite3.connect(DATABASE_PATH, factory=DatabaseConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _add_column_if_missing(connection: sqlite3.Connection, table: str, definition: str) -> None:
    column = definition.split()[0]
    existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")


def init_db() -> None:
    """Create the current Smart Wealth schema and safely upgrade the legacy schema."""
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                account_type TEXT NOT NULL DEFAULT 'checking',
                currency TEXT NOT NULL DEFAULT 'SAR',
                opening_balance_cents INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                account_id INTEGER,
                description TEXT NOT NULL,
                merchant TEXT,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
                transaction_date TEXT NOT NULL DEFAULT CURRENT_DATE,
                payment_method TEXT,
                notes TEXT,
                source TEXT NOT NULL DEFAULT 'manual',
                external_id TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL,
                UNIQUE(user_id, source, external_id)
            );

            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                period_start TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(user_id, category, period_start)
            );

            CREATE TABLE IF NOT EXISTS savings_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                target_amount REAL NOT NULL CHECK(target_amount > 0),
                current_amount REAL NOT NULL DEFAULT 0 CHECK(current_amount >= 0),
                target_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS savings_goal_contributions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                contributed_on TEXT NOT NULL DEFAULT CURRENT_DATE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (goal_id) REFERENCES savings_goals(id) ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS import_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                imported_count INTEGER NOT NULL DEFAULT 0,
                skipped_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS import_preview_rows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER NOT NULL,
                row_number INTEGER NOT NULL,
                transaction_date TEXT,
                description TEXT,
                amount REAL,
                external_id TEXT,
                error TEXT,
                is_duplicate INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (batch_id) REFERENCES import_batches(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                event_type TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );

            """
        )

        for definition in (
            "filename TEXT",
            "total_rows INTEGER NOT NULL DEFAULT 0",
            "invalid_count INTEGER NOT NULL DEFAULT 0",
            "status TEXT NOT NULL DEFAULT 'completed'",
        ):
            _add_column_if_missing(connection, "import_batches", definition)

        _add_column_if_missing(connection, "import_preview_rows", "row_number INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(connection, "users", "created_at TEXT")
        for definition in (
            "account_id INTEGER",
            "merchant TEXT",
            "transaction_date TEXT",
            "payment_method TEXT",
            "notes TEXT",
            "source TEXT DEFAULT 'manual'",
            "external_id TEXT",
            "created_at TEXT",
        ):
            _add_column_if_missing(connection, "transactions", definition)

        connection.execute("UPDATE transactions SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
        connection.execute("UPDATE users SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
        connection.execute("UPDATE transactions SET transaction_date = DATE(created_at) WHERE transaction_date IS NULL")
        connection.execute("UPDATE transactions SET source = 'manual' WHERE source IS NULL")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_user_date "
            "ON transactions(user_id, transaction_date DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_account ON transactions(account_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_goal_contributions_goal ON savings_goal_contributions(goal_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_import_preview_rows_batch ON import_preview_rows(batch_id)"
        )


def log_event(connection: sqlite3.Connection, user_id: int | None, event_type: str, details: str = "") -> None:
    connection.execute(
        "INSERT INTO audit_logs (user_id, event_type, details) VALUES (?, ?, ?)",
        (user_id, event_type, details),
    )
