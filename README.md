# SplitSnap

**Split expenses. Settle smarter. Stay friends.**

SplitSnap is a portfolio demo for friends and roommates who share costs.
It brings expenses, individual balances and suggested repayments into one
workspace. The project demonstrates a small Flask application with a
transactional SQLite ledger and a responsive, server-rendered interface.

## Screenshots

![Weekend Trip dashboard](docs/screenshots/dashboard.jpg)

[Home](docs/screenshots/home.jpg) · [Mobile dashboard](docs/screenshots/mobile-dashboard.jpg) · [Payment confirmation](docs/screenshots/payment.jpg)

The screenshots show the fictional Weekend Trip workspace in version 1, before
accounts were added.

## Features

- Register, sign in, and manage your profile and password.
- Keep groups private, with admin and member roles.
- Invite people with expiring, revocable links.
- Create groups and manage financial participants.
- Record, inspect, edit and delete expenses.
- Split expenses equally or assign custom amounts.
- Review payment-adjusted balances and deterministic settlement suggestions.
- Explicitly record full or partial payments and view payment history.
- Preserve historical participants and reject stale expense edits.
- Load a repeatable fictional demo workspace.

## Technology

Python, Flask, SQLite, Jinja2, HTML, CSS, vanilla JavaScript and Python unittest.
Direct dependencies are Flask, Flask-WTF (CSRF protection) and Flask-Limiter.

## Architecture

| Component | Responsibility |
| --- | --- |
| `app.py`, `splitsnap/__init__.py` | Local entry point and application factory |
| `splitsnap/routes.py` | Group, expense and payment requests |
| `splitsnap/auth.py`, `accounts.py` | Sign-in, sessions, accounts and memberships |
| `splitsnap/access.py` | Permission checks |
| `splitsnap/invites.py` | Invitation links |
| `splitsnap/cli.py` | Operator commands |
| `splitsnap/db.py`, `schema.sql`, `auth_schema.py` | SQLite connections and schema |
| `splitsnap/store.py` | Persistence, transactions and consistent dashboard reads |
| `splitsnap/finance.py` | Money parsing, splits, balances and settlement suggestions |
| `splitsnap/payments.py` | Payment-adjusted accounting |
| `splitsnap/expense_rules.py` | Expense validation |
| `splitsnap/templates/`, `static/` | Jinja pages, CSS and JavaScript |
| `splitsnap/migrate.py` | Explicit, backed-up schema migration |
| `splitsnap/seed_demo.py` | Explicit fictional demo seeding |
| `tests/` | Isolated automated tests |

## Financial logic

Money is stored as integer paise. Equal splits distribute leftover paise in
member-ID order. Custom shares must be positive and sum exactly to the total.

A member's net balance is contributions minus assigned shares, plus payments
sent, minus payments received. Positive balances are amounts to receive.
Suggestions are calculated from the net balances and do not record payments.
The greedy algorithm clears balances without guaranteeing the fewest transfers.

Payment recording validates the current suggestion in a SQLite write
transaction. Expense changes preserve confirmed payments and can create reverse
obligations. Historical inactive participants remain visible during editing.
UUIDs and revision counters detect stale edit and deletion forms.

## Install and run

Version 1 was verified on Windows with Python 3.12. Version 2 was tested on Linux
with Python 3.12 and has not yet been verified on Windows. If you already have a
version 1 database, migrate it first (see below). From the project directory:

### Windows PowerShell

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m splitsnap.seed_demo
.\.venv\Scripts\python.exe app.py
~~~

### macOS or Linux

~~~bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m splitsnap.seed_demo
.venv/bin/python app.py
~~~

Open http://127.0.0.1:5000. Stop the server with Ctrl+C. The macOS commands have not
been verified.

The app initializes `instance/portfolio-demo.sqlite` on first startup. Without a
seed, create an account to begin.

## Demo accounts (local development only)

The seed creates a Weekend Trip with four fictional accounts:

