import tempfile
import unittest
from pathlib import Path

from splitsnap import create_app, store


class ExpenseStoreTests(unittest.TestCase):
    def test_edit_and_delete_recalculate_from_records(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app({"DATABASE": str(Path(directory) / "test.sqlite")})
            with app.app_context():
                group = store.create_group("Trip", "")
                store.add_member(group, "A")
                store.add_member(group, "B")
                a, b = [m["id"] for m in store.members(group)]
                store.save_expense(group, a, "Lunch", 100, "2026-01-01", "Food", "equal", {a: 50, b: 50})
                expense_id = store.expenses(group)[0]["id"]
                store.update_expense(group, expense_id, b, "Dinner", 200, "2026-01-01",
                                     "Food", "custom", {a: 75, b: 125}, **store.expense_reference(group, expense_id))
                expense = store.expenses(group)[0]
                self.assertEqual(expense["payer_id"], b)
                self.assertEqual(expense["shares"], {a: 75, b: 125})
                with self.assertRaises(ValueError):
                    store.update_expense(group, expense_id, a, "Invalid", 200, "2026-01-01",
                                         "Food", "custom", {a: 100}, **store.expense_reference(group, expense_id))
                self.assertEqual(store.expenses(group)[0]["description"], "Dinner")
                store.delete_expense(group, expense_id, **store.expense_reference(group, expense_id))
                self.assertEqual(store.expenses(group), [])
