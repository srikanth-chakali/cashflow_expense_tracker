import unittest
from datetime import date
from decimal import Decimal

from modules.finance_validation import (
    parse_money,
    parse_transaction_filters,
    validate_goal_form,
    validate_schedule_form,
    validate_transaction,
)


class FinanceValidationTests(unittest.TestCase):
    def test_money_parser_rounds_to_cents_and_rejects_invalid_values(self):
        self.assertEqual(parse_money("12.345"), Decimal("12.35"))
        self.assertIsNone(parse_money("0"))
        self.assertEqual(parse_money("0", allow_zero=True), Decimal("0"))
        self.assertIsNone(parse_money("-1"))
        self.assertIsNone(parse_money("NaN"))

    def test_expense_and_income_validation_normalizes_values(self):
        expense = validate_transaction(
            "expense",
            {
                "amount": "12.345",
                "expense_date": "2026-10-14",
                "category": " Food ",
                "payment": " UPI ",
                "description": " Lunch ",
            },
        )
        self.assertEqual(
            expense,
            {
                "amount": "12.35",
                "date": "2026-10-14",
                "category": "Food",
                "payment": "UPI",
                "description": "Lunch",
            },
        )

        income = validate_transaction("income", {"amount": "25"})
        self.assertEqual(income["date"], date.today().isoformat())
        with self.assertRaises(ValueError):
            validate_transaction("expense", {"amount": "0"})

    def test_transaction_filter_validation_returns_normalized_filter_data(self):
        filters, page = parse_transaction_filters(
            {
                "type": "expense",
                "start_date": "2026-10-01",
                "end_date": "2026-10-31",
                "min_amount": "10",
                "max_amount": "100.00",
                "search": " lunch ",
                "sort": "amount",
                "direction": "asc",
                "page": "3",
            }
        )
        self.assertEqual(filters["search"], "lunch")
        self.assertEqual(filters["min_amount"], "10.00")
        self.assertEqual(filters["max_amount"], "100.00")
        self.assertEqual(page, 3)

        with self.assertRaisesRegex(ValueError, "Minimum amount"):
            parse_transaction_filters(
                {"min_amount": "20", "max_amount": "10"}
            )
        with self.assertRaisesRegex(ValueError, "sort field"):
            parse_transaction_filters({"sort": "unsupported"})

    def test_goal_and_schedule_validation_enforce_allowed_values(self):
        goal = validate_goal_form(
            {
                "name": " Emergency ",
                "target_amount": "250.00",
                "deadline": "2027-01-01",
                "color": "#00ffa3",
            }
        )
        self.assertEqual(goal["name"], "Emergency")
        self.assertEqual(goal["target"], Decimal("250.00"))
        with self.assertRaisesRegex(ValueError, "available goal colors"):
            validate_goal_form(
                {"name": "Emergency", "target_amount": "250", "color": "red"}
            )

        schedule = validate_schedule_form(
            {
                "transaction_type": "expense",
                "title": "Utilities",
                "frequency": "monthly",
                "amount": "40",
                "category": " Bills ",
                "payment": " UPI ",
                "start_date": "2026-10-14",
            }
        )
        self.assertEqual(schedule["category"], "Bills")
        self.assertEqual(schedule["start_date"], "2026-10-14")
        with self.assertRaisesRegex(ValueError, "end date"):
            validate_schedule_form(
                {
                    "transaction_type": "income",
                    "title": "Salary",
                    "frequency": "weekly",
                    "amount": "40",
                    "start_date": "2026-10-14",
                    "end_date": "2026-10-13",
                }
            )


if __name__ == "__main__":
    unittest.main()
