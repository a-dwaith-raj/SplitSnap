import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from flask.testing import FlaskClient

from helpers import PASSWORD, CsrfClient, signed_in_client, token_from
from splitsnap import accounts, create_app
from splitsnap.db import get_db

EMAIL = "tester@example.com"


class AuthCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": str(Path(temp.name) / "auth.sqlite")})

    def client(self):
        return signed_in_client(self.app)

    def anonymous(self):
        previous, self.app.test_client_class = self.app.test_client_class, CsrfClient
        client = self.app.test_client()
        self.app.test_client_class = previous
        return client

    def user(self, email=EMAIL):
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM users WHERE normalized_email = ?", (email,)).fetchone()
            return dict(row) if row else None

    def register(self, client=None, **changes):
        data = {"name": "Tester", "email": EMAIL, "password": PASSWORD, "confirm_password": PASSWORD, **changes}
        return (client or self.anonymous()).post("/register", data=data, follow_redirects=True)

    def login(self, client, email=EMAIL, password=PASSWORD, path="/login"):
        return client.post(path, data={"email": email, "password": password})

    def signed_in(self, client):
        return client.get("/profile").status_code == 200

    def copy_of(self, client):
        """A second client holding the same session cookie."""
        other = self.app.test_client()
        other.set_cookie("session", client.get_cookie("session").value)
        return other


class RegistrationTests(AuthCase):
    def test_register_normalizes_email_and_hashes_password(self):
        response = self.register(email="  Tester@Example.COM ")
        self.assertIn(b"Account created", response.data)
        stored = self.user()["password_hash"]
        self.assertNotIn(PASSWORD, stored)
        with self.app.app_context():
            self.assertIsNotNone(accounts.authenticate(EMAIL, PASSWORD))
            self.assertIsNone(accounts.authenticate(EMAIL, PASSWORD + "x"))
        self.assertNotIn(stored.encode(), response.data)

    def test_duplicate_email_rejected(self):
        self.register()
        response = self.register(email="TESTER@example.com")
        self.assertIn(b"That email cannot be used", response.data)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)

    def test_invalid_input_rejected(self):
        for changes in ({"name": " "}, {"email": "nope"}, {"password": "short", "confirm_password": "short"},
                        {"password": "x" * 129, "confirm_password": "x" * 129},
                        {"confirm_password": "something else"}):
            with self.subTest(changes=changes):
                self.register(**changes)
                self.assertIsNone(self.user())


class LoginAndSessionTests(AuthCase):
    def test_failures_look_identical(self):
        self.client()
        for email, password in ((EMAIL, "wrong password!"), ("nobody@example.com", PASSWORD)):
            response = self.login(self.anonymous(), email, password)
            self.assertEqual(response.status_code, 401)
            self.assertIn(b"Email or password is incorrect.", response.data)

    def test_login_discards_planted_session_data(self):
        self.client()
        client = self.anonymous()
        with client.session_transaction() as planted:
            planted["planted"] = "value"
        self.assertEqual(self.login(client).status_code, 302)
        with client.session_transaction() as current:
            self.assertNotIn("planted", current)

    def test_cookie_flags(self):
        self.client()
        cookie = self.login(self.anonymous()).headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_logout_kills_copied_cookie(self):
        client = self.client()
        copy = self.copy_of(client)
        self.assertTrue(self.signed_in(copy))
        client.post("/logout")
        self.assertFalse(self.signed_in(client))
        self.assertFalse(self.signed_in(copy))

    def test_deactivation_ends_sessions_and_blocks_login(self):
        client = self.client()
        user_id = self.user()["id"]
        with self.app.app_context():
            accounts.deactivate(user_id)
        self.assertFalse(self.signed_in(client))
        self.assertEqual(self.login(self.anonymous()).status_code, 401)
        with self.app.app_context():
            db = get_db()
            with db:
                db.execute("UPDATE users SET is_active = 1")
        self.assertFalse(self.signed_in(client), "an old cookie must not come back to life")

    def test_inactive_flag_alone_is_enough(self):
        client = self.client()
        with self.app.app_context():
            db = get_db()
            with db:
                db.execute("UPDATE users SET is_active = 0")
        self.assertFalse(self.signed_in(client))

    def test_session_expires_even_if_used(self):
        client = self.client()
        later = time.time() + 12 * 3600 + 1
        with patch("splitsnap.auth.time.time", return_value=later):
            self.assertFalse(self.signed_in(client))

    def test_next_stays_on_this_site(self):
        self.client()
        for target, expected in (("/groups/new", "/groups/new"), ("https://evil.example", "/"),
                                 ("//evil.example", "/"), ("/\\evil.example", "/"), ("/\t/evil.example", "/")):
            with self.subTest(target=target):
                response = self.anonymous().post("/login", query_string={"next": target},
                                                 data={"email": EMAIL, "password": PASSWORD})
                self.assertEqual(response.headers["Location"], expected)


