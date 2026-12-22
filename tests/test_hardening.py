import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import PASSWORD, signed_in_client, token_from
from splitsnap import create_app


class HardeningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = str(Path(temp.name) / "h.sqlite")
        self.app = create_app({"TESTING": True, "DATABASE": self.database})

    def test_oversized_requests_are_refused(self):
        client = self.app.test_client()
        token = token_from(client.get("/login"))
        response = client.post("/login", data={"csrf_token": token, "email": "x" * 100_000})
        self.assertEqual(response.status_code, 413)

    def test_security_headers(self):
        headers = self.app.test_client().get("/login").headers
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Strict-Transport-Security", headers)

    def test_production_adds_hsts_and_checks_the_host(self):
        environment = {"SPLITSNAP_ENV": "production", "SPLITSNAP_SECRET_KEY": "k" * 64,
                       "SPLITSNAP_TRUSTED_HOSTS": "split.example, www.split.example"}
        with patch.dict(os.environ, environment):
            client = create_app({"DATABASE": self.database}).test_client()
        response = client.get("https://split.example/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn("max-age", response.headers["Strict-Transport-Security"])
        self.assertEqual(client.get("https://evil.example/login").status_code, 400)

    def test_email_probing_through_the_profile_is_limited(self):
        signed_in_client(self.app, "taken@example.com")
        client = signed_in_client(self.app)
        data = {"name": "Tester", "email": "taken@example.com", "current_password": PASSWORD}
        codes = [client.post("/profile", data=data).status_code for _ in range(21)]
        self.assertEqual(codes, [200] * 20 + [429])


if __name__ == "__main__":
    unittest.main()
