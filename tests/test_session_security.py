import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


from support import PROJECT_DIR, TEST_SECRET, cashflow_app, _test_db_dir


class SessionSecurityTests(unittest.TestCase):
    def test_app_uses_configured_secret_without_insecure_fallback(self):
        self.assertEqual(
            cashflow_app.app.secret_key,
            TEST_SECRET,
        )
        self.assertNotEqual(cashflow_app.app.secret_key, "dev-secret-change-me")

    def test_app_refuses_to_start_without_a_secret(self):
        env = os.environ.copy()
        env["SECRET_KEY"] = ""
        env["DATABASE_URL"] = ""
        env["CASHFLOW_SQLITE_PATH"] = os.path.join(
            _test_db_dir.name, "missing-secret.db"
        )
        result = subprocess.run(
            [sys.executable, "-c", "import app"],
            cwd=PROJECT_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SECRET_KEY", result.stderr)

    def test_dashboard_requires_an_authenticated_session(self):
        response = cashflow_app.app.test_client().get("/dashboard")
        self.assertEqual(response.status_code, 302)

    def test_import_does_not_initialize_a_database_automatically(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "not-created.db")
            env = os.environ.copy()
            env["SECRET_KEY"] = TEST_SECRET
            env["DATABASE_URL"] = ""
            env["CASHFLOW_SQLITE_PATH"] = database_path
            result = subprocess.run(
                [sys.executable, "-c", "import app"],
                cwd=PROJECT_DIR,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(os.path.exists(database_path))

    def test_postgres_connection_failure_never_selects_sqlite(self):
        original_mode = cashflow_app._db_mode
        original_pool = cashflow_app._connection_pool
        try:
            cashflow_app._db_mode = None
            cashflow_app._connection_pool = None
            with patch.dict(
                os.environ,
                {"DATABASE_URL": "postgresql://user:password@db.invalid/cashflow"},
            ):
                with patch.object(
                    cashflow_app.pg_pool,
                    "ThreadedConnectionPool",
                    side_effect=OSError("connection failed"),
                ):
                    with self.assertRaisesRegex(RuntimeError, "configured PostgreSQL"):
                        cashflow_app.get_db_connection()
            self.assertIsNone(cashflow_app._db_mode)
        finally:
            cashflow_app._db_mode = original_mode
            cashflow_app._connection_pool = original_pool


if __name__ == "__main__":
    unittest.main()
