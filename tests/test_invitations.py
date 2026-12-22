import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from helpers import PASSWORD, CsrfClient, add_membership, signed_in_client
from splitsnap import accounts, create_app, invites, store
from splitsnap.db import get_db

ADMIN = "admin@x.test"


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "i.sqlite"
        self.app = create_app({"TESTING": True, "DATABASE": str(self.path)})
        self.admin = signed_in_client(self.app, ADMIN)
        with self.app.app_context():
            self.group = store.create_group("Hill trip", "")
            self.a, self.sam = (self.person(self.group, n) for n in ("Alex", "Sam"))
            add_membership(self.group, self.a, ADMIN)
            self.admin_id = self.user_id(ADMIN)

    def person(self, group, name):
        store.add_member(group, name)
        return store.members(group)[-1]["id"]

    def user_id(self, email):
        return get_db().execute("SELECT id FROM users WHERE normalized_email = ?", (email,)).fetchone()["id"]

    def make(self, **options):
        with self.app.app_context():
            return invites.create(self.group, self.admin_id, **options)

    def sql(self, statement, *values):
        with self.app.app_context():
            db = get_db()
            with db:
                return [dict(r) for r in db.execute(statement, values)]

    def uses(self):
        return self.sql("SELECT successful_uses FROM group_invitations ORDER BY id DESC")[0]["successful_uses"]

    def anonymous(self):
        previous, self.app.test_client_class = self.app.test_client_class, CsrfClient
        client = self.app.test_client()
        self.app.test_client_class = previous
        return client

    def open_link(self, client, token):
        return client.post("/invite", data={"token": token}, follow_redirects=True)

    def join(self, client):
        return client.post("/invite/join", follow_redirects=True)

    def visitor(self, email="new@x.test"):
        return signed_in_client(self.app, email)

    def assert_invalid(self, token):
        client = self.visitor()
        response = self.open_link(client, token)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"not valid", response.data)
        self.assertNotIn(b"Hill trip", response.data)
        self.join(client)
        self.assertEqual(client.get(f"/groups/{self.group}").status_code, 404)


class TokenTests(Case):
    def test_only_the_hash_is_stored(self):
        response = self.admin.post(f"/groups/{self.group}/invitations", data={"days": "7", "max_uses": "10"})
        token = re.search(rb"/invite#([\w-]+)", response.data).group(1).decode()
        self.assertGreaterEqual(len(token), 43)
        row = self.sql("SELECT * FROM group_invitations")[0]
        self.assertEqual(row["token_hash"], invites.token_hash(token))
        self.assertNotIn(token.encode(), self.path.read_bytes())
        self.assertNotIn(token.encode(), self.admin.get(f"/groups/{self.group}/invitations").data)
        with self.admin.session_transaction() as session:
            self.assertNotIn(token, str(dict(session)))

    def test_defaults(self):
        self.make()
        row = self.sql("""SELECT max_uses, CAST(ROUND(julianday(expires_at) - julianday('now')) AS INT) AS days
                          FROM group_invitations""")[0]
        self.assertEqual((row["max_uses"], row["days"]), (10, 7))

    def test_bad_settings_rejected(self):
        for data in ({"days": "0"}, {"days": "31"}, {"max_uses": "0"}, {"max_uses": "101"},
                     {"days": "x"}, {"target": str(self.a)}, {"target": "99999"}):
            with self.subTest(data=data):
                response = self.admin.post(f"/groups/{self.group}/invitations", data=data)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.sql("SELECT * FROM group_invitations"), [])


class AcceptanceTests(Case):
    def test_opening_a_link_does_not_join(self):
        token = self.make()
        client = self.visitor()
        response = self.open_link(client, token)
        self.assertIn(b"Join Hill trip?", response.data)
        self.assertNotIn(b"Sam", response.data)
        client.get("/invite")
        self.assertEqual(client.get(f"/groups/{self.group}").status_code, 404)
        self.assertEqual(self.uses(), 0)

    def test_existing_user_signs_in_then_confirms(self):
        self.visitor()
        client = self.anonymous()
        self.open_link(client, "http://localhost/invite#" + self.make())  # pasted whole link
        response = client.post("/login?next=/invite", data={"email": "new@x.test", "password": PASSWORD},
                               follow_redirects=True)
        self.assertIn(b"Join Hill trip?", response.data)
        self.assertEqual(self.uses(), 0)
        self.assertIn(b"You joined the group", self.join(client).data)
        self.assertEqual(self.uses(), 1)

    def test_new_user_registers_then_confirms(self):
        client = self.anonymous()
        self.assertIn(b"Sign in or create an account", self.open_link(client, self.make()).data)
        response = client.post("/register?next=/invite", follow_redirects=True, data={
            "name": "Sam", "email": "sam@x.test", "password": PASSWORD, "confirm_password": PASSWORD})
        self.assertIn(b"Join Hill trip?", response.data)
        self.join(client)
        with self.app.app_context():
            # A matching name is never used to claim the existing Sam.
            self.assertEqual([m["name"] for m in store.members(self.group)], ["Alex", "Sam", "Sam (2)"])

    def test_join_needs_sign_in(self):
        client = self.anonymous()
        self.open_link(client, self.make())
        response = client.post("/invite/join")
        self.assertTrue(response.headers["Location"].startswith("/login"))
        self.assertEqual(self.uses(), 0)

    def test_targeted_invitation_claims_that_participant_once(self):
        token = self.make(target_member_id=self.sam, max_uses=10)
        client = self.visitor()
        self.open_link(client, token)
        self.join(client)
        row = self.sql("SELECT * FROM group_memberships WHERE role = 'member'")[0]
        self.assertEqual(row["financial_member_id"], self.sam)
        self.assertEqual(self.sql("SELECT max_uses FROM group_invitations")[0]["max_uses"], 1)
        self.assertEqual(self.open_link(self.visitor("second@x.test"), token).status_code, 400)

    def test_target_from_another_group_or_already_linked(self):
        first = self.make(target_member_id=self.sam)
        second = self.make(target_member_id=self.sam)
        client = self.visitor()
        self.open_link(client, first)
        self.join(client)
        self.assertEqual(self.open_link(self.visitor("second@x.test"), second).status_code, 400)
        with self.app.app_context():
            other = store.create_group("Other", "")
            with self.assertRaises(invites.InviteError):
                invites.create(self.group, self.admin_id, target_member_id=self.person(other, "X"))

    def test_duplicate_and_replay_consume_nothing(self):
        token = self.make()
        client = self.visitor()
        for _ in range(3):
            self.open_link(client, token)
            self.join(client)
        self.assertEqual(self.uses(), 1)
        self.join(client)  # replayed confirmation
        self.open_link(self.admin, token)
        self.assertIn(b"already in this group", self.join(self.admin).data)
        self.assertEqual(self.uses(), 1)

    def test_left_member_rejoins_same_participant_but_removed_cannot(self):
        token = self.make()
        client = self.visitor()
        self.open_link(client, token)
        self.join(client)
        row = self.sql("SELECT * FROM group_memberships WHERE role = 'member'")[0]
        client.post(f"/groups/{self.group}/leave")
        self.open_link(client, token)
        self.join(client)
        again = self.sql("SELECT * FROM group_memberships WHERE role = 'member'")[0]
        self.assertEqual(again["financial_member_id"], row["financial_member_id"])
        self.assertEqual(self.uses(), 2)
        self.admin.post(f"/groups/{self.group}/access/{row['id']}/remove")
        self.open_link(client, token)
        self.assertIn(b"removed you", self.join(client).data)
        self.assertEqual(self.uses(), 2)


