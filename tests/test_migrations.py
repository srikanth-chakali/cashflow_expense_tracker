import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import migrate_finance
from modules.schema_migrations import (
    FINANCE_SCHEMA_VERSION,
    apply_finance_schema,
    finance_schema_ready,
)


def create_legacy_database(path):
    conn = sqlite3.connect(path)
    try:
        conn.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE,
                password TEXT
            );
            CREATE TABLE expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                expense_date TEXT,
                category TEXT,
                payment TEXT,
                amount REAL,
                description TEXT
            );
            CREATE TABLE income (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount REAL,
                date DATE
            );
            CREATE TABLE budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                category TEXT,
                monthly_limit REAL
            );
            CREATE INDEX idx_expenses_user_id ON expenses(user_id);
            CREATE INDEX idx_income_user_id ON income(user_id);
        """)
        conn.execute(
            "INSERT INTO users (id, username, password) VALUES (1, ?, ?)",
            ("migration-test-user", "test-password-hash"),
        )
        conn.execute(
            """
            INSERT INTO expenses
            (user_id, expense_date, category, payment, amount, description)
            VALUES (1, '2026-10-01', 'Food', 'Cash', 850, 'Legacy expense')
            """
        )
        conn.execute(
            "INSERT INTO income (user_id, amount, date) "
            "VALUES (1, 100000, '2026-10-01')"
        )
        conn.commit()
    finally:
        conn.close()


class FinanceMigrationTests(unittest.TestCase):
    def test_sqlite_dry_run_is_read_only_and_checks_the_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "legacy-source.db"
            target_path = Path(temp_dir) / "cashflow-target.db"
            backup_path = Path(temp_dir) / "cashflow-backup.db"
            create_legacy_database(source_path)
            source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
            try:
                target = sqlite3.connect(target_path)
                source.backup(target)
                target.close()
                backup = sqlite3.connect(backup_path)
                source.backup(backup)
                backup.close()
            finally:
                source.close()

            output = io.StringIO()
            with patch.dict(os.environ, {"DATABASE_URL": ""}):
                with redirect_stdout(output):
                    result = migrate_finance.main([
                        "--sqlite-path", str(target_path),
                        "--backup-file", str(backup_path),
                    ])
            self.assertEqual(result, 0)
            self.assertIn("read-only database checks passed", output.getvalue())
            self.assertIn("Finance schema: pending", output.getvalue())

            conn = sqlite3.connect(target_path)
            try:
                migration_table = conn.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'schema_migrations'"
                ).fetchone()
                self.assertIsNone(migration_table)
            finally:
                conn.close()

    def test_upgrade_from_001_preserves_ledger_and_paid_recurring_history(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "legacy-source.db"
            copy_path = Path(temp_dir) / "cashflow-v1.db"
            create_legacy_database(source_path)
            source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
            copy = sqlite3.connect(copy_path)
            try:
                source.backup(copy)
            finally:
                source.close()
                copy.close()

            conn = sqlite3.connect(copy_path)
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                self.assertTrue(
                    apply_finance_schema(
                        conn, "sqlite", target_version="001_finance_features"
                    )
                )
                user_id = conn.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
                conn.execute(
                    "INSERT INTO savings_goals "
                    "(user_id, name, target_amount, deadline, color) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (user_id, "Preserved goal", 400, None, "#00ffa3"),
                )
                conn.execute(
                    """
                    INSERT INTO scheduled_transactions
                    (user_id, transaction_type, category, payment, amount,
                     description, frequency, start_date, next_date)
                    VALUES (?, 'expense', 'Bills', 'UPI', 75, 'Internet bill',
                            'monthly', '2026-10-01', '2026-11-01')
                    """,
                    (user_id,),
                )
                schedule_id = conn.execute(
                    "SELECT id FROM scheduled_transactions ORDER BY id DESC LIMIT 1"
                ).fetchone()[0]
                conn.execute(
                    """
                    INSERT INTO expenses
                    (user_id, expense_date, category, payment, amount, description)
                    VALUES (?, '2026-10-01', 'Bills', 'UPI', 68.50, 'Internet bill')
                    """,
                    (user_id,),
                )
                transaction_id = conn.execute(
                    "SELECT id FROM expenses ORDER BY id DESC LIMIT 1"
                ).fetchone()[0]
                conn.execute(
                    """
                    INSERT INTO recurring_runs
                    (scheduled_transaction_id, due_date, transaction_type, transaction_id)
                    VALUES (?, '2026-10-01', 'expense', ?)
                    """,
                    (schedule_id, transaction_id),
                )
                conn.commit()

                self.assertTrue(apply_finance_schema(conn, "sqlite"))
                goal = conn.execute(
                    "SELECT name, workflow_status FROM savings_goals"
                ).fetchone()
                self.assertEqual(tuple(goal), ("Preserved goal", "active"))
                schedule = conn.execute(
                    "SELECT title, lifecycle_status, frequency_interval "
                    "FROM scheduled_transactions WHERE id = ?",
                    (schedule_id,),
                ).fetchone()
                self.assertEqual(tuple(schedule), ("Internet bill", "active", 1))
                occurrence = conn.execute(
                    "SELECT amount, status, transaction_id FROM recurring_occurrences "
                    "WHERE scheduled_transaction_id = ?",
                    (schedule_id,),
                ).fetchone()
                self.assertEqual(tuple(occurrence), (68.5, "paid", transaction_id))
                self.assertFalse(apply_finance_schema(conn, "sqlite"))
                self.assertEqual(
                    conn.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
            finally:
                conn.close()

    def test_migration_is_additive_repeatable_and_preserves_database_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_path = Path(temp_dir) / "legacy-source.db"
            copy_path = Path(temp_dir) / "cashflow-copy.db"
            create_legacy_database(source_path)
            source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
            copy = sqlite3.connect(copy_path)
            try:
                source.backup(copy)
            finally:
                source.close()
                copy.close()

            conn = sqlite3.connect(copy_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                counts_before = {
                    table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("users", "expenses", "income", "budgets")
                }
                totals_before = {
                    table: Decimal(str(conn.execute(
                        f"SELECT COALESCE(SUM(amount), 0) FROM {table}"
                    ).fetchone()[0])).quantize(Decimal("0.01"))
                    for table in ("expenses", "income")
                }
                self.assertTrue(apply_finance_schema(conn, "sqlite"))
                self.assertFalse(apply_finance_schema(conn, "sqlite"))
                self.assertTrue(finance_schema_ready(conn, "sqlite"))

                counts_after = {
                    table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("users", "expenses", "income", "budgets")
                }
                totals_after = {
                    table: Decimal(str(conn.execute(
                        f"SELECT COALESCE(SUM(amount), 0) FROM {table}"
                    ).fetchone()[0])).quantize(Decimal("0.01"))
                    for table in ("expenses", "income")
                }
                self.assertEqual(counts_after, counts_before)
                self.assertEqual(totals_after, totals_before)
                versions = [
                    row[0] for row in conn.execute(
                        "SELECT version FROM schema_migrations"
                    ).fetchall()
                ]
                self.assertEqual(
                    versions,
                    ["001_finance_features", FINANCE_SCHEMA_VERSION],
                )
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
                self.assertEqual(integrity, "ok")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
