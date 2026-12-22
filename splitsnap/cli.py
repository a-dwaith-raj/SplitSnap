"""Operator commands. They need shell access to the server; there is no web equivalent."""
import click
from flask import Blueprint

from . import accounts, store
from .db import get_db

bp = Blueprint("cli", __name__, cli_group="splitsnap")


@bp.cli.command("legacy-groups")
def legacy_groups():
    """List groups with no active admin, with their participants."""
    db = get_db()
    found = False
    for group in store.groups():
        if accounts.has_admin(db, group["id"]):
            continue
        found = True
        click.echo(f"Group {group['id']}: {group['name']}")
        for member in store.members(group["id"]):
            click.echo(f"    participant {member['id']}: {member['name']}"
                       + ("" if member["is_active"] else " (inactive)"))
    if not found:
        click.echo("Every group has an active admin.")


def link_options(command):
    for option in reversed((
            click.option("--group-id", type=int, required=True),
            click.option("--email", required=True, help="An account that has already registered."),
            click.option("--member-id", type=int, help="Existing participant to link."),
            click.option("--new-member", is_flag=True, help="Create a zero-balance participant."))):
        command = option(command)
    return command


def link(group_id, email, member_id, new_member, role, **rules):
    if (member_id is None) != new_member:
        raise click.UsageError("Give exactly one of --member-id or --new-member.")
    group = store.group(group_id)
    if group is None:
        raise click.ClickException("No such group.")
    user = get_db().execute("SELECT * FROM users WHERE normalized_email = ?",
                            (email.strip().casefold(),)).fetchone()
    if user is None:
        raise click.ClickException("No account uses that email. Register it first.")
    names = {m["id"]: m["name"] for m in store.members(group_id)}
    if member_id is not None and member_id not in names:
        raise click.ClickException("That participant is not in this group.")
    target = "a new participant" if new_member else f"participant {member_id} ({names[member_id]})"
    click.confirm(f"Make {user['name']} <{user['normalized_email']}> {role} of "
                  f"group {group_id} ({group['name']}) as {target}?", abort=True)
    try:
        accounts.join(group_id, user["id"], member_id, role, **rules)
    except accounts.MembershipError as error:
        raise click.ClickException(str(error)) from None
    click.echo("Done.")


@bp.cli.command("assign-admin")
@link_options
def assign_admin(group_id, email, member_id, new_member):
    """Give a group without an admin its first one."""
    link(group_id, email, member_id, new_member, "admin", only_if_no_admin=True)


@bp.cli.command("add-member")
@link_options
def add_member(group_id, email, member_id, new_member):
    """Add an account as a normal member."""
    link(group_id, email, member_id, new_member, "member")
