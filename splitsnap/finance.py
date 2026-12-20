from decimal import Decimal
import re


def parse_money(value):
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Enter a positive amount with up to two decimal places.")
    paise = int(Decimal(value) * 100)
    if paise <= 0:
        raise ValueError("Amount must be positive.")
    return paise


def parse_payment_money(value):
    """Accept aggregate settlements up to SQLite's signed integer limit."""
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,17}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Enter a positive payment with up to two decimal places.")
    paise = int(Decimal(value) * 100)
    if not 0 < paise <= 2**63 - 1:
        raise ValueError("Payment amount is outside the supported range.")
    return paise


def format_money(paise):
    sign = "−" if paise < 0 else ""
    rupees, remainder = divmod(abs(paise), 100)
    return f"{sign}₹{rupees:,}.{remainder:02d}"


def equal_split(amount, members):
    ids = sorted(members)
    if type(amount) is not int or amount <= 0 or not ids or len(set(ids)) != len(ids):
        raise ValueError("Choose distinct participants and a positive amount.")
    base, extra = divmod(amount, len(ids))
    if base == 0:
        raise ValueError("Amount is too small for the selected participants.")
    return {member: base + (index < extra) for index, member in enumerate(ids)}


def custom_split(amount, shares):
    if type(amount) is not int or amount <= 0 or not shares or any(type(value) is not int or value <= 0 for value in shares.values()):
        raise ValueError("Every share must be positive.")
    if sum(shares.values()) != amount:
        raise ValueError("Custom shares must equal the expense total.")
    return shares


def calculate_balances(member_ids, expenses):
    balances = {member: {"paid": 0, "assigned": 0, "net": 0} for member in member_ids}
    for expense in expenses:
        custom_split(expense["amount_paise"], expense["shares"])
        if expense["payer_id"] not in balances or not set(expense["shares"]) <= balances.keys():
            raise ValueError("Expense members must belong to the group.")
        balances[expense["payer_id"]]["paid"] += expense["amount_paise"]
        for member, share in expense["shares"].items():
            balances[member]["assigned"] += share
    for balance in balances.values():
        balance["net"] = balance["paid"] - balance["assigned"]
    if sum(b["net"] for b in balances.values()) != 0:
        raise ValueError("Expense records do not balance.")
    return balances


def settlements(balances):
    if sum(balances.values()) != 0:
        raise ValueError("Balances must sum to zero.")
    creditors = sorted(([member, net] for member, net in balances.items() if net > 0), key=lambda x: (-x[1], x[0]))
    debtors = sorted(([member, -net] for member, net in balances.items() if net < 0), key=lambda x: (-x[1], x[0]))
    result = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        debtor, owed = debtors[i]
        creditor, due = creditors[j]
        amount = min(owed, due)
        result.append({"from": debtor, "to": creditor, "amount": amount})
        debtors[i][1] -= amount
        creditors[j][1] -= amount
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return result
