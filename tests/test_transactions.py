import unittest
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from openpyxl import load_workbook
from modules.finance_features import next_occurrence
from modules.schema_migrations import apply_finance_schema
from support import cashflow_app, create_user


class TransactionWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        conn = cashflow_app.get_db_connection()
        try:
            apply_finance_schema(conn, cashflow_app._db_mode)
        finally:
            cashflow_app._release(conn)

    def setUp(self):
        self.user_id, self.username = create_user("owner")
        self.other_user_id, _ = create_user("other")
        self.client = cashflow_app.app.test_client()
        self.client.get("/auth")
        with self.client.session_transaction() as session:
            self.csrf_token = session["_csrf_token"]
            session["user_id"] = self.user_id
            session["username"] = self.username

    def csrf_form(self, **values):
        return {"csrf_token": self.csrf_token, **values}

    def test_mutating_routes_reject_missing_csrf_tokens(self):
        response = cashflow_app.app.test_client().post(
            "/add-income", data={"amount": "50", "date": "2026-10-14"}
        )
        self.assertEqual(response.status_code, 400)

    def test_goals_and_recurring_pages_require_the_finance_migration(self):
        with patch.object(cashflow_app, "has_finance_schema", return_value=False):
            for path in ("/goals", "/recurring"):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertIn(b"migration", response.data.lower())

    def test_shared_theme_and_motion_assets_render_on_major_pages(self):
        for path in (
            "/dashboard",
            "/transactions",
            "/budgets",
            "/goals",
            "/recurring",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'class="document-loading"', response.data)
                self.assertIn(b'id="atmosphere-particles"', response.data)
                self.assertIn(b'id="page-content"', response.data)
                if path == "/dashboard":
                    self.assertIn(b"data-count-up", response.data)
                    main_end = response.data.index(b"</main>")
                    self.assertGreater(response.data.index(b'id="ai-chat-toggle"'), main_end)
                    self.assertGreater(response.data.index(b'id="ai-chat-modal"'), main_end)

        public_client = cashflow_app.app.test_client()
        for path in ("/", "/auth"):
            with self.subTest(path=path):
                response = public_client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b'class="site-atmosphere"', response.data)

        script = self.client.get("/static/loading.js")
        stylesheet = self.client.get("/static/style.css")
        self.addCleanup(script.close)
        self.addCleanup(stylesheet.close)
        self.assertEqual(script.status_code, 200)
        self.assertEqual(stylesheet.status_code, 200)
        self.assertIn(b"DOMContentLoaded", script.data)
        self.assertIn(b"cashflow-in-app-navigation", script.data)
        self.assertIn(b"setTimeout(revealPage, 2000)", script.data)
        self.assertIn(b"prefers-reduced-motion", stylesheet.data)
        self.assertIn(b"@view-transition", stylesheet.data)

    def test_expenses_income_and_searchable_transaction_list(self):
        add_expense = self.client.post(
            "/add-expense",
            data=self.csrf_form(
                expense_date="2026-10-14",
                category="Food",
                payment="UPI",
                amount="12.345",
                description="Lunch coffee",
            ),
        )
        add_income = self.client.post(
            "/add-income",
            data=self.csrf_form(amount="100.00", date="2026-10-01"),
        )
        self.assertEqual(add_expense.status_code, 302)
        self.assertEqual(add_income.status_code, 302)

        response = self.client.get(
            "/transactions?type=expense&search=coffee&start_date=2026-10-01"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Lunch coffee", response.data)
        self.assertNotIn(b"100.00", response.data)

        csv_response = self.client.get(
            "/transactions.csv?type=expense&search=coffee"
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn(b"expense,2026-10-14,Food,UPI,12.35,Lunch coffee", csv_response.data)

    def test_edit_and_delete_are_scoped_to_the_signed_in_user(self):
        cashflow_app.insert_expense(
            self.user_id, "2026-10-12", "Food", "Cash", 25, "Old note"
        )
        own_rows, _ = cashflow_app.load_transactions(
            self.user_id, {"type": "expense"}, paginate=False
        )
        own_id = own_rows[0]["id"]

        response = self.client.post(
            f"/transactions/expense/{own_id}/edit",
            data=self.csrf_form(
                expense_date="2026-10-13",
                category="Food",
                payment="UPI",
                amount="27.50",
                description="Updated note",
            ),
        )
        self.assertEqual(response.status_code, 302)
        edited = cashflow_app.get_transaction(self.user_id, "expense", own_id)
        self.assertEqual(edited["description"], "Updated note")
        self.assertEqual(str(edited["amount"]), "27.5")

        cashflow_app.insert_expense(
            self.other_user_id, "2026-10-12", "Food", "Cash", 40, "Private"
        )
        other_rows, _ = cashflow_app.load_transactions(
            self.other_user_id, {"type": "expense"}, paginate=False
        )
        other_id = other_rows[0]["id"]
        forbidden = self.client.post(
            f"/transactions/expense/{other_id}/delete",
            data=self.csrf_form(),
        )
        self.assertEqual(forbidden.status_code, 404)
        self.assertIsNotNone(
            cashflow_app.get_transaction(self.other_user_id, "expense", other_id)
        )

        deleted = self.client.post(
            f"/transactions/expense/{own_id}/delete",
            data=self.csrf_form(),
        )
        self.assertEqual(deleted.status_code, 302)
        self.assertIsNone(cashflow_app.get_transaction(self.user_id, "expense", own_id))

    def test_monthly_summary_uses_matching_month_boundaries(self):
        summary = cashflow_app.calculate_monthly_summary(
            [
                {"expense_date": "2026-10-01", "amount": 60},
                {"expense_date": "2026-09-30", "amount": 20},
            ],
            [
                {"date": "2026-10-14", "amount": 200},
                {"date": "2026-09-01", "amount": 100},
            ],
            today=date(2026, 10, 14),
        )
        self.assertEqual(summary["income"], 200)
        self.assertEqual(summary["expenses"], 60)
        self.assertEqual(summary["savings"], 140)
        self.assertEqual(summary["savings_rate"], 70)
        self.assertEqual(summary["expense_change"], 200)

    def test_dashboard_renders_current_month_financial_summary(self):
        today = date.today().isoformat()
        cashflow_app.insert_expense(
            self.user_id, today, "Food", "UPI", 60, "Current month expense"
        )
        cashflow_app.insert_income(self.user_id, 200, today)
        with patch.object(
            cashflow_app,
            "load_dashboard_data",
            wraps=cashflow_app.load_dashboard_data,
        ) as load_data:
            response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(load_data.call_count, 1)
        self.assertIn(b"This month", response.data)
        self.assertIn(b"Savings rate 70.0%", response.data)
        self.assertIn(b'id="cashflow-loader"', response.data)

        insights = self.client.get("/api/ai-insights")
        self.assertEqual(insights.status_code, 200)
        self.assertTrue(insights.get_json()["success"])
        loader_script = self.client.get("/static/loading.js")
        self.assertEqual(loader_script.status_code, 200)
        self.addCleanup(loader_script.close)
        stylesheet = self.client.get("/static/style.css")
        self.addCleanup(stylesheet.close)
        self.assertIn(b"prefers-reduced-motion", stylesheet.data)

    def test_financial_cursor_rolls_back_partial_work_on_failure(self):
        before, _ = cashflow_app.load_dashboard_data(self.user_id)
        with self.assertRaisesRegex(RuntimeError, "abort transaction"):
            with cashflow_app.finance_cursor() as (cursor, _mode):
                cursor.execute(
                    """
                    INSERT INTO expenses
                    (user_id, expense_date, category, payment, amount, description)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        self.user_id,
                        date.today().isoformat(),
                        "Test",
                        "Cash",
                        "1.00",
                        "Must roll back",
                    ),
                )
                raise RuntimeError("abort transaction")
        after, _ = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after), len(before))

    def test_budget_utilization_and_owned_delete(self):
        cashflow_app.save_budget(self.user_id, "Food", cashflow_app.parse_money("50"))
        cashflow_app.insert_expense(
            self.user_id, date.today().isoformat(), "Food", "UPI", 45, "Groceries"
        )
        budgets = cashflow_app.budget_status(
            self.user_id,
            cashflow_app.load_dashboard_data(self.user_id)[0],
        )
        self.assertEqual(len(budgets), 1)
        self.assertEqual(budgets[0]["utilization"], 90)
        self.assertTrue(budgets[0]["warning"])

        page = self.client.get("/budgets")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Food", page.data)

        cashflow_app.save_budget(
            self.other_user_id, "Transport", cashflow_app.parse_money("20")
        )
        other_budget = cashflow_app.load_budgets(self.other_user_id)[0]
        forbidden = self.client.post(
            f"/budgets/legacy/{other_budget['id']}/delete",
            data=self.csrf_form(),
        )
        self.assertEqual(forbidden.status_code, 404)
        self.assertEqual(len(cashflow_app.load_budgets(self.user_id)), 1)

        allowed = self.client.post(
            f"/budgets/legacy/{budgets[0]['id']}/delete",
            data=self.csrf_form(),
        )
        self.assertEqual(allowed.status_code, 302)
        self.assertEqual(cashflow_app.load_budgets(self.user_id), [])

    def test_month_specific_budget_thresholds_and_ownership(self):
        cashflow_app.save_monthly_budget(
            self.user_id, "2026-10", "Food", cashflow_app.parse_money("100"), 65
        )
        cashflow_app.insert_expense(
            self.user_id, "2026-10-08", "Food", "UPI", 70, "Dinner"
        )
        status = cashflow_app.budget_status(
            self.user_id,
            cashflow_app.load_dashboard_data(self.user_id)[0],
            date(2026, 10, 15),
        )
        food = next(item for item in status if item["category"] == "Food")
        self.assertEqual(food["alert_pct"], 65)
        self.assertTrue(food["warning"])
        self.assertFalse(food["is_legacy"])

        page = self.client.get("/budgets?month=2026-10")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"2026-10", page.data)

    def test_goal_ledger_withdrawals_and_ownership(self):
        before_expenses, before_income = cashflow_app.load_dashboard_data(self.user_id)
        created = self.client.post(
            "/goals",
            data=self.csrf_form(
                name="Emergency fund",
                target_amount="500.00",
                deadline="2027-10-01",
                color="#00ffa3",
            ),
        )
        self.assertEqual(created.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT id FROM savings_goals WHERE user_id = %s AND name = %s",
                (self.user_id, "Emergency fund"),
            )
            goal_id = cursor.fetchone()[0]

        for entry_type, amount in (("contribution", "120"), ("withdrawal", "20")):
            response = self.client.post(
                f"/goals/{goal_id}/entries",
                data=self.csrf_form(
                    entry_type=entry_type,
                    amount=amount,
                    entry_date=date.today().isoformat(),
                    note=entry_type,
                ),
            )
            self.assertEqual(response.status_code, 302)

        with cashflow_app.finance_cursor() as (cursor, _mode):
            goals = cashflow_app.list_savings_goals(cursor, self.user_id)
        self.assertEqual(len(goals), 1)
        self.assertEqual(goals[0]["saved_amount"], 100)
        self.assertEqual(goals[0]["progress"], 20)

        invalid_withdrawal = self.client.post(
            f"/goals/{goal_id}/entries",
            data=self.csrf_form(
                entry_type="withdrawal",
                amount="101",
                entry_date=date.today().isoformat(),
            ),
        )
        self.assertEqual(invalid_withdrawal.status_code, 302)
        other_client = cashflow_app.app.test_client()
        other_client.get("/auth")
        with other_client.session_transaction() as session:
            other_csrf = session["_csrf_token"]
            session["user_id"] = self.other_user_id
            session["username"] = "other"
        forbidden = other_client.post(
            f"/goals/{goal_id}/entries",
            data={
                "csrf_token": other_csrf,
                "entry_type": "contribution",
                "amount": "10",
                "entry_date": date.today().isoformat(),
            },
        )
        self.assertEqual(forbidden.status_code, 404)

        edit_goal = self.client.post(
            f"/goals/{goal_id}/edit",
            data=self.csrf_form(
                name="Emergency fund plus",
                target_amount="600.00",
                deadline="2027-12-01",
                color="#00ffa3",
            ),
        )
        self.assertEqual(edit_goal.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            goals = cashflow_app.list_savings_goals(cursor, self.user_id)
        self.assertEqual(goals[0]["name"], "Emergency fund plus")
        self.assertEqual(goals[0]["target_amount"], 600)

        archived = self.client.post(
            f"/goals/{goal_id}/status/archived", data=self.csrf_form()
        )
        self.assertEqual(archived.status_code, 302)
        archived_page = self.client.get("/goals?archived=1")
        self.assertIn(b"Emergency fund plus", archived_page.data)
        archived_entry = self.client.post(
            f"/goals/{goal_id}/entries",
            data=self.csrf_form(
                entry_type="contribution",
                amount="10",
                entry_date=date.today().isoformat(),
            ),
        )
        self.assertEqual(archived_entry.status_code, 302)

        restored = self.client.post(
            f"/goals/{goal_id}/status/active", data=self.csrf_form()
        )
        self.assertEqual(restored.status_code, 302)
        deleted = self.client.post(
            f"/goals/{goal_id}/delete", data=self.csrf_form()
        )
        self.assertEqual(deleted.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT COUNT(*) FROM savings_goal_entries WHERE goal_id = %s",
                (goal_id,),
            )
            self.assertEqual(cursor.fetchone()[0], 0)

        after_expenses, after_income = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after_expenses), len(before_expenses))
        self.assertEqual(len(after_income), len(before_income))

    def test_goal_initial_allocation_and_lifecycle_do_not_change_transactions(self):
        before = cashflow_app.load_dashboard_data(self.user_id)
        response = self.client.post(
            "/goals",
            data=self.csrf_form(
                name="Home deposit",
                target_amount="1000",
                initial_amount="100",
                category="Home",
                description="Long-term savings",
                deadline="2027-10-15",
                color="#00ffa3",
            ),
        )
        self.assertEqual(response.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT id FROM savings_goals WHERE user_id = %s AND name = %s",
                (self.user_id, "Home deposit"),
            )
            goal_id = cursor.fetchone()[0]
            goals = cashflow_app.list_savings_goals(cursor, self.user_id)
        goal = goals[0]
        self.assertEqual(goal["saved_amount"], 100)
        self.assertEqual(goal["remaining"], 900)
        self.assertEqual(goal["category"], "Home")
        self.assertEqual(goal["progress"], 10)

        pause = self.client.post(
            f"/goals/{goal_id}/status/paused", data=self.csrf_form()
        )
        self.assertEqual(pause.status_code, 302)
        blocked = self.client.post(
            f"/goals/{goal_id}/entries",
            data=self.csrf_form(
                entry_type="contribution",
                amount="20",
                entry_date=date.today().isoformat(),
            ),
        )
        self.assertEqual(blocked.status_code, 302)
        resume = self.client.post(
            f"/goals/{goal_id}/status/active", data=self.csrf_form()
        )
        self.assertEqual(resume.status_code, 302)
        for amount in ("400", "500"):
            contribution = self.client.post(
                f"/goals/{goal_id}/entries",
                data=self.csrf_form(
                    entry_type="contribution",
                    amount=amount,
                    entry_date=date.today().isoformat(),
                ),
            )
            self.assertEqual(contribution.status_code, 302)

        with cashflow_app.finance_cursor() as (cursor, _mode):
            goals = cashflow_app.list_savings_goals(cursor, self.user_id)
        self.assertEqual(goals[0]["saved_amount"], 1000)
        self.assertEqual(goals[0]["progress"], 100)
        self.assertEqual(goals[0]["status"], "completed")
        after = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after[0]), len(before[0]))
        self.assertEqual(len(after[1]), len(before[1]))

    def test_recurring_due_post_is_single_and_keeps_transactions_on_schedule_removal(self):
        today = date.today()
        create_response = self.client.post(
            "/recurring",
            data=self.csrf_form(
                transaction_type="expense",
                title="Internet bill",
                frequency="monthly",
                amount="75.00",
                category="Bills",
                payment="UPI",
                start_date=today.isoformat(),
                end_date=(today + timedelta(days=1)).isoformat(),
                description="Internet bill",
            ),
        )
        self.assertEqual(create_response.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT id FROM scheduled_transactions "
                "WHERE user_id = %s AND description = %s",
                (self.user_id, "Internet bill"),
            )
            schedule_id = cursor.fetchone()[0]

        before, _ = cashflow_app.load_dashboard_data(self.user_id)
        page = self.client.get("/recurring")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Mark paid", page.data)

        other_client = cashflow_app.app.test_client()
        other_client.get("/auth")
        with other_client.session_transaction() as session:
            other_csrf = session["_csrf_token"]
            session["user_id"] = self.other_user_id
            session["username"] = "other"
        forbidden = other_client.post(
            f"/recurring/{schedule_id}/record",
            data={"csrf_token": other_csrf},
        )
        self.assertEqual(forbidden.status_code, 404)

        first_record = self.client.post(
            f"/recurring/{schedule_id}/record", data=self.csrf_form()
        )
        self.assertEqual(first_record.status_code, 302)
        after, _ = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after), len(before) + 1)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            schedules = cashflow_app.list_scheduled_transactions(
                cursor, self.user_id
            )
        self.assertEqual(schedules[0]["status"], "completed")

        repeated = self.client.post(
            f"/recurring/{schedule_id}/record", data=self.csrf_form()
        )
        self.assertEqual(repeated.status_code, 302)
        after_repeat, _ = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after_repeat), len(after))

        self.assertEqual(
            next_occurrence(date(2026, 1, 31), "monthly"),
            date(2026, 2, 28),
        )
        self.assertEqual(
            next_occurrence(date(2026, 1, 31), "monthly", 31, interval=3),
            date(2026, 4, 30),
        )
        self.assertEqual(
            next_occurrence(date(2024, 2, 29), "monthly", 29, interval=12),
            date(2025, 2, 28),
        )

        second_start = today + timedelta(days=1)
        self.client.post(
            "/recurring",
            data=self.csrf_form(
                transaction_type="expense",
                title="Weekly commute",
                frequency="weekly",
                amount="20",
                category="Transport",
                payment="Cash",
                start_date=second_start.isoformat(),
                description="Weekly commute",
            ),
        )
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT id FROM scheduled_transactions "
                "WHERE user_id = %s AND description = %s",
                (self.user_id, "Weekly commute"),
            )
            second_schedule_id = cursor.fetchone()[0]

        paused = self.client.post(
            f"/recurring/{second_schedule_id}/status/paused",
            data=self.csrf_form(),
        )
        self.assertEqual(paused.status_code, 302)
        edit_schedule = self.client.post(
            f"/recurring/{second_schedule_id}/edit",
            data=self.csrf_form(
                transaction_type="expense",
                title="Weekly commute updated",
                frequency="weekly",
                amount="25",
                category="Transport",
                payment="Cash",
                start_date=second_start.isoformat(),
                description="Weekly commute updated",
            ),
        )
        self.assertEqual(edit_schedule.status_code, 302)
        resumed = self.client.post(
            f"/recurring/{second_schedule_id}/status/active",
            data=self.csrf_form(),
        )
        self.assertEqual(resumed.status_code, 302)
        deleted_schedule = self.client.post(
            f"/recurring/{second_schedule_id}/delete",
            data=self.csrf_form(),
        )
        self.assertEqual(deleted_schedule.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT lifecycle_status FROM scheduled_transactions WHERE id = %s",
                (second_schedule_id,),
            )
            self.assertEqual(cursor.fetchone()[0], "cancelled")

    def test_recurring_skip_history_and_reminder_summary(self):
        today = date.today()
        created = self.client.post(
            "/recurring",
            data=self.csrf_form(
                transaction_type="income",
                title="Quarterly contract",
                frequency="quarterly",
                amount="1200",
                start_date=today.isoformat(),
                reminder_enabled="1",
                description="Consulting income",
            ),
        )
        self.assertEqual(created.status_code, 302)
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT id FROM scheduled_transactions "
                "WHERE user_id = %s AND title = %s",
                (self.user_id, "Quarterly contract"),
            )
            schedule_id = cursor.fetchone()[0]
            schedules = cashflow_app.list_scheduled_transactions(
                cursor, self.user_id, today=today
            )
        schedule = next(item for item in schedules if item["id"] == schedule_id)
        self.assertEqual(schedule["frequency_label"], "Quarterly")
        self.assertTrue(schedule["is_due"])
        self.assertEqual(
            cashflow_app.recurring_summary(schedules, today)["reminders"][0]["id"],
            schedule_id,
        )
        before = cashflow_app.load_dashboard_data(self.user_id)

        skipped = self.client.post(
            f"/recurring/{schedule_id}/skip", data=self.csrf_form()
        )
        self.assertEqual(skipped.status_code, 302)
        after = cashflow_app.load_dashboard_data(self.user_id)
        self.assertEqual(len(after[0]), len(before[0]))
        self.assertEqual(len(after[1]), len(before[1]))
        with cashflow_app.finance_cursor() as (cursor, _mode):
            cursor.execute(
                "SELECT due_date, status, transaction_id FROM recurring_occurrences "
                "WHERE scheduled_transaction_id = %s",
                (schedule_id,),
            )
            occurrence = cursor.fetchone()
            cursor.execute(
                "SELECT next_date FROM scheduled_transactions WHERE id = %s",
                (schedule_id,),
            )
            next_date = date.fromisoformat(cursor.fetchone()[0])
        self.assertEqual(occurrence[0], today.isoformat())
        self.assertEqual(occurrence[1], "skipped")
        self.assertIsNone(occurrence[2])
        self.assertEqual(
            next_date,
            next_occurrence(today, "monthly", today.day, interval=3),
        )
    def test_pdf_excel_and_csv_exports_are_filtered_and_valid(self):
        cashflow_app.insert_expense(
            self.user_id, "2026-10-14", "Food", "UPI", 24.5, "=1+1"
        )
        cashflow_app.insert_expense(
            self.other_user_id, "2026-10-14", "Food", "UPI", 999, "Other user's row"
        )

        query = "?type=expense&start_date=2026-10-01&end_date=2026-10-31"
        csv_response = self.client.get("/transactions.csv" + query)
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn(b"'=1+1", csv_response.data)
        self.assertNotIn(b"Other user's row", csv_response.data)

        excel_response = self.client.get("/transactions.xlsx" + query)
        self.assertEqual(excel_response.status_code, 200)
        self.assertTrue(excel_response.data.startswith(b"PK"))
        workbook = load_workbook(BytesIO(excel_response.data), read_only=True)
        sheet = workbook["Transactions"]
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet["F2"].value, "'=1+1")

        pdf_response = self.client.get("/reports/pdf" + query)
        self.assertEqual(pdf_response.status_code, 200)
        self.assertTrue(pdf_response.data.startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
