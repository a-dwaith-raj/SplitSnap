import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import signed_in_client, token_from
from splitsnap import accounts, create_app, store
from splitsnap.db import get_db
from splitsnap.seed_demo import DEMO_ACCOUNTS, DEMO_PASSWORD, seed


class SeedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(temp.name) / "seed.sqlite")})

    def dump(self):
        with self.app.app_context():
            return {table: [tuple(r) for r in get_db().execute(f"SELECT * FROM {table} ORDER BY rowid")]
                    for table in ("users", "groups", "members", "group_memberships",
                                  "expenses", "expense_shares", "confirmed_payments")}

    def run_seed(self):
        with self.app.app_context():
            return seed(with_accounts=True)

    def test_creates_linked_accounts_and_balanced_books(self):
        self.assertTrue(self.run_seed())
        with self.app.app_context():
            group = store.groups()[0]["id"]
            people = accounts.memberships(group)
            self.assertEqual([(p["name"], p["participant"], p["role"]) for p in people],
                             [(name, name, "admin" if n == 0 else "member")
                              for n, (name, _) in enumerate(DEMO_ACCOUNTS)])
            self.assertEqual(sum(b["net"] for b in store.ledger(group)[0].values()), 0)
            self.assertEqual({e["split_type"] for e in store.expenses(group)}, {"equal", "custom"})
            self.assertEqual(len(store.confirmed_payments(group)), 2)

    def test_demo_accounts_can_sign_in_with_their_roles(self):
        self.run_seed()
        for email, access in (("alex@example.com", 200), ("sam@example.com", 403)):
            client = self.app.test_client()
            token = token_from(client.get("/login"))
            client.post("/login", data={"csrf_token": token, "email": email, "password": DEMO_PASSWORD})
            self.assertEqual(client.get("/groups/1").status_code, 200)
            self.assertEqual(client.get("/groups/1/access").status_code, access)

    def test_repeating_changes_nothing(self):
        self.run_seed()
        before = self.dump()
        self.assertFalse(self.run_seed())
        self.assertEqual(self.dump(), before)

    def test_existing_group_is_never_linked(self):
        with self.app.app_context():
            group = store.create_group("Weekend Trip", "mine")
            store.add_member(group, "Alex Morgan")
        before = self.dump()
        self.assertFalse(self.run_seed())
        after = self.dump()
        self.assertEqual(after.pop("group_memberships"), [])
        self.assertEqual(len(after.pop("users")), 4)
        for table, rows in after.items():
            self.assertEqual(rows, before[table])

    def test_someone_elses_account_is_left_alone(self):
        signed_in_client(self.app, "sam@example.com")
        before = self.dump()
        with self.assertRaisesRegex(RuntimeError, "Nothing was changed"):
            self.run_seed()
        self.assertEqual(self.dump(), before)

    def test_refuses_production(self):
        with patch.dict(os.environ, {"SPLITSNAP_ENV": "production"}):
            with self.assertRaisesRegex(RuntimeError, "production"):
                self.run_seed()
        self.assertEqual(self.dump()["users"], [])


if __name__ == "__main__":
    unittest.main()
