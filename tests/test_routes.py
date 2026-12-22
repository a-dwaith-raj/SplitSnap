import tempfile
import unittest
from pathlib import Path

from helpers import signed_in_client
from splitsnap import create_app


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "test.sqlite")
        self.app = create_app({"TESTING": True, "DATABASE": self.path})
        self.client = signed_in_client(self.app)

    def tearDown(self):
        self.temp.cleanup()

    def test_group_lifecycle(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        response = self.client.post("/groups/new", data={"name": "Roommates"}, follow_redirects=True)
        self.assertIn(b"Roommates", response.data)
        self.client.post("/groups/1/members", data={"name": "A"})
        self.client.post("/groups/1/members", data={"name": "B"})
        response = self.client.post("/groups/1/expenses/new", data={
            "description": "Lunch", "amount": "100.01", "date": "2026-01-01",
            "category": "Food", "payer": "1", "participants": ["1", "2"], "split_type": "equal"
        }, follow_redirects=True)
        self.assertIn(b"Lunch", response.data)
        self.client.post("/groups/1/members/2/remove")
        restarted = signed_in_client(create_app({"TESTING": True, "DATABASE": self.path}))
        page = restarted.get("/groups/1")
        self.assertIn(b"Inactive", page.data)
        self.assertIn(b"Lunch", restarted.get("/groups/1/expenses").data)

    def test_invalid_expense(self):
        self.client.post("/groups/new", data={"name": "Trip"})
        self.client.post("/groups/1/members", data={"name": "A"})
        response = self.client.post("/groups/1/expenses/new", data={
            "description": "Lunch", "amount": "10", "date": "2026-01-01",
            "category": "Food", "payer": "1", "participants": ["1"],
            "split_type": "custom", "share_1": "9"
        }, follow_redirects=True)
        self.assertIn(b"Custom shares must equal", response.data)
        self.assertNotIn(b"Lunch", self.client.get("/groups/1/expenses").data)
