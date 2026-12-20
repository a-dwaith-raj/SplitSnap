import sqlite3
from pathlib import Path

from flask import current_app, g


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


def close_db(_error=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    existing = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'expenses'").fetchone()
    if existing:
        from .migrate import EXPENSE_VERSION, VERSION

        expense_columns = {row["name"] for row in db.execute("PRAGMA table_info(expenses)")}
        payment_columns = {row["name"] for row in db.execute("PRAGMA table_info(confirmed_payments)")}
        versions = set()
        if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone():
            versions = {row["version"] for row in db.execute("SELECT version FROM schema_migrations")}
        if (not {"expense_uuid", "revision"} <= expense_columns
                or not {"payment_date", "note"} <= payment_columns
                or versions - {VERSION, EXPENSE_VERSION}):
            raise RuntimeError("Unsupported SplitSnap database schema. Stop the app, back up the database "
                               "and follow the migration instructions in README.md.")
        if db.execute("SELECT 1 FROM expenses WHERE expense_uuid IS NULL LIMIT 1").fetchone():
            raise RuntimeError("Expense identities are missing. Stop the app and follow the migration instructions in README.md.")
    db.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))


def init_app(app):
    app.teardown_appcontext(close_db)
