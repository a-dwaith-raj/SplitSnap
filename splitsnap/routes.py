from datetime import date
from uuid import UUID, uuid4

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import accounts, finance, store
from .access import admin_required
from .expense_rules import CATEGORIES

bp = Blueprint("main", __name__)


def require_group(group_id):
    group = store.group(group_id)
    if group is None:
        abort(404)
    return group


def label(value, title, limit=120):
    value = value.strip()
    if not value or len(value) > limit:
        raise ValueError(f"{title} is required and must be at most {limit} characters.")
    return value


@bp.app_template_filter("money")
def money(value):
    return finance.format_money(value)


@bp.get("/")
def index():
    return render_template("index.html", groups=store.groups_for(g.user["id"]))


@bp.route("/groups/new", methods=["GET", "POST"])
def new_group():
    if request.method == "POST":
        try:
            name = label(request.form.get("name", ""), "Group name", 80)
            description = request.form.get("description", "").strip()
            if len(description) > 500:
                raise ValueError("Description must be at most 500 characters.")
            group_id = store.create_group(name, description, owner=g.user)
            flash("Group created.")
            return redirect(url_for("main.group", group_id=group_id))
        except ValueError as error:
            flash(str(error), "error")
    return render_template("create_group.html")


@bp.get("/groups/<int:group_id>")
def group(group_id):
    snapshot = store.dashboard(group_id)
    if snapshot is None:
        abort(404)
    item, members, expenses, payments, balances, suggestions = snapshot
    return render_template("group.html", group=item, members=members, balances=balances,
                           names={m["id"]: m["name"] for m in members}, recent=expenses[:5],
                           suggestions=suggestions, payments=payments[-5:], can_pay=bool(payable(suggestions)),
                           linked={m["financial_member_id"] for m in accounts.memberships(group_id)
                                   if m["status"] == "active"},
                           total=sum(e["amount_paise"] for e in expenses))


def payable(suggestions):
    """Transfers the signed-in account may record: any for admins, otherwise their own."""
    if g.membership["role"] == "admin":
        return suggestions
    mine = g.membership["financial_member_id"]
    return [s for s in suggestions if mine in (s["from"], s["to"])]


@bp.post("/groups/<int:group_id>/members")
@admin_required
def add_member(group_id):
    require_group(group_id)
    try:
        name = label(request.form.get("name", ""), "Member name", 80)
        if any(m["is_active"] and m["name"].casefold() == name.casefold() for m in store.members(group_id)):
            raise ValueError("An active member already uses that name.")
        store.add_member(group_id, name)
        flash("Member added.")
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("main.group", group_id=group_id))


@bp.post("/groups/<int:group_id>/members/<int:member_id>/remove")
@admin_required
def remove_member(group_id, member_id):
    require_group(group_id)
    linked = next((m for m in accounts.memberships(group_id)
                   if m["financial_member_id"] == member_id and m["status"] == "active"), None)
    if linked:
        # Deactivating a participant with an account also removes their access.
        return remove_access(group_id, linked["id"])
    if not store.deactivate_member(group_id, member_id):
        abort(404)
    flash("Member deactivated. Financial history is preserved.")
    return redirect(url_for("main.group", group_id=group_id))


@bp.route("/groups/<int:group_id>/expenses/new", methods=["GET", "POST"])
def new_expense(group_id):
    item = require_group(group_id)
    members = [m for m in store.members(group_id) if m["is_active"]]
    active = {m["id"] for m in members}
    if request.method == "POST":
        try:
            store.save_expense(group_id, *expense_form_data(active))
            flash("Expense recorded.")
            return redirect(url_for("main.group", group_id=group_id))
        except ValueError as error:
            flash(str(error), "error")
    return render_template("add_expense.html", group=item, members=members, categories=CATEGORIES, today=date.today().isoformat())


