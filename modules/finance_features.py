import math
import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal


def _mapping(cursor, row):
    columns = [description[0] for description in cursor.description]
    return dict(zip(columns, row))


def list_savings_goals(
    cursor, user_id, include_archived=False, today=None, status=None, search=""
):
    today = today or date.today()
    cutoff = today - timedelta(days=90)
    status_clause = ""
    params = [cutoff, user_id]
    if status == "archived" or (include_archived and not status):
        status_clause += "AND g.status = 'archived' "
    elif status in {"active", "paused", "completed"}:
        status_clause += "AND g.status = 'active' AND g.workflow_status = %s "
        params.append(status)
    elif not include_archived:
        status_clause += "AND g.status = 'active' "
    if search:
        status_clause += "AND (g.name LIKE %s OR g.description LIKE %s OR g.category LIKE %s) "
        pattern = f"%{search}%"
        params.extend((pattern, pattern, pattern))
    cursor.execute(
        f"""
        SELECT g.id, g.name, g.description, g.category, g.target_amount,
               g.deadline, g.color,
               CASE WHEN g.status = 'archived' THEN 'archived'
                    WHEN g.workflow_status = 'completed'
                         OR COALESCE(SUM(CASE
                             WHEN e.entry_type = 'contribution' THEN e.amount
                             ELSE -e.amount END), 0) >= g.target_amount
                         THEN 'completed'
                    ELSE g.workflow_status END AS status,
               COALESCE(SUM(CASE
                   WHEN e.entry_type = 'contribution' THEN e.amount
                   ELSE -e.amount END), 0) AS saved_amount,
               COALESCE(SUM(CASE
                   WHEN e.entry_type = 'contribution' AND e.entry_date >= %s
                   THEN e.amount ELSE 0 END), 0) AS recent_contributions
        FROM savings_goals g
        LEFT JOIN savings_goal_entries e ON e.goal_id = g.id
        WHERE g.user_id = %s {status_clause}
        GROUP BY g.id, g.name, g.description, g.category, g.target_amount,
                 g.deadline, g.color, g.status, g.workflow_status
        ORDER BY g.deadline NULLS LAST, g.id
        """,
        tuple(params),
    )
    goals = []
    for row in cursor.fetchall():
        goal = _mapping(cursor, row)
        target = Decimal(str(goal["target_amount"]))
        saved = Decimal(str(goal["saved_amount"]))
        remaining = max(Decimal("0"), target - saved)
        monthly_rate = Decimal(str(goal["recent_contributions"])) / Decimal("3")
        estimate = None
        if remaining == 0:
            estimate = today
        elif monthly_rate > 0:
            days_needed = math.ceil(float(remaining / monthly_rate * 30))
            estimate = today + timedelta(days=days_needed)
        goal["status"] = goal["status"] or "active"
        goal["is_overdue"] = bool(
            goal["deadline"] and _as_date(goal["deadline"]) < today
            and goal["status"] not in {"completed", "archived"}
        )
        goal.update({
            "target_amount": target,
            "saved_amount": saved,
            "remaining": remaining,
            "progress": min(100.0, float(saved * 100 / target)) if target else 0.0,
            "estimated_completion": estimate,
        })
        goals.append(goal)
    return goals


def list_goal_entries(cursor, user_id, goal_id, limit=20):
    cursor.execute(
        """
        SELECT e.id, e.entry_type, e.amount, e.entry_date, e.note
        FROM savings_goal_entries e
        JOIN savings_goals g ON g.id = e.goal_id
        WHERE g.user_id = %s AND g.id = %s
        ORDER BY e.entry_date DESC, e.id DESC
        LIMIT %s
        """,
        (user_id, goal_id, limit),
    )
    return [_mapping(cursor, row) for row in cursor.fetchall()]


