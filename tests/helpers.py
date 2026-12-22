"""Signed-in test client that sends a real CSRF token. No protection is switched off."""
import re

from flask.testing import FlaskClient

from splitsnap import accounts
from splitsnap.db import get_db

PASSWORD = "test-only password"


def token_from(response):
    return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()


class CsrfClient(FlaskClient):
    def post(self, *args, **kwargs):
        # A real page supplies the token; the server validates it as for a browser.
        page = self.get("/profile", follow_redirects=True)
        kwargs["data"] = {"csrf_token": token_from(page), **(kwargs.get("data") or {})}
        return super().post(*args, **kwargs)


def signed_in_client(app, email="tester@example.com", client_class=CsrfClient):
    """Register the account, or sign in if it already exists."""
    previous, app.test_client_class = app.test_client_class, client_class
    client = app.test_client()
    app.test_client_class = previous
    response = client.post("/register", data={"name": "Tester", "email": email,
                                              "password": PASSWORD, "confirm_password": PASSWORD})
    if response.status_code != 302:
        response = client.post("/login", data={"email": email, "password": PASSWORD})
    assert response.status_code == 302, "test sign-in failed"
    return client


def add_membership(group_id, member_id, email="tester@example.com", role="admin"):
    """Call inside an app context, after the account has been registered."""
    user = get_db().execute("SELECT id FROM users WHERE normalized_email = ?", (email,)).fetchone()
    accounts.join(group_id, user["id"], member_id, role)
