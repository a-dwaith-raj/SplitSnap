"""Invitations. Raw tokens travel only in the URL fragment and form bodies; only hashes are stored."""
import hashlib
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for

from . import accounts, store
from .access import admin_required
from .auth import limiter
from .db import get_db

bp = Blueprint("invites", __name__)

PENDING = "pending_invite"
INVALID = "This invitation is not valid. Ask a group admin for a new one."

# Usable only while its creator is still an active admin and any reserved participant is still claimable.
VALID = """SELECT i.*, g.name AS group_name FROM group_invitations i
    JOIN groups g ON g.id = i.group_id
    JOIN group_memberships m ON m.group_id = i.group_id AND m.user_id = i.created_by
        AND m.role = 'admin' AND m.status = 'active'
    JOIN users u ON u.id = m.user_id AND u.is_active = 1
    WHERE i.revoked_at IS NULL AND i.expires_at > datetime('now') AND i.successful_uses < i.max_uses
        AND (i.target_member_id IS NULL OR EXISTS (SELECT 1 FROM members p
             WHERE p.group_id = i.group_id AND p.id = i.target_member_id AND p.is_active = 1
                 AND NOT EXISTS (SELECT 1 FROM group_memberships t
                     WHERE t.group_id = p.group_id AND t.financial_member_id = p.id)))"""


class InviteError(ValueError):
    pass


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def claimable(group_id):
    """Active participants that no account has ever been linked to."""
    return get_db().execute(
        """SELECT id, name FROM members p WHERE group_id = ? AND is_active = 1
           AND NOT EXISTS (SELECT 1 FROM group_memberships m
                           WHERE m.group_id = p.group_id AND m.financial_member_id = p.id)
           ORDER BY id""", (group_id,)).fetchall()


def create(group_id, user_id, days=7, max_uses=10, target_member_id=None):
    """Return the raw token. It cannot be recovered later."""
    if not 1 <= days <= 30:
        raise InviteError("Expiry must be 1 to 30 days.")
    if not 1 <= max_uses <= 100:
        raise InviteError("Maximum uses must be 1 to 100.")
    token = secrets.token_urlsafe(32)
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if target_member_id is not None:
            if target_member_id not in {p["id"] for p in claimable(group_id)}:
                raise InviteError("Choose an unlinked participant from this group.")
            max_uses = 1
        db.execute("""INSERT INTO group_invitations
                      (group_id, token_hash, created_by, target_member_id, expires_at, max_uses)
                      VALUES (?, ?, ?, ?, datetime('now', ?), ?)""",
                   (group_id, token_hash(token), user_id, target_member_id, f"+{days} days", max_uses))
    return token


def usable(invitation_id):
    return get_db().execute(VALID + " AND i.id = ?", (invitation_id,)).fetchone()


def accept(invitation_id, user_id):
    """Return (group_id, joined). joined is False, and no use is counted, for existing members."""
    db = get_db()
    with db:
        # One writer at a time: validity, membership and the use count cannot change underneath us.
        db.execute("BEGIN IMMEDIATE")
        invitation = usable(invitation_id)
        user = accounts.by_id(user_id)
        if invitation is None or not user or not user["is_active"]:
            raise InviteError(INVALID)
        group_id, target = invitation["group_id"], invitation["target_member_id"]
        row = db.execute("SELECT * FROM group_memberships WHERE group_id = ? AND user_id = ?",
                         (group_id, user_id)).fetchone()
        if row and row["status"] == "active":
            return group_id, False
        if row and row["status"] == "removed":
            raise InviteError("An admin removed you from this group. Ask them to restore your access.")
        if row:  # left earlier: same participant, so history never moves
            if target is not None:
                raise InviteError("This invitation is for a different participant.")
            db.execute("""UPDATE group_memberships SET status = 'active', role = 'member',
                          joined_at = CURRENT_TIMESTAMP WHERE id = ?""", (row["id"],))
            db.execute("UPDATE members SET is_active = 1 WHERE group_id = ? AND id = ?",
                       (group_id, row["financial_member_id"]))
        else:
            member_id = target if target is not None else accounts.add_participant(db, group_id, user["name"])
            accounts.insert_membership(db, group_id, user_id, member_id, "member")
        db.execute("UPDATE group_invitations SET successful_uses = successful_uses + 1 WHERE id = ?",
                   (invitation_id,))
    return group_id, True


