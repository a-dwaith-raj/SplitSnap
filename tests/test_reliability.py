import sqlite3
import tempfile
import unittest
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from helpers import add_membership, signed_in_client
from splitsnap import create_app, store
from splitsnap.db import get_db
from splitsnap.finance import parse_payment_money
from splitsnap.migrate import migrate


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite"
        self.app = create_app({"TESTING": True, "DATABASE": str(self.path)})
        self.client = signed_in_client(self.app)
        with self.app.app_context():
            self.group = store.create_group("Trip", "")
            for name in ("A", "B", "C"):
                store.add_member(self.group, name)
            self.a, self.b, self.c = [m["id"] for m in store.members(self.group)]
            store.save_expense(self.group, self.a, "Lunch", 100, "2026-01-01",
                               "Food", "custom", {self.a: 40, self.b: 60})
            self.eid = store.expenses(self.group)[0]["id"]
            self.ref = store.expense_reference(self.group, self.eid)
            add_membership(self.group, self.c)

    def tearDown(self):
        self.temp.cleanup()

    def form(self, **changes):
        return {"expense_uuid": self.ref["expected_uuid"], "revision": str(self.ref["expected_revision"]),
                "description": "Lunch", "amount": "1.00", "date": "2026-01-01",
                "category": "Food", "payer": str(self.a), "participants": [str(self.a), str(self.b)],
                "split_type": "custom", f"share_{self.a}": "0.40", f"share_{self.b}": "0.60", **changes}

    def test_reused_integer_id_cannot_be_edited_or_deleted_by_old_form(self):
        with self.app.app_context():
            store.delete_expense(self.group, self.eid, **self.ref)
            store.save_expense(self.group, self.a, "Replacement", 100, "2026-01-01",
                               "Food", "custom", {self.a: 40, self.b: 60})
            self.assertEqual(store.expenses(self.group)[0]["id"], self.eid)
        url = f"/groups/{self.group}/expenses/{self.eid}"
        self.assertEqual(self.client.post(url + "/edit", data=self.form()).status_code, 409)
        self.assertEqual(self.client.post(url + "/delete", data=self.form()).status_code, 409)
        with self.app.app_context():
            self.assertEqual(store.expense(self.group, self.eid)["description"], "Replacement")

    def test_stale_revision_rejected(self):
        url = f"/groups/{self.group}/expenses/{self.eid}/edit"
        self.assertEqual(self.client.post(url, data=self.form(description="First")).status_code, 302)
        self.assertEqual(self.client.post(url, data=self.form(description="Second")).status_code, 409)
        with self.app.app_context():
            self.assertEqual(store.expense(self.group, self.eid)["description"], "First")

    def test_historical_payer_and_shares_preserved(self):
        with self.app.app_context():
            store.deactivate_member(self.group, self.a)
            store.deactivate_member(self.group, self.b)
        url = f"/groups/{self.group}/expenses/{self.eid}/edit"
        page = self.client.get(url)
        self.assertEqual(page.data.count(b"inactive, historical"), 3)
        self.assertEqual(self.client.post(url, data=self.form(description="Renamed")).status_code, 302)
        with self.app.app_context():
            item = store.expense(self.group, self.eid)
            self.assertEqual(item["payer_id"], self.a)
            self.assertEqual(item["shares"], {self.a: 40, self.b: 60})
            self.assertEqual([m["is_active"] for m in store.members(self.group)], [0, 0, 1])

    def test_historical_allocation_can_be_explicitly_changed(self):
        with self.app.app_context():
            store.deactivate_member(self.group, self.b)
        url = f"/groups/{self.group}/expenses/{self.eid}/edit"
        response = self.client.post(url, data=self.form(
            participants=[str(self.a), str(self.c)], **{f"share_{self.a}": "0.50", f"share_{self.c}": "0.50"}))
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            self.assertEqual(store.expense(self.group, self.eid)["shares"], {self.a: 50, self.c: 50})

    def test_new_inactive_or_outside_participant_rejected(self):
        with self.app.app_context():
            store.deactivate_member(self.group, self.c)
        url = f"/groups/{self.group}/expenses/{self.eid}/edit"
        for member in (self.c, 99999):
            self.client.post(url, data=self.form(participants=[str(member)], **{f"share_{member}": "1.00"}))
        with self.app.app_context():
            self.assertEqual(store.expense(self.group, self.eid)["revision"], 0)

    def test_dashboard_uses_one_snapshot(self):
        with self.app.app_context():
            get_db().execute("PRAGMA journal_mode = WAL")
            original = store.expenses

            def write():
                with self.app.app_context():
                    store.save_expense(self.group, self.a, "Dinner", 200, "2026-01-02",
                                       "Food", "equal", {self.a: 100, self.b: 100})

            def interleaved(group_id):
                entries = original(group_id)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(write).result(timeout=5)
                return entries

            with patch.object(store, "expenses", side_effect=interleaved):
                _, _, entries, _, balances, _ = store.dashboard(self.group)
            self.assertEqual(len(entries), 1)
            self.assertEqual(balances[self.a]["net"], 60)
            self.assertEqual(store.ledger(self.group)[0][self.a]["net"], 160)

    def test_missing_expense_and_large_payment_input(self):
        self.assertEqual(self.client.get(f"/groups/{self.group}/expenses/99999").status_code, 404)
        self.assertEqual(parse_payment_money("1000000000.01"), 100000000001)
        with self.assertRaises(ValueError):
            parse_payment_money("92233720368547759.00")

    def test_payment_date_and_note_survive_web_submission(self):
        response = self.client.post(f"/groups/{self.group}/payments/new", data={
            "transfer": f"{self.b}:{self.a}", "amount": "0.20", "date": "2026-01-03",
            "note": "Fictional cash", "reference": str(uuid4()), "confirmed": "yes"
        }, follow_redirects=True)
        self.assertIn(b"Fictional cash", response.data)
        with self.app.app_context():
            payment = store.confirmed_payments(self.group)[0]
            self.assertEqual((payment["payment_date"], payment["note"]), ("2026-01-03", "Fictional cash"))
            self.assertEqual(store.ledger(self.group)[0][self.b]["net"], -40)

    def test_invalid_edit_does_not_refresh_stale_revision(self):
        url = f"/groups/{self.group}/expenses/{self.eid}/edit"
        self.client.post(url, data=self.form(description="First"))
        response = self.client.post(url, data=self.form(amount="invalid"))
        self.assertIn(f'name="revision" value="0"'.encode(), response.data)
        self.assertEqual(self.client.post(url, data=self.form(description="Second")).status_code, 409)


