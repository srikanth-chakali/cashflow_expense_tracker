import os
import io
import csv
import hmac
import re
import json
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path
from contextlib import contextmanager

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, Response, jsonify, send_from_directory, abort, send_file
)
from dotenv import load_dotenv
import psycopg2
from psycopg2 import pool as pg_pool
import bcrypt
from modules.flask_reports import (
    build_excel_report,
    build_pdf_report,
    safe_export_text,
)
from modules.schema_migrations import FINANCE_SCHEMA_VERSION, finance_schema_ready
from modules.finance_features import (
    create_savings_goal,
    create_scheduled_transaction,
    delete_savings_goal,
    delete_scheduled_transaction,
    list_goal_entries,
    list_savings_goals,
    list_scheduled_transactions,
    record_due_transaction,
    record_goal_entry,
    recurring_summary,
    set_goal_status,
    set_scheduled_status,
    skip_due_transaction,
    update_savings_goal,
    update_scheduled_transaction,
)
from modules.finance_validation import (
    parse_iso_date,
    parse_money,
    parse_transaction_filters,
    validate_goal_form,
    validate_schedule_form,
    validate_transaction,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if len(SECRET_KEY.encode("utf-8")) < 32:
    raise RuntimeError(
        "Set SECRET_KEY to a randomly generated value of at least 32 bytes."
    )

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(
        os.getenv("APP_ENV", "").lower() == "production"
        or os.getenv("SESSION_COOKIE_SECURE", "").lower() in {"1", "true", "yes", "on"}
    ),
)


def csrf_token():
    token = session.get("_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token}


@app.before_request
def protect_state_changes():
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return

    expected = session.get("_csrf_token")
    submitted = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
    if not expected or not submitted or not hmac.compare_digest(expected, submitted):
        abort(400, description="Missing or invalid CSRF token.")


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if os.getenv("APP_ENV", "").lower() == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response

# ---------------- DATABASE ADAPTER (PostgreSQL with SQLite Fallback) ---------------- #
DATABASE_URL = os.getenv("DATABASE_URL")
SQLITE_DB_PATH = Path(os.getenv("CASHFLOW_SQLITE_PATH", str(BASE_DIR / "cashflow.db")))

_connection_pool = None
_db_mode = None  # "postgres" or "sqlite"


class SQLiteCursorWrapper:
    """Wraps sqlite3.Cursor to support psycopg2 %s parameter placeholders seamlessly."""
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, query, params=None):
        sqlite_query = query.replace("%s", "?")
        if params is not None:
            return self._cursor.execute(sqlite_query, params)
        return self._cursor.execute(sqlite_query)

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def description(self):
        return self._cursor.description

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    def close(self):
        return self._cursor.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._cursor.close()


class SQLiteConnectionWrapper:
    """Wraps sqlite3.Connection to provide a uniform interface with psycopg2."""
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return SQLiteCursorWrapper(self._conn.cursor())

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()


def _init_db_mode():
    global _connection_pool, _db_mode
    db_url = os.getenv("DATABASE_URL")
    if db_url and db_url.strip():
        try:
            _connection_pool = pg_pool.ThreadedConnectionPool(
                1,
                int(os.getenv("DB_POOL_MAX", "10")),
                dsn=db_url.strip(),
                connect_timeout=5,
                sslmode="require"
            )
            _db_mode = "postgres"
            app.logger.info("Connected to PostgreSQL database pool.")
            return
        except Exception as exc:
            _connection_pool = None
            _db_mode = None
            app.logger.error(
                "Unable to connect to the configured PostgreSQL database; "
                "refusing to switch to SQLite."
            )
            raise RuntimeError(
                "Could not connect to the configured PostgreSQL database."
            ) from exc

    _db_mode = "sqlite"
    app.logger.info("Operating in local SQLite mode at: %s", SQLITE_DB_PATH)


def get_db_connection():
    global _db_mode
    if _db_mode is None:
        _init_db_mode()

    if _db_mode == "postgres":
        return _connection_pool.getconn()
    else:
        conn = sqlite3.connect(SQLITE_DB_PATH, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys=ON")
        return SQLiteConnectionWrapper(conn)


def _release(conn):
    if _db_mode == "postgres":
        if _connection_pool:
            try:
                if not conn.closed:
                    conn.rollback()
            except Exception:
                _connection_pool.putconn(conn, close=True)
                raise
            _connection_pool.putconn(conn)
    else:
        if hasattr(conn, "close"):
            conn.close()


@contextmanager
def db_conn():
    conn = get_db_connection()
    try:
        yield conn
    finally:
        _release(conn)


# ---------------- CREATE TABLES SAFELY ---------------- #
def initialize_database():
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            if _db_mode == "sqlite":
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS expenses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        expense_date TEXT,
                        category TEXT,
                        payment TEXT,
                        amount REAL,
                        description TEXT
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE,
                        password TEXT
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS income (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        amount REAL,
                        date DATE
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS budgets (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        category TEXT,
                        monthly_limit REAL
                    )
                """)
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_expenses_user_id ON expenses(user_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_income_user_id ON income(user_id)")
            else:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS expenses (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER,
                        expense_date TEXT,
                        category TEXT,
                        payment TEXT,
                        amount REAL,
                        description TEXT
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        id SERIAL PRIMARY KEY,
                        username TEXT UNIQUE,
                        password TEXT
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS income (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER,
                        amount REAL,
                        date DATE
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS budgets (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER,
                        category VARCHAR(100),
                        monthly_limit DECIMAL(10,2)
                    )
                """)
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_expenses_user_id ON expenses(user_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_income_user_id ON income(user_id)")

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


# ---------------- AUTH FUNCTIONS ---------------- #
def register_user(username, password):
    conn = get_db_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM users WHERE username = %s",
                (username,)
            )

            if cursor.fetchone():
                return False

            hashed_password = bcrypt.hashpw(
                password.encode("utf-8"),
                bcrypt.gensalt()
            ).decode("utf-8")

            cursor.execute(
                """
                INSERT INTO users (username, password)
                VALUES (%s, %s)
                """,
                (username, hashed_password)
            )

        conn.commit()
        return True
    finally:
        _release(conn)


def login_user(username, password):
    conn = get_db_connection()

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, username, password
                FROM users
                WHERE username = %s
                """,
                (username,)
            )

            user = cursor.fetchone()

            if user and bcrypt.checkpw(
                password.encode("utf-8"),
                user[2].encode("utf-8")
            ):
                return user[0]

            return None

    finally:
        _release(conn)


# ---------------- DATA HELPERS ---------------- #
def load_expenses(user_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT id, user_id, expense_date, category, payment, amount, description
                FROM expenses
                WHERE user_id = %s
                ORDER BY expense_date DESC
            """, (user_id,))
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    finally:
        _release(conn)


