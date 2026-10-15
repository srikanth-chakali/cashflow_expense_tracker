"""Apply additive finance tables only after a separate verified backup exists."""
import argparse
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv

from modules.schema_migrations import apply_finance_schema, finance_schema_ready


def _row_counts(conn, mode):
    cursor = conn.cursor()
    try:
        tables = ("users", "expenses", "income", "budgets")
        result = {}
        for table in tables:
            if mode == "sqlite":
                cursor.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (table,),
                )
            else:
                cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                result[table] = None
                continue
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            result[table] = cursor.fetchone()[0]
        return result
    finally:
        cursor.close()


def _sqlite_integrity(conn, label):
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed for {label}.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path",
        help="Explicit path to the SQLite database; required for SQLite.",
    )
    parser.add_argument(
        "--backup-file",
        required=True,
        help="Path to a verified backup made before this migration.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration (without this flag the command is a dry run).",
    )
    args = parser.parse_args(argv)

    project_dir = Path(__file__).resolve().parent
    load_dotenv(project_dir / ".env")
    backup = Path(args.backup_file).resolve()
    if not backup.is_file() or backup.stat().st_size == 0:
        parser.error("--backup-file must name a non-empty, verified backup.")

    database_url = os.getenv("DATABASE_URL", "").strip()
    if args.sqlite_path:
        if database_url:
            parser.error("Unset DATABASE_URL when selecting --sqlite-path.")
        database_path = Path(args.sqlite_path).resolve()
        if database_path == backup:
            parser.error("The backup file must not be the SQLite database itself.")
        if not database_path.is_file():
            parser.error("--sqlite-path must name an existing database file.")
        backup_conn = sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)
        try:
            _sqlite_integrity(backup_conn, "the supplied backup")
        finally:
            backup_conn.close()
        if args.apply:
            conn = sqlite3.connect(database_path)
            conn.execute("PRAGMA foreign_keys = ON")
        else:
            conn = sqlite3.connect(
                database_path.as_uri() + "?mode=ro", uri=True
            )
        mode = "sqlite"
    else:
        if not database_url:
            parser.error("Set DATABASE_URL or provide --sqlite-path.")
        import psycopg2

        conn = psycopg2.connect(database_url, connect_timeout=5, sslmode="require")
        if not args.apply:
            conn.set_session(readonly=True)
        mode = "postgres"

    try:
        if mode == "sqlite":
            _sqlite_integrity(conn, "the target database")
        before = _row_counts(conn, mode)
        if not args.apply:
            if before["users"] is None:
                parser.error("The target database has no users table.")
            already_applied = finance_schema_ready(conn, mode)
            print("Dry run: read-only database checks passed; no changes made.")
            print("Current table row counts:", before)
            print(
                "Finance schema:",
                "already applied" if already_applied else "pending",
            )
            return 0

        changed = apply_finance_schema(conn, mode)
        after = _row_counts(conn, mode)
        if before != after:
            raise RuntimeError("Existing financial table row counts changed.")
        if mode == "sqlite":
            _sqlite_integrity(conn, "the target database after migration")
        print(
            "Migration applied." if changed else "Migration was already applied."
        )
        print("Preserved existing table row counts:", before)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