class LegacySchemaTests(unittest.TestCase):
    def test_legacy_startup_and_additive_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            schema = (Path(__file__).resolve().parents[1] / "splitsnap" / "schema.sql").read_text(encoding="utf-8")
            schema = schema.replace("    expense_uuid TEXT UNIQUE,\n", "").replace(
                "    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),\n", "")
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript(schema)
                db.execute("INSERT INTO groups (id, name) VALUES (1, 'Trip')")
                db.executemany("INSERT INTO members (id, group_id, name) VALUES (?, 1, ?)", [(1, "A"), (2, "B")])
                db.execute("""INSERT INTO expenses (id, group_id, payer_id, description, amount_paise,
                              expense_date, category, split_type) VALUES (7, 1, 1, 'Lunch', 100, '2026-01-01', 'Food', 'equal')""")
                db.executemany("INSERT INTO expense_shares VALUES (1, 7, ?, 50)", [(1,), (2,)])
                db.execute("""INSERT INTO confirmed_payments
                    (group_id, sender_id, receiver_id, amount_paise, confirmation_reference, payment_date, note)
                    VALUES (1, 2, 1, 20, 'p1', '2026-01-02', 'Cash')""")
            with self.assertRaisesRegex(RuntimeError, "migration"):
                create_app({"DATABASE": str(path)})
            migrate(path, Path(directory) / "backup.sqlite")
            app = create_app({"DATABASE": str(path)})
            with app.app_context():
                item = store.expense(1, 7)
                self.assertTrue(item["expense_uuid"])
                self.assertEqual(item["revision"], 0)
                self.assertEqual(item["shares"], {1: 50, 2: 50})
                payment = store.confirmed_payments(1)[0]
                self.assertEqual((payment["payment_date"], payment["note"]), ("2026-01-02", "Cash"))
                self.assertEqual(store.ledger(1)[0][2]["net"], -30)

    def test_failed_migration_rolls_back_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.sqlite"
            schema = (Path(__file__).resolve().parents[1] / "splitsnap" / "schema.sql").read_text(encoding="utf-8")
            schema = schema.replace("    expense_uuid TEXT UNIQUE,\n", "").replace(
                "    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),\n", "")
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript(schema)
                db.execute("INSERT INTO members (group_id, name) VALUES (999, 'Orphan')")
            with self.assertRaisesRegex(ValueError, "references"):
                migrate(path, Path(directory) / "backup.sqlite")
            with closing(sqlite3.connect(path)) as db:
                columns = {r[1] for r in db.execute("PRAGMA table_info(expenses)")}
                self.assertNotIn("expense_uuid", columns)
                self.assertNotIn("revision", columns)