def load_income(user_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT id, user_id, amount, date
                FROM income
                WHERE user_id = %s
                ORDER BY date DESC
            """, (user_id,))
            rows = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    finally:
        _release(conn)


def load_dashboard_data(user_id):
    """Same result as calling load_expenses() + load_income(), but uses
    one pooled connection for both queries instead of two."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT id, user_id, expense_date, category, payment, amount, description
                FROM expenses
                WHERE user_id = %s
                ORDER BY expense_date DESC
            """, (user_id,))
            expense_rows = cursor.fetchall()
            expense_columns = [desc[0] for desc in cursor.description]
            expenses = [dict(zip(expense_columns, row)) for row in expense_rows]

            cursor.execute("""
                SELECT id, user_id, amount, date
                FROM income
                WHERE user_id = %s
                ORDER BY date DESC
            """, (user_id,))
            income_rows = cursor.fetchall()
            income_columns = [desc[0] for desc in cursor.description]
            income = [dict(zip(income_columns, row)) for row in income_rows]

        return expenses, income
    finally:
        _release(conn)


def insert_expense(user_id, expense_date, category, payment, amount, description):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO expenses
                (user_id, expense_date, category, payment, amount, description)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (user_id, expense_date, category, payment, amount, description))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


def insert_income(user_id, amount, income_date=None):
    income_date = income_date or str(datetime.today().date())
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                INSERT INTO income
                (user_id, amount, date)
                VALUES (%s, %s, %s)
            """, (user_id, amount, income_date))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


def _transaction_union(user_id, transaction_type="all"):
    queries = []
    params = []
    if transaction_type in {"all", "expense"}:
        queries.append("""
            SELECT id, 'expense' AS transaction_type,
                   CAST(expense_date AS TEXT) AS transaction_date, category, payment,
                   amount, description
            FROM expenses
            WHERE user_id = %s
        """)
        params.append(user_id)
    if transaction_type in {"all", "income"}:
        queries.append("""
            SELECT id, 'income' AS transaction_type,
                   CAST(date AS TEXT) AS transaction_date, NULL AS category, NULL AS payment,
                   amount, NULL AS description
            FROM income
            WHERE user_id = %s
        """)
        params.append(user_id)
    if not queries:
        return None, []
    return " UNION ALL ".join(queries), params


def load_transactions(user_id, filters=None, page=1, page_size=25, paginate=True):
    filters = filters or {}
    union_sql, params = _transaction_union(user_id, filters.get("type", "all"))
    if union_sql is None:
        return [], 0

    conditions = []
    query_params = list(params)
    filter_columns = {
        "start_date": ("transaction_date", ">="),
        "end_date": ("transaction_date", "<="),
        "category": ("category", "="),
        "payment": ("payment", "="),
        "min_amount": ("amount", ">="),
        "max_amount": ("amount", "<="),
    }
    for key, (column, operator) in filter_columns.items():
        value = filters.get(key)
        if value not in (None, ""):
            conditions.append(f"{column} {operator} %s")
            query_params.append(value)
    search = str(filters.get("search", "")).strip()
    if search:
        conditions.append("LOWER(COALESCE(description, '')) LIKE %s")
        query_params.append(f"%{search.lower()}%")
    where_sql = f" WHERE {' AND '.join(conditions)}" if conditions else ""

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) FROM ({union_sql}) AS transactions{where_sql}",
                tuple(query_params),
            )
            total = cursor.fetchone()[0]

            sort_fields = {
                "date": "transaction_date",
                "amount": "amount",
                "category": "category",
                "type": "transaction_type",
            }
            sort_field = sort_fields.get(filters.get("sort"), "transaction_date")
            direction = "ASC" if filters.get("direction") == "asc" else "DESC"
            sql = (
                f"SELECT * FROM ({union_sql}) AS transactions{where_sql} "
                f"ORDER BY {sort_field} {direction}, id DESC"
            )
            row_params = list(query_params)
            if paginate:
                page = max(1, int(page))
                sql += " LIMIT %s OFFSET %s"
                row_params.extend((page_size, (page - 1) * page_size))
            cursor.execute(sql, tuple(row_params))
            rows = cursor.fetchall()
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows], total
    finally:
        conn.rollback()
        _release(conn)


def get_transaction(user_id, transaction_type, transaction_id):
    if transaction_type == "expense":
        sql = """
            SELECT id, expense_date AS transaction_date, category, payment,
                   amount, description
            FROM expenses WHERE id = %s AND user_id = %s
        """
    elif transaction_type == "income":
        sql = """
            SELECT id, date AS transaction_date, NULL AS category, NULL AS payment,
                   amount, NULL AS description
            FROM income WHERE id = %s AND user_id = %s
        """
    else:
        return None

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, (transaction_id, user_id))
            row = cursor.fetchone()
            if row is None:
                return None
            columns = [description[0] for description in cursor.description]
            return dict(zip(columns, row))
    finally:
        conn.rollback()
        _release(conn)


def update_transaction(user_id, transaction_type, transaction_id, values):
    if transaction_type == "expense":
        table = "expenses"
        sql = """
            UPDATE expenses
            SET expense_date = %s, category = %s, payment = %s,
                amount = %s, description = %s
            WHERE id = %s AND user_id = %s
        """
        params = (
            values["date"], values["category"], values["payment"],
            values["amount"], values["description"], transaction_id, user_id,
        )
    elif transaction_type == "income":
        table = "income"
        sql = """
            UPDATE income SET date = %s, amount = %s
            WHERE id = %s AND user_id = %s
        """
        params = (values["date"], values["amount"], transaction_id, user_id)
    else:
        return False

    if get_transaction(user_id, transaction_type, transaction_id) is None:
        return False
    return _execute_owned_mutation(sql, params)


def delete_transaction(user_id, transaction_type, transaction_id):
    tables = {"expense": "expenses", "income": "income"}
    table = tables.get(transaction_type)
    if table is None:
        return False
    return _execute_owned_mutation(
        f"DELETE FROM {table} WHERE id = %s AND user_id = %s",
        (transaction_id, user_id),
    )


def _execute_owned_mutation(sql, params):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            changed = cursor.rowcount > 0 if hasattr(cursor, "rowcount") else True
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


def calculate_monthly_summary(expenses, income, today=None):
    today = today or date.today()
    this_month = today.strftime("%Y-%m")
    previous_month_date = today.replace(day=1) - timedelta(days=1)
    previous_month = previous_month_date.strftime("%Y-%m")

    def month_total(rows, field):
        total = Decimal("0.00")
        for row in rows:
            row_date = str(row.get(field) or "")[:7]
            if row_date == this_month:
                amount = parse_money(row.get("amount"), allow_zero=True)
                if amount is not None:
                    total += amount
        return total

    def previous_total(rows, field):
        total = Decimal("0.00")
        for row in rows:
            row_date = str(row.get(field) or "")[:7]
            if row_date == previous_month:
                amount = parse_money(row.get("amount"), allow_zero=True)
                if amount is not None:
                    total += amount
        return total

    monthly_income = month_total(income, "date")
    monthly_expenses = month_total(expenses, "expense_date")
    previous_income = previous_total(income, "date")
    previous_expenses = previous_total(expenses, "expense_date")
    monthly_savings = monthly_income - monthly_expenses

    def change_percent(current, previous):
        return None if previous == 0 else round(
            float((current - previous) * 100 / previous), 1
        )

    return {
        "month": this_month,
        "income": monthly_income,
        "expenses": monthly_expenses,
        "savings": monthly_savings,
        "savings_rate": (
            round(float(monthly_savings * 100 / monthly_income), 1)
            if monthly_income else None
        ),
        "previous_income": previous_income,
        "previous_expenses": previous_expenses,
        "income_change": change_percent(monthly_income, previous_income),
        "expense_change": change_percent(monthly_expenses, previous_expenses),
    }