def expense_form_data(active):
    description = label(request.form.get("description", ""), "Description")
    amount = finance.parse_money(request.form.get("amount", ""))
    expense_date = request.form.get("date", "")
    try:
        if date.fromisoformat(expense_date).isoformat() != expense_date:
            raise ValueError
    except ValueError:
        raise ValueError("Enter a valid date.") from None
    category = request.form.get("category")
    if category not in CATEGORIES:
        raise ValueError("Choose a valid category.")
    try:
        payer = int(request.form.get("payer", ""))
        participants = [int(v) for v in request.form.getlist("participants")]
    except ValueError:
        raise ValueError("Choose valid members.") from None
    if payer not in active or not participants or not set(participants) <= active or len(set(participants)) != len(participants):
        raise ValueError("Choose an active payer and distinct active participants.")
    split_type = request.form.get("split_type")
    if split_type == "equal":
        shares = finance.equal_split(amount, participants)
    elif split_type == "custom":
        shares = finance.custom_split(amount, {
            m: finance.parse_money(request.form.get(f"share_{m}", "")) for m in participants})
    else:
        raise ValueError("Choose a split type.")
    return payer, description, amount, expense_date, category, split_type, shares


def require_expense(group_id, expense_id):
    require_group(group_id)
    item = store.expense(group_id, expense_id)
    if item is None:
        abort(404)
    return item


def amount_input(paise):
    return f"{paise // 100}.{paise % 100:02d}"


@bp.get("/groups/<int:group_id>/expenses/<int:expense_id>")
def expense_detail(group_id, expense_id):
    item = require_expense(group_id, expense_id)
    return render_template("expense_detail.html", group=store.group(group_id), expense=item,
                           names={m["id"]: m["name"] for m in store.members(group_id)})


