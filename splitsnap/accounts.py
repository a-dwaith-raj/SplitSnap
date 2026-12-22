"""SQL for user accounts. Password hashes never leave this module except in user rows."""
import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

# Checked when the email is unknown, so both failures cost the same time.
_DUMMY_HASH = generate_password_hash("no such account")


class EmailTaken(ValueError):
    pass


def by_id(user_id):
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def authenticate(email, password):
    """Return the active user with these credentials, or None."""
    user = get_db().execute("SELECT * FROM users WHERE normalized_email = ?", (email,)).fetchone()
    matches = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
    return user if user and matches and user["is_active"] else None


def create(name, email, password):
    db = get_db()
    try:
        with db:
            return db.execute("INSERT INTO users (name, normalized_email, password_hash) VALUES (?, ?, ?)",
                              (name, email, generate_password_hash(password))).lastrowid
    except sqlite3.IntegrityError:
        raise EmailTaken("That email cannot be used.") from None


def update_profile(user_id, name, email):
    """A new email also invalidates existing sessions."""
    db = get_db()
    try:
        with db:
            db.execute("""UPDATE users SET name = ?, updated_at = CURRENT_TIMESTAMP,
                          session_version = session_version + (normalized_email != ?),
                          normalized_email = ? WHERE id = ?""", (name, email, email, user_id))
    except sqlite3.IntegrityError:
        raise EmailTaken("That email cannot be used.") from None


def set_password(user_id, password):
    _change(user_id, "password_hash = ?,", generate_password_hash(password))


def end_sessions(user_id):
    _change(user_id, "")


def deactivate(user_id):
    """Block sign-in. Old cookies stay dead even if the account is reactivated."""
    _change(user_id, "is_active = ?,", 0)
    db = get_db()
    with db:
        revoke_invitations(db, user_id)


def revoke_invitations(db, user_id, group_id=None):
    """Permanently revoke what someone created once they lose the right to invite."""
    db.execute("""UPDATE group_invitations SET revoked_at = CURRENT_TIMESTAMP
                  WHERE revoked_at IS NULL AND created_by = ? AND group_id = COALESCE(?, group_id)""",
               (user_id, group_id))


def _change(user_id, assignment, *values):
    # assignment is always a constant from this module, never user input.
    db = get_db()
    with db:
        db.execute(f"""UPDATE users SET {assignment} session_version = session_version + 1,
                       updated_at = CURRENT_TIMESTAMP WHERE id = ?""", (*values, user_id))


# Group memberships. An account is linked to one financial participant per group.

class MembershipError(ValueError):
    pass


def membership(group_id, user_id):
    """The account's active membership in this group, or None."""
    return get_db().execute(
        "SELECT * FROM group_memberships WHERE group_id = ? AND user_id = ? AND status = 'active'",
        (group_id, user_id)).fetchone()


def memberships(group_id):
    """Everyone who has or had access, without password hashes."""
    return get_db().execute(
        """SELECT m.id, m.user_id, m.financial_member_id, m.role, m.status,
                  u.name, u.normalized_email AS email, u.is_active, p.name AS participant
           FROM group_memberships m
           JOIN users u ON u.id = m.user_id
           JOIN members p ON p.group_id = m.group_id AND p.id = m.financial_member_id
           WHERE m.group_id = ? ORDER BY m.id""", (group_id,)).fetchall()


def has_admin(db, group_id, excluding=None):
    """Whether an admin who can actually sign in exists, apart from `excluding`."""
    return db.execute(
        """SELECT 1 FROM group_memberships m JOIN users u ON u.id = m.user_id
           WHERE m.group_id = ? AND m.role = 'admin' AND m.status = 'active'
             AND u.is_active = 1 AND m.id IS NOT ?""", (group_id, excluding)).fetchone() is not None


def add_participant(db, group_id, name):
    """Create a financial member, numbering the name if an active one already has it."""
    taken = {row["name"].casefold() for row in db.execute(
        "SELECT name FROM members WHERE group_id = ? AND is_active = 1", (group_id,))}
    candidate, number = name, 2
    while candidate.casefold() in taken:
        candidate, number = f"{name} ({number})", number + 1
    return db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (group_id, candidate)).lastrowid


