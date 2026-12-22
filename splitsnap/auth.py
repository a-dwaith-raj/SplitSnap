"""Registration, login, logout, profile and per-request session checks."""
import re
import time
from urllib.parse import urlsplit

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from . import accounts

bp = Blueprint("auth", __name__)
limiter = Limiter(key_func=get_remote_address)

# Everything else requires a signed-in user, including routes added later.
PUBLIC_ENDPOINTS = {"static", "auth.login", "auth.register", "invites.landing", "invites.submit"}


@bp.before_app_request
def load_user():
    g.user = None
    if "user_id" in session:
        user = accounts.by_id(session["user_id"])
        age = time.time() - session.get("signed_in_at", 0)
        if (user and user["is_active"] and session.get("session_version") == user["session_version"]
                and age < current_app.permanent_session_lifetime.total_seconds()):
            g.user = user
        else:
            session.clear()
    # endpoint is None for unknown URLs, which should stay 404.
    if g.user is None and request.endpoint and request.endpoint not in PUBLIC_ENDPOINTS:
        target = request.full_path.rstrip("?") if request.method == "GET" else None
        return redirect(url_for("auth.login", next=target))


def start_session(user_id):
    """Discard anything already in the cookie, so a planted session gains nothing."""
    user = accounts.by_id(user_id)
    pending = session.get("pending_invite")  # an opened invitation survives sign-in
    session.clear()
    if pending is not None:
        session["pending_invite"] = pending
    session.permanent = True
    session.update(user_id=user["id"], session_version=user["session_version"], signed_in_at=time.time())


def safe_next(target):
    """Allow only paths on this site."""
    if (target and target.startswith("/") and not target.startswith("//") and "\\" not in target
            and all(c >= " " for c in target) and not urlsplit(target).netloc):
        return target
    return url_for("main.index")


def normalize_email(value):
    return value.strip().casefold()


def valid_name(value):
    value = value.strip()
    if not value or len(value) > 80:
        raise ValueError("Name is required and must be at most 80 characters.")
    return value


def valid_email(value):
    value = normalize_email(value)
    if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address.")
    return value


def new_password(password, confirmation):
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must be 12 to 128 characters.")
    if password != confirmation:
        raise ValueError("The passwords do not match.")
    return password


def _login_key():
    return f"{get_remote_address()}|{normalize_email(request.form.get('email', ''))}"


def _failed(response):
    return response.status_code == 401


def _account_key():
    return f"account|{g.user['id']}"


# One shared budget for both forms that ask for the current password.
password_limit = limiter.shared_limit("5 per 15 minutes", scope="current-password", key_func=_account_key,
                                      methods=["POST"], deduct_when=_failed)


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def register():
    if g.user:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        form = request.form
        try:
            user_id = accounts.create(
                valid_name(form.get("name", "")), valid_email(form.get("email", "")),
                new_password(form.get("password", ""), form.get("confirm_password", "")))
        except ValueError as error:
            flash(str(error), "error")
        else:
            start_session(user_id)
            flash("Account created.")
            return redirect(safe_next(request.args.get("next")))
    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per 15 minutes", key_func=_login_key, methods=["POST"], deduct_when=_failed)
@limiter.limit("30 per 15 minutes", methods=["POST"], deduct_when=_failed)
def login():
    if g.user:
        return redirect(url_for("main.index"))
    status = 200
    if request.method == "POST":
        user = accounts.authenticate(normalize_email(request.form.get("email", "")),
                                     request.form.get("password", "")[:128])
        if user:
            start_session(user["id"])
            return redirect(safe_next(request.args.get("next")))
        flash("Email or password is incorrect.", "error")
        status = 401
    return render_template("login.html"), status


@bp.post("/logout")
def logout():
    accounts.end_sessions(g.user["id"])
    session.clear()
    flash("Signed out.")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@limiter.limit("20 per hour", key_func=_account_key, methods=["POST"])  # limits probing for used emails
@password_limit
def profile():
    status = 200
    if request.method == "POST":
        try:
            # Only these fields are read; anything else in the form is ignored.
            name = valid_name(request.form.get("name", ""))
            email = valid_email(request.form.get("email", ""))
            if email != g.user["normalized_email"] and not accounts.authenticate(
                    g.user["normalized_email"], request.form.get("current_password", "")):
                status = 401
                raise ValueError("Enter your current password to change your email.")
            accounts.update_profile(g.user["id"], name, email)
        except ValueError as error:
            flash(str(error), "error")
        else:
            start_session(g.user["id"])
            flash("Profile updated.")
            return redirect(url_for("auth.profile"))
    return render_template("profile.html"), status


@bp.post("/profile/password")
@password_limit
def change_password():
    form = request.form
    if not accounts.authenticate(g.user["normalized_email"], form.get("current_password", "")):
        flash("Current password is incorrect.", "error")
        return render_template("profile.html"), 401
    try:
        password = new_password(form.get("new_password", ""), form.get("confirm_password", ""))
    except ValueError as error:
        flash(str(error), "error")
        return render_template("profile.html")
    accounts.set_password(g.user["id"], password)
    start_session(g.user["id"])
    flash("Password changed. Other devices have been signed out.")
    return redirect(url_for("auth.profile"))