class InvalidationTests(Case):
    def test_unknown_token(self):
        self.assert_invalid("not-a-real-token")

    def test_expired(self):
        token = self.make()
        self.sql("UPDATE group_invitations SET expires_at = datetime('now', '-1 second')")
        self.assert_invalid(token)

    def test_revoked_even_after_preview(self):
        token = self.make()
        client = self.visitor("early@x.test")
        self.open_link(client, token)
        self.admin.post(f"/groups/{self.group}/invitations/1/revoke")
        self.assertIn(b"not valid", self.join(client).data)
        self.assert_invalid(token)

    def test_exhausted(self):
        token = self.make(max_uses=1)
        first = self.visitor("first@x.test")
        self.open_link(first, token)
        self.join(first)
        self.assert_invalid(token)

    def test_creator_loses_admin_rights_permanently(self):
        token = self.make()
        other = self.visitor("second@x.test")
        with self.app.app_context():
            add_membership(self.group, self.sam, "second@x.test")
            admin_row = accounts.membership(self.group, self.admin_id)["id"]
            accounts.set_role(self.group, admin_row, "member")
            accounts.set_role(self.group, admin_row, "admin")
        self.assertEqual(self.open_link(other, token).status_code, 400)

    def test_disabled_creator(self):
        token = self.make()
        with self.app.app_context():
            accounts.deactivate(self.admin_id)
        self.assert_invalid(token)

    def test_disabled_visitor(self):
        self.make()
        client = self.visitor()
        with self.app.app_context():
            user = self.user_id("new@x.test")
            accounts.deactivate(user)
            with self.assertRaises(invites.InviteError):
                invites.accept(1, user)
        self.assertEqual(client.get("/profile").status_code, 302)

    def test_guessing_is_rate_limited(self):
        client = self.anonymous()
        codes = [client.post("/invite", data={"token": f"guess-{n}"}).status_code for n in range(21)]
        self.assertEqual(codes, [400] * 20 + [429])


class TransactionTests(Case):
    def make_users(self, count):
        for n in range(count):
            self.visitor(f"u{n}@x.test")
        with self.app.app_context():
            return [self.user_id(f"u{n}@x.test") for n in range(count)]

    def race(self, users):
        def attempt(user_id):
            with self.app.app_context():
                try:
                    return invites.accept(1, user_id)[1]
                except invites.InviteError:
                    return "refused"
        with ThreadPoolExecutor(max_workers=len(users)) as pool:
            return list(pool.map(attempt, users))

    def test_concurrent_users_cannot_exceed_the_limit(self):
        users = self.make_users(6)
        self.make(max_uses=2)
        results = self.race(users)
        self.assertEqual(results.count(True), 2)
        self.assertEqual(results.count("refused"), 4)
        self.assertEqual(self.uses(), 2)
        self.assertEqual(len(self.sql("SELECT * FROM members")), 4)

    def test_concurrent_repeats_by_one_user_count_once(self):
        user = self.make_users(1)[0]
        self.make()
        self.assertEqual(sorted(self.race([user] * 6)), [False] * 5 + [True])
        self.assertEqual(self.uses(), 1)

    def test_failure_rolls_back_participant_membership_and_count(self):
        user = self.make_users(1)[0]
        self.make()
        with patch.object(accounts, "insert_membership", side_effect=sqlite3.OperationalError("boom")):
            with self.app.app_context(), self.assertRaises(sqlite3.OperationalError):
                invites.accept(1, user)
        self.assertEqual(len(self.sql("SELECT * FROM members")), 2)
        self.assertEqual(len(self.sql("SELECT * FROM group_memberships")), 1)
        self.assertEqual(self.uses(), 0)


if __name__ == "__main__":
    unittest.main()
