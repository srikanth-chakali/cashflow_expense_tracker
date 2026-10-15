# CashFlow - Personal Finance Tracker

CashFlow is a personal finance project with two separate web applications:

- **Flask** (`app.py`): a server-rendered web app built with Flask, Jinja,
  HTML, CSS, and JavaScript.
- **Streamlit** (`streamlit_app.py`): a Python dashboard app with its own
  authentication, page routing, and database layer.

Choose the app you want to run and install its matching dependencies. The two
apps are separate implementations; using one does not start the other. Both
default to a local `cashflow.db` file, but their schemas and feature behavior
differ. They do not synchronize data between separate databases or provide an
automatic migration between the apps.

## Contents

- [Features](#features)
- [Project layout](#project-layout)
- [Requirements](#requirements)
- [Run the Flask app](#run-the-flask-app)
- [Run the Streamlit app](#run-the-streamlit-app)
- [Database configuration](#database-configuration)
- [Flask finance schema migrations](#flask-finance-schema-migrations)
- [Tests](#tests)
- [Security notes](#security-notes)
- [Project link](#project-link)

## Features

### Flask app

- Account registration and login with user-scoped financial records.
- Expense and income creation, editing, deletion, search, filtering, sorting,
  and pagination.
- Monthly financial summaries, historical comparisons, category budgets, and
  budget utilization alerts.
- CSV, PDF, and Excel transaction exports.
- Savings goals with progress tracking and a separate contribution/withdrawal
  history.
- Recurring income and expense schedules, with explicit pay/receive and skip
  actions, occurrence history, and optional reminders.
- Dashboard AI tools for natural-language expense parsing and an AI finance
  assistant.
- Responsive interface with reduced-motion support.

### Streamlit app

- Dashboard, transactions, budgets, savings goals, recurring transactions,
  AI insights, reports, and settings.
- Account registration and login.
- SQLite by default, with an optional MySQL connection.
- Rule-based AI insight responses; Gemini-powered responses can be enabled with
  an API key.

Savings goal allocations do not create income or expense records. Flask
recurring schedules do not post transactions automatically; a user must record
each due occurrence.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Flask app, routes, security configuration, and Flask database adapter |
| `streamlit_app.py` | Streamlit app entry point |
| `modules/` | Shared project modules and the Streamlit database, routing, auth, and finance logic |
| `pages/` | Streamlit feature pages |
| `templates/` | Flask Jinja templates |
| `static/` | Flask CSS, JavaScript, and static assets |
| `tests/` | Flask unit and integration tests |
| `migrate_finance.py` | Explicit, backup-gated Flask finance schema migration tool |
| `inspect_db.py` | SQLite database inspection utility |
| `requirements.txt` | Flask app dependencies |
| `requirements_streamlit.txt` | Streamlit app dependencies |
| `.streamlit/config.toml` | Streamlit server and theme configuration |

The Flask app's finance validation, feature operations, reports, and schema
migrations are primarily in `modules/finance_validation.py`,
`modules/finance_features.py`, `modules/flask_reports.py`, and
`modules/schema_migrations.py`.

## Requirements

- Python 3.10 or newer is recommended.
- Install dependencies for the app you plan to run.
- A database server is optional for local use: both apps support SQLite by
  default. PostgreSQL is supported by Flask; MySQL is supported by Streamlit.

Commands below use the Python launcher on Windows (`py -3`) and should be run
from the project directory.

## Run the Flask app

### 1. Install dependencies

```powershell
py -3 -m pip install -r requirements.txt
```

### 2. Configure the environment

Flask loads a `.env` file from the project directory. Create one containing a
secret key of at least 32 bytes:

```dotenv
SECRET_KEY=replace-with-a-random-secret-of-at-least-32-bytes
```

Generate a random value with:

```powershell
py -3 -c "import secrets; print(secrets.token_hex(32))"
```

To use PostgreSQL, add a valid connection URL to `.env`:

```dotenv
DATABASE_URL=postgresql://username:password@localhost:5432/cashflow
```

If `DATABASE_URL` is unset, Flask uses `cashflow.db` in the project directory.
Set `CASHFLOW_SQLITE_PATH` to use a different SQLite file. If a configured
PostgreSQL connection fails, Flask stops rather than silently switching to
SQLite.

### 3. Initialize a new database, if needed

Flask does not create or migrate its database tables automatically at startup.
For a brand-new, empty database only, initialize the core tables explicitly:

```powershell
py -3 -c "from app import initialize_database; initialize_database()"
```

This creates the core users, expenses, income, and budgets tables if they do
not exist. It does not apply the Flask finance feature migrations described
below. Check the selected database carefully before running this command.

### 4. Start Flask

```powershell
py -3 app.py
```

Open `http://127.0.0.1:5000` in a browser.

For production, serve `app:app` with a production WSGI server and configure
`SECRET_KEY` and database settings in the hosting environment. Do not use
Flask's development server in production.

## Run the Streamlit app

### 1. Install dependencies

```powershell
py -3 -m pip install -r requirements_streamlit.txt
```

### 2. Start Streamlit

```powershell
py -3 -m streamlit run streamlit_app.py
```

Streamlit prints the local URL in the terminal (normally
`http://localhost:8501`).

The Streamlit database layer initializes its tables when the app is used. It
uses `cashflow.db` in the project directory by default. To use MySQL, set the
following environment variables before starting Streamlit:

```powershell
$env:MYSQL_HOST = "localhost"
$env:MYSQL_PORT = "3306"
$env:MYSQL_DB = "cashflow"
$env:MYSQL_USER = "root"
$env:MYSQL_PASSWORD = "your-password"
py -3 -m streamlit run streamlit_app.py
```

These PowerShell variables apply to the current terminal session. The
Streamlit entry point does not load `.env` automatically, so make sure
environment variables are set in the process environment when using MySQL or
Gemini.

Gemini AI is optional. Set `GEMINI_API_KEY` in the environment to enable it for
Streamlit AI Insights. Without a key, the page uses its built-in rule-based
responses. The Streamlit dependency for Gemini is commented out in
`requirements_streamlit.txt`; install the optional `google-genai` package if
you want to use the Gemini integration.

## Database configuration

| App | Default | Optional database configuration |
| --- | --- | --- |
| Flask | SQLite: `cashflow.db` | PostgreSQL with `DATABASE_URL`; override SQLite path with `CASHFLOW_SQLITE_PATH` |
| Streamlit | SQLite: `cashflow.db` | MySQL with `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DB`, `MYSQL_USER`, and `MYSQL_PASSWORD` |

The two apps default to the same SQLite filename, but implement their own
database and finance logic. Back up your data before switching between apps,
and do not assume schemas or feature records will be compatible. Use a
separate database file if you need to isolate their local data.

## Flask finance schema migrations

Flask migrations `001_finance_features` and `002_finance_lifecycle` add
month-specific budgets, savings goals and their ledger, recurring schedules,
and paid/skipped occurrence history. The lifecycle migration adds goal details
and lifecycle fields, recurrence intervals, reminders, and an occurrence
history table. It copies existing paid occurrences with their transaction
amounts and IDs. These additive migrations do not convert legacy category
budgets or rewrite existing expense and income rows.

Migration versions are tracked in `schema_migrations`; re-running an applied
migration is a no-op. The current migration is `002_finance_lifecycle`, applied
after `001_finance_features`. Flask application startup does not apply these
migrations automatically.

Before applying a migration:

1. Create a separate database backup with a database-appropriate tool.
2. Verify that the backup is readable and can be restored. The migration tool
   checks that the provided backup file is non-empty; for SQLite it also runs
   an integrity check. It cannot establish that a backup is complete or
   restorable.
3. Run the migration tool without `--apply` to perform its read-only checks
   and review the reported row counts. A dry run does not simulate or apply
   schema changes.
4. Test the migration against a disposable copy of the actual database before
   applying it to the intended database.

### SQLite (PowerShell)

Run from the project directory. This example creates a separate backup,
checks that it can be copied into an isolated in-memory SQLite database, then
shows the dry-run and explicit apply commands:

```powershell
$env:DATABASE_URL = ""
$database = (Resolve-Path ".\cashflow.db").Path
$backup = Join-Path $HOME "Documents\CashFlowBackups\cashflow-before-finance.db"
New-Item -ItemType Directory -Force (Split-Path $backup) | Out-Null
py -3 -c "import sqlite3; source=sqlite3.connect(r'$database'); target=sqlite3.connect(r'$backup'); source.backup(target); target.close(); source.close()"
py -3 -c "import sqlite3; source=sqlite3.connect(r'$backup'); target=sqlite3.connect(':memory:'); source.backup(target); print(target.execute('PRAGMA integrity_check').fetchone()[0]); target.close(); source.close()"
py -3 migrate_finance.py --sqlite-path "$database" --backup-file "$backup"
py -3 migrate_finance.py --sqlite-path "$database" --backup-file "$backup" --apply
```

### PostgreSQL

Set `DATABASE_URL` in `.env` or the environment, and provide the path to a
separately verified backup or dump:

```powershell
py -3 migrate_finance.py --backup-file "C:\Backups\cashflow-before-finance.dump"
py -3 migrate_finance.py --backup-file "C:\Backups\cashflow-before-finance.dump" --apply
```

The PostgreSQL dry run uses a read-only connection. Backup creation,
verification, and restoration are deliberately separate from the migration
command. The migration tool does not back up the database.

## Tests

Run the Flask test suite from the project directory:

```powershell
py -3 -m unittest discover -s tests -v
```

Tests use isolated temporary databases. Migration-preservation tests apply
migrations to disposable copies and verify existing financial rows, amounts,
and recurring history; they do not alter the project's original database.

## Security notes

- Keep `.env`, database backups, and credentials private. `.env` is excluded
  from Git by `.gitignore`.
- Use a unique, randomly generated `SECRET_KEY` for Flask. Never commit it.
- For production, use HTTPS and set `APP_ENV=production` so Flask enables
  secure session cookies and the production security header.
- Back up the database before running migrations or any operation that may
  change or delete user data.

## Project link

https://cashflow-expense-tracker.vercel.app/
