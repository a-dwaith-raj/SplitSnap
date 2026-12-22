"""Create fictional portfolio data in the separate demo database. Development only."""
import os
from pathlib import Path
from uuid import uuid4

from werkzeug.security import generate_password_hash

from . import accounts, create_app, store
from .db import get_db
from .expense_rules import validate_expense
from .finance import equal_split
from .payments import validate_suggestion


# Public on purpose: these accounts exist only in local demo databases.
DEMO_PASSWORD = "splitsnap-demo-only"
# In participant order. The first is the group admin.
DEMO_ACCOUNTS = (("Alex Morgan", "alex@example.com"), ("Sam Wilson", "sam@example.com"),
                 ("Jordan Lee", "jordan@example.com"), ("Taylor Smith", "taylor@example.com"))


def _demo_users(db, group_exists):
    """Create missing demo accounts. Existing accounts are never modified."""
    ids = []
    for name, email in DEMO_ACCOUNTS:
        existing = db.execute("SELECT id FROM users WHERE normalized_email = ?", (email,)).fetchone()
        if existing is None:
            ids.append(db.execute("INSERT INTO users (name, normalized_email, password_hash) VALUES (?, ?, ?)",
                                  (name, email, generate_password_hash(DEMO_PASSWORD))).lastrowid)
        elif group_exists or accounts.authenticate(email, DEMO_PASSWORD):
            ids.append(existing["id"])
        else:
            # Someone else's account: linking it would hand them a group they did not ask for.
            raise RuntimeError(f"{email} already belongs to an account with another password. Nothing was changed.")
    return ids


def seed(with_accounts=False):
    """Return True if the demo group was created. All or nothing."""
    if os.environ.get("SPLITSNAP_ENV") == "production":
        raise RuntimeError("The demo seed must never run in production.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        exists = db.execute("SELECT 1 FROM groups WHERE name = ?", ("Weekend Trip",)).fetchone() is not None
        user_ids = _demo_users(db, exists) if with_accounts else []
        # An existing group is never linked here: matching names prove nothing about ownership.
        if exists:
            return False
        group = db.execute("INSERT INTO groups (name, description) VALUES (?, ?)",
                           ("Weekend Trip", "Shared expenses for a weekend trip with friends.")).lastrowid
        ids = []
        for name, _ in DEMO_ACCOUNTS:
            ids.append(db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (group, name)).lastrowid)
        alex, sam, jordan, taylor = ids
        for user_id, member_id in zip(user_ids, ids):
            accounts.insert_membership(db, group, user_id, member_id, "admin" if member_id == alex else "member")
        examples = [
            (alex, "Hotel booking", 1200000, "2026-06-12", "Travel", equal_split(1200000, ids), "equal"),
            (sam, "Dinner", 284000, "2026-06-12", "Food",
             {alex: 68000, sam: 72000, jordan: 76000, taylor: 68000}, "custom"),
            (jordan, "Petrol", 36000, "2026-06-13", "Travel", equal_split(36000, [alex, jordan, taylor]), "equal"),
            (taylor, "Snacks", 12400, "2026-06-13", "Food", equal_split(12400, ids), "equal"),
        ]
        for payer, title, amount, day, category, shares, kind in examples:
            validate_expense(payer, title, amount, day, category, kind, shares, set(ids))
            expense = db.execute(
                """INSERT INTO expenses (group_id, payer_id, description, amount_paise, expense_date, category, split_type, expense_uuid)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (group, payer, title, amount, day, category, kind, str(uuid4()))).lastrowid
            db.executemany("INSERT INTO expense_shares VALUES (?, ?, ?, ?)",
                           [(group, expense, member, share) for member, share in shares.items()])
        for index in range(2):
            balances, suggestions = store.ledger(group)
            if not suggestions:
                break
            suggestion = suggestions[0]
            amount = suggestion["amount"] if index == 0 else max(1, suggestion["amount"] // 2)
            validate_suggestion({m: b["net"] for m, b in balances.items()}, suggestion["from"], suggestion["to"], amount)
            db.execute("""INSERT INTO confirmed_payments
                (group_id, sender_id, receiver_id, amount_paise, confirmation_reference, payment_date, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (group, suggestion["from"], suggestion["to"], amount, f"demo-payment-{index + 1}",
                 "2026-06-14", "Fictional demo transfer"))
    return True


def main():
    path = Path(__file__).resolve().parents[1] / "instance" / "portfolio-demo.sqlite"
    app = create_app({"DATABASE": str(path)})
    with app.app_context():
        try:
            created = seed(with_accounts=True)
        except RuntimeError as error:
            raise SystemExit(str(error))
        if created:
            print("Weekend Trip created. Alex is the admin; the others are members.")
        else:
            print("Weekend Trip already exists. Its records and memberships were not changed.")
            print("If it has no admin yet, see: flask --app app splitsnap legacy-groups")
        print(f"Demo sign-ins (password for new demo accounts: {DEMO_PASSWORD}):")
        for _, email in DEMO_ACCOUNTS:
            print("   ", email)


if __name__ == "__main__":
    main()