# Visitor routes. The token is never part of a path or query string.

def show(status=200, invalid=False):
    invitation = None
    if PENDING in session:
        invitation = usable(session[PENDING])
        if invitation is None:
            session.pop(PENDING)
            invalid = True
    return render_template("invite.html", invitation=invitation, invalid=INVALID if invalid else None), status


@bp.get("/invite")
def landing():
    return show()


@bp.post("/invite")
@limiter.limit("20 per 15 minutes", deduct_when=lambda response: response.status_code == 400)
def submit():
    # The manual box also accepts a whole pasted link.
    token = request.form.get("token", "").strip().rsplit("#", 1)[-1]
    invitation = get_db().execute(VALID + " AND i.token_hash = ?", (token_hash(token),)).fetchone()
    session.pop(PENDING, None)
    if invitation is None:
        return show(400, invalid=True)
    session[PENDING] = invitation["id"]
    return redirect(url_for("invites.landing"))


@bp.post("/invite/join")
def join():
    if PENDING not in session:
        flash(INVALID, "error")
        return redirect(url_for("invites.landing"))
    try:
        group_id, joined = accept(session.pop(PENDING), g.user["id"])
    except InviteError as error:
        flash(str(error), "error")
        return redirect(url_for("invites.landing"))
    flash("You joined the group." if joined else "You are already in this group.")
    return redirect(url_for("main.group", group_id=group_id))


@bp.post("/invite/dismiss")
def dismiss():
    session.pop(PENDING, None)
    return redirect(url_for("main.index"))


# Admin routes.

def admin_page(group_id, link=None, status=200):
    group = store.group(group_id)
    invitations = get_db().execute(
        """SELECT i.*, p.name AS target,
                  CASE WHEN i.revoked_at IS NOT NULL THEN 'revoked'
                       WHEN i.successful_uses >= i.max_uses THEN 'used up'
                       WHEN i.expires_at <= datetime('now') THEN 'expired'
                       WHEN i.id IN (SELECT id FROM (""" + VALID + """)) THEN 'active'
                       ELSE 'no longer valid' END AS status
           FROM group_invitations i
           LEFT JOIN members p ON p.group_id = i.group_id AND p.id = i.target_member_id
           WHERE i.group_id = ? ORDER BY i.id DESC""", (group_id,)).fetchall()
    return render_template("invitations.html", group=group, invitations=invitations,
                           people=claimable(group_id), link=link), status


@bp.route("/groups/<int:group_id>/invitations", methods=["GET", "POST"])
@admin_required
def manage(group_id):
    if request.method == "GET":
        return admin_page(group_id)
    form = request.form
    try:
        target = form.get("target") or None
        token = create(group_id, g.user["id"], int(form.get("days", 7)), int(form.get("max_uses", 10)),
                       int(target) if target else None)
    except (ValueError, OverflowError) as error:
        flash(str(error) if isinstance(error, InviteError) else "Enter whole numbers.", "error")
        return admin_page(group_id, status=400)
    # Rendered directly, not redirected, so the raw token never enters the session cookie.
    return admin_page(group_id, link=url_for("invites.landing", _external=True) + "#" + token)


@bp.post("/groups/<int:group_id>/invitations/<int:invitation_id>/revoke")
@admin_required
def revoke(group_id, invitation_id):
    db = get_db()
    with db:
        changed = db.execute("""UPDATE group_invitations SET revoked_at = COALESCE(revoked_at, CURRENT_TIMESTAMP)
                                WHERE group_id = ? AND id = ?""", (group_id, invitation_id)).rowcount
    if not changed:
        abort(404)
    flash("Invitation revoked.")
    return redirect(url_for("invites.manage", group_id=group_id))
