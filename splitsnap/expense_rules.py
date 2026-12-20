"""Shared expense validation for forms and storage."""
from datetime import date

from .finance import custom_split, equal_split

CATEGORIES = ("Food", "Travel", "Rent", "Utilities", "Shopping", "Other")


def validate_expense(payer, description, amount, expense_date, category, split_type, shares, active_ids):
    if not isinstance(description, str) or not description.strip() or len(description.strip()) > 120:
        raise ValueError("Description is required and must be at most 120 characters.")
    try:
        parsed = date.fromisoformat(expense_date)
    except (TypeError, ValueError):
        raise ValueError("Enter a valid date.") from None
    if parsed.isoformat() != expense_date or category not in CATEGORIES:
        raise ValueError("Choose a valid date and category.")
    if payer not in active_ids or not set(shares) <= active_ids:
        raise ValueError("Choose active members of this group.")
    custom_split(amount, shares)
    if split_type == "equal":
        if shares != equal_split(amount, shares):
            raise ValueError("Equal shares do not match the expense total.")
    elif split_type != "custom":
        raise ValueError("Choose a split type.")
