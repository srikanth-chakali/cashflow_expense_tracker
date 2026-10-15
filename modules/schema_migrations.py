BASE_FINANCE_SCHEMA_VERSION = "001_finance_features"
FINANCE_SCHEMA_VERSION = "002_finance_lifecycle"


def apply_finance_schema(conn, mode, target_version=None):
    if mode not in {"sqlite", "postgres"}:
        raise ValueError("Unsupported database mode.")
    if target_version not in {
        None, BASE_FINANCE_SCHEMA_VERSION, FINANCE_SCHEMA_VERSION
    }:
        raise ValueError("Unsupported finance schema target version.")
    placeholder = "?" if mode == "sqlite" else "%s"
    cursor = conn.cursor()
    try:
        if mode == "sqlite":
            cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(64) PRIMARY KEY,
                applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor.execute(
            f"SELECT version FROM schema_migrations WHERE version IN "
            f"({placeholder}, {placeholder})",
            (BASE_FINANCE_SCHEMA_VERSION, FINANCE_SCHEMA_VERSION),
        )
        applied_versions = {row[0] for row in cursor.fetchall()}
        changed = False

        if BASE_FINANCE_SCHEMA_VERSION not in applied_versions:
            if mode == "sqlite":
                statements = [
                    """
                    CREATE TABLE IF NOT EXISTS monthly_budgets (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        month TEXT NOT NULL CHECK (length(month) = 7),
                        category TEXT NOT NULL,
                        monthly_limit DECIMAL(12,2) NOT NULL CHECK (monthly_limit > 0),
                        alert_pct INTEGER NOT NULL DEFAULT 80
                            CHECK (alert_pct BETWEEN 1 AND 100),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (user_id, month, category),
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS savings_goals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        target_amount DECIMAL(12,2) NOT NULL CHECK (target_amount > 0),
                        deadline TEXT,
                        color TEXT NOT NULL DEFAULT '#00ffa3',
                        status TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'archived')),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS savings_goal_entries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        goal_id INTEGER NOT NULL,
                        entry_type TEXT NOT NULL
                            CHECK (entry_type IN ('contribution', 'withdrawal')),
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        entry_date TEXT NOT NULL,
                        note TEXT,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (goal_id) REFERENCES savings_goals(id) ON DELETE CASCADE
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS scheduled_transactions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        transaction_type TEXT NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        category TEXT,
                        payment TEXT,
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        description TEXT,
                        frequency TEXT NOT NULL
                            CHECK (frequency IN ('daily', 'weekly', 'monthly')),
                        start_date TEXT NOT NULL,
                        end_date TEXT,
                        next_date TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'paused', 'completed')),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS recurring_runs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        scheduled_transaction_id INTEGER NOT NULL,
                        due_date TEXT NOT NULL,
                        transaction_type TEXT NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        transaction_id INTEGER NOT NULL,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (scheduled_transaction_id, due_date),
                        FOREIGN KEY (scheduled_transaction_id)
                            REFERENCES scheduled_transactions(id) ON DELETE CASCADE
                    )
                    """,
                ]
                index_statements = [
                    "CREATE INDEX IF NOT EXISTS idx_monthly_budgets_user_month "
                    "ON monthly_budgets(user_id, month)",
                    "CREATE INDEX IF NOT EXISTS idx_savings_goals_user_status "
                    "ON savings_goals(user_id, status)",
                    "CREATE INDEX IF NOT EXISTS idx_goal_entries_goal_date "
                    "ON savings_goal_entries(goal_id, entry_date)",
                    "CREATE INDEX IF NOT EXISTS idx_scheduled_user_next_status "
                    "ON scheduled_transactions(user_id, next_date, status)",
                ]
            else:
                statements = [
                    """
                    CREATE TABLE IF NOT EXISTS monthly_budgets (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        month VARCHAR(7) NOT NULL CHECK (length(month) = 7),
                        category VARCHAR(255) NOT NULL,
                        monthly_limit DECIMAL(12,2) NOT NULL CHECK (monthly_limit > 0),
                        alert_pct INTEGER NOT NULL DEFAULT 80
                            CHECK (alert_pct BETWEEN 1 AND 100),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (user_id, month, category)
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS savings_goals (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        name VARCHAR(255) NOT NULL,
                        target_amount DECIMAL(12,2) NOT NULL CHECK (target_amount > 0),
                        deadline DATE,
                        color VARCHAR(32) NOT NULL DEFAULT '#00ffa3',
                        status VARCHAR(16) NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'archived')),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS savings_goal_entries (
                        id SERIAL PRIMARY KEY,
                        goal_id INTEGER NOT NULL
                            REFERENCES savings_goals(id) ON DELETE CASCADE,
                        entry_type VARCHAR(16) NOT NULL
                            CHECK (entry_type IN ('contribution', 'withdrawal')),
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        entry_date DATE NOT NULL,
                        note TEXT,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS scheduled_transactions (
                        id SERIAL PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        transaction_type VARCHAR(16) NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        category VARCHAR(255),
                        payment VARCHAR(255),
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        description TEXT,
                        frequency VARCHAR(16) NOT NULL
                            CHECK (frequency IN ('daily', 'weekly', 'monthly')),
                        start_date DATE NOT NULL,
                        end_date DATE,
                        next_date DATE NOT NULL,
                        status VARCHAR(16) NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'paused', 'completed')),
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """,
                    """
                    CREATE TABLE IF NOT EXISTS recurring_runs (
                        id SERIAL PRIMARY KEY,
                        scheduled_transaction_id INTEGER NOT NULL
                            REFERENCES scheduled_transactions(id) ON DELETE CASCADE,
                        due_date DATE NOT NULL,
                        transaction_type VARCHAR(16) NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        transaction_id INTEGER NOT NULL,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (scheduled_transaction_id, due_date)
                    )
                    """,
                ]
                index_statements = [
                    "CREATE INDEX IF NOT EXISTS idx_monthly_budgets_user_month "
                    "ON monthly_budgets(user_id, month)",
                    "CREATE INDEX IF NOT EXISTS idx_savings_goals_user_status "
                    "ON savings_goals(user_id, status)",
                    "CREATE INDEX IF NOT EXISTS idx_goal_entries_goal_date "
                    "ON savings_goal_entries(goal_id, entry_date)",
                    "CREATE INDEX IF NOT EXISTS idx_scheduled_user_next_status "
                    "ON scheduled_transactions(user_id, next_date, status)",
                ]
    
            for statement in statements + index_statements:
                cursor.execute(statement)
            cursor.execute(
                f"INSERT INTO schema_migrations (version) VALUES ({placeholder})",
                (BASE_FINANCE_SCHEMA_VERSION,),
            )
            changed = True

        if (
            FINANCE_SCHEMA_VERSION not in applied_versions
            and target_version != BASE_FINANCE_SCHEMA_VERSION
        ):
            if mode == "sqlite":
                lifecycle_statements = [
                    """
                    ALTER TABLE savings_goals
                    ADD COLUMN description TEXT
                    """,
                    """
                    ALTER TABLE savings_goals
                    ADD COLUMN category TEXT
                    """,
                    """
                    ALTER TABLE savings_goals
                    ADD COLUMN workflow_status TEXT NOT NULL DEFAULT 'active'
                        CHECK (workflow_status IN ('active', 'paused', 'completed'))
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN frequency_interval INTEGER NOT NULL DEFAULT 1
                        CHECK (frequency_interval BETWEEN 1 AND 12)
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN lifecycle_status TEXT NOT NULL DEFAULT 'active'
                        CHECK (lifecycle_status IN
                               ('active', 'paused', 'completed', 'cancelled'))
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN reminder_enabled INTEGER NOT NULL DEFAULT 0
                        CHECK (reminder_enabled IN (0, 1))
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN title TEXT
                    """,
                    """
                    CREATE TABLE recurring_occurrences (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        scheduled_transaction_id INTEGER NOT NULL,
                        due_date TEXT NOT NULL,
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        status TEXT NOT NULL
                            CHECK (status IN ('paid', 'skipped')),
                        transaction_type TEXT NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        transaction_id INTEGER,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (scheduled_transaction_id, due_date),
                        FOREIGN KEY (scheduled_transaction_id)
                            REFERENCES scheduled_transactions(id) ON DELETE CASCADE
                    )
                    """,
                    """
                    INSERT INTO recurring_occurrences
                    (scheduled_transaction_id, due_date, amount, status,
                     transaction_type, transaction_id)
                    SELECT r.scheduled_transaction_id, r.due_date,
                           CASE
                               WHEN r.transaction_type = 'expense' THEN
                                   COALESCE((SELECT amount FROM expenses
                                             WHERE id = r.transaction_id), s.amount)
                               ELSE
                                   COALESCE((SELECT amount FROM income
                                             WHERE id = r.transaction_id), s.amount)
                           END,
                           'paid', r.transaction_type, r.transaction_id
                    FROM recurring_runs r
                    JOIN scheduled_transactions s
                      ON s.id = r.scheduled_transaction_id
                    """,
                    """
                    UPDATE scheduled_transactions
                    SET title = COALESCE(NULLIF(description, ''), category, transaction_type)
                    """,
                    """
                    UPDATE scheduled_transactions
                    SET lifecycle_status = status
                    """,
                ]
                lifecycle_indexes = [
                    "CREATE INDEX idx_recurring_occurrences_schedule_date "
                    "ON recurring_occurrences(scheduled_transaction_id, due_date)",
                    "CREATE INDEX idx_scheduled_user_lifecycle_due "
                    "ON scheduled_transactions(user_id, lifecycle_status, next_date)",
                ]
            else:
                lifecycle_statements = [
                    """
                    ALTER TABLE savings_goals ADD COLUMN description TEXT
                    """,
                    """
                    ALTER TABLE savings_goals ADD COLUMN category VARCHAR(255)
                    """,
                    """
                    ALTER TABLE savings_goals
                    ADD COLUMN workflow_status VARCHAR(16) NOT NULL DEFAULT 'active'
                        CHECK (workflow_status IN ('active', 'paused', 'completed'))
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN frequency_interval INTEGER NOT NULL DEFAULT 1
                        CHECK (frequency_interval BETWEEN 1 AND 12)
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN lifecycle_status VARCHAR(16) NOT NULL DEFAULT 'active'
                        CHECK (lifecycle_status IN
                               ('active', 'paused', 'completed', 'cancelled'))
                    """,
                    """
                    ALTER TABLE scheduled_transactions
                    ADD COLUMN reminder_enabled BOOLEAN NOT NULL DEFAULT FALSE
                    """,
                    """
                    ALTER TABLE scheduled_transactions ADD COLUMN title VARCHAR(255)
                    """,
                    """
                    CREATE TABLE recurring_occurrences (
                        id SERIAL PRIMARY KEY,
                        scheduled_transaction_id INTEGER NOT NULL
                            REFERENCES scheduled_transactions(id) ON DELETE CASCADE,
                        due_date DATE NOT NULL,
                        amount DECIMAL(12,2) NOT NULL CHECK (amount > 0),
                        status VARCHAR(16) NOT NULL
                            CHECK (status IN ('paid', 'skipped')),
                        transaction_type VARCHAR(16) NOT NULL
                            CHECK (transaction_type IN ('expense', 'income')),
                        transaction_id INTEGER,
                        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (scheduled_transaction_id, due_date)
                    )
                    """,
                    """
                    INSERT INTO recurring_occurrences
                    (scheduled_transaction_id, due_date, amount, status,
                     transaction_type, transaction_id)
                    SELECT r.scheduled_transaction_id, r.due_date,
                           s.amount, 'paid', r.transaction_type, r.transaction_id
                    FROM recurring_runs r
                    JOIN scheduled_transactions s ON s.id = r.scheduled_transaction_id
                    """,
                    """
                    UPDATE scheduled_transactions
                    SET title = COALESCE(NULLIF(description, ''), category, transaction_type)
                    """,
                    """
                    UPDATE scheduled_transactions
                    SET lifecycle_status = status
                    """,
                ]
                lifecycle_indexes = [
                    "CREATE INDEX idx_recurring_occurrences_schedule_date "
                    "ON recurring_occurrences(scheduled_transaction_id, due_date)",
                    "CREATE INDEX idx_scheduled_user_lifecycle_due "
                    "ON scheduled_transactions(user_id, lifecycle_status, next_date)",
                ]

            for statement in lifecycle_statements + lifecycle_indexes:
                cursor.execute(statement)
            cursor.execute(
                f"INSERT INTO schema_migrations (version) VALUES ({placeholder})",
                (FINANCE_SCHEMA_VERSION,),
            )
            changed = True

        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def finance_schema_ready(conn, mode):
    placeholder = "?" if mode == "sqlite" else "%s"
    cursor = conn.cursor()
    try:
        if mode == "sqlite":
            cursor.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = 'schema_migrations'"
            )
        elif mode == "postgres":
            cursor.execute("SELECT to_regclass('schema_migrations')")
        else:
            raise ValueError("Unsupported database mode.")
        relation = cursor.fetchone()
        if relation is None or relation[0] is None:
            return False
        cursor.execute(
            f"SELECT 1 FROM schema_migrations WHERE version = {placeholder}",
            (FINANCE_SCHEMA_VERSION,),
        )
        return cursor.fetchone() is not None
    finally:
        cursor.close()