def load_budgets(user_id):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, category, monthly_limit FROM budgets "
                "WHERE user_id = %s ORDER BY category, id",
                (user_id,),
            )
            rows = cursor.fetchall()
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.rollback()
        _release(conn)


def has_finance_schema():
    conn = get_db_connection()
    try:
        return finance_schema_ready(conn, _db_mode)
    finally:
        conn.rollback()
        _release(conn)


@contextmanager
def finance_cursor():
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        yield cursor, _db_mode
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        _release(conn)


def load_monthly_budgets(user_id, month):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, category, monthly_limit, alert_pct FROM monthly_budgets "
                "WHERE user_id = %s AND month = %s ORDER BY category, id",
                (user_id, month),
            )
            rows = cursor.fetchall()
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.rollback()
        _release(conn)


def save_monthly_budget(user_id, month, category, monthly_limit, alert_pct):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            if _db_mode == "sqlite":
                cursor.execute("BEGIN IMMEDIATE")
            else:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    (f"cashflow-monthly-budget:{user_id}:{month}:{category}",),
                )
            cursor.execute(
                "SELECT id FROM monthly_budgets "
                "WHERE user_id = %s AND month = %s AND category = %s ORDER BY id",
                (user_id, month, category),
            )
            existing = cursor.fetchall()
            if len(existing) > 1:
                raise ValueError(
                    "Duplicate monthly budgets exist for this category and month."
                )
            if existing:
                cursor.execute(
                    "UPDATE monthly_budgets SET monthly_limit = %s, alert_pct = %s "
                    "WHERE id = %s AND user_id = %s",
                    (str(monthly_limit), alert_pct, existing[0][0], user_id),
                )
            else:
                cursor.execute(
                    "INSERT INTO monthly_budgets "
                    "(user_id, month, category, monthly_limit, alert_pct) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (user_id, month, category, str(monthly_limit), alert_pct),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


def save_budget(user_id, category, monthly_limit):
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            if _db_mode == "sqlite":
                cursor.execute("BEGIN IMMEDIATE")
            else:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    (f"cashflow-budget:{user_id}:{category}",),
                )
            cursor.execute(
                "SELECT id FROM budgets WHERE user_id = %s AND category = %s "
                "ORDER BY id",
                (user_id, category),
            )
            existing = cursor.fetchall()
            if len(existing) > 1:
                raise ValueError(
                    "This category has duplicate existing budgets. "
                    "Resolve the duplicates before changing it."
                )
            if existing:
                cursor.execute(
                    "UPDATE budgets SET monthly_limit = %s "
                    "WHERE id = %s AND user_id = %s",
                    (str(monthly_limit), existing[0][0], user_id),
                )
            else:
                cursor.execute(
                    "INSERT INTO budgets (user_id, category, monthly_limit) "
                    "VALUES (%s, %s, %s)",
                    (user_id, category, str(monthly_limit)),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _release(conn)


def budget_status(user_id, expenses, today=None):
    today = today or date.today()
    month = today.strftime("%Y-%m")
    spent_by_category = {}
    for expense in expenses:
        if str(expense.get("expense_date") or "")[:7] != month:
            continue
        category = expense.get("category") or "Uncategorized"
        amount = parse_money(expense.get("amount"), allow_zero=True)
        if amount is not None:
            spent_by_category[category] = (
                spent_by_category.get(category, Decimal("0.00")) + amount
            )

    budgets_by_category = {}
    for budget in load_budgets(user_id):
        budgets_by_category[budget["category"]] = {
            **budget,
            "alert_pct": 80,
            "is_legacy": True,
        }
    if has_finance_schema():
        for budget in load_monthly_budgets(user_id, month):
            budgets_by_category[budget["category"]] = {
                **budget,
                "is_legacy": False,
            }

    results = []
    for budget in budgets_by_category.values():
        limit = parse_money(budget.get("monthly_limit"), allow_zero=True)
        if limit is None or limit <= 0:
            continue
        spent = spent_by_category.get(budget["category"], Decimal("0.00"))
        utilization = float(spent * 100 / limit)
        results.append({
            **budget,
            "spent": spent,
            "remaining": limit - spent,
            "utilization": utilization,
            "alert_pct": budget.get("alert_pct", 80),
            "warning": utilization >= budget.get("alert_pct", 80),
            "over_budget": spent > limit,
        })
    return results



# ---------------- AI FINANCIAL INTELLIGENCE HELPERS ---------------- #
def get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception as exc:
        app.logger.warning("Gemini Client init exception: %s", exc)
        return None


def parse_expense_heuristic(text):
    text_clean = text.strip()
    lowered = text_clean.lower()

    # 1. Extract Amount
    amount = 0.0
    amount_match = re.search(r'(?:[\$₹£€]|rs\.?|inr)?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)', lowered)
    if amount_match:
        try:
            amt_str = amount_match.group(1).replace(",", "")
            amount = float(amt_str)
        except Exception:
            amount = 0.0

    # 2. Extract Payment Method
    payment = "UPI"
    payment_map = [
        (["credit card", "credit", "cc"], "Credit Card"),
        (["debit card", "debit", "dc", "atm card"], "Debit Card"),
        (["cash"], "Cash"),
        (["net banking", "netbanking", "bank transfer", "neft", "imps", "rtgs"], "Net Banking"),
        (["upi", "gpay", "google pay", "phonepe", "paytm"], "UPI"),
    ]
    for keywords, method in payment_map:
        if any(re.search(r'\b' + re.escape(kw) + r'\b', lowered) for kw in keywords):
            payment = method
            break

    # 3. Extract Category
    category = "Other"
    category_map = [
        (["food", "dinner", "lunch", "breakfast", "swiggy", "zomato", "cafe", "coffee", "burger", "pizza", "starbucks", "snack", "groceries", "grocery", "restaurant", "mcdonalds", "kfc", "drinks", "chai", "tea", "cake"], "Food"),
        (["transport", "uber", "ola", "auto", "cab", "petrol", "fuel", "diesel", "metro", "bus", "train", "flight", "taxi", "toll", "parking", "rapido"], "Transport"),
        (["shopping", "clothes", "amazon", "flipkart", "myntra", "shoes", "mall", "electronics", "dress", "shirt", "tshirt", "jeans", "zara", "h&m"], "Shopping"),
        (["entertainment", "movie", "netflix", "cinema", "concert", "spotify", "game", "steam", "party", "theatre", "show", "club", "hotstar"], "Entertainment"),
        (["bill", "bills", "electricity", "water", "wifi", "internet", "recharge", "rent", "gas", "subscription", "broadband", "mobile recharge"], "Bills"),
        (["health", "healthcare", "medicine", "doctor", "hospital", "clinic", "pharmacy", "medicines", "medical", "gym", "fitness", "supplement"], "Healthcare"),
        (["education", "books", "book", "course", "tuition", "fee", "fees", "udemy", "coursera", "school", "college"], "Education"),
        (["investment", "invest", "stocks", "mutual fund", "sip", "crypto", "shares"], "Investment"),
    ]
    for keywords, cat in category_map:
        if any(re.search(r'\b' + re.escape(kw) + r'\b', lowered) for kw in keywords):
            category = cat
            break

    # 4. Extract Date
    expense_date = str(datetime.today().date())
    if "yesterday" in lowered:
        from datetime import timedelta
        expense_date = str((datetime.today() - timedelta(days=1)).date())
    else:
        date_match = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', text_clean)
        if date_match:
            expense_date = date_match.group(1)

    # 5. Extract clean Description
    desc = text_clean
    if amount_match:
        desc = desc.replace(amount_match.group(0), " ")
    desc = re.sub(
        r'\b(upi|gpay|phonepe|paytm|cash|credit card|credit|debit card|debit|net banking|today|yesterday|rs\.?|inr|\$|₹)\b',
        ' ',
        desc,
        flags=re.IGNORECASE
    )
    desc = re.sub(r'\s+', ' ', desc).strip()
    if not desc:
        desc = f"{category} Expense"
    else:
        desc = desc.capitalize()

    return {
        "amount": amount,
        "category": category,
        "payment": payment,
        "expense_date": expense_date,
        "description": desc
    }


def parse_expense_text(raw_text):
    client = get_gemini_client()
    if client:
        try:
            today_str = str(datetime.today().date())
            prompt = f"""
Extract expense details from the following message: "{raw_text}".
Current date is {today_str}.
Return JSON only matching this exact schema:
{{
  "amount": float,
  "category": "Food" | "Transport" | "Shopping" | "Entertainment" | "Bills" | "Healthcare" | "Education" | "Investment" | "Other",
  "payment": "UPI" | "Credit Card" | "Debit Card" | "Cash" | "Net Banking",
  "expense_date": "YYYY-MM-DD",
  "description": string
}}
Output raw JSON only without markdown markers.
"""
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            raw_out = resp.text.strip()
            if raw_out.startswith("```"):
                raw_out = re.sub(r"^```(?:json)?\s*|```$", "", raw_out, flags=re.MULTILINE).strip()
            data = json.loads(raw_out)
            return {
                "amount": float(data.get("amount", 0)),
                "category": data.get("category", "Other"),
                "payment": data.get("payment", "UPI"),
                "expense_date": data.get("expense_date", today_str),
                "description": data.get("description", raw_text)
            }
        except Exception as exc:
            app.logger.warning("Gemini parsing fallback to heuristic: %s", exc)

    return parse_expense_heuristic(raw_text)


def compute_ai_insights(user_id, expenses=None, income=None):
    if expenses is None or income is None:
        expenses, income = load_dashboard_data(user_id)
    total_expense = sum(float(e["amount"]) for e in expenses) if expenses else 0.0
    total_income = sum(float(i["amount"]) for i in income) if income else 0.0
    savings = total_income - total_expense

    category_totals = {}
    for e in expenses:
        cat = e["category"]
        category_totals[cat] = category_totals.get(cat, 0.0) + float(e["amount"])

    sorted_categories = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    top_category = sorted_categories[0][0] if sorted_categories else None
    top_cat_amount = sorted_categories[0][1] if sorted_categories else 0.0
    top_cat_pct = round((top_cat_amount / total_expense * 100), 1) if total_expense > 0 else 0.0

    # Composite financial health score (0-100)
    score = 65
    tips = []

    if total_income > 0:
        savings_rate = (savings / total_income) * 100
        if savings_rate >= 30:
            score += 25
            tips.append(f"🌟 Phenomenal savings rate of {savings_rate:.0f}% (well ahead of the 20% standard)!")
        elif savings_rate >= 15:
            score += 15
            tips.append(f"👍 Healthy savings rate of {savings_rate:.0f}%. Pushing towards 20% accelerates your goals.")
        elif savings_rate >= 0:
            score += 5
            tips.append(f"⚠️ Modest savings rate of {savings_rate:.0f}%. Aim to reserve at least 15% in emergency funds.")
        else:
            score -= 20
            tips.append(f"🚨 Expenses exceed income by ₹{abs(savings):,.2f}. Review high-burn categories immediately.")
    else:
        if total_expense > 0:
            score = 45
            tips.append("💡 Add your monthly income to unlock your savings velocity and accurate health score.")
        else:
            score = 70
            tips.append("👋 Welcome! Log your daily expenses and income to generate smart financial health metrics.")

    if top_category and total_expense > 0:
        if top_cat_pct > 40:
            score -= 10
            potential_saving = top_cat_amount * 0.15
            tips.append(f"📊 **{top_category}** represents {top_cat_pct}% of total spend. Trimming by 15% saves ₹{potential_saving:,.2f}.")
        else:
            tips.append(f"🎯 Spending is nicely balanced. Largest category is **{top_category}** ({top_cat_pct}%).")

    if len(expenses) >= 5:
        score += 10
        tips.append("🔥 High tracking discipline! Users who log consistently save 10-15% more each month.")
    elif len(expenses) > 0:
        score += 5

    score = max(15, min(100, int(score)))

    if score >= 85:
        status_label = "Optimal 🚀"
        status_color = "#10b981"
    elif score >= 70:
        status_label = "Good Track 👍"
        status_color = "#3b82f6"
    elif score >= 50:
        status_label = "Needs Optimization ⚠️"
        status_color = "#f59e0b"
    else:
        status_label = "High Burn Alert 🚨"
        status_color = "#ef4444"

    return {
        "score": score,
        "status_label": status_label,
        "status_color": status_color,
        "total_income": total_income,
        "total_expense": total_expense,
        "savings": savings,
        "top_category": top_category,
        "top_cat_pct": top_cat_pct,
        "expense_count": len(expenses),
        "tips": tips[:3]
    }


def chat_with_financial_ai(user_id, message):
    expenses, income = load_dashboard_data(user_id)
    total_expense = sum(float(e["amount"]) for e in expenses) if expenses else 0.0
    total_income = sum(float(i["amount"]) for i in income) if income else 0.0
    savings = total_income - total_expense

    category_totals = {}
    for e in expenses:
        cat = e["category"]
        category_totals[cat] = category_totals.get(cat, 0.0) + float(e["amount"])
    top_cats = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)[:3]
    top_cats_str = ", ".join(f"{c}: ₹{a:,.0f}" for c, a in top_cats) if top_cats else "None yet"
    recent_expenses = expenses[:5]
    recent_str = "; ".join(f"{e['expense_date']} {e['category']} ₹{e['amount']}" for e in recent_expenses) if recent_expenses else "None yet"

    client = get_gemini_client()
    if client:
        try:
            sys_context = f"""
You are CashFlow AI, an empowering, sharp, and concise personal financial coach.
User Financial Snapshot:
- Total Income: ₹{total_income:,.2f}
- Total Expenses: ₹{total_expense:,.2f}
- Net Savings: ₹{savings:,.2f}
- Top Categories: {top_cats_str}
- Recent Transactions: {recent_str}

Guidelines:
- Keep answers concise, actionable, and formatted with markdown bullets and friendly emojis.
- Reference their figures whenever relevant.
- Offer practical saving, budgeting (50/30/20), and investment guidance.
"""
            prompt = f"{sys_context}\n\nUser: {message}\nAssistant:"
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )
            return resp.text.strip()
        except Exception as exc:
            app.logger.warning("Gemini AI Chat fallback: %s", exc)

    # Heuristic AI Assistant Engine
    msg_low = message.lower()
    if any(w in msg_low for w in ["summary", "overview", "status", "how am i", "how's my", "report"]):
        if total_income == 0 and total_expense == 0:
            return "👋 You don't have any financial entries yet! Start by recording your income and logging your daily expenses using the **✨ AI Smart Log Bar**."
        savings_pct = (savings / total_income * 100) if total_income > 0 else 0
        return (
            f"📊 **Financial Health Snapshot**:\n\n"
            f"• **Income**: ₹{total_income:,.2f}\n"
            f"• **Expenses**: ₹{total_expense:,.2f}\n"
            f"• **Net Savings**: ₹{savings:,.2f} ({savings_pct:.1f}%)\n"
            f"• **Top Spending**: {top_cats_str}\n\n"
            f"{'🚀 Excellent job keeping spending below income!' if savings > 0 else '⚠️ Your expenses currently exceed income. Consider trimming discretionary items.'}"
        )

    if any(w in msg_low for w in ["50/30/20", "50 30 20", "budget rule", "rule", "split"]):
        if total_income == 0:
            return "💡 Under the **50/30/20 Rule**, your income is divided into:\n• **50% Needs** (Rent, bills, groceries)\n• **30% Wants** (Dining, entertainment, shopping)\n• **20% Savings** (Emergency fund, investments)\n\nAdd your monthly income above to see your exact targets!"
        needs = total_income * 0.50
        wants = total_income * 0.30
        save_target = total_income * 0.20
        return (
            f"🎯 **Your 50/30/20 Monthly Budget Breakdown** (based on ₹{total_income:,.2f} income):\n\n"
            f"• **50% Needs**: Up to **₹{needs:,.2f}** (Rent, utilities, groceries, health)\n"
            f"• **30% Wants**: Up to **₹{wants:,.2f}** (Dining out, entertainment, shopping)\n"
            f"• **20% Savings**: At least **₹{save_target:,.2f}** (Emergency fund, index funds/SIP)\n\n"
            f"Currently, your total spending is **₹{total_expense:,.2f}**, leaving **₹{savings:,.2f}** in savings!"
        )

    if any(w in msg_low for w in ["save", "cut", "reduce", "tips", "trim", "invest"]):
        if not top_cats:
            return "💡 **Quick Savings Tactics**:\n• Follow the **48-Hour Rule**: Wait 2 days before non-essential purchases.\n• Audit monthly subscriptions and cancel unused ones.\n• Set a weekly dining-out threshold."
        top_cat_name, top_cat_val = top_cats[0]
        potential_save = top_cat_val * 0.20
        return (
            f"💡 **Tailored Savings Recommendations**:\n\n"
            f"1. **Target {top_cat_name}**: You've spent ₹{top_cat_val:,.2f} here. A modest 20% reduction frees up **₹{potential_save:,.2f}**!\n"
            f"2. **Automate Transfers**: Move 20% of your paycheck into high-yield savings or mutual funds on pay day.\n"
            f"3. **Micro-Expense Check**: Small daily snacks, coffees, or impulse deliveries can quietly total 15–25% of monthly spending."
        )

    if any(w in msg_low for w in ["top", "highest", "where is my money", "category", "breakdown"]):
        if not top_cats:
            return "You haven't logged expenses yet. Once you add items, I'll calculate your highest spending categories automatically."
        return (
            f"🔍 **Your Highest Spending Areas**:\n\n" +
            "\n".join([f"• **{c}**: ₹{a:,.2f}" for c, a in top_cats]) +
            f"\n\nFocusing budget caps on **{top_cats[0][0]}** will provide the quickest financial leverage."
        )

    if any(w in msg_low for w in ["forecast", "predict", "next month", "burn", "projection"]):
        if not expenses:
            return "Log expenses over a few days to generate a burn-rate prediction."
        avg_daily = total_expense / max(1, len(set(e["expense_date"] for e in expenses)))
        est_monthly = avg_daily * 30
        outcome = f"₹{total_income - est_monthly:,.2f} surplus" if total_income >= est_monthly else f"₹{abs(total_income - est_monthly):,.2f} deficit"
        return (
            f"📈 **Burn Rate & Projections**:\n\n"
            f"• **Average Daily Spend**: ~₹{avg_daily:,.2f}/day\n"
            f"• **Projected 30-Day Expense**: ~₹{est_monthly:,.2f}\n"
            f"• **Projected Net Outcome**: {outcome}\n\n"
            f"Logging daily keeps this projection accurate!"
        )

    return (
        f"🤖 **CashFlow AI Financial Assistant**\n\n"
        f"I'm here to coach your financial growth! Ask me:\n"
        f"• *\"Give me a 50/30/20 budget breakdown\"*\n"
        f"• *\"How can I save more on {top_cats[0][0] if top_cats else 'expenses'}?\"*\n"
        f"• *\"Summarize my financial health\"*\n"
        f"• *\"What is my daily burn rate?\"*"
    )


