from datetime import date
from uuid import uuid4

from . import accounts
from .db import get_db
from .expense_rules import validate_expense
from .payments import calculate_ledger, validate_suggestion


class ExpenseConflict(ValueError):
    """The expense changed after the form was opened."""


def groups():
    return get_db().execute("SELECT * FROM groups ORDER BY id DESC").fetchall()


def group(group_id):
    return get_db().execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()


def groups_for(user_id):
    return get_db().execute(
        """SELECT g.*, m.role FROM groups g JOIN group_memberships m ON m.group_id = g.id
           WHERE m.user_id = ? AND m.status = 'active' ORDER BY g.id DESC""", (user_id,)).fetchall()


def create_group(name, description, owner=None):
    """With an owner (a user row), create their participant and admin membership too."""
    db = get_db()
    with db:
        group_id = db.execute("INSERT INTO groups (name, description) VALUES (?, ?)", (name, description)).lastrowid
        if owner is not None:
            member_id = accounts.add_participant(db, group_id, owner["name"])
            accounts.insert_membership(db, group_id, owner["id"], member_id, "admin")
        return group_id


def members(group_id):
    return get_db().execute("SELECT * FROM members WHERE group_id = ? ORDER BY id", (group_id,)).fetchall()


def add_member(group_id, name):
    db = get_db()
    with db:
        db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (group_id, name))


def deactivate_member(group_id, member_id):
    db = get_db()
    with db:
        return db.execute("UPDATE members SET is_active = 0 WHERE group_id = ? AND id = ? AND is_active = 1", (group_id, member_id)).rowcount


def expenses(group_id):
    db = get_db()
    rows = db.execute("SELECT * FROM expenses WHERE group_id = ? ORDER BY expense_date DESC, id DESC", (group_id,)).fetchall()
    shares = {}
    for share in db.execute("SELECT expense_id, member_id, amount_paise FROM expense_shares WHERE group_id = ?", (group_id,)):
        shares.setdefault(share["expense_id"], {})[share["member_id"]] = share["amount_paise"]
    return [{**dict(row), "shares": shares.get(row["id"], {})} for row in rows]


def expense(group_id, expense_id):
    db = get_db()
    row = db.execute("SELECT * FROM expenses WHERE group_id = ? AND id = ?", (group_id, expense_id)).fetchone()
    if row is None:
        return None
    shares = {s["member_id"]: s["amount_paise"] for s in db.execute(
        "SELECT member_id, amount_paise FROM expense_shares WHERE group_id = ? AND expense_id = ?",
        (group_id, expense_id))}
    return {**dict(row), "shares": shares}


