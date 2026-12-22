"""Version 003 tables, shared by fresh installation and migration.

Kept apart from schema.sql, which stays the v1 baseline.
"""

AUTH_VERSION = "003_auth_groups"

AUTH_TABLES = ("users", "group_memberships", "group_invitations")

# Run one at a time: executescript() would commit and break rollback.
AUTH_STATEMENTS = (
    """CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        normalized_email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        session_version INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    """CREATE TABLE group_memberships (
        id INTEGER PRIMARY KEY,
        group_id INTEGER NOT NULL REFERENCES groups(id),
        user_id INTEGER NOT NULL REFERENCES users(id),
        financial_member_id INTEGER NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'left', 'removed')),
        joined_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (group_id, user_id),
        UNIQUE (group_id, financial_member_id),
        FOREIGN KEY (group_id, financial_member_id) REFERENCES members(group_id, id)
    )""",
    "CREATE INDEX membership_user_index ON group_memberships(user_id, status)",
    """CREATE TABLE group_invitations (
        id INTEGER PRIMARY KEY,
        group_id INTEGER NOT NULL REFERENCES groups(id),
        token_hash TEXT NOT NULL UNIQUE,
        created_by INTEGER NOT NULL REFERENCES users(id),
        target_member_id INTEGER,
        expires_at TEXT NOT NULL,
        max_uses INTEGER NOT NULL DEFAULT 10 CHECK (max_uses BETWEEN 1 AND 100),
        successful_uses INTEGER NOT NULL DEFAULT 0
            CHECK (successful_uses BETWEEN 0 AND max_uses),
        revoked_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK (target_member_id IS NULL OR max_uses = 1),
        FOREIGN KEY (group_id, target_member_id) REFERENCES members(group_id, id)
    )""",
    "CREATE INDEX invitation_group_index ON group_invitations(group_id)",
)