@bp.route("/groups/<int:group_id>/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_expense(group_id, expense_id):
    item = require_expense(group_id, expense_id)
    members = []
    for member in store.members(group_id):
        member_id = member["id"]
        can_pay = bool(member["is_active"] or member_id == item["payer_id"])
        can_participate = bool(member["is_active"] or member_id in item["shares"])
        if can_pay or can_participate:
            members.append({**dict(member), "can_pay": can_pay, "can_participate": can_participate})
    if request.method == "POST":
        try:
            store.update_expense(group_id, expense_id, *expense_form_data({m["id"] for m in members}),
                                 expected_uuid=request.form.get("expense_uuid", ""),
                                 expected_revision=request.form.get("revision", ""))
            flash("Expense updated. Balances have been recalculated.")
            return redirect(url_for("main.expense_detail", group_id=group_id, expense_id=expense_id))
        except store.ExpenseConflict as error:
            return render_template("expense_conflict.html", group_id=group_id, message=str(error)), 409
        except LookupError:
            abort(404)
        except ValueError as error:
            flash(str(error), "error")
    initial = {"description": item["description"], "amount": amount_input(item["amount_paise"]),
               "date": item["expense_date"], "category": item["category"], "payer": str(item["payer_id"]),
               "split_type": item["split_type"], "participants": [str(m) for m in item["shares"]],
               "expense_uuid": item["expense_uuid"], "revision": str(item["revision"])}
    initial.update({f"share_{m}": amount_input(v) for m, v in item["shares"].items()})
    identity = item if request.method == "GET" else {
        "expense_uuid": request.form.get("expense_uuid", ""),
        "revision": request.form.get("revision", ""),
    }
    return render_template("add_expense.html", group=store.group(group_id), members=members,
                           categories=CATEGORIES, today=date.today().isoformat(), initial=initial, editing=True,
                           expense_identity=identity)


@bp.route("/groups/<int:group_id>/expenses/<int:expense_id>/delete", methods=["GET", "POST"])
@admin_required
def delete_expense(group_id, expense_id):
    item = require_expense(group_id, expense_id)
    if request.method == "POST":
        try:
            store.delete_expense(group_id, expense_id, expected_uuid=request.form.get("expense_uuid", ""),
                                 expected_revision=request.form.get("revision", ""))
        except store.ExpenseConflict as error:
            return render_template("expense_conflict.html", group_id=group_id, message=str(error)), 409
        except LookupError:
            abort(404)
        flash("Expense deleted. Confirmed payments were kept.")
        return redirect(url_for("main.group", group_id=group_id))
    return render_template("delete_expense.html", group=store.group(group_id), expense=item)


@bp.route("/groups/<int:group_id>/payments/new", methods=["GET", "POST"])
def new_payment(group_id):
    item = require_group(group_id)
    balances, suggestions = store.ledger(group_id)
    reference = str(uuid4())
    if request.method == "POST":
        reference = request.form.get("reference", "")
        try:
            if request.form.get("confirmed") != "yes":
                raise ValueError("Confirm that the payment has already happened.")
            try:
                UUID(reference)
            except ValueError:
                raise ValueError("Invalid confirmation reference. Open a new payment form.") from None
            try:
                sender, receiver = (int(v) for v in request.form.get("transfer", "").split(":"))
            except ValueError:
                raise ValueError("Choose a valid suggested transfer.") from None
            if not payable([{"from": sender, "to": receiver}]):
                abort(403)
            store.record_payment(group_id, sender, receiver, finance.parse_payment_money(request.form.get("amount", "")),
                                 reference, request.form.get("date", ""), request.form.get("note", ""))
            flash("Payment confirmed and balances updated.")
            return redirect(url_for("main.payment_history", group_id=group_id))
        except ValueError as error:
            flash(str(error), "error")
    return render_template("add_payment.html", group=item, suggestions=payable(suggestions), reference=reference,
                           names={m["id"]: m["name"] for m in store.members(group_id)},
                           today=date.today().isoformat(), amount_input=amount_input)


@bp.get("/groups/<int:group_id>/payments")
def payment_history(group_id):
    return render_template("payments.html", group=require_group(group_id), payments=store.confirmed_payments(group_id),
                           names={m["id"]: m["name"] for m in store.members(group_id)})


@bp.get("/groups/<int:group_id>/expenses")
def history(group_id):
    item = require_group(group_id)
    return render_template("history.html", group=item, expenses=store.expenses(group_id),
                           names={m["id"]: m["name"] for m in store.members(group_id)})


@bp.get("/groups/<int:group_id>/access")
@admin_required
def group_access(group_id):
    return render_template("members.html", group=require_group(group_id), people=accounts.memberships(group_id))


def remove_access(group_id, membership_id):
    if membership_id == g.membership["id"]:
        flash("Use Leave group to remove yourself.", "error")
    else:
        try:
            accounts.end_membership(group_id, membership_id, "removed")
            flash("Access removed. Financial history is preserved.")
        except LookupError:
            abort(404)
        except accounts.MembershipError as error:
            flash(str(error), "error")
    return redirect(url_for("main.group_access", group_id=group_id))


@bp.post("/groups/<int:group_id>/access/<int:membership_id>/remove")
@admin_required
def remove_membership(group_id, membership_id):
    return remove_access(group_id, membership_id)


@bp.post("/groups/<int:group_id>/access/<int:membership_id>/restore")
@admin_required
def restore_membership(group_id, membership_id):
    try:
        accounts.restore(group_id, membership_id)
        flash("Access restored.")
    except LookupError:
        abort(404)
    return redirect(url_for("main.group_access", group_id=group_id))


@bp.post("/groups/<int:group_id>/access/<int:membership_id>/role")
@admin_required
def change_role(group_id, membership_id):
    try:
        accounts.set_role(group_id, membership_id, request.form.get("role", ""))
        flash("Role updated.")
    except LookupError:
        abort(404)
    except accounts.MembershipError as error:
        flash(str(error), "error")
        return redirect(url_for("main.group_access", group_id=group_id))
    # An admin who stepped down can no longer open the access page.
    own = membership_id == g.membership["id"] and request.form.get("role") == "member"
    return redirect(url_for("main.group" if own else "main.group_access", group_id=group_id))


@bp.post("/groups/<int:group_id>/leave")
def leave_group(group_id):
    try:
        accounts.end_membership(group_id, g.membership["id"], "left")
    except accounts.MembershipError as error:
        flash(str(error), "error")
        return redirect(url_for("main.group", group_id=group_id))
    flash("You left the group. Its financial history is preserved.")
    return redirect(url_for("main.index"))
