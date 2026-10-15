import os
import sys
import tempfile
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parents[1]
_test_db_dir = tempfile.TemporaryDirectory()
TEST_SECRET = "test-only-secret-key-with-at-least-32-bytes"
os.environ["SECRET_KEY"] = TEST_SECRET
os.environ["DATABASE_URL"] = ""
os.environ["CASHFLOW_SQLITE_PATH"] = str(Path(_test_db_dir.name) / "test.db")
sys.path.insert(0, str(PROJECT_DIR))

import app as cashflow_app
cashflow_app.initialize_database()


def create_user(prefix="test-user"):
    username = f"{prefix}-{os.urandom(8).hex()}"
    password = "test-password"
    if not cashflow_app.register_user(username, password):
        raise RuntimeError("Could not create isolated test user.")
    user_id = cashflow_app.login_user(username, password)
    if user_id is None:
        raise RuntimeError("Could not authenticate isolated test user.")
    return user_id, username
