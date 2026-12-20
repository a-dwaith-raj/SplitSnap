"""Create fictional portfolio data in the separate demo database."""
from pathlib import Path
from uuid import uuid4

from . import create_app, store
from .db import get_db
from .expense_rules import validate_expense
from .finance import equal_split
from .payments import validate_suggestion


def seed():
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM groups WHERE name = ?", ("Weekend Trip",)).fetchone():
            return False
        group = db.execute("INSERT INTO groups (name, description) VALUES (?, ?)",
                           ("Weekend Trip", "Shared expenses for a weekend trip with friends.")).lastrowid
        ids = []
        for name in ("Alex Morgan", "Sam Wilson", "Jordan Lee", "Taylor Smith"):
            ids.append(db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (group, name)).lastrowid)
        alex, sam, jordan, taylor = ids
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
        print("Weekend Trip created." if seed() else "Weekend Trip already exists. No records changed.")


if __name__ == "__main__":
    main()
