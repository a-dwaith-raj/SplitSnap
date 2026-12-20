import unittest

from splitsnap.payments import apply_payments, validate_suggestion


class PaymentAccountingTests(unittest.TestCase):
    def test_recorded_transfer_clears_balances(self):
        balances = {1: 5000, 2: -5000}
        result = apply_payments(balances, [
            {"sender_id": 2, "receiver_id": 1, "amount_paise": 5000}
        ])
        self.assertEqual(result, {1: 0, 2: 0})
        self.assertEqual(balances, {1: 5000, 2: -5000})

    def test_later_expenses_do_not_invalidate_history(self):
        result = apply_payments({1: 100, 2: -100}, [
            {"sender_id": 2, "receiver_id": 1, "amount_paise": 200}
        ])
        self.assertEqual(result, {1: -100, 2: 100})

    def test_invalid_payment(self):
        for sender, receiver, amount in [(3, 1, 5), (1, 1, 5), (2, 1, 0), (2, 1, 1.5)]:
            with self.assertRaises(ValueError):
                apply_payments({1: 5, 2: -5}, [
                    {"sender_id": sender, "receiver_id": receiver, "amount_paise": amount}
                ])

    def test_suggestion_must_be_current(self):
        validate_suggestion({1: 50, 2: -50}, 2, 1, 50)
        with self.assertRaises(ValueError):
            validate_suggestion({1: 0, 2: 0}, 2, 1, 50)
