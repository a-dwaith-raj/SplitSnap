import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from helpers import add_membership, signed_in_client
from splitsnap import create_app, store
from splitsnap.seed_demo import seed


class DemoWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(self.temp.name) / "demo.sqlite")})
        self.client = signed_in_client(self.app)
        with self.app.app_context():
            seed()
            self.group = store.groups()[0]["id"]
            self.expense_id = store.expenses(self.group)[0]["id"]
            self.members = [m["id"] for m in store.members(self.group)]
            self.identity = store.expense_reference(self.group, self.expense_id)
            add_membership(self.group, self.members[0])

    def tearDown(self):
        self.temp.cleanup()

    def test_seed_is_repeatable(self):
        with self.app.app_context():
            self.assertFalse(seed())
            self.assertEqual(len(store.groups()), 1)
            self.assertEqual(len(store.expenses(self.group)), 4)
            self.assertEqual(len(store.confirmed_payments(self.group)), 2)

    def test_edit_and_delete_keep_payments(self):
        url = f"/groups/{self.group}/expenses/{self.expense_id}"
        self.assertEqual(self.client.get(url).status_code, 200)
        a, b, *_ = self.members
        response = self.client.post(url + "/edit", data={
            "expense_uuid": self.identity["expected_uuid"], "revision": self.identity["expected_revision"],
            "description": "Revised lunch", "amount": "100.00", "date": "2026-06-13",
            "category": "Food", "payer": str(a), "participants": [str(a), str(b)], "split_type": "equal"
        }, follow_redirects=True)
        self.assertIn(b"Revised lunch", response.data)
        self.assertEqual(self.client.get(url + "/delete").status_code, 200)
        with self.app.app_context():
            current = store.expense_reference(self.group, self.expense_id)
        self.client.post(url + "/delete", data={"expense_uuid": current["expected_uuid"],
                                                "revision": current["expected_revision"]}, follow_redirects=True)
        with self.app.app_context():
            self.assertIsNone(store.expense(self.group, self.expense_id))
            self.assertEqual(len(store.confirmed_payments(self.group)), 2)

    def test_payment_confirmation_and_repeat(self):
        with self.app.app_context():
            _, suggestions = store.ledger(self.group)
            suggestion = suggestions[0]
        amount = suggestion["amount"]
        data = {"transfer": f"{suggestion['from']}:{suggestion['to']}",
                "amount": f"{amount // 100}.{amount % 100:02}", "date": "2026-06-15",
                "reference": str(uuid4()), "note": "Demo", "confirmed": "yes"}
        url = f"/groups/{self.group}/payments/new"
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, data=data, follow_redirects=True)
        self.assertIn(b"Demo", response.data)
        self.client.post(url, data=data, follow_redirects=True)
        with self.app.app_context():
            self.assertEqual(len(store.confirmed_payments(self.group)), 3)
        self.assertIn(b"Confirmed payments", self.client.get(f"/groups/{self.group}").data)

    def test_payment_requires_explicit_confirmation(self):
        with self.app.app_context():
            _, suggestions = store.ledger(self.group)
        s = suggestions[0]
        response = self.client.post(f"/groups/{self.group}/payments/new", data={
            "transfer": f"{s['from']}:{s['to']}", "amount": "1.00",
            "date": "2026-06-15", "reference": str(uuid4())
        }, follow_redirects=True)
        self.assertIn(b"Confirm that the payment", response.data)
        with self.app.app_context():
            self.assertEqual(len(store.confirmed_payments(self.group)), 2)
