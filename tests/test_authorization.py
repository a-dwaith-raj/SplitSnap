import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from flask.testing import FlaskClient

from helpers import add_membership, signed_in_client, token_from
from splitsnap import accounts, create_app, store
from splitsnap.db import get_db

ADMIN, BOB, CAROL, OUTSIDER = "admin@x.test", "bob@x.test", "carol@x.test", "out@x.test"

# Every route with a group_id must be listed in exactly one of these.
MEMBER_ROUTES = {"main.group", "main.new_expense", "main.expense_detail", "main.history",
                 "main.new_payment", "main.payment_history", "main.leave_group"}
ADMIN_ROUTES = {"main.add_member", "main.remove_member", "main.edit_expense", "main.delete_expense",
                "main.group_access", "main.remove_membership", "main.restore_membership", "main.change_role",
                "invites.manage", "invites.revoke"}


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(temp.name) / "a.sqlite")})
        self.admin, self.bob, self.carol, self.outsider = (
            signed_in_client(self.app, email) for email in (ADMIN, BOB, CAROL, OUTSIDER))
        self.group, self.people = self.make_group("Trip", [(ADMIN, "admin"), (BOB, "member"), (CAROL, "member")])
        self.other, self.others = self.make_group("Secret flat", [(OUTSIDER, "admin")])
        self.a, self.b, self.c = self.people
        with self.app.app_context():
            # A paid 90 for three: B and C each owe A 30.
            store.save_expense(self.group, self.a, "Hotel", 90, "2026-01-01", "Travel", "equal",
                               {self.a: 30, self.b: 30, self.c: 30})
            self.expense = store.expenses(self.group)[0]["id"]
            self.other_x = self.add_person(self.other, "X")
            store.save_expense(self.other, self.others[0], "Private rent", 100, "2026-01-01", "Rent",
                               "equal", {self.others[0]: 50, self.other_x: 50})
            self.other_expense = store.expenses(self.other)[0]["id"]

    def add_person(self, group, name):
        store.add_member(group, name)
        return store.members(group)[-1]["id"]

    def make_group(self, name, accounts_and_roles):
        with self.app.app_context():
            group = store.create_group(name, "")
            people = []
            for email, role in accounts_and_roles:
                people.append(self.add_person(group, email.split("@")[0]))
                add_membership(group, people[-1], email, role)
        return group, people

    def url(self, path, group=None):
        return f"/groups/{group or self.group}{path}"

    def membership_id(self, member_id):
        with self.app.app_context():
            return get_db().execute("SELECT id FROM group_memberships WHERE financial_member_id = ?",
                                    (member_id,)).fetchone()["id"]

    def row(self, member_id):
        with self.app.app_context():
            return dict(get_db().execute("SELECT * FROM group_memberships WHERE financial_member_id = ?",
                                         (member_id,)).fetchone())

    def history(self, group=None):
        with self.app.app_context():
            group = group or self.group
            return (store.expenses(group), [tuple(p) for p in store.confirmed_payments(group)],
                    store.ledger(group))

    def pay(self, client, sender, receiver, **extra):
        return client.post(self.url("/payments/new"), data={
            "transfer": f"{sender}:{receiver}", "amount": "0.10", "date": "2026-01-02",
            "reference": str(uuid4()), "confirmed": "yes", **extra})

    def group_urls(self, method, **ids):
        for rule in self.app.url_map.iter_rules():
            if "group_id" in rule.arguments and method in rule.methods:
                url = rule.rule
                for name, value in ids.items():
                    url = url.replace(f"<int:{name}>", str(value))
                yield rule.endpoint, url

    def every_route(self, **overrides):
        ids = {"group_id": self.group, "expense_id": self.expense, "member_id": self.c,
               "membership_id": self.membership_id(self.c), "invitation_id": 1, **overrides}
        for method in ("GET", "POST"):
            for endpoint, url in self.group_urls(method, **ids):
                yield method, endpoint, url

    def send(self, client, method, url):
        data = {"csrf_token": token_from(client.get("/profile"))} if method == "POST" else None
        return FlaskClient.open(client, url, method=method, data=data)


