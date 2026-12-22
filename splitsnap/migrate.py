"""Explicit, backed-up SplitSnap schema migration."""
import argparse
from pathlib import Path
import sqlite3
from uuid import uuid4

from .auth_schema import AUTH_STATEMENTS, AUTH_VERSION

VERSION = "001_payment_metadata"
EXPENSE_VERSION = "002_expense_identity"


def migrate(database, backup):
    database = Path(database).resolve()
    backup = Path(backup).resolve()
    if not database.is_file() or database == backup:
        raise ValueError("Provide an existing database and a separate backup path.")
    # Exclusive creation prevents overwriting an earlier backup.
    with backup.open("xb"):
        pass
    source = sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
        destination.close()
        with source:
            source.execute("BEGIN IMMEDIATE")
            if source.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone():
                versions = {r[0] for r in source.execute("SELECT version FROM schema_migrations")}
                if versions - {VERSION, EXPENSE_VERSION, AUTH_VERSION}:
                    raise ValueError("Database contains an unsupported migration version.")
            tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not {"groups", "members", "expenses", "expense_shares", "confirmed_payments"} <= tables:
                raise ValueError("Initialize the SplitSnap database before migrating.")
            columns = {row[1] for row in source.execute("PRAGMA table_info(confirmed_payments)")}
            if "payment_date" not in columns:
                source.execute("ALTER TABLE confirmed_payments ADD COLUMN payment_date TEXT")
            if "note" not in columns:
                source.execute("ALTER TABLE confirmed_payments ADD COLUMN note TEXT NOT NULL DEFAULT ''")
            source.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
            source.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)", (VERSION,))
            expense_columns = {row[1] for row in source.execute("PRAGMA table_info(expenses)")}
            if "expense_uuid" not in expense_columns:
                source.execute("ALTER TABLE expenses ADD COLUMN expense_uuid TEXT")
            if "revision" not in expense_columns:
                source.execute("ALTER TABLE expenses ADD COLUMN revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0)")
            for (expense_id,) in source.execute("SELECT id FROM expenses WHERE expense_uuid IS NULL").fetchall():
                source.execute("UPDATE expenses SET expense_uuid = ? WHERE id = ?", (str(uuid4()), expense_id))
            source.execute("CREATE UNIQUE INDEX IF NOT EXISTS expense_uuid_index ON expenses(expense_uuid)")
            # No IF NOT EXISTS: an unrecorded table of the same name must fail, not be adopted.
            if not source.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (AUTH_VERSION,)).fetchone():
                for statement in AUTH_STATEMENTS:
                    source.execute(statement)
                source.execute("INSERT INTO schema_migrations (version) VALUES (?)", (AUTH_VERSION,))
            if source.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Existing financial references failed validation. Migration rolled back.")
            source.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)", (EXPENSE_VERSION,))
    finally:
        destination.close()
        source.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--backup", required=True, help="New backup file path")
    args = parser.parse_args()
    migrate(args.database, args.backup)
    print("SplitSnap database migration completed.")


if __name__ == "__main__":
    main()
