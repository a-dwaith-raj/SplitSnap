import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from splitsnap import auth_schema, create_app, store
from splitsnap.db import get_db
from splitsnap.migrate import migrate

SCHEMA = (Path(__file__).resolve().parents[1] / "splitsnap" / "schema.sql").read_text(encoding="utf-8")
FINANCIAL = ("groups", "members", "expenses", "expense_shares", "confirmed_payments")
VERSIONS = ["001_payment_metadata", "002_expense_identity", "003_auth_groups"]


def query(path, sql):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def records(path):
    return {table: query(path, f"SELECT * FROM {table} ORDER BY rowid") for table in FINANCIAL}


def shape(path):
    """Columns and foreign keys of every table."""
    return {table: (query(path, f"PRAGMA table_info({table})"),
                    sorted(query(path, f"PRAGMA foreign_key_list({table})"), key=repr))
            for table in (*FINANCIAL, *auth_schema.AUTH_TABLES)}


def versions(path):
    return [r[0] for r in query(path, "SELECT version FROM schema_migrations ORDER BY version")]


def tables(path):
    return {r[0] for r in query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}


def make_v1(path, recorded=False):
    """A v1 database: fresh installs have no schema_migrations table, migrated ones do."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.executescript("""
            INSERT INTO groups (id, name) VALUES (5, 'Trip'), (6, 'Flat');
            INSERT INTO members (id, group_id, name, is_active) VALUES
                (11, 5, 'A', 1), (12, 5, 'B', 1), (13, 5, 'C', 0), (21, 6, 'D', 1);
            INSERT INTO expenses (id, expense_uuid, revision, group_id, payer_id, description,
                amount_paise, expense_date, category, split_type)
                VALUES (7, 'uuid-7', 3, 5, 11, 'Hotel', 100, '2026-01-01', 'Travel', 'custom');
            INSERT INTO expense_shares VALUES (5, 7, 11, 20), (5, 7, 12, 50), (5, 7, 13, 30);
            INSERT INTO confirmed_payments (id, group_id, sender_id, receiver_id, amount_paise,
                confirmation_reference, payment_date, note)
                VALUES (9, 5, 12, 11, 10, 'ref', '2026-01-02', 'Cash');
        """)
        if recorded:
            db.executescript("""
                CREATE TABLE schema_migrations (version TEXT PRIMARY KEY);
                INSERT INTO schema_migrations VALUES ('001_payment_metadata'), ('002_expense_identity');
            """)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.path = self.dir / "test.sqlite"
        self.backup = self.dir / "backup.sqlite"

    def start(self, path=None):
        return create_app({"TESTING": True, "DATABASE": str(path or self.path)})


class FreshInstallTests(Base):
    def test_fresh_install_and_restart(self):
        self.start()
        self.start()
        self.assertEqual(versions(self.path), VERSIONS)
        self.assertTrue(set(FINANCIAL) | set(auth_schema.AUTH_TABLES) <= tables(self.path))
        self.assertEqual(query(self.path, "PRAGMA foreign_key_check"), [])

    def test_fresh_install_matches_upgrade(self):
        self.start()
        old = self.dir / "old.sqlite"
        make_v1(old)
        migrate(old, self.backup)
        self.assertEqual(shape(self.path), shape(old))

    def test_failed_fresh_install_leaves_database_empty(self):
        broken = (*auth_schema.AUTH_STATEMENTS, "NOT SQL")
        with patch.object(auth_schema, "AUTH_STATEMENTS", broken):
            with self.assertRaises(sqlite3.OperationalError):
                self.start()
        self.assertEqual(tables(self.path), set())

    def test_simultaneous_first_start(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: self.start(), range(4)))
        self.assertEqual(versions(self.path), VERSIONS)


class UpgradeTests(Base):
    def check_upgrade(self, recorded):
        make_v1(self.path, recorded)
        before = records(self.path)
        content = self.path.read_bytes()
        with self.assertRaisesRegex(RuntimeError, "needs a migration"):
            self.start()
        self.assertEqual(self.path.read_bytes(), content, "startup must not write to a v1 database")

        migrate(self.path, self.backup)
        self.assertEqual(records(self.path), before)
        self.assertEqual(records(self.backup), before)
        self.assertNotIn("users", tables(self.backup))
        self.assertEqual(versions(self.path), VERSIONS)
        self.assertEqual(query(self.path, "PRAGMA foreign_key_check"), [])
        for table in auth_schema.AUTH_TABLES:
            self.assertEqual(query(self.path, f"SELECT * FROM {table}"), [])
        with self.start().app_context():
            nets = {m: b["net"] for m, b in store.ledger(5)[0].items()}
        self.assertEqual(nets, {11: 70, 12: -40, 13: -30})
        self.assertEqual(sum(nets.values()), 0)

    def test_upgrade_fresh_v1(self):
        self.check_upgrade(recorded=False)

    def test_upgrade_migrated_v1(self):
        self.check_upgrade(recorded=True)

    def test_rerun_keeps_account_rows(self):
        make_v1(self.path)
        migrate(self.path, self.backup)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO users (name, normalized_email, password_hash) VALUES ('A', 'a@example.com', 'x')")
        migrate(self.path, self.dir / "second.sqlite")
        self.assertEqual(len(query(self.path, "SELECT * FROM users")), 1)
        self.assertEqual(versions(self.path), VERSIONS)

    def assert_rolled_back(self, error, expected_tables):
        before = records(self.path)
        with self.assertRaises(error):
            migrate(self.path, self.backup)
        self.assertEqual(records(self.path), before)
        self.assertEqual(tables(self.path), expected_tables)

    def test_failure_part_way_rolls_everything_back(self):
        make_v1(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE group_invitations (unexpected TEXT)")
        self.assert_rolled_back(sqlite3.OperationalError, tables(self.path))

    def test_broken_reference_rolls_everything_back(self):
        make_v1(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO members (group_id, name) VALUES (999, 'Orphan')")
        self.assert_rolled_back(ValueError, tables(self.path))

    def test_unknown_version_is_refused(self):
        make_v1(self.path, recorded=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO schema_migrations VALUES ('999_future')")
        with self.assertRaisesRegex(RuntimeError, "Unsupported"):
            self.start()
        self.assert_rolled_back(ValueError, tables(self.path))


class ConstraintTests(Base):
    """The app connection (foreign keys on) over an upgraded database."""

    def setUp(self):
        super().setUp()
        make_v1(self.path)
        migrate(self.path, self.backup)
        context = self.start().app_context()
        context.push()
        self.addCleanup(context.pop)  # runs before the directory cleanup
        self.db = get_db()
        with self.db:
            self.db.execute("""INSERT INTO users (id, name, normalized_email, password_hash)
                VALUES (1, 'A', 'a@example.com', 'x'), (2, 'B', 'b@example.com', 'x')""")
        self.link(5, 1, 11, "admin")

    def link(self, group, user, member, role="member", status="active"):
        with self.db:
            self.db.execute("""INSERT INTO group_memberships
                (group_id, user_id, financial_member_id, role, status) VALUES (?, ?, ?, ?, ?)""",
                            (group, user, member, role, status))

    def invite(self, token, **changes):
        row = {"group_id": 5, "token_hash": token, "created_by": 1, "expires_at": "2030-01-01", **changes}
        with self.db:
            self.db.execute(f"INSERT INTO group_invitations ({', '.join(row)}) "
                            f"VALUES ({', '.join('?' * len(row))})", list(row.values()))

    def test_membership_constraints(self):
        bad = [(5, 1, 12),                    # same user twice in a group
               (5, 2, 11),                    # participant already linked
               (5, 2, 21),                    # participant from another group
               (5, 99, 12),                   # unknown user
               (5, 2, 12, "owner"),           # invalid role
               (5, 2, 12, "member", "gone")]  # invalid status
        for row in bad:
            with self.subTest(row=row), self.assertRaises(sqlite3.IntegrityError):
                self.link(*row)

    def test_duplicate_email(self):
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("""INSERT INTO users (name, normalized_email, password_hash)
                               VALUES ('Again', 'a@example.com', 'x')""")

    def test_invitation_constraints(self):
        self.invite("good")
        for changes in ({"token_hash": "good"}, {"max_uses": 0}, {"max_uses": 101},
                        {"successful_uses": 11}, {"target_member_id": 12},
                        {"target_member_id": 21, "max_uses": 1}):
            with self.subTest(changes=changes), self.assertRaises(sqlite3.IntegrityError):
                self.invite(**{"token": "other", **changes})
        self.invite("targeted", target_member_id=12, max_uses=1)

    def test_leaving_keeps_financial_history(self):
        self.link(5, 2, 12)

        def snapshot():
            return (store.expenses(5), [tuple(p) for p in store.confirmed_payments(5)], store.ledger(5))

        before = snapshot()
        for status in ("left", "removed"):
            with self.db:
                self.db.execute("UPDATE group_memberships SET status = ? WHERE user_id = 2", (status,))
            store.deactivate_member(5, 12)
            self.assertEqual(snapshot(), before)
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("DELETE FROM members WHERE id = 12")


if __name__ == "__main__":
    unittest.main()