# ---------------- AUTH GUARD ---------------- #
def login_required(view_fn):
    @wraps(view_fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("landing"))
        return view_fn(*args, **kwargs)
    return wrapped


# ---------------- ROUTES ---------------- #
@app.route("/")
def landing():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return render_template("landing.html")


@app.route("/auth")
def auth():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    active_tab = request.args.get("tab", "login")
    return render_template("login.html", active_tab=active_tab)


@app.route("/login", methods=["POST"])
def login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    user_id = login_user(username, password)
    if user_id:
        session.clear()
        session["user_id"] = user_id
        session["username"] = username
        return redirect(url_for("dashboard"))

    flash("✗ Invalid credentials", "error")
    return redirect(url_for("auth", tab="login"))


@app.route("/register", methods=["POST"])
def register():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    if not username or not password:
        flash("✗ Username and password are required", "error")
        return redirect(url_for("auth", tab="register"))
    if len(username) > 64:
        flash("✗ Username must be 64 characters or fewer", "error")
        return redirect(url_for("auth", tab="register"))
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        flash("✗ Password must be at least 8 characters and no more than 72 bytes", "error")
        return redirect(url_for("auth", tab="register"))

    if register_user(username, password):
        flash("✓ Account created — login now", "success")
        return redirect(url_for("auth", tab="login"))

    flash("✗ Username already taken", "error")
    return redirect(url_for("auth", tab="register"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/dashboard")
@login_required
def dashboard():
    user_id = session["user_id"]
    expenses, income = load_dashboard_data(user_id)

    total_expense = sum(float(e["amount"]) for e in expenses) if expenses else 0.0
    total_income = sum(float(i["amount"]) for i in income) if income else 0.0
    savings = total_income - total_expense

    category_totals = {}
    for e in expenses:
        category_totals[e["category"]] = category_totals.get(e["category"], 0.0) + float(e["amount"])

    ai_insights = compute_ai_insights(user_id, expenses, income)
    monthly_summary = calculate_monthly_summary(expenses, income)
    current_budgets = budget_status(user_id, expenses)

    return render_template(
        "dashboard.html",
        username=session.get("username"),
        expenses=expenses,
        total_expense=total_expense,
        total_income=total_income,
        savings=savings,
        category_labels=list(category_totals.keys()),
        category_values=list(category_totals.values()),
        has_expenses=bool(expenses),
        ai_insights=ai_insights,
        monthly_summary=monthly_summary,
        today_date=date.today().isoformat(),
        budgets=current_budgets,
    )


@app.route("/transactions")
@login_required
def transactions():
    try:
        filters, page = parse_transaction_filters(request.args)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("transactions"))

    user_id = session["user_id"]
    rows, total = load_transactions(user_id, filters, page=page)
    page_size = 25
    total_pages = max(1, (total + page_size - 1) // page_size)
    if page > total_pages:
        page = total_pages
        rows, total = load_transactions(user_id, filters, page=page)
    return render_template(
        "transactions.html",
        transactions=rows,
        filters=filters,
        page=page,
        total=total,
        total_pages=total_pages,
    )


@app.route("/transactions.csv")
@login_required
def download_transactions_csv():
    try:
        filters, _ = parse_transaction_filters(request.args)
    except ValueError as exc:
        abort(400, description=str(exc))

    rows, _ = load_transactions(
        session["user_id"], filters, paginate=False
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["type", "date", "category", "payment", "amount", "description"]
    )
    for row in rows:
        writer.writerow([
            safe_export_text(row["transaction_type"]),
            safe_export_text(row["transaction_date"]),
            safe_export_text(row["category"]),
            safe_export_text(row["payment"]),
            row["amount"],
            safe_export_text(row["description"]),
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=cashflow_transactions.csv"},
    )


@app.route("/transactions.xlsx")
@login_required
def download_transactions_excel():
    try:
        filters, _ = parse_transaction_filters(request.args)
    except ValueError as exc:
        abort(400, description=str(exc))
    rows, _ = load_transactions(session["user_id"], filters, paginate=False)
    output = build_excel_report(rows)
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="cashflow_transactions.xlsx",
    )


@app.route("/reports/pdf")
@login_required
def download_transactions_pdf():
    try:
        filters, _ = parse_transaction_filters(request.args)
    except ValueError as exc:
        abort(400, description=str(exc))
    rows, _ = load_transactions(session["user_id"], filters, paginate=False)
    period_start = filters["start_date"]
    period_end = filters["end_date"]
    if period_start and period_end:
        period = f"{period_start} to {period_end}"
    elif period_start:
        period = f"From {period_start}"
    elif period_end:
        period = f"Through {period_end}"
    else:
        period = "All recorded dates"
    output = build_pdf_report(
        rows, period, BASE_DIR / "static" / "logo.png"
    )
    return send_file(
        output,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="cashflow_financial_report.pdf",
    )


@app.route(
    "/transactions/<transaction_type>/<int:transaction_id>/edit",
    methods=["GET", "POST"],
)
@login_required
def edit_transaction(transaction_type, transaction_id):
    transaction = get_transaction(
        session["user_id"], transaction_type, transaction_id
    )
    if transaction is None:
        abort(404)

    if request.method == "POST":
        try:
            values = validate_transaction(transaction_type, request.form)
        except ValueError as exc:
            flash(str(exc), "error")
            return render_template(
                "transaction_form.html", transaction=transaction,
                transaction_type=transaction_type,
            ), 400

        if update_transaction(
            session["user_id"], transaction_type, transaction_id, values
        ):
            flash("Transaction updated.", "success")
            return redirect(url_for("transactions"))
        abort(404)

    return render_template(
        "transaction_form.html",
        transaction=transaction,
        transaction_type=transaction_type,
    )


@app.route(
    "/transactions/<transaction_type>/<int:transaction_id>/delete",
    methods=["POST"],
)
@login_required
def remove_transaction(transaction_type, transaction_id):
    if not delete_transaction(
        session["user_id"], transaction_type, transaction_id
    ):
        abort(404)
    flash("Transaction deleted.", "success")
    return redirect(url_for("transactions"))


@app.route("/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    schema_ready = has_finance_schema()
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        limit = parse_money(request.form.get("monthly_limit"))
        month = request.form.get("month", date.today().strftime("%Y-%m"))
        try:
            month_date = date.fromisoformat(f"{month}-01")
        except (TypeError, ValueError):
            month_date = None
        try:
            alert_pct = int(request.form.get("alert_pct", "80"))
        except (TypeError, ValueError):
            alert_pct = 80
        if not category or len(category) > 255:
            flash("Enter a category no longer than 255 characters.", "error")
        elif limit is None:
            flash("Enter a valid monthly limit greater than zero.", "error")
        elif month_date is None or month_date.strftime("%Y-%m") != month:
            flash("Choose a valid budget month.", "error")
        elif not 1 <= alert_pct <= 100:
            flash("Alert threshold must be between 1 and 100 percent.", "error")
        else:
            try:
                if schema_ready:
                    save_monthly_budget(
                        session["user_id"], month, category, limit, alert_pct
                    )
                elif month == date.today().strftime("%Y-%m"):
                    save_budget(session["user_id"], category, limit)
                else:
                    raise ValueError(
                        "Monthly budget history requires the approved schema migration."
                    )
            except ValueError as exc:
                flash(str(exc), "error")
            else:
                flash("Monthly budget saved.", "success")
        return redirect(url_for("budgets", month=month))

    expenses, _ = load_dashboard_data(session["user_id"])
    month = request.args.get("month", date.today().strftime("%Y-%m"))
    try:
        month_date = date.fromisoformat(f"{month}-01")
        if month_date.strftime("%Y-%m") != month:
            raise ValueError
    except (TypeError, ValueError):
        abort(400, description="Choose a valid budget month.")
    return render_template(
        "budgets.html",
        budgets=budget_status(session["user_id"], expenses, month_date),
        categories=sorted({
            expense.get("category") for expense in expenses
            if expense.get("category")
        }),
        month=month,
        schema_ready=schema_ready,
    )


@app.route("/budgets/<budget_scope>/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete_budget(budget_scope, budget_id):
    tables = {
        "legacy": "budgets",
        "monthly": "monthly_budgets",
    }
    table = tables.get(budget_scope)
    if table is None or (budget_scope == "monthly" and not has_finance_schema()):
        abort(404)
    if not _execute_owned_mutation(
        f"DELETE FROM {table} WHERE id = %s AND user_id = %s",
        (budget_id, session["user_id"]),
    ):
        abort(404)
    flash("Budget deleted.", "success")
    return redirect(url_for("budgets"))


def finance_schema_required(feature):
    return render_template(
        "feature_upgrade.html",
        feature=feature,
        migration_version=FINANCE_SCHEMA_VERSION,
    ), 503


@app.route("/goals", methods=["GET", "POST"])
@login_required
def savings_goals():
    if not has_finance_schema():
        return finance_schema_required("Savings goals")
    if request.method == "POST":
        try:
            values = validate_goal_form(request.form)
            with finance_cursor() as (cursor, mode):
                create_savings_goal(
                    cursor,
                    mode,
                    session["user_id"],
                    values,
                )
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("savings_goals"))
        flash("Savings goal created.", "success")
        return redirect(url_for("savings_goals"))

    include_archived = request.args.get("archived") == "1"
    status = request.args.get("status", "").strip().lower()
    if status not in {"active", "paused", "completed", "archived"}:
        status = "archived" if include_archived else ""
    search = request.args.get("search", "").strip()
    if len(search) > 120:
        abort(400, description="Goal search must be 120 characters or fewer.")
    sort = request.args.get("sort", "deadline")
    if sort not in {"deadline", "progress", "amount", "name"}:
        abort(400, description="Choose a valid goal sort order.")
    with finance_cursor() as (cursor, _mode):
        goals = list_savings_goals(
            cursor,
            session["user_id"],
            include_archived=include_archived,
            status=status or None,
            search=search,
        )
        for goal in goals:
            goal["entries"] = list_goal_entries(
                cursor, session["user_id"], goal["id"]
            )
    if sort == "progress":
        goals.sort(key=lambda goal: goal["progress"], reverse=True)
    elif sort == "amount":
        goals.sort(key=lambda goal: goal["target_amount"], reverse=True)
    elif sort == "name":
        goals.sort(key=lambda goal: goal["name"].casefold())
    else:
        goals.sort(key=lambda goal: (goal["deadline"] is None, goal["deadline"] or ""))
    active_goals = [goal for goal in goals if goal["status"] == "active"]
    totals = {
        "count": len(active_goals),
        "target": sum((goal["target_amount"] for goal in active_goals), Decimal("0")),
        "saved": sum((goal["saved_amount"] for goal in active_goals), Decimal("0")),
        "remaining": sum((goal["remaining"] for goal in active_goals), Decimal("0")),
    }
    totals["progress"] = (
        min(100, float(totals["saved"] * 100 / totals["target"]))
        if totals["target"] else 0
    )
    return render_template(
        "goals.html",
        goals=goals,
        include_archived=include_archived,
        selected_status=status,
        search=search,
        sort=sort,
        totals=totals,
        today_date=date.today().isoformat(),
    )


@app.route("/goals/<int:goal_id>/edit", methods=["GET", "POST"])
@login_required
def edit_savings_goal(goal_id):
    if not has_finance_schema():
        return finance_schema_required("Savings goals")
    user_id = session["user_id"]
    if request.method == "POST":
        try:
            values = validate_goal_form(request.form)
            with finance_cursor() as (cursor, mode):
                update_savings_goal(cursor, mode, user_id, goal_id, values)
        except LookupError:
            abort(404)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("edit_savings_goal", goal_id=goal_id))
        flash("Savings goal updated.", "success")
        return redirect(url_for("savings_goals"))

    with finance_cursor() as (cursor, _mode):
        goals = list_savings_goals(cursor, user_id, include_archived=True)
    goal = next((item for item in goals if item["id"] == goal_id), None)
    if goal is None:
        abort(404)
    return render_template("goal_form.html", goal=goal)


@app.route("/goals/<int:goal_id>/entries", methods=["POST"])
@login_required
def add_goal_entry(goal_id):
    if not has_finance_schema():
        return finance_schema_required("Savings goals")
    entry_type = request.form.get("entry_type", "").strip()
    amount = parse_money(request.form.get("amount"))
    entry_date = parse_iso_date(
        request.form.get("entry_date") or date.today().isoformat()
    )
    note = request.form.get("note", "").strip()
    if entry_type not in {"contribution", "withdrawal"}:
        flash("Choose a valid contribution or withdrawal.", "error")
    elif amount is None:
        flash("Enter a valid amount greater than zero.", "error")
    elif entry_date is None or entry_date > date.today().isoformat():
        flash("Enter a valid date that is not in the future.", "error")
    elif len(note) > 255:
        flash("Note must be 255 characters or fewer.", "error")
    else:
        try:
            with finance_cursor() as (cursor, mode):
                record_goal_entry(
                    cursor, mode, session["user_id"], goal_id,
                    entry_type, amount, entry_date, note or None,
                )
        except LookupError:
            abort(404)
        except ValueError as exc:
            flash(str(exc), "error")
        else:
            flash(
                "Goal contribution recorded." if entry_type == "contribution"
                else "Goal withdrawal recorded.",
                "success",
            )
    return redirect(url_for("savings_goals"))


@app.route("/goals/<int:goal_id>/status/<status>", methods=["POST"])
@login_required
def set_savings_goal_status(goal_id, status):
    if not has_finance_schema():
        return finance_schema_required("Savings goals")
    if status not in {"active", "paused", "completed", "archived"}:
        abort(404)
    try:
        with finance_cursor() as (cursor, mode):
            set_goal_status(cursor, mode, session["user_id"], goal_id, status)
    except LookupError:
        abort(404)
    flash("Goal status updated.", "success")
    return redirect(url_for(
        "savings_goals",
        status=status if status != "active" else None,
        archived="1" if status == "archived" else None,
    ))


@app.route("/goals/<int:goal_id>/delete", methods=["POST"])
@login_required
def remove_savings_goal(goal_id):
    if not has_finance_schema():
        return finance_schema_required("Savings goals")
    try:
        with finance_cursor() as (cursor, mode):
            delete_savings_goal(cursor, mode, session["user_id"], goal_id)
    except LookupError:
        abort(404)
    flash("Savings goal and its separate contribution history deleted.", "success")
    return redirect(url_for("savings_goals"))


@app.route("/recurring", methods=["GET", "POST"])
@login_required
def recurring_transactions():
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    if request.method == "POST":
        try:
            values = validate_schedule_form(request.form)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("recurring_transactions"))
        with finance_cursor() as (cursor, _mode):
            create_scheduled_transaction(cursor, session["user_id"], values)
        flash("Recurring schedule created.", "success")
        return redirect(url_for("recurring_transactions"))

    status = request.args.get("status")
    if status not in {"active", "paused", "completed", "cancelled"}:
        status = None
    transaction_type = request.args.get("type")
    if transaction_type not in {"expense", "income"}:
        transaction_type = None
    category = request.args.get("category", "").strip()
    if len(category) > 255:
        abort(400, description="Category filter is too long.")
    with finance_cursor() as (cursor, _mode):
        schedules = list_scheduled_transactions(
            cursor, session["user_id"], status=status
        )
    categories = sorted({
        item["category"] for item in schedules if item["category"]
    })
    summary = recurring_summary(schedules)
    if transaction_type:
        schedules = [
            item for item in schedules
            if item["transaction_type"] == transaction_type
        ]
    if category:
        schedules = [
            item for item in schedules if item["category"] == category
        ]
    return render_template(
        "recurring.html",
        schedules=schedules,
        status=status or "all",
        transaction_type=transaction_type or "all",
        category=category,
        categories=categories,
        summary=summary,
        today=date.today().isoformat(),
    )


@app.route("/recurring/<int:schedule_id>/edit", methods=["GET", "POST"])
@login_required
def edit_recurring_transaction(schedule_id):
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    user_id = session["user_id"]
    if request.method == "POST":
        try:
            values = validate_schedule_form(request.form)
            with finance_cursor() as (cursor, mode):
                update_scheduled_transaction(
                    cursor, mode, user_id, schedule_id, values
                )
        except LookupError:
            abort(404)
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("edit_recurring_transaction", schedule_id=schedule_id))
        flash("Recurring schedule updated.", "success")
        return redirect(url_for("recurring_transactions"))

    with finance_cursor() as (cursor, _mode):
        schedules = list_scheduled_transactions(cursor, user_id)
    schedule = next((item for item in schedules if item["id"] == schedule_id), None)
    if schedule is None:
        abort(404)
    return render_template(
        "recurring_form.html", schedule=schedule, today=date.today().isoformat()
    )


