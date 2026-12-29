# CASHFLOW — Personal Finance Tracker

A Flask-based personal finance tracker with transaction management, budgets,
savings goals, recurring transactions, reports, and SQLite/PostgreSQL support.

## Requirements

- Python 3.10+
- pip

## Setup

1. Create and activate a virtual environment:

   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS/Linux:
   source venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Create a `.env` file in the project root:

   ```env
   SECRET_KEY=replace-with-a-random-secret-of-at-least-32-bytes
   # Optional: use PostgreSQL instead of the local SQLite database
   # DATABASE_URL=postgresql://user:password@host:5432/database
   ```

   Generate a secret with:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

4. Start the Flask application:

   ```bash
   flask --app app run --debug
   ```

   Open http://127.0.0.1:5000 in your browser.

The application creates/uses `cashflow.db` locally when SQLite is selected.
The database file is intentionally not included in this source archive.

## Run tests

```bash
python -m unittest discover -s tests -v
```

## Project structure

- `app.py` — Flask application, routes, and database integration
- `modules/` — Flask finance features, validation, migrations, and report generation
- `templates/` — Jinja2 HTML templates
- `static/` — CSS, JavaScript, and static assets
- `tests/` — automated tests
- `migrate_finance.py` — finance schema migration utility

## Configuration

- `SECRET_KEY` is required and must contain at least 32 bytes.
- `DATABASE_URL` is optional. If omitted, the app uses local SQLite.
- `CASHFLOW_SQLITE_PATH` optionally sets a custom SQLite database path.
- `APP_ENV=production` enables production cookie/security behavior.