def save_expense(group_id, payer, description, amount, date, category, split_type, shares):
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        _validate_expense(group_id, payer, description, amount, date, category, split_type, shares)
        expense_id = db.execute(
            "INSERT INTO expenses (group_id, payer_id, description, amount_paise, expense_date, category, split_type, expense_uuid) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (group_id, payer, description, amount, date, category, split_type, str(uuid4()))).lastrowid
        db.executemany("INSERT INTO expense_shares (group_id, expense_id, member_id, amount_paise) VALUES (?, ?, ?, ?)",
                       [(group_id, expense_id, member, share) for member, share in shares.items()])


def update_expense(group_id, expense_id, payer, description, amount, date, category, split_type, shares,
                   *, expected_uuid, expected_revision):
    """Replace an expense and its shares if the supplied revision is current."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        original = expense(group_id, expense_id)
        if original is None:
            raise LookupError("Expense not found in group.")
        _check_revision(original, expected_uuid, expected_revision)
        active = {m["id"] for m in members(group_id) if m["is_active"]}
        if payer not in active | {original["payer_id"]} or not set(shares) <= active | set(original["shares"]):
            raise ValueError("Choose active members or retain original historical participants.")
        validate_expense(payer, description, amount, date, category, split_type, shares,
                         active | {original["payer_id"]} | set(original["shares"]))
        cursor = db.execute(
            """UPDATE expenses SET payer_id = ?, description = ?, amount_paise = ?,
               expense_date = ?, category = ?, split_type = ?, revision = revision + 1 WHERE group_id = ? AND id = ?""",
            (payer, description, amount, date, category, split_type, group_id, expense_id))
        if cursor.rowcount != 1:
            raise LookupError("Expense not found in group.")
        db.execute("DELETE FROM expense_shares WHERE group_id = ? AND expense_id = ?", (group_id, expense_id))
        db.executemany("INSERT INTO expense_shares (group_id, expense_id, member_id, amount_paise) VALUES (?, ?, ?, ?)",
                       [(group_id, expense_id, member, share) for member, share in shares.items()])


def delete_expense(group_id, expense_id, *, expected_uuid, expected_revision):
    """Remove an expense and its shares as one transaction."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        original = expense(group_id, expense_id)
        if original is None:
            raise LookupError("Expense not found in group.")
        _check_revision(original, expected_uuid, expected_revision)
        db.execute("DELETE FROM expense_shares WHERE group_id = ? AND expense_id = ?", (group_id, expense_id))
        db.execute("DELETE FROM expenses WHERE group_id = ? AND id = ?", (group_id, expense_id))


def _check_revision(original, expected_uuid, expected_revision):
    if (not expected_uuid or original["expense_uuid"] != expected_uuid
            or str(original["revision"]) != str(expected_revision)):
        raise ExpenseConflict("This expense changed. Reopen it before saving or deleting.")


def expense_reference(group_id, expense_id):
    """Return the identity and revision of a freshly loaded expense."""
    item = expense(group_id, expense_id)
    if item is None:
        raise LookupError("Expense not found in group.")
    return {"expected_uuid": item["expense_uuid"], "expected_revision": item["revision"]}


def _validate_expense(group_id, payer, description, amount, date, category, split_type, shares):
    active_ids = {m["id"] for m in members(group_id) if m["is_active"]}
    validate_expense(payer, description, amount, date, category, split_type, shares, active_ids)


def confirmed_payments(group_id):
    return get_db().execute(
        "SELECT * FROM confirmed_payments WHERE group_id = ? ORDER BY id", (group_id,)).fetchall()


def ledger(group_id):
    db = get_db()
    if db.in_transaction:
        return calculate_ledger([m["id"] for m in members(group_id)], expenses(group_id), confirmed_payments(group_id))
    with db:
        db.execute("BEGIN")
        return calculate_ledger([m["id"] for m in members(group_id)], expenses(group_id), confirmed_payments(group_id))


def dashboard(group_id):
    """Load all dashboard data from one short SQLite read snapshot."""
    db = get_db()
    with db:
        db.execute("BEGIN")
        item = group(group_id)
        if item is None:
            return None
        people = members(group_id)
        entries = expenses(group_id)
        payments = confirmed_payments(group_id)
        balances, suggestions = calculate_ledger([m["id"] for m in people], entries, payments)
        return item, people, entries, payments, balances, suggestions


def record_payment(group_id, sender, receiver, amount, reference, payment_date=None, note=""):
    """Record a full or partial current suggestion under a SQLite write transaction."""
    if not isinstance(reference, str) or not reference.strip() or len(reference) > 200:
        raise ValueError("A confirmation reference is required.")
    if payment_date is None:
        payment_date = date.today().isoformat()
    try:
        valid_date = date.fromisoformat(payment_date).isoformat() == payment_date
    except (ValueError, TypeError):
        valid_date = False
    if not valid_date:
        raise ValueError("Enter a valid payment date.")
    if not isinstance(note, str) or len(note) > 500:
        raise ValueError("Payment note must be at most 500 characters.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM confirmed_payments WHERE group_id = ? AND confirmation_reference = ?",
                      (group_id, reference)).fetchone():
            raise ValueError("This confirmation reference has already been recorded.")
        balances, _ = ledger(group_id)
        validate_suggestion({m: b["net"] for m, b in balances.items()}, sender, receiver, amount)
        return db.execute(
            """INSERT INTO confirmed_payments
               (group_id, sender_id, receiver_id, amount_paise, confirmation_reference, payment_date, note)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (group_id, sender, receiver, amount, reference, payment_date, note)).lastrowid