| Email | Role |
| --- | --- |
| `alex@example.com` | Admin |
| `sam@example.com` | Member |
| `jordan@example.com` | Member |
| `taylor@example.com` | Member |

The password for all four is `splitsnap-demo-only`. It is public, so never seed a
database that other people can reach. The seed refuses to run when
`SPLITSNAP_ENV=production`, runs only when you invoke it, never changes an
existing account, and never links accounts to a group that already exists.

## Configuration

Set these in your shell or host settings. `.env.example` lists them but is not
loaded automatically.

| Variable | Purpose |
| --- | --- |
| `SPLITSNAP_SECRET_KEY` | Signs session cookies. Without it, a temporary key is used and a restart signs everyone out. |
| `SPLITSNAP_ENV` | `production` requires a secret of 32 or more characters, sends HTTPS-only cookies and HSTS. |
| `SPLITSNAP_TRUSTED_HOSTS` | Comma-separated host names the app accepts. Set it in production. |

Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`.

## Upgrading a version 1 database

Version 2 refuses to start on a version 1 database until you migrate it. Stop the
app, then choose a backup path that does not exist yet:

~~~powershell
.\.venv\Scripts\python.exe -m splitsnap.migrate --database instance/portfolio-demo.sqlite --backup instance/portfolio-before-auth.sqlite
~~~

The migration adds three tables inside one transaction. It does not change your
groups, members, expenses, shares or payments. To return to version 1, restore the
backup; anything entered after the migration is lost.

Existing groups have no owner and stay hidden until an admin is assigned. Register
the account first, then run:

~~~powershell
.\.venv\Scripts\python.exe -m flask --app app splitsnap legacy-groups
.\.venv\Scripts\python.exe -m flask --app app splitsnap assign-admin --group-id 1 --email you@example.com --member-id 1
~~~

Use `--new-member` instead of `--member-id` if the admin is not already a
participant. `add-member` takes the same options and adds a normal member.

## Demo walkthrough

1. Seed, start the app and sign in as Alex.
2. Open **Weekend Trip** to inspect expenditure and balances.
3. Add an expense, then open it to edit or delete it.
4. Choose **Confirm a payment** and record an amount already paid. The app does
   not transfer money.
5. Open **Invite people**, create a link, and open it in a private window.
6. Sign in as Sam to see the member view.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

On macOS or Linux, use `.venv/bin/python -m unittest discover -s tests -v`.
Tests use temporary databases and cover financial calculations, workflows,
migration, authentication, permissions, invitations, the demo seed and request
hardening. Unset `SPLITSNAP_ENV` before running them.

## Production requirements

This project has not been deployed or independently reviewed. Sign-in alone does
not make it production-ready. Before exposing it:

- Serve it only over HTTPS, behind a production WSGI server. Do not use `app.py`
  or the Flask development server.
- Set all three environment variables above and keep the secret out of Git.
- Call `create_app()` with a database outside the demo file, and restrict who can
  read the database and its backups.
- Give rate limiting shared storage (`RATELIMIT_STORAGE_URI`), and configure
  proxy headers so limits and invitation links see real addresses and HTTPS.
- Arrange backups, monitoring and dependency updates.
- Never seed it. There is deliberately no web route that creates an admin for an
  existing group; operators use the commands above after verifying ownership.

## Known limitations

- No email verification, password reset or multi-factor authentication.
- Registration and email changes reveal whether an email is already used.
- No screen or command to disable an account or delete a group.
- Rate-limit counts reset on restart and are per process. Simultaneous requests
  can allow a few extra attempts.
- Anyone holding a valid invitation link sees the group name and can join.
- A member can record an expense with any participant as payer. A sender or
  receiver can record a payment without the other person's approval.
- Expense deletion is permanent and there is no revision log.
- No online payments, synchronization or multiple currencies.

## Future improvements

An expense revision log, password reset, account administration and an
accessibility audit.

## License

No open-source license has been selected. No license grant is implied.
