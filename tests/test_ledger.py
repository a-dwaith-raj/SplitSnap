import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from helpers import add_membership, signed_in_client
from splitsnap import create_app, store
from splitsnap.db import get_db
from splitsnap.finance import settlements


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.temp.name) / "ledger.sqlite")})
        self.context = self.app.app_context()
        self.context.push()
        self.group = store.create_group("Trip", "")
        for name in ("A", "B", "C", "D", "E"):
            store.add_member(self.group, name)
        self.a, self.b, self.c, self.d, self.e = [m["id"] for m in store.members(self.group)]

    def tearDown(self):
        self.context.pop()
        self.temp.cleanup()

    def expense(self, payer=None, shares=None):
        shares = shares if shares is not None else {self.a: 50, self.b: 50}
        store.save_expense(self.group, payer or self.a, "Lunch", sum(shares.values()),
                           "2026-01-01", "Food", "custom", shares)
        return store.expenses(self.group)[0]["id"]

    def nets(self):
        balances, suggestions = store.ledger(self.group)
        nets = {m: b["net"] for m, b in balances.items()}
        self.assertEqual(sum(nets.values()), 0)
        self.assertEqual(suggestions, settlements(nets))
        return nets

    def test_empty_and_expense_only(self):
        self.assertTrue(all(v == 0 for v in self.nets().values()))
        self.expense()
        self.assertEqual(self.nets()[self.a], 50)
        self.assertEqual(self.nets()[self.b], -50)

    def test_partial_full_and_multiple_payments(self):
        self.expense()
        store.record_payment(self.group, self.b, self.a, 20, "first")
        self.assertEqual(self.nets()[self.b], -30)
        store.record_payment(self.group, self.b, self.a, 30, "second")
        self.assertTrue(all(v == 0 for v in self.nets().values()))
        self.assertEqual(store.ledger(self.group)[1], [])
        self.assertEqual(len(store.confirmed_payments(self.group)), 2)
        client = signed_in_client(self.app)
        add_membership(self.group, self.e)
        self.assertIn(b"No outstanding balances", client.get(f"/groups/{self.group}").data)

    def test_multiple_creditors_debtors_and_zero(self):
        self.expense(self.a, {self.c: 60})
        self.expense(self.b, {self.d: 40})
        expected = [{"from": self.c, "to": self.a, "amount": 60},
                    {"from": self.d, "to": self.b, "amount": 40}]
        self.assertEqual(store.ledger(self.group)[1], expected)
        self.assertEqual(store.ledger(self.group)[1], expected)
        self.assertEqual(self.nets()[self.e], 0)

    def test_invalid_payments_and_duplicate_reference(self):
        self.expense()
        other = store.create_group("Other", "")
        store.add_member(other, "Outside")
        outsider = store.members(other)[0]["id"]
        for sender, receiver, amount in [(self.a, self.b, 1), (self.b, self.a, 51),
                                         (self.b, self.b, 1), (outsider, self.a, 1),
                                         (self.b, self.a, 0), (self.b, self.a, 1.5)]:
            with self.assertRaises(ValueError):
                store.record_payment(self.group, sender, receiver, amount, "invalid")
        store.record_payment(self.group, self.b, self.a, 10, "same")
        with self.assertRaises(ValueError):
            store.record_payment(self.group, self.b, self.a, 10, "same")

    def test_edit_and_delete_preserve_payment_and_credits(self):
        eid = self.expense()
        store.record_payment(self.group, self.b, self.a, 50, "paid")
        store.update_expense(self.group, eid, self.a, "Reduced", 60, "2026-01-01",
                             "Food", "custom", {self.a: 30, self.b: 30}, **store.expense_reference(self.group, eid))
        self.assertEqual(self.nets()[self.b], 20)
        self.assertEqual(store.ledger(self.group)[1][0]["from"], self.a)
        store.delete_expense(self.group, eid, **store.expense_reference(self.group, eid))
        self.assertEqual(self.nets()[self.b], 50)
        self.assertEqual(len(store.confirmed_payments(self.group)), 1)

    def test_write_failure_rolls_back_update_and_delete(self):
        eid = self.expense()
        db = get_db()
        db.execute("""CREATE TRIGGER fail_share BEFORE INSERT ON expense_shares
                      BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            store.update_expense(self.group, eid, self.a, "Changed", 100, "2026-01-01",
                                 "Food", "custom", {self.a: 50, self.b: 50}, **store.expense_reference(self.group, eid))
        self.assertEqual(store.expenses(self.group)[0]["description"], "Lunch")
        self.assertEqual(store.expenses(self.group)[0]["shares"], {self.a: 50, self.b: 50})
        db.execute("""CREATE TRIGGER fail_delete BEFORE DELETE ON expenses
                      BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            store.delete_expense(self.group, eid, **store.expense_reference(self.group, eid))
        self.assertEqual(store.expenses(self.group)[0]["shares"], {self.a: 50, self.b: 50})

    def test_concurrent_full_payments_only_record_once(self):
        self.expense()
        barrier = Barrier(2)

        def pay(reference):
            with self.app.app_context():
                barrier.wait(timeout=5)
                try:
                    store.record_payment(self.group, self.b, self.a, 50, reference)
                    return True
                except ValueError:
                    return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(pay, ["one", "two"]))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(len(store.confirmed_payments(self.group)), 1)
        self.assertTrue(all(v == 0 for v in self.nets().values()))