class ProtectionTests(AuthCase):
    def urls(self, method):
        public = {"static", "auth.login", "auth.register", "invites.landing", "invites.submit"}
        for rule in self.app.url_map.iter_rules():
            if method in rule.methods and rule.endpoint not in public:
                url = rule.rule
                for name in rule.arguments:
                    url = url.replace(f"<int:{name}>", "1")
                yield url

    def test_every_private_route_refuses_anonymous_users(self):
        client = self.anonymous()
        token = token_from(client.get("/login"))
        for method in ("GET", "POST"):
            urls = list(self.urls(method))
            self.assertTrue(urls)
            for url in urls:
                with self.subTest(method=method, url=url):
                    # Plain Flask post: a valid anonymous token, so only the login check can refuse.
                    response = FlaskClient.open(
                        client, url, method=method, data={"csrf_token": token} if method == "POST" else None)
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response.headers["Location"].startswith("/login"))

    def test_every_post_needs_a_valid_token(self):
        client = self.client()
        other_token = token_from(self.anonymous().get("/login"))
        urls = [*self.urls("POST"), "/login", "/register", "/invite"]
        for data in ({}, {"csrf_token": "forged"}, {"csrf_token": other_token}):
            for url in urls:
                with self.subTest(url=url, data=data):
                    response = FlaskClient.open(client, url, method="POST", data=data)
                    self.assertEqual(response.status_code, 400)
        self.assertTrue(self.signed_in(client), "a forged logout must not sign the user out")

    def test_signed_in_pages_are_not_cached(self):
        self.assertEqual(self.client().get("/profile").headers["Cache-Control"], "no-store")


class ProfileTests(AuthCase):
    def change_password(self, client, current=PASSWORD, new="a brand new password", confirm=None):
        return client.post("/profile/password", data={
            "current_password": current, "new_password": new, "confirm_password": confirm or new})

    def test_name_change_ignores_protected_fields(self):
        client = self.client()
        before = self.user()
        client.post("/profile", data={"name": "Renamed", "email": EMAIL, "is_active": "0", "id": "99",
                                      "session_version": "50", "password_hash": "x"})
        after = self.user()
        self.assertEqual(after["name"], "Renamed")
        for field in ("id", "is_active", "session_version", "password_hash"):
            self.assertEqual(after[field], before[field])

    def test_email_change_needs_password_and_ends_other_sessions(self):
        client = self.client()
        copy = self.copy_of(client)
        data = {"name": "Tester", "email": "new@example.com"}
        self.assertEqual(client.post("/profile", data=data).status_code, 401)
        self.assertIsNotNone(self.user())
        self.assertEqual(client.post("/profile", data={**data, "current_password": PASSWORD}).status_code, 302)
        self.assertIsNotNone(self.user("new@example.com"))
        self.assertTrue(self.signed_in(client))
        self.assertFalse(self.signed_in(copy))

    def test_cannot_take_another_email(self):
        signed_in_client(self.app, "other@example.com")
        response = self.client().post("/profile", data={
            "name": "Tester", "email": "other@example.com", "current_password": PASSWORD})
        self.assertIn(b"That email cannot be used", response.data)
        self.assertIsNotNone(self.user())

    def test_password_change(self):
        client = self.client()
        copy = self.copy_of(client)
        self.assertEqual(self.change_password(client, current="wrong password!").status_code, 401)
        self.change_password(client, confirm="does not match!")
        self.assertTrue(self.signed_in(copy))
        self.assertEqual(self.change_password(client).status_code, 302)
        self.assertTrue(self.signed_in(client))
        self.assertFalse(self.signed_in(copy))
        self.assertEqual(self.login(self.anonymous()).status_code, 401)
        self.assertEqual(self.login(self.anonymous(), password="a brand new password").status_code, 302)


class RateLimitTests(AuthCase):
    def test_login_blocks_after_five_failures(self):
        self.client()
        client = self.anonymous()
        for _ in range(5):
            self.assertEqual(self.login(client, password="wrong password!").status_code, 401)
        self.assertEqual(self.login(client).status_code, 429)

    def test_successful_logins_do_not_count(self):
        self.client()
        for _ in range(8):
            self.assertEqual(self.login(self.anonymous()).status_code, 302)

    def test_one_address_cannot_try_many_emails(self):
        client = self.anonymous()
        codes = [self.login(client, f"user{n}@example.com").status_code for n in range(31)]
        self.assertEqual(codes, [401] * 30 + [429])

    def test_current_password_guesses_are_shared_across_forms(self):
        client = self.client()
        for _ in range(3):
            client.post("/profile/password", data={"current_password": "wrong password!"})
        for _ in range(2):
            client.post("/profile", data={"name": "T", "email": "new@example.com", "current_password": "no"})
        response = client.post("/profile/password", data={"current_password": PASSWORD})
        self.assertEqual(response.status_code, 429)

    def test_registration_is_limited(self):
        client = self.anonymous()
        codes = [client.post("/register", data={}).status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)


class ProductionConfigTests(unittest.TestCase):
    def test_production_needs_a_secret_and_secure_cookies(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"DATABASE": str(Path(directory) / "p.sqlite")}
            with patch.dict(os.environ, {"SPLITSNAP_ENV": "production", "SPLITSNAP_SECRET_KEY": ""}):
                with self.assertRaisesRegex(RuntimeError, "SPLITSNAP_SECRET_KEY"):
                    create_app(config)
            with patch.dict(os.environ, {"SPLITSNAP_ENV": "production", "SPLITSNAP_SECRET_KEY": "k" * 64}):
                self.assertTrue(create_app(config).config["SESSION_COOKIE_SECURE"])


if __name__ == "__main__":
    unittest.main()