def _lock_goal(cursor, mode, user_id, goal_id):
    if mode == "sqlite":
        cursor.execute("BEGIN IMMEDIATE")
    else:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))",
            (f"cashflow-goal:{user_id}:{goal_id}",),
        )
    lock_suffix = "" if mode == "sqlite" else " FOR UPDATE"
    cursor.execute(
        f"SELECT id, target_amount, status, workflow_status FROM savings_goals "
        f"WHERE id = %s AND user_id = %s{lock_suffix}",
        (goal_id, user_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise LookupError("Savings goal not found.")
    return row


def create_savings_goal(cursor, mode, user_id, values):
    insert_sql = """
        INSERT INTO savings_goals
        (user_id, name, description, category, target_amount, deadline, color)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """
    params = (
        user_id, values["name"], values.get("description"),
        values.get("category"), str(values["target"]),
        values.get("deadline"), values["color"],
    )
    if mode == "postgres":
        cursor.execute(insert_sql + " RETURNING id", params)
        goal_id = cursor.fetchone()[0]
    else:
        cursor.execute(insert_sql, params)
        goal_id = cursor.lastrowid
    if values.get("initial_amount") and values["initial_amount"] > 0:
        cursor.execute(
            "INSERT INTO savings_goal_entries "
            "(goal_id, entry_type, amount, entry_date, note) "
            "VALUES (%s, 'contribution', %s, %s, %s)",
            (
                goal_id, str(values["initial_amount"]),
                date.today().isoformat(), "Initial savings",
            ),
        )
    if values.get("initial_amount", Decimal("0")) >= values["target"]:
        cursor.execute(
            "UPDATE savings_goals SET workflow_status = 'completed' "
            "WHERE id = %s AND user_id = %s",
            (goal_id, user_id),
        )


def update_savings_goal(cursor, mode, user_id, goal_id, values):
    _, _, archived_status, workflow_status = _lock_goal(
        cursor, mode, user_id, goal_id
    )
    if archived_status == "archived" or workflow_status != "active":
        raise ValueError("Only active goals can be edited.")
    cursor.execute(
        """
        SELECT COALESCE(SUM(CASE
            WHEN entry_type = 'contribution' THEN amount ELSE -amount END), 0)
        FROM savings_goal_entries WHERE goal_id = %s
        """,
        (goal_id,),
    )
    current_saved = Decimal(str(cursor.fetchone()[0]))
    if values["target"] < current_saved:
        raise ValueError("Target cannot be lower than the amount already saved.")
    cursor.execute(
        """
        UPDATE savings_goals
        SET name = %s, description = %s, category = %s, target_amount = %s,
            deadline = %s, color = %s
        WHERE id = %s AND user_id = %s AND status = 'active'
        """,
        (
            values["name"], values.get("description"), values.get("category"),
            str(values["target"]), values.get("deadline"), values["color"],
            goal_id, user_id,
        ),
    )


def record_goal_entry(
    cursor, mode, user_id, goal_id, entry_type, amount, entry_date, note
):
    _, _, archived_status, workflow_status = _lock_goal(
        cursor, mode, user_id, goal_id
    )
    if archived_status != "active" or workflow_status != "active":
        raise ValueError("Only active goals accept contributions or withdrawals.")
    cursor.execute(
        """
        SELECT COALESCE(SUM(CASE
            WHEN entry_type = 'contribution' THEN amount ELSE -amount END), 0)
        FROM savings_goal_entries WHERE goal_id = %s
        """,
        (goal_id,),
    )
    saved = Decimal(str(cursor.fetchone()[0]))
    if entry_type == "withdrawal" and amount > saved:
        raise ValueError("Withdrawal cannot exceed the goal's current saved balance.")
    cursor.execute(
        """
        INSERT INTO savings_goal_entries
        (goal_id, entry_type, amount, entry_date, note)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (goal_id, entry_type, str(amount), entry_date, note),
    )
    if entry_type == "contribution":
        cursor.execute(
            "SELECT target_amount FROM savings_goals WHERE id = %s",
            (goal_id,),
        )
        target = Decimal(str(cursor.fetchone()[0]))
        if saved + amount >= target:
            cursor.execute(
                "UPDATE savings_goals SET workflow_status = 'completed' "
                "WHERE id = %s AND user_id = %s",
                (goal_id, user_id),
            )


def set_goal_status(cursor, mode, user_id, goal_id, status):
    _lock_goal(cursor, mode, user_id, goal_id)
    if status == "archived":
        cursor.execute(
            "UPDATE savings_goals SET status = 'archived' "
            "WHERE id = %s AND user_id = %s",
            (goal_id, user_id),
        )
    else:
        cursor.execute(
            "UPDATE savings_goals SET status = 'active', workflow_status = %s "
            "WHERE id = %s AND user_id = %s",
            (status, goal_id, user_id),
        )


def delete_savings_goal(cursor, mode, user_id, goal_id):
    _lock_goal(cursor, mode, user_id, goal_id)
    cursor.execute(
        "DELETE FROM savings_goals WHERE id = %s AND user_id = %s",
        (goal_id, user_id),
    )


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def next_occurrence(current, frequency, anchor_day=None, interval=1):
    if interval < 1 or interval > 12:
        raise ValueError("Recurrence interval must be between 1 and 12.")
    if frequency == "daily":
        return current + timedelta(days=interval)
    if frequency == "weekly":
        return current + timedelta(days=7 * interval)
    if frequency != "monthly":
        raise ValueError("Unsupported recurring frequency.")
    month_index = current.month - 1 + interval
    year = current.year + month_index // 12
    month_index = month_index % 12 + 1
    day = min(anchor_day or current.day, calendar.monthrange(year, month_index)[1])
    return date(year, month_index, day)


def list_scheduled_transactions(cursor, user_id, status=None, today=None):
    today = today or date.today()
    where = "WHERE user_id = %s"
    params = [user_id]
    if status in {"active", "paused", "completed", "cancelled"}:
        where += " AND lifecycle_status = %s"
        params.append(status)
    cursor.execute(
        f"""
        SELECT id, transaction_type, title, category, payment, amount,
               description, frequency, frequency_interval, start_date,
               end_date, next_date, status, lifecycle_status, reminder_enabled
        FROM scheduled_transactions
        {where}
        ORDER BY next_date, id
        """,
        tuple(params),
    )
    schedules = []
    for row in cursor.fetchall():
        schedule = _mapping(cursor, row)
        schedule["next_date"] = _as_date(schedule["next_date"])
        schedule["start_date"] = _as_date(schedule["start_date"])
        schedule["end_date"] = (
            _as_date(schedule["end_date"]) if schedule["end_date"] else None
        )
        schedule["status"] = schedule["lifecycle_status"]
        schedule["frequency_label"] = frequency_label(
            schedule["frequency"], schedule["frequency_interval"]
        )
        schedule["is_due"] = (
            schedule["status"] == "active" and schedule["next_date"] <= today
        )
        schedule["is_overdue"] = schedule["is_due"] and schedule["next_date"] < today
        schedule["is_upcoming"] = (
            schedule["status"] == "active" and schedule["next_date"] > today
        )
        schedule["due_state"] = (
            "overdue" if schedule["is_overdue"]
            else "due" if schedule["is_due"]
            else "upcoming" if schedule["is_upcoming"]
            else schedule["status"]
        )
        cursor.execute(
            """
            SELECT due_date, amount, status, transaction_type, transaction_id
            FROM recurring_occurrences
            WHERE scheduled_transaction_id = %s
            ORDER BY due_date DESC, id DESC
            LIMIT 20
            """,
            (schedule["id"],),
        )
        schedule["history"] = [
            _mapping(cursor, row) for row in cursor.fetchall()
        ]
        schedules.append(schedule)
    return schedules


def create_scheduled_transaction(cursor, user_id, values):
    cursor.execute(
        """
        INSERT INTO scheduled_transactions
        (user_id, transaction_type, title, category, payment, amount,
         description, frequency, frequency_interval, start_date, end_date,
         next_date, reminder_enabled)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            values["transaction_type"],
            values["title"],
            values.get("category"),
            values.get("payment"),
            str(values["amount"]),
            values.get("description"),
            values["frequency"],
            values["frequency_interval"],
            values["start_date"],
            values.get("end_date"),
            values["start_date"],
            values["reminder_enabled"],
        ),
    )


def update_scheduled_transaction(cursor, mode, user_id, schedule_id, values):
    schedule = _lock_schedule(cursor, mode, user_id, schedule_id)
    if schedule["lifecycle_status"] not in {"active", "paused"}:
        raise ValueError("Only active or paused schedules can be edited.")
    next_date = max(
        _as_date(schedule["next_date"]), _as_date(values["start_date"])
    )
    end_date = (
        _as_date(values["end_date"]) if values.get("end_date") else None
    )
    next_status = (
        "completed" if end_date and next_date > end_date else schedule["status"]
    )
    cursor.execute(
        """
        UPDATE scheduled_transactions
        SET transaction_type = %s, title = %s, category = %s, payment = %s,
            amount = %s, description = %s, frequency = %s,
            frequency_interval = %s, start_date = %s, end_date = %s,
            next_date = %s, status = %s, lifecycle_status = %s,
            reminder_enabled = %s
        WHERE id = %s AND user_id = %s
        """,
        (
            values["transaction_type"],
            values["title"],
            values.get("category"),
            values.get("payment"),
            str(values["amount"]),
            values.get("description"),
            values["frequency"],
            values["frequency_interval"],
            values["start_date"],
            values.get("end_date"),
            next_date,
            next_status,
            next_status,
            values["reminder_enabled"],
            schedule_id,
            user_id,
        ),
    )


def _lock_schedule(cursor, mode, user_id, schedule_id):
    if mode == "sqlite":
        cursor.execute("BEGIN IMMEDIATE")
    else:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))",
            (f"cashflow-schedule:{user_id}:{schedule_id}",),
        )
    lock_suffix = "" if mode == "sqlite" else " FOR UPDATE"
    cursor.execute(
        "SELECT id, transaction_type, title, category, payment, amount, description, "
        "frequency, frequency_interval, start_date, end_date, next_date, status, "
        "lifecycle_status, reminder_enabled "
        f"FROM scheduled_transactions WHERE id = %s AND user_id = %s{lock_suffix}",
        (schedule_id, user_id),
    )
    row = cursor.fetchone()
    if row is None:
        raise LookupError("Recurring schedule not found.")
    return _mapping(cursor, row)