class RouteProtectionTests(Case):
    def test_every_group_route_is_classified(self):
        found = {r.endpoint for r in self.app.url_map.iter_rules() if "group_id" in r.arguments}
        self.assertEqual(found, MEMBER_ROUTES | ADMIN_ROUTES)

    def test_non_members_get_404_everywhere(self):
        before = self.history()
        for method, _, url in self.every_route():
            with self.subTest(method=method, url=url):
                response = self.send(self.outsider, method, url)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn(b"Hotel", response.data)
        self.assertEqual(self.history(), before)

    def test_members_get_403_on_admin_routes(self):
        before = self.history()
        for method, endpoint, url in self.every_route():
            if endpoint in ADMIN_ROUTES:
                with self.subTest(method=method, url=url):
                    self.assertEqual(self.send(self.bob, method, url).status_code, 403)
        self.assertEqual(self.history(), before)

    def test_unknown_and_private_groups_look_the_same(self):
        self.outsider.get("/")  # consume the sign-up message
        private = self.outsider.get(self.url(""))
        missing = self.outsider.get("/groups/999999")
        huge = self.outsider.get(f"/groups/{2**70}")
        self.assertEqual([private.status_code, missing.status_code, huge.status_code], [404] * 3)
        strip = lambda response: response.data.split(b"<main")[1].split(b"</main>")[0]
        self.assertEqual(strip(private), strip(missing))

    def test_members_can_view_and_add_expenses(self):
        for path in ("", "/expenses", f"/expenses/{self.expense}", "/payments", "/payments/new", "/expenses/new"):
            self.assertEqual(self.bob.get(self.url(path)).status_code, 200, path)
        response = self.bob.post(self.url("/expenses/new"), data={
            "description": "Taxi", "amount": "1.00", "date": "2026-01-01", "category": "Travel",
            "payer": str(self.b), "participants": [str(self.a), str(self.b)], "split_type": "equal"})
        self.assertEqual(response.status_code, 302)

    def test_admin_controls_are_hidden_from_members(self):
        for client, visible in ((self.admin, True), (self.bob, False)):
            page = client.get(self.url("")).data + client.get(self.url(f"/expenses/{self.expense}")).data
            for marker in (b"Manage members", b"Edit expense", b"Delete expense", b"Access and roles"):
                self.assertEqual(marker in page, visible, marker)

    def test_home_lists_only_own_groups(self):
        page = self.bob.get("/").data
        self.assertIn(b"Trip", page)
        self.assertNotIn(b"Secret flat", page)

    def test_creating_a_group_makes_the_creator_admin(self):
        response = self.bob.post("/groups/new", data={"name": "New"})
        group = int(response.headers["Location"].rsplit("/", 1)[1])
        self.assertEqual(self.bob.get(self.url("/access", group)).status_code, 200)
        self.assertEqual(self.admin.get(self.url("", group)).status_code, 404)
        with self.app.app_context():
            self.assertEqual(len(store.members(group)), 1)


class CrossGroupTests(Case):
    def test_foreign_ids_under_own_group_are_refused(self):
        before = self.history(self.other)
        foreign_membership = self.membership_id(self.others[0])
        for method, endpoint, url in self.every_route(expense_id=self.other_expense, member_id=self.other_x,
                                                      membership_id=foreign_membership):
            if any(str(i) in url.split("/")[3:] for i in (self.other_expense, self.other_x, foreign_membership)):
                with self.subTest(method=method, url=url):
                    data = {"csrf_token": token_from(self.admin.get("/profile")), "role": "member",
                            "expense_uuid": before[0][0]["expense_uuid"], "revision": "0"}
                    response = FlaskClient.open(self.admin, url, method=method,
                                                data=data if method == "POST" else None)
                    self.assertEqual(response.status_code, 404)
        self.assertEqual(self.history(self.other), before)
        self.assertEqual(self.row(self.others[0])["status"], "active")

    def test_foreign_people_in_forms_are_rejected(self):
        before = self.history()
        foreign = self.others[0]
        self.admin.post(self.url("/expenses/new"), data={
            "description": "Bad", "amount": "1.00", "date": "2026-01-01", "category": "Food",
            "payer": str(foreign), "participants": [str(foreign)], "split_type": "equal"})
        self.pay(self.admin, foreign, self.a)
        self.assertEqual(self.history(), before)


class PaymentPermissionTests(Case):
    def count(self):
        return len(self.history()[1])

    def test_member_records_as_sender(self):
        self.assertEqual(self.pay(self.bob, self.b, self.a).status_code, 302)
        self.assertEqual(self.count(), 1)

    def test_member_records_as_receiver_admin_records_any(self):
        self.assertEqual(self.pay(self.admin, self.c, self.a).status_code, 302)
        with self.app.app_context():
            accounts.set_role(self.group, self.membership_id(self.b), "admin")
            accounts.set_role(self.group, self.membership_id(self.a), "member")
        self.assertEqual(self.pay(self.admin, self.b, self.a).status_code, 302)  # receiver
        self.assertEqual(self.pay(self.bob, self.c, self.a).status_code, 302)    # other people, as admin
        self.assertEqual(self.count(), 3)

    def test_member_cannot_record_for_others_even_with_forged_identity(self):
        response = self.pay(self.bob, self.c, self.a, financial_member_id=str(self.c),
                            member_id=str(self.c), role="admin", user_id="1")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_member_is_only_offered_own_transfers(self):
        page = self.bob.get(self.url("/payments/new")).data
        self.assertIn(f'value="{self.b}:{self.a}"'.encode(), page)
        self.assertNotIn(f'value="{self.c}:{self.a}"'.encode(), page)


