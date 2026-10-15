from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


GOAL_COLORS = {"#00ffa3", "#7c3aff", "#ff2d78", "#38bdf8", "#fbbf24"}


def parse_money(raw_value, allow_zero=False):
    try:
        amount = Decimal(str(raw_value)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount < 0 or (amount == 0 and not allow_zero):
        return None
    return amount


def parse_iso_date(raw_value):
    try:
        parsed = date.fromisoformat(str(raw_value))
    except (TypeError, ValueError):
        return None
    return parsed.isoformat()


def validate_transaction(transaction_type, form):
    if transaction_type not in {"expense", "income"}:
        raise ValueError("Unsupported transaction type.")

    amount = parse_money(form.get("amount"))
    if amount is None:
        raise ValueError("Enter a valid amount greater than zero.")

    date_field = "expense_date" if transaction_type == "expense" else "date"
    raw_date = form.get(date_field) or (
        date.today().isoformat() if transaction_type == "income" else None
    )
    transaction_date = parse_iso_date(raw_date)
    if transaction_date is None:
        raise ValueError("Enter a valid transaction date.")

    values = {"amount": str(amount), "date": transaction_date}
    if transaction_type == "expense":
        category = form.get("category", "").strip()
        payment = form.get("payment", "").strip()
        description = form.get("description", "").strip()
        if not category or len(category) > 255:
            raise ValueError("Choose a category no longer than 255 characters.")
        if not payment or len(payment) > 255:
            raise ValueError("Choose a payment method no longer than 255 characters.")
        if len(description) > 1000:
            raise ValueError("Description must be 1,000 characters or fewer.")
        values.update(
            category=category,
            payment=payment,
            description=description,
        )
    return values


def parse_transaction_filters(args):
    transaction_type = args.get("type", "all").lower()
    if transaction_type not in {"all", "expense", "income"}:
        raise ValueError("Choose a valid transaction type.")

    start_date = args.get("start_date", "").strip()
    end_date = args.get("end_date", "").strip()
    if start_date and parse_iso_date(start_date) is None:
        raise ValueError("Enter a valid start date.")
    if end_date and parse_iso_date(end_date) is None:
        raise ValueError("Enter a valid end date.")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Start date must be on or before end date.")

    min_amount = args.get("min_amount", "").strip()
    max_amount = args.get("max_amount", "").strip()
    parsed_min = parse_money(min_amount, allow_zero=True) if min_amount else None
    parsed_max = parse_money(max_amount, allow_zero=True) if max_amount else None
    if min_amount and parsed_min is None:
        raise ValueError("Enter a valid minimum amount.")
    if max_amount and parsed_max is None:
        raise ValueError("Enter a valid maximum amount.")
    if parsed_min is not None and parsed_max is not None and parsed_min > parsed_max:
        raise ValueError("Minimum amount cannot exceed maximum amount.")

    search = args.get("search", "").strip()
    category = args.get("category", "").strip()
    payment = args.get("payment", "").strip()
    if len(search) > 200 or len(category) > 255 or len(payment) > 255:
        raise ValueError("A filter value is too long.")
    sort = args.get("sort", "date").lower()
    if sort not in {"date", "amount", "category", "type"}:
        raise ValueError("Choose a valid sort field.")
    direction = args.get("direction", "desc").lower()
    if direction not in {"asc", "desc"}:
        raise ValueError("Choose a valid sort direction.")
    try:
        page = max(1, int(args.get("page", "1")))
    except (TypeError, ValueError):
        raise ValueError("Page must be a positive integer.")

    filters = {
        "type": transaction_type,
        "start_date": start_date or None,
        "end_date": end_date or None,
        "category": category or None,
        "payment": payment or None,
        "min_amount": str(parsed_min) if parsed_min is not None else None,
        "max_amount": str(parsed_max) if parsed_max is not None else None,
        "search": search,
        "sort": sort,
        "direction": direction,
    }
    return filters, page


def validate_goal_form(form):
    name = form.get("name", "").strip()
    target = parse_money(form.get("target_amount"))
    initial_amount_raw = form.get("initial_amount", "").strip()
    initial_amount = (
        parse_money(initial_amount_raw, allow_zero=True)
        if initial_amount_raw else Decimal("0")
    )
    deadline_raw = form.get("deadline", "").strip()
    deadline = parse_iso_date(deadline_raw) if deadline_raw else None
    color = form.get("color", "#00ffa3")
    description = form.get("description", "").strip()
    category = form.get("category", "").strip()
    if not name or len(name) > 120:
        raise ValueError("Goal name is required and must be 120 characters or fewer.")
    if target is None:
        raise ValueError("Enter a valid target amount greater than zero.")
    if initial_amount is None or initial_amount > target:
        raise ValueError("Initial savings must be between zero and the target amount.")
    if deadline_raw and deadline is None:
        raise ValueError("Enter a valid goal deadline.")
    if len(description) > 1000 or len(category) > 120:
        raise ValueError("Goal description or category exceeds the allowed length.")
    if color not in GOAL_COLORS:
        raise ValueError("Choose one of the available goal colors.")
    return {
        "name": name,
        "description": description or None,
        "category": category or None,
        "target": target,
        "initial_amount": initial_amount,
        "deadline": deadline,
        "color": color,
    }


def validate_schedule_form(form):
    transaction_type = form.get("transaction_type", "").strip().lower()
    if transaction_type not in {"expense", "income"}:
        raise ValueError("Choose expense or income for the recurring schedule.")
    frequency_options = {
        "daily": ("daily", 1),
        "weekly": ("weekly", 1),
        "biweekly": ("weekly", 2),
        "monthly": ("monthly", 1),
        "quarterly": ("monthly", 3),
        "yearly": ("monthly", 12),
    }
    frequency_option = form.get("frequency", "").strip().lower()
    if frequency_option not in frequency_options:
        raise ValueError("Choose a supported recurring frequency.")
    frequency, frequency_interval = frequency_options[frequency_option]
    amount = parse_money(form.get("amount"))
    if amount is None:
        raise ValueError("Enter a valid amount greater than zero.")
    start_date = parse_iso_date(
        form.get("start_date") or date.today().isoformat()
    )
    end_date_raw = form.get("end_date", "").strip()
    end_date = parse_iso_date(end_date_raw) if end_date_raw else None
    if start_date is None or (end_date_raw and end_date is None):
        raise ValueError("Enter valid recurring schedule dates.")
    if end_date and end_date < start_date:
        raise ValueError("The schedule end date must be on or after the start date.")
    category = form.get("category", "").strip()
    payment = form.get("payment", "").strip()
    title = form.get("title", "").strip()
    description = form.get("description", "").strip()
    reminder_enabled = form.get("reminder_enabled") in {"1", "true", "on", "yes"}
    if not title or len(title) > 255:
        raise ValueError("A schedule title is required and must be 255 characters or fewer.")
    if transaction_type == "expense" and (not category or not payment):
        raise ValueError("Recurring expenses need a category and payment method.")
    if len(category) > 255 or len(payment) > 255 or len(description) > 1000:
        raise ValueError("Recurring transaction details exceed the allowed length.")
    return {
        "transaction_type": transaction_type,
        "title": title,
        "frequency": frequency,
        "frequency_interval": frequency_interval,
        "amount": amount,
        "start_date": start_date,
        "end_date": end_date,
        "category": category or None,
        "payment": payment or None,
        "description": description or None,
        "reminder_enabled": reminder_enabled,
    }