def set_scheduled_status(cursor, mode, user_id, schedule_id, status):
    schedule = _lock_schedule(cursor, mode, user_id, schedule_id)
    if schedule["lifecycle_status"] in {"completed", "cancelled"}:
        if schedule["lifecycle_status"] != status:
            raise ValueError("Completed or cancelled schedules cannot be reopened.")
    legacy_status = "completed" if status == "cancelled" else status
    cursor.execute(
        "UPDATE scheduled_transactions SET status = %s, lifecycle_status = %s "
        "WHERE id = %s AND user_id = %s",
        (legacy_status, status, schedule_id, user_id),
    )


def delete_scheduled_transaction(cursor, mode, user_id, schedule_id):
    set_scheduled_status(cursor, mode, user_id, schedule_id, "cancelled")


def record_due_transaction(cursor, mode, user_id, schedule_id, today=None):
    today = today or date.today()
    schedule = _lock_schedule(cursor, mode, user_id, schedule_id)
    if schedule["lifecycle_status"] != "active":
        raise ValueError("Only active recurring schedules can be recorded.")
    due_date = _as_date(schedule["next_date"])
    start_date = _as_date(schedule["start_date"])
    if schedule["end_date"] and due_date > _as_date(schedule["end_date"]):
        cursor.execute(
            "UPDATE scheduled_transactions SET status = 'completed' "
            "WHERE id = %s AND user_id = %s",
            (schedule_id, user_id),
        )
        return False
    if due_date > today:
        raise ValueError("This payment is not due yet.")
    cursor.execute(
        "SELECT 1 FROM recurring_occurrences "
        "WHERE scheduled_transaction_id = %s AND due_date = %s",
        (schedule_id, due_date),
    )
    if cursor.fetchone():
        raise ValueError("This scheduled occurrence has already been recorded.")

    amount = str(schedule["amount"])
    if schedule["transaction_type"] == "expense":
        insert_sql = """
            INSERT INTO expenses
            (user_id, expense_date, category, payment, amount, description)
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        values = (
            user_id, due_date, schedule["category"], schedule["payment"],
            amount, schedule["description"],
        )
    else:
        insert_sql = "INSERT INTO income (user_id, amount, date) VALUES (%s, %s, %s)"
        values = (user_id, amount, due_date)
    if mode == "postgres":
        cursor.execute(insert_sql + " RETURNING id", values)
        transaction_id = cursor.fetchone()[0]
        cursor.execute(
            """
            INSERT INTO recurring_occurrences
            (scheduled_transaction_id, due_date, amount, status,
             transaction_type, transaction_id)
            VALUES (%s, %s, %s, 'paid', %s, %s)
            """,
            (
                schedule_id, due_date, amount,
                schedule["transaction_type"], transaction_id,
            ),
        )
        cursor.execute(
            """
            INSERT INTO recurring_runs
            (scheduled_transaction_id, due_date, transaction_type, transaction_id)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            (schedule_id, due_date, schedule["transaction_type"], transaction_id),
        )
    else:
        cursor.execute(insert_sql, values)
        transaction_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO recurring_occurrences
            (scheduled_transaction_id, due_date, amount, status,
             transaction_type, transaction_id)
            VALUES (%s, %s, %s, 'paid', %s, %s)
            """,
            (
                schedule_id, due_date, amount,
                schedule["transaction_type"], transaction_id,
            ),
        )
        cursor.execute(
            """
            INSERT INTO recurring_runs
            (scheduled_transaction_id, due_date, transaction_type, transaction_id)
            VALUES (%s, %s, %s, %s)
            """,
            (schedule_id, due_date, schedule["transaction_type"], transaction_id),
        )

    frequency = schedule["frequency"]
    next_date = next_occurrence(
        due_date, frequency, start_date.day, schedule["frequency_interval"]
    )
    end_date = _as_date(schedule["end_date"]) if schedule["end_date"] else None
    status = "completed" if end_date and next_date > end_date else "active"
    cursor.execute(
        """
        UPDATE scheduled_transactions SET next_date = %s, status = %s,
            lifecycle_status = %s
        WHERE id = %s AND user_id = %s
        """,
        (next_date, status, status, schedule_id, user_id),
    )
    return True


def frequency_label(frequency, interval):
    if frequency == "daily":
        return "Daily" if interval == 1 else f"Every {interval} days"
    if frequency == "weekly":
        return "Weekly" if interval == 1 else "Biweekly"
    if frequency == "monthly":
        labels = {1: "Monthly", 3: "Quarterly", 12: "Yearly"}
        return labels.get(interval, f"Every {interval} months")
    return frequency.title()


def skip_due_transaction(cursor, mode, user_id, schedule_id, today=None):
    today = today or date.today()
    schedule = _lock_schedule(cursor, mode, user_id, schedule_id)
    if schedule["lifecycle_status"] != "active":
        raise ValueError("Only active recurring schedules can be skipped.")
    due_date = _as_date(schedule["next_date"])
    start_date = _as_date(schedule["start_date"])
    if due_date > today:
        raise ValueError("This payment is not due yet.")
    if schedule["end_date"] and due_date > _as_date(schedule["end_date"]):
        raise ValueError("This schedule has ended.")
    cursor.execute(
        """
        INSERT INTO recurring_occurrences
        (scheduled_transaction_id, due_date, amount, status,
         transaction_type, transaction_id)
        VALUES (%s, %s, %s, 'skipped', %s, NULL)
        """,
        (schedule_id, due_date, str(schedule["amount"]), schedule["transaction_type"]),
    )
    next_date = next_occurrence(
        due_date, schedule["frequency"], start_date.day,
        schedule["frequency_interval"],
    )
    end_date = _as_date(schedule["end_date"]) if schedule["end_date"] else None
    status = "completed" if end_date and next_date > end_date else "active"
    cursor.execute(
        "UPDATE scheduled_transactions SET next_date = %s, status = %s, "
        "lifecycle_status = %s WHERE id = %s AND user_id = %s",
        (next_date, status, status, schedule_id, user_id),
    )
    return due_date, next_date


def recurring_summary(schedules, today=None):
    today = today or date.today()
    active = [s for s in schedules if s["status"] == "active"]
    monthly_expenses = Decimal("0")
    monthly_income = Decimal("0")
    for schedule in active:
        amount = Decimal(str(schedule["amount"]))
        if schedule["frequency"] == "daily":
            monthly_amount = amount * Decimal("30") / schedule["frequency_interval"]
        elif schedule["frequency"] == "weekly":
            monthly_amount = amount * Decimal("52") / (
                Decimal("12") * schedule["frequency_interval"]
            )
        else:
            monthly_amount = amount * Decimal("12") / schedule["frequency_interval"]
        if schedule["transaction_type"] == "expense":
            monthly_expenses += monthly_amount
        else:
            monthly_income += monthly_amount
    return {
        "active_count": len(active),
        "upcoming_count": sum(s["is_upcoming"] for s in active),
        "due_count": sum(s["is_due"] and not s["is_overdue"] for s in active),
        "overdue_count": sum(s["is_overdue"] for s in active),
        "monthly_expenses": monthly_expenses.quantize(Decimal("0.01")),
        "monthly_income": monthly_income.quantize(Decimal("0.01")),
        "reminders": [
            s for s in active
            if s["reminder_enabled"] and s["next_date"] <= today + timedelta(days=7)
        ],
    }