class MembershipTests(Case):
    def test_leaving_keeps_history_and_ends_access_at_once(self):
        self.pay(self.bob, self.b, self.a)
        before = self.history()
        self.assertEqual(self.bob.post(self.url("/leave")).status_code, 302)
        self.assertEqual(self.history(), before)
        self.assertEqual(self.bob.get(self.url("")).status_code, 404)
        self.assertEqual(self.row(self.b)["status"], "left")
        # The settlement can still be recorded by an admin.
        self.assertEqual(self.pay(self.admin, self.b, self.a).status_code, 302)

    def test_removal_and_restore(self):
        before = self.history()
        membership = self.membership_id(self.b)
        self.admin.post(self.url(f"/access/{membership}/remove"))
        self.assertEqual(self.bob.get(self.url("")).status_code, 404)
        self.assertEqual(self.history(), before)
        self.admin.post(self.url(f"/access/{membership}/restore"))
        self.assertEqual(self.bob.get(self.url("")).status_code, 200)
        self.assertEqual(self.history(), before)

    def test_someone_who_left_cannot_be_restored_by_an_admin(self):
        membership = self.membership_id(self.b)
        self.bob.post(self.url("/leave"))
        self.assertEqual(self.admin.post(self.url(f"/access/{membership}/restore")).status_code, 404)

    def test_deactivating_a_linked_participant_removes_access(self):
        self.admin.post(self.url(f"/members/{self.b}/remove"))
        self.assertEqual(self.bob.get(self.url("")).status_code, 404)
        self.assertEqual(self.row(self.b)["status"], "removed")

    def test_last_admin_cannot_leave_be_demoted_or_remove_themselves(self):
        membership = self.membership_id(self.a)
        self.admin.post(self.url("/leave"))
        self.admin.post(self.url(f"/access/{membership}/role"), data={"role": "member"})
        self.admin.post(self.url(f"/access/{membership}/remove"))
        self.admin.post(self.url(f"/members/{self.a}/remove"))
        self.assertEqual((self.row(self.a)["role"], self.row(self.a)["status"]), ("admin", "active"))

    def test_disabled_admin_does_not_count(self):
        with self.app.app_context():
            accounts.set_role(self.group, self.membership_id(self.b), "admin")
            accounts.deactivate(self.row(self.b)["user_id"])
        self.admin.post(self.url("/leave"))
        self.assertEqual(self.row(self.a)["status"], "active")

    def test_admin_can_hand_over_and_leave(self):
        self.admin.post(self.url(f"/access/{self.membership_id(self.b)}/role"), data={"role": "admin"})
        self.admin.post(self.url("/leave"))
        self.assertEqual(self.row(self.a)["status"], "left")
        self.assertEqual(self.bob.get(self.url("/access")).status_code, 200)

    def test_invalid_role_rejected(self):
        self.admin.post(self.url(f"/access/{self.membership_id(self.b)}/role"), data={"role": "owner"})
        self.assertEqual(self.row(self.b)["role"], "member")


class LegacyOnboardingTests(Case):
    def setUp(self):
        super().setUp()
        with self.app.app_context():
            self.legacy = store.create_group("Old trip", "")
            self.sam = self.add_person(self.legacy, "tester")

    def cli(self, *args, answer="y\n"):
        return self.app.test_cli_runner().invoke(args=["splitsnap", *args], input=answer)

    def assign(self, email=BOB, *extra, command="assign-admin", **kwargs):
        extra = extra or ("--member-id", str(self.sam))
        return self.cli(command, "--group-id", str(self.legacy), "--email", email, *extra, **kwargs)

    def test_legacy_group_is_hidden_until_assigned(self):
        self.assertEqual(self.bob.get(self.url("", self.legacy)).status_code, 404)
        listing = self.cli("legacy-groups").output
        self.assertIn("Old trip", listing)
        self.assertNotIn("Secret flat", listing)
        before = self.history(self.legacy)
        result = self.assign()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.bob.get(self.url("/access", self.legacy)).status_code, 200)
        self.assertEqual(self.history(self.legacy), before)

    def test_refusals_change_nothing(self):
        for result in (self.assign(answer="n\n"), self.assign("nobody@x.test"),
                       self.assign(BOB, "--member-id", str(self.others[0])),
                       self.assign(BOB, "--new-member", "--member-id", str(self.sam))):
            self.assertNotEqual(result.exit_code, 0, result.output)
        self.assertIn("Old trip", self.cli("legacy-groups").output)

    def test_second_admin_cannot_be_assigned(self):
        self.assign()
        result = self.assign(CAROL, "--new-member")
        self.assertIn("already has an active admin", result.output)
        self.assertEqual(self.carol.get(self.url("", self.legacy)).status_code, 404)

    def test_add_member_and_taken_participant(self):
        self.assign()
        self.assertIn("already linked", self.assign(CAROL, command="add-member").output)
        result = self.assign(CAROL, "--new-member", command="add-member")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.carol.get(self.url("", self.legacy)).status_code, 200)
        self.assertEqual(self.carol.get(self.url("/access", self.legacy)).status_code, 403)
        with self.app.app_context():
            # A second participant with the same account name gets a number.
            self.assertEqual(store.members(self.legacy)[-1]["name"], "Tester (2)")


if __name__ == "__main__":
    unittest.main()
