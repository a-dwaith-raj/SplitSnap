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
    """Create an empty database, or check that an existing one is current. Never migrates."""
    from .auth_schema import AUTH_STATEMENTS, AUTH_TABLES, AUTH_VERSION
    from .migrate import EXPENSE_VERSION, VERSION

    known = {VERSION, EXPENSE_VERSION, AUTH_VERSION}
    db = get_db()
    with db:
        # The write lock stops two starting processes from both seeing an empty database.
        if not _tables(db):
            db.execute("BEGIN IMMEDIATE")
        tables = _tables(db)
        if not tables:
            # schema.sql has no semicolons inside statements, so a plain split is safe.
            baseline = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')
            for statement in (*filter(str.strip, baseline.split(';')), *AUTH_STATEMENTS):
                db.execute(statement)
            db.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO schema_migrations (version) VALUES (?)",
                           [(version,) for version in sorted(known)])
            return
        versions = set()
        if "schema_migrations" in tables:
            versions = {row["version"] for row in db.execute("SELECT version FROM schema_migrations")}
        if versions - known:
            raise RuntimeError("Unsupported SplitSnap database schema. It was made by a newer or different version.")
        if versions != known or not set(AUTH_TABLES) <= tables:
            raise RuntimeError("This database needs a migration. Stop the app and run "
                               "python -m splitsnap.migrate as described in README.md.")
        if db.execute("SELECT 1 FROM expenses WHERE expense_uuid IS NULL LIMIT 1").fetchone():
            raise RuntimeError("Expense identities are missing. Stop the app and follow the migration instructions in README.md.")


def _tables(db):
    return {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def init_app(app):
    app.teardown_appcontext(close_db)
