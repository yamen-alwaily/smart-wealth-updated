"""Database access and schema migrations for Smart Wealth (PostgreSQL 16 + SQLite Dual-Engine)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import os
from pathlib import Path
import re
import sqlite3

DATABASE_PATH = Path(os.getenv("SMART_WEALTH_DATABASE", Path(__file__).with_name("finance.db")))

SQLITE_SCHEMA_SQL = """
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
    filename TEXT,
    total_rows INTEGER NOT NULL DEFAULT 0,
    invalid_count INTEGER NOT NULL DEFAULT 0,
    imported_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS import_preview_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL,
    row_number INTEGER NOT NULL DEFAULT 0,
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


def is_postgres_url(database_url: str | None = None) -> bool:
    """Return True when DATABASE_URL points to a PostgreSQL instance."""
    raw = (database_url if database_url is not None else os.getenv("DATABASE_URL", "")).strip().lower()
    return raw.startswith(("postgres://", "postgresql://"))


def normalize_postgres_url(database_url: str) -> str:
    """Normalize legacy postgres:// URI scheme to postgresql:// for libpq/psycopg2."""
    stripped = database_url.strip()
    if stripped.lower().startswith("postgres://"):
        return "postgresql://" + stripped[len("postgres://"):]
    return stripped


def _replace_qmark_placeholders(sql: str) -> str:
    """Replace SQLite ? placeholders with PostgreSQL %s outside single-quoted literals."""
    result: list[str] = []
    in_single_quote = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            result.append(ch)
            if in_single_quote and i + 1 < length and sql[i + 1] == "'":
                result.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == "?" and not in_single_quote:
            result.append("%s")
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def translate_ddl_for_postgres(ddl: str) -> str:
    """Translate SQLite DDL statements into PostgreSQL 16 compatible DDL."""
    translated = re.sub(
        r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b",
        "SERIAL PRIMARY KEY",
        ddl,
        flags=re.IGNORECASE,
    )
    translated = re.sub(r"\bREAL\b", "DOUBLE PRECISION", translated, flags=re.IGNORECASE)
    translated = re.sub(
        r"\bcreated_at\s+TEXT\s+NOT\s+NULL\s+DEFAULT\s+CURRENT_TIMESTAMP\b",
        "created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP",
        translated,
        flags=re.IGNORECASE,
    )
    return translated


def translate_sql_for_postgres(sql: str, append_returning_id: bool = False) -> str:
    """Translate a SQLite SQL statement into PostgreSQL syntax."""
    stripped = sql.strip()
    if not stripped:
        return ""
    if re.match(r"^PRAGMA\b", stripped, flags=re.IGNORECASE):
        return ""

    has_semicolon = stripped.endswith(";")
    body = stripped[:-1].rstrip() if has_semicolon else stripped

    # Convert strftime('%Y-%m', col) -> substr(col, 1, 7)
    body = re.sub(
        r"strftime\(\s*'%Y-%m'\s*,\s*([^)]+)\)",
        r"substr(\1, 1, 7)",
        body,
        flags=re.IGNORECASE,
    )

    # Convert DATE(expr, '+1 month') -> TO_CHAR((CAST(expr AS DATE) + INTERVAL '1 month'), 'YYYY-MM-DD')
    body = re.sub(
        r"DATE\(\s*([^,]+?)\s*,\s*'\+1 month'\s*\)",
        r"TO_CHAR((CAST(\1 AS DATE) + INTERVAL '1 month'), 'YYYY-MM-DD')",
        body,
        flags=re.IGNORECASE,
    )

    # Convert ROUND(AVG(ABS(amount)), 2) -> ROUND(CAST(AVG(ABS(amount)) AS NUMERIC), 2)
    body = re.sub(
        r"ROUND\(\s*AVG\(ABS\(amount\)\)\s*,\s*2\s*\)",
        "ROUND(CAST(AVG(ABS(amount)) AS NUMERIC), 2)",
        body,
        flags=re.IGNORECASE,
    )

    # Convert INSERT OR IGNORE INTO ... -> INSERT INTO ... ON CONFLICT DO NOTHING
    is_insert_or_ignore = bool(re.match(r"^INSERT\s+OR\s+IGNORE\s+INTO\b", body, flags=re.IGNORECASE))
    if is_insert_or_ignore:
        body = re.sub(r"^INSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", body, count=1, flags=re.IGNORECASE)
        if not re.search(r"\bON\s+CONFLICT\b", body, flags=re.IGNORECASE):
            body = f"{body} ON CONFLICT DO NOTHING"

    body = _replace_qmark_placeholders(body)

    if (
        append_returning_id
        and re.match(r"^INSERT\s+INTO\b", body, flags=re.IGNORECASE)
        and not re.search(r"\bRETURNING\b", body, flags=re.IGNORECASE)
        and not re.search(r"\bON\s+CONFLICT\b", body, flags=re.IGNORECASE)
    ):
        body = f"{body} RETURNING id"

    return f"{body};" if has_semicolon and not append_returning_id else body


