import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from splitsnap import create_app, store
from splitsnap.migrate import migrate


class PaymentMigrationTests(unittest.TestCase):
    def test_existing_records_and_backup_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.sqlite"
            backup = Path(directory) / "backup.sqlite"
            schema = (Path(__file__).resolve().parents[1] / "splitsnap" / "schema.sql").read_text(encoding="utf-8")
            schema = schema.replace("    payment_date TEXT,\n", "").replace("    note TEXT NOT NULL DEFAULT '',\n", "")
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript(schema)
                db.execute("INSERT INTO groups (id, name) VALUES (1, 'Trip')")
                db.executemany("INSERT INTO members (id, group_id, name) VALUES (?, 1, ?)", [(1, "A"), (2, "B")])
                db.execute("""INSERT INTO expenses
                    (id, group_id, payer_id, description, amount_paise, expense_date, category, split_type)
                    VALUES (1, 1, 1, 'Lunch', 100, '2026-01-01', 'Food', 'equal')""")
                db.executemany("INSERT INTO expense_shares VALUES (1, 1, ?, 50)", [(1,), (2,)])
                db.execute("""INSERT INTO confirmed_payments
                    (group_id, sender_id, receiver_id, amount_paise, confirmation_reference)
                    VALUES (1, 2, 1, 20, 'original')""")
            migrate(path, backup)
            with closing(sqlite3.connect(backup)) as db:
                self.assertNotIn("payment_date", {r[1] for r in db.execute("PRAGMA table_info(confirmed_payments)")})
            app = create_app({"TESTING": True, "DATABASE": str(path)})
            with app.app_context():
                self.assertEqual(store.expenses(1)[0]["shares"], {1: 50, 2: 50})
                self.assertEqual(store.confirmed_payments(1)[0]["confirmation_reference"], "original")
                self.assertIsNone(store.confirmed_payments(1)[0]["payment_date"])
                self.assertEqual(store.ledger(1)[0][2]["net"], -30)
                store.record_payment(1, 2, 1, 30, "remainder", "2026-01-02", "Cash")
                self.assertEqual(store.ledger(1)[1], [])
            migrate(path, Path(directory) / "second-backup.sqlite")
            with self.assertRaises(FileExistsError):
                migrate(path, backup)
