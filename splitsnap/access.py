"""Group permissions, always decided from the database for the signed-in account."""
from functools import wraps

from flask import abort, g, request

from . import accounts


def require_membership():
    """Runs before every request. Any URL with a group_id needs an active membership."""
    g.membership = None
    args = request.view_args or {}
    # SQLite cannot hold larger integers.
    if any(isinstance(value, int) and value >= 2**63 for value in args.values()):
        abort(404)
    if "group_id" in args:
        g.membership = accounts.membership(args["group_id"], g.user["id"])
        # Same answer as a missing group, so private groups are not revealed.
        if g.membership is None:
            abort(404)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.membership["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped
