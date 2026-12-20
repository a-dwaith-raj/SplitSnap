"""Accounting for explicitly recorded settlements, independent of Flask."""


def apply_payments(balances, payments):
    """Return balances after recorded transfers, leaving the input unchanged."""
    result = balances.copy()
    if sum(result.values()) != 0:
        raise ValueError("Balances must sum to zero.")
    for payment in payments:
        sender = payment["sender_id"]
        receiver = payment["receiver_id"]
        amount = payment["amount_paise"]
        if sender not in result or receiver not in result or sender == receiver:
            raise ValueError("Payment members must be distinct group members.")
        if type(amount) is not int or amount <= 0:
            raise ValueError("Payment amount must be positive integer paise.")
        # Historical payments remain valid when later expenses change balances.
        result[sender] += amount
        result[receiver] -= amount
    return result


def validate_suggestion(balances, sender, receiver, amount):
    """Allow a full or partial payment of a current greedy suggestion."""
    from .finance import settlements

    if type(amount) is not int or not 0 < amount <= 2**63 - 1:
        raise ValueError("Payment amount must be positive integer paise.")
    if not any(s["from"] == sender and s["to"] == receiver and amount <= s["amount"]
               for s in settlements(balances)):
        raise ValueError("This suggestion is no longer current. Refresh the balances.")


def calculate_ledger(member_ids, expenses, payments):
    """Calculate expense totals, payment-adjusted balances and suggestions."""
    from .finance import calculate_balances, settlements

    balances = calculate_balances(member_ids, expenses)
    adjusted = apply_payments({member: b["net"] for member, b in balances.items()}, payments)
    for member, net in adjusted.items():
        balances[member]["net"] = net
    return balances, settlements(adjusted)
