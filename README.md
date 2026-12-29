# CashFlow – Personal Finance Tracker

CashFlow is a web-based personal finance management application developed using **Python Flask**. It helps users manage their income and expenses, monitor budgets, track savings goals, and understand their spending habits through financial summaries and insights.

## Features

- **User Authentication:** Secure user registration, login, and logout.
- **Dashboard:** View income, expenses, savings, and monthly financial summaries.
- **Expense Management:** Add, edit, delete, search, filter, and manage expenses.
- **Income Management:** Record and track income.
- **Transaction History:** View and filter income and expense records.
- **Budget Management:** Set monthly category-wise budgets and monitor spending limits.
- **Savings Goals:** Create savings goals, track progress, and manage contributions.
- **Recurring Transactions:** Create recurring income or expense schedules and record or skip due transactions.
- **AI-Powered Features:** Parse expense details from natural-language text and receive financial insights.
- **Financial Reports:** Export transaction records in CSV, Excel, and PDF formats.
- **Responsive Interface:** Access the application through a browser on different screen sizes.

## Technologies Used

| Component | Technology |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Templates | Jinja2 |
| Database | SQLite / PostgreSQL |
| Authentication | Flask Sessions, bcrypt |
| AI Integration | Google Gemini API (optional) |
| Excel Reports | OpenPyXL |
| PDF Reports | ReportLab |

## Project Structure

```text
cashflow_expense_tracker/
│
├── app.py
├── modules/
│   ├── auth.py
│   ├── db.py
│   ├── finance_features.py
│   ├── finance_validation.py
│   ├── flask_reports.py
│   ├── schema_migrations.py
│   └── ...
│
├── templates/
│   ├── base.html
│   ├── landing.html
│   ├── login.html
│   ├── dashboard.html
│   ├── transactions.html
│   ├── budgets.html
│   ├── goals.html
│   └── ...
│
├── static/
│   ├── style.css
│   └── loading.js
│
├── tests/
├── requirements.txt
├── migrate_finance.py
└── README.md
```

## Installation and Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
```

### 2. Navigate to the Project Folder

```bash
cd cashflow_expense_tracker
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows:

```bash
venv\Scripts\activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create a `.env` file in the project root directory and add:

```env
SECRET_KEY=your_random_secret_key
```

Generate a suitable random secret key using:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Optional configuration:

- `DATABASE_URL` – PostgreSQL connection URL. If not configured, the application uses SQLite.
- `GEMINI_API_KEY` – Enables Gemini-powered expense parsing and AI chat features when configured.

Keep environment variables and credentials private. Do not upload the `.env` file to a public repository.

### 6. Run the Application

```bash
python app.py
```

### 7. Open in Browser

Visit:

```text
http://127.0.0.1:5000
```

Register an account or log in to start using CashFlow.

## Running Tests

Run the project's test suite using:

```bash
python -m unittest discover -s tests -v
```

## Database

CashFlow supports:

- **SQLite:** Default database for local development.
- **PostgreSQL:** Optional database configuration through the `DATABASE_URL` environment variable.

Database schema migrations for additional finance features are provided separately. Back up the database before applying migrations.

## Security

- Password hashing using bcrypt.
- Session-based authentication.
- CSRF protection for state-changing requests.
- User-specific financial records.
- Secure session cookie settings.
- Security-related HTTP response headers.

## Project Objective

The main objective of CashFlow is to provide a simple and organized platform for personal financial management. It helps users record transactions, monitor spending, plan budgets, track savings goals, and make informed financial decisions.

## Future Enhancements

- Advanced financial analytics and visualizations.
- Improved AI-based financial recommendations.
- Mobile application integration.
- Additional report customization.
- Enhanced financial planning tools.

---

**CashFlow – Personal Finance Tracker**  
*Track Your Money. Understand Your Spending. Manage Your Future.*
