"""Database layer – SQLite (local) with optional MySQL upgrade path."""
import os
import sqlite3
import threading
from pathlib import Path
from contextlib import contextmanager

# ── Config ──────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
SQLITE_PATH = BASE_DIR / "cashflow.db"

_local = threading.local()

# ── MySQL (optional) ────────────────────────────────
def _get_mysql_cfg():
    host = os.getenv("MYSQL_HOST", "")
    if not host:
        return None
    return {
        "host": host,
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "database": os.getenv("MYSQL_DB", "cashflow"),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
    }

def _get_conn():
    """Return a thread-local SQLite connection (or MySQL if configured)."""
    cfg = _get_mysql_cfg()
    if cfg:
        import mysql.connector
        conn = mysql.connector.connect(**cfg)
        conn.autocommit = False
        return conn, "mysql"

    # SQLite
    if not hasattr(_local, "conn") or _local.conn is None:
        _local.conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL")
        _local.conn.execute("PRAGMA foreign_keys=ON")
    return _local.conn, "sqlite"


@contextmanager
def get_db():
    """Context manager yielding (connection, cursor)."""
    conn, mode = _get_conn()
    cur = conn.cursor()
    try:
        yield conn, cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if mode == "mysql":
            cur.close()
            conn.close()


def q(sql: str, mode: str) -> str:
    """Replace %s placeholders with ? for SQLite."""
    if mode == "sqlite":
        return sql.replace("%s", "?")
    return sql


def execute(sql: str, params=(), fetch="none"):
    """Convenience: execute and optionally fetch rows."""
    conn, mode = _get_conn()
    cur = conn.cursor()
    try:
        cur.execute(q(sql, mode), params)
        if fetch == "one":
            row = cur.fetchone()
            conn.commit()
            return row
        elif fetch == "all":
            rows = cur.fetchall()
            conn.commit()
            return rows
        else:
            conn.commit()
            return cur.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def fetchall_dict(sql: str, params=()):
    """Return list of dicts from a SELECT."""
    conn, mode = _get_conn()
    cur = conn.cursor()
    try:
        cur.execute(q(sql, mode), params)
        if mode == "sqlite":
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        else:
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        cur.close()


def fetchone_dict(sql: str, params=()):
    """Return single dict row."""
    rows = fetchall_dict(sql, params)
    return rows[0] if rows else None


# ── Schema initialisation ────────────────────────────
def init_db():
    conn, mode = _get_conn()
    cur = conn.cursor()

    ai = "AUTO_INCREMENT" if mode == "mysql" else "AUTOINCREMENT"
    int_t = "INT" if mode == "mysql" else "INTEGER"
    dec = "DECIMAL(12,2)" if mode == "mysql" else "REAL"
    text = "VARCHAR(255)" if mode == "mysql" else "TEXT"

    stmts = [
        f"""
        CREATE TABLE IF NOT EXISTS users (
            id {int_t} PRIMARY KEY {ai},
            username {text} UNIQUE NOT NULL,
            password {text} NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS expenses (
            id {int_t} PRIMARY KEY {ai},
            user_id {int_t} NOT NULL,
            expense_date TEXT NOT NULL,
            category {text},
            payment {text},
            amount {dec} NOT NULL,
            description {text},
            is_recurring INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS income (
            id {int_t} PRIMARY KEY {ai},
            user_id {int_t} NOT NULL,
            amount {dec} NOT NULL,
            source {text},
            date TEXT NOT NULL,
            note {text},
            is_recurring INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS budgets (
            id {int_t} PRIMARY KEY {ai},
            user_id {int_t} NOT NULL,
            category {text} NOT NULL,
            monthly_limit {dec} NOT NULL,
            alert_pct {int_t} DEFAULT 80,
            UNIQUE(user_id, category)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS savings_goals (
            id {int_t} PRIMARY KEY {ai},
            user_id {int_t} NOT NULL,
            name {text} NOT NULL,
            target_amount {dec} NOT NULL,
            saved_amount {dec} DEFAULT 0,
            deadline TEXT,
            color {text} DEFAULT '#00ffa3',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS recurring_transactions (
            id {int_t} PRIMARY KEY {ai},
            user_id {int_t} NOT NULL,
            type {text} NOT NULL,
            category {text},
            amount {dec} NOT NULL,
            description {text},
            frequency {text} DEFAULT 'monthly',
            next_date TEXT,
            active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """,
    ]

    for stmt in stmts:
        cur.execute(stmt.strip())

    # Migrate: add columns that may not exist in old schema
    _safe_add_column(cur, mode, "income", "source", "TEXT")
    _safe_add_column(cur, mode, "income", "note", "TEXT")
    _safe_add_column(cur, mode, "income", "is_recurring", "INTEGER DEFAULT 0")
    _safe_add_column(cur, mode, "expenses", "is_recurring", "INTEGER DEFAULT 0")

    conn.commit()
    cur.close()


def _safe_add_column(cur, mode, table, col, col_def):
    try:
        if mode == "sqlite":
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
        else:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
    except Exception:
        pass  # Column already exists