@app.route(
    "/recurring/<int:schedule_id>/status/<status>",
    methods=["POST"],
)
@login_required
def set_recurring_status(schedule_id, status):
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    if status not in {"active", "paused", "completed", "cancelled"}:
        abort(404)
    try:
        with finance_cursor() as (cursor, mode):
            set_scheduled_status(cursor, mode, session["user_id"], schedule_id, status)
    except LookupError:
        abort(404)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("recurring_transactions"))
    flash("Recurring schedule status updated.", "success")
    return redirect(url_for("recurring_transactions"))


@app.route("/recurring/<int:schedule_id>/record", methods=["POST"])
@login_required
def record_recurring_transaction(schedule_id):
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    try:
        with finance_cursor() as (cursor, mode):
            recorded = record_due_transaction(
                cursor, mode, session["user_id"], schedule_id
            )
    except LookupError:
        abort(404)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash(
            "Scheduled payment recorded." if recorded
            else "Schedule has ended and was marked complete.",
            "success",
        )
    return redirect(url_for("recurring_transactions"))


@app.route("/recurring/<int:schedule_id>/skip", methods=["POST"])
@login_required
def skip_recurring_transaction(schedule_id):
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    try:
        with finance_cursor() as (cursor, mode):
            due_date, next_date = skip_due_transaction(
                cursor, mode, session["user_id"], schedule_id
            )
    except LookupError:
        abort(404)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash(f"Occurrence for {due_date} skipped; next due {next_date}.", "success")
    return redirect(url_for("recurring_transactions"))