class HybridRow:
    """Row wrapper matching sqlite3.Row and psycopg2 DictRow semantics.

    Supports key access (row['col']), index/slice access (row[0]), dict(row), and tuple(row).
    """

    def __init__(self, columns: Sequence[str], values: Sequence[object]) -> None:
        self._columns = tuple(columns)
        self._values = tuple(values)
        self._map = dict(zip(self._columns, self._values))

    def keys(self) -> list[str]:
        return list(self._columns)

    def values(self) -> list[object]:
        return list(self._values)

    def items(self) -> list[tuple[str, object]]:
        return list(self._map.items())

    def get(self, key: str, default: object = None) -> object:
        return self._map.get(key, default)

    def __getitem__(self, key: int | slice | str) -> object:
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._map[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __contains__(self, key: object) -> bool:
        return key in self._map

    def __eq__(self, other: object) -> bool:
        if isinstance(other, HybridRow):
            return self._values == other._values and self._columns == other._columns
        if isinstance(other, (tuple, list)):
            return list(self._values) == list(other)
        if isinstance(other, dict):
            return self._map == other
        return False

    def __repr__(self) -> str:
        return f"HybridRow({self._map!r})"


class PostgresCursorWrapper:
    """Cursor wrapper around psycopg2 DictCursor providing sqlite3.Cursor compatibility."""

    def __init__(self, cursor, lastrowid: int | None = None, rowcount: int | None = None) -> None:
        self._cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount if rowcount is None and cursor is not None else (rowcount or 0)

    def _wrap_row(self, row) -> HybridRow | None:
        if row is None:
            return None
        if isinstance(row, HybridRow):
            return row
        if self._cursor is not None and getattr(self._cursor, "description", None):
            cols = [col.name if hasattr(col, "name") else col[0] for col in self._cursor.description]
            return HybridRow(cols, tuple(row))
        if isinstance(row, dict):
            return HybridRow(list(row.keys()), list(row.values()))
        return HybridRow([str(i) for i in range(len(row))], tuple(row))

    def fetchone(self) -> HybridRow | None:
        if self._cursor is None:
            return None
        return self._wrap_row(self._cursor.fetchone())

    def fetchall(self) -> list[HybridRow]:
        if self._cursor is None:
            return []
        rows = self._cursor.fetchall()
        return [wrapped for r in rows if (wrapped := self._wrap_row(r)) is not None]

    def __iter__(self):
        return iter(self.fetchall())


class PostgresConnectionWrapper:
    """Connection wrapper around psycopg2 connection with sqlite3 context manager & execute API."""

    def __init__(self, raw_connection, cursor_factory=None) -> None:
        self._conn = raw_connection
        self._cursor_factory = cursor_factory

    @staticmethod
    def _normalize_params(params: Sequence[object] | None) -> tuple[object, ...] | None:
        if params is None:
            return None
        return tuple(int(p) if isinstance(p, bool) else p for p in params)

    def execute(self, sql: str, params: Sequence[object] | None = None) -> PostgresCursorWrapper:
        stripped = sql.strip()
        is_plain_insert = bool(
            re.match(r"^INSERT\s+INTO\b", stripped, flags=re.IGNORECASE)
            and not re.search(r"\bRETURNING\b", stripped, flags=re.IGNORECASE)
            and not re.search(r"\bON\s+CONFLICT\b", stripped, flags=re.IGNORECASE)
        )
        translated = translate_sql_for_postgres(sql, append_returning_id=is_plain_insert)
        if not translated:
            return PostgresCursorWrapper(None, lastrowid=None, rowcount=0)

        cur = (
            self._conn.cursor(cursor_factory=self._cursor_factory)
            if self._cursor_factory is not None
            else self._conn.cursor()
        )
        norm_params = self._normalize_params(params)
        if norm_params is not None:
            cur.execute(translated, norm_params)
        else:
            cur.execute(translated)

        lastrowid = None
        rowcount = cur.rowcount
        if is_plain_insert:
            returned = cur.fetchone()
            if returned is not None:
                lastrowid = returned[0]

        return PostgresCursorWrapper(cur, lastrowid=lastrowid, rowcount=rowcount)

    def executemany(self, sql: str, seq_of_params: Iterable[Sequence[object]]) -> PostgresCursorWrapper:
        translated = translate_sql_for_postgres(sql, append_returning_id=False)
        if not translated:
            return PostgresCursorWrapper(None, lastrowid=None, rowcount=0)

        cur = (
            self._conn.cursor(cursor_factory=self._cursor_factory)
            if self._cursor_factory is not None
            else self._conn.cursor()
        )
        normalized_seq = [self._normalize_params(params) or () for params in seq_of_params]
        cur.executemany(translated, normalized_seq)
        return PostgresCursorWrapper(cur, lastrowid=None, rowcount=cur.rowcount)

    def executescript(self, sql_script: str) -> None:
        for statement in sql_script.split(";"):
            stmt = statement.strip()
            if stmt:
                self.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> PostgresConnectionWrapper:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self.close()
        return False


class DatabaseConnection(sqlite3.Connection):
    """SQLite connection that commits or rolls back, then always closes in a with block."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def get_connection() -> sqlite3.Connection | PostgresConnectionWrapper:
    """Return a PostgreSQL connection (when DATABASE_URL is postgres://) or SQLite connection."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if is_postgres_url(database_url):
        import psycopg2
        import psycopg2.extras

        dsn = normalize_postgres_url(database_url)
        raw_conn = psycopg2.connect(dsn, cursor_factory=psycopg2.extras.DictCursor)
        return PostgresConnectionWrapper(raw_conn, cursor_factory=psycopg2.extras.DictCursor)

    connection = sqlite3.connect(DATABASE_PATH, factory=DatabaseConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _add_column_if_missing(
    connection: sqlite3.Connection | PostgresConnectionWrapper,
    table: str,
    definition: str,
) -> None:
    if isinstance(connection, PostgresConnectionWrapper):
        pg_def = translate_ddl_for_postgres(definition)
        connection.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {pg_def}")
        return

    column = definition.split()[0]
    existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")


def init_db() -> None:
    """Create the current Smart Wealth schema and safely upgrade the legacy schema on PostgreSQL or SQLite."""
    with get_connection() as connection:
        if isinstance(connection, PostgresConnectionWrapper):
            pg_schema = translate_ddl_for_postgres(SQLITE_SCHEMA_SQL)
            connection.executescript(pg_schema)
        else:
            connection.executescript(SQLITE_SCHEMA_SQL)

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
        connection.execute(
            "UPDATE transactions SET transaction_date = SUBSTR(CAST(created_at AS TEXT), 1, 10) "
            "WHERE transaction_date IS NULL"
        )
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


def log_event(
    connection: sqlite3.Connection | PostgresConnectionWrapper,
    user_id: int | None,
    event_type: str,
    details: str = "",
) -> None:
    connection.execute(
        "INSERT INTO audit_logs (user_id, event_type, details) VALUES (?, ?, ?)",
        (user_id, event_type, details),
    )

