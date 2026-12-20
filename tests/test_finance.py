import unittest

from splitsnap.finance import parse_money, equal_split, custom_split, calculate_balances, settlements


class FinanceTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(parse_money("12.09"), 1209)
        for value in ("0", "-2", "1.001", "NaN", ""):
            with self.assertRaises(ValueError):
                parse_money(value)

    def test_equal(self):
        self.assertEqual(equal_split(10000, [3, 1, 2]), {1: 3334, 2: 3333, 3: 3333})
        with self.assertRaises(ValueError):
            equal_split(1, [1, 2])

    def test_custom(self):
        self.assertEqual(custom_split(100, {1: 30, 2: 70}), {1: 30, 2: 70})
        for shares in ({1: 99}, {1: 100, 2: 0}):
            with self.assertRaises(ValueError):
                custom_split(100, shares)

    def test_balances(self):
        result = calculate_balances([1, 2, 3], [
            {"payer_id": 1, "amount_paise": 100, "shares": {1: 50, 2: 50}},
            {"payer_id": 2, "amount_paise": 80, "shares": {2: 40, 3: 40}}])
        self.assertEqual([result[i]["net"] for i in (1, 2, 3)], [50, -10, -40])

    def test_settlements(self):
        balances = {1: 70, 2: 30, 3: -60, 4: -40, 5: 0}
        remaining = balances.copy()
        for payment in settlements(balances):
            remaining[payment["from"]] += payment["amount"]
            remaining[payment["to"]] -= payment["amount"]
        self.assertTrue(all(v == 0 for v in remaining.values()))
        self.assertEqual(settlements({1: 0}), [])
        with self.assertRaises(ValueError):
            settlements({1: 1})