@app.route("/recurring/<int:schedule_id>/delete", methods=["POST"])
@login_required
def delete_recurring_transaction(schedule_id):
    if not has_finance_schema():
        return finance_schema_required("Recurring transactions")
    try:
        with finance_cursor() as (cursor, mode):
            delete_scheduled_transaction(
                cursor, mode, session["user_id"], schedule_id
            )
    except LookupError:
        abort(404)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("recurring_transactions"))
    flash(
        "Schedule removed from active processing. Previously recorded transactions were kept.",
        "success",
    )
    return redirect(url_for("recurring_transactions"))


# ---------------- AI API ENDPOINTS ---------------- #
@app.route("/api/ai-parse-expense", methods=["POST"])
@login_required
def api_ai_parse_expense():
    payload = request.get_json(silent=True) or {}
    text = payload.get("text", "").strip()
    if not text:
        return jsonify({"success": False, "error": "Empty text"}), 400

    parsed = parse_expense_text(text)
    return jsonify({"success": True, "data": parsed})


@app.route("/api/ai-insights", methods=["GET"])
@login_required
def api_ai_insights():
    user_id = session["user_id"]
    insights = compute_ai_insights(user_id)
    return jsonify({"success": True, "insights": insights})


@app.route("/api/ai-chat", methods=["POST"])
@login_required
def api_ai_chat():
    payload = request.get_json(silent=True) or {}
    message = payload.get("message", "").strip()
    if not message:
        return jsonify({"success": False, "error": "Message cannot be empty"}), 400

    user_id = session["user_id"]
    reply = chat_with_financial_ai(user_id, message)
    return jsonify({"success": True, "reply": reply})