def insert_membership(db, group_id, user_id, member_id, role):
    db.execute("""INSERT INTO group_memberships (group_id, user_id, financial_member_id, role)
                  VALUES (?, ?, ?, ?)""", (group_id, user_id, member_id, role))


def join(group_id, user_id, member_id=None, role="member", *, only_if_no_admin=False):
    """Link an account to a participant; member_id=None creates a new participant."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        user = by_id(user_id)
        if not user or not user["is_active"]:
            raise MembershipError("That account does not exist or is inactive.")
        if only_if_no_admin and has_admin(db, group_id):
            raise MembershipError("This group already has an active admin.")
        row = db.execute("SELECT * FROM group_memberships WHERE group_id = ? AND user_id = ?",
                         (group_id, user_id)).fetchone()
        if member_id is not None:
            if not db.execute("SELECT 1 FROM members WHERE group_id = ? AND id = ?",
                              (group_id, member_id)).fetchone():
                raise MembershipError("That participant is not in this group.")
            if db.execute("""SELECT 1 FROM group_memberships
                             WHERE group_id = ? AND financial_member_id = ? AND user_id != ?""",
                          (group_id, member_id, user_id)).fetchone():
                raise MembershipError("That participant is already linked to another account.")
        if row:
            # An account keeps its original participant, so history never moves.
            if member_id != row["financial_member_id"]:
                raise MembershipError(f"This account is linked to participant {row['financial_member_id']}.")
            if row["status"] == "active" and not only_if_no_admin:
                raise MembershipError("This account is already in the group.")
            db.execute("""UPDATE group_memberships SET role = ?, status = 'active',
                          joined_at = CURRENT_TIMESTAMP WHERE id = ?""", (role, row["id"]))
        else:
            if member_id is None:
                member_id = add_participant(db, group_id, user["name"])
            insert_membership(db, group_id, user_id, member_id, role)
        db.execute("UPDATE members SET is_active = 1 WHERE group_id = ? AND id = ?",
                   (group_id, member_id))


def _find(db, group_id, membership_id, status):
    row = db.execute("SELECT * FROM group_memberships WHERE group_id = ? AND id = ? AND status = ?",
                     (group_id, membership_id, status)).fetchone()
    if row is None:
        raise LookupError("Membership not found in group.")
    return row


def _keep_an_admin(db, row):
    if row["role"] == "admin" and not has_admin(db, row["group_id"], excluding=row["id"]):
        raise MembershipError("A group needs at least one admin. Make someone else an admin first.")


def set_role(group_id, membership_id, role):
    if role not in ("admin", "member"):
        raise MembershipError("Choose a valid role.")
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _find(db, group_id, membership_id, "active")
        if role != "admin":
            _keep_an_admin(db, row)
            revoke_invitations(db, row["user_id"], group_id)
        db.execute("UPDATE group_memberships SET role = ? WHERE id = ?", (role, row["id"]))


def end_membership(group_id, membership_id, status):
    """status is 'left' or 'removed'. Financial records are never deleted or changed."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _find(db, group_id, membership_id, "active")
        _keep_an_admin(db, row)
        revoke_invitations(db, row["user_id"], group_id)
        db.execute("UPDATE group_memberships SET status = ?, role = 'member' WHERE id = ?", (status, row["id"]))
        db.execute("UPDATE members SET is_active = 0 WHERE group_id = ? AND id = ?",
                   (group_id, row["financial_member_id"]))


def restore(group_id, membership_id):
    """Undo a removal, as a normal member. People who left must rejoin themselves."""
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = _find(db, group_id, membership_id, "removed")
        db.execute("""UPDATE group_memberships SET status = 'active', role = 'member',
                      joined_at = CURRENT_TIMESTAMP WHERE id = ?""", (row["id"],))
        db.execute("UPDATE members SET is_active = 1 WHERE group_id = ? AND id = ?",
                   (group_id, row["financial_member_id"]))