@app.route("/add-expense", methods=["POST"])
@login_required
def add_expense_route():
    user_id = session["user_id"]
    try:
        values = validate_transaction("expense", request.form)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("dashboard"))

    insert_expense(
        user_id, values["date"], values["category"], values["payment"],
        values["amount"], values["description"],
    )
    flash("✓ Expense logged", "success")
    return redirect(url_for("dashboard"))


@app.route("/add-income", methods=["POST"])
@login_required
def add_income_route():
    user_id = session["user_id"]
    try:
        values = validate_transaction("income", request.form)
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("dashboard"))

    insert_income(user_id, values["amount"], values["date"])
    flash("✓ Income recorded", "success")
    return redirect(url_for("dashboard"))


@app.route("/download-csv")
@login_required
def download_csv():
    user_id = session["user_id"]
    expenses = load_expenses(user_id)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["expense_date", "category", "payment", "amount", "description"])
    for e in expenses:
        writer.writerow([
            safe_export_text(e["expense_date"]),
            safe_export_text(e["category"]),
            safe_export_text(e["payment"]),
            e["amount"],
            safe_export_text(e["description"]),
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"}
    )


@app.route("/sitemap.xml")
def sitemap():
    return send_from_directory(BASE_DIR / "public", "sitemap.xml")


@app.route("/robots.txt")
def robots():
    return send_from_directory(BASE_DIR / "public", "robots.txt")




if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "").lower() in {"1", "true", "yes", "on"}
    app.run(debug=debug, port=5000, threaded=True)