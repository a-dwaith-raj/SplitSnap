# SplitSnap

**Split expenses. Settle smarter. Stay friends.**

SplitSnap is a local portfolio demo for friends and roommates who share costs.
It brings expenses, individual balances and suggested repayments into one
workspace. The project demonstrates a small Flask application with a
transactional SQLite ledger and a responsive, server-rendered interface.

## Screenshots

![Weekend Trip dashboard](docs/screenshots/dashboard.jpg)

[Home](docs/screenshots/home.jpg) · [Mobile dashboard](docs/screenshots/mobile-dashboard.jpg) · [Payment confirmation](docs/screenshots/payment.jpg)

The screenshots show the fictional Weekend Trip workspace.

## Features

- Create groups and manage financial participants.
- Record, inspect, edit and delete expenses.
- Split expenses equally or assign custom amounts.
- Review payment-adjusted balances and deterministic settlement suggestions.
- Explicitly record full or partial payments and view payment history.
- Preserve historical participants and reject stale expense edits.
- Load a repeatable fictional demo workspace.

## Technology

Python, Flask, SQLite, Jinja2, HTML, CSS, vanilla JavaScript and Python unittest.
Flask is the only direct dependency.

## Architecture

| Component | Responsibility |
| --- | --- |
| `app.py`, `splitsnap/__init__.py` | Local entry point and application factory |
| `splitsnap/routes.py` | Request handling, forms and rendering |
| `splitsnap/db.py`, `schema.sql` | SQLite connections and initial schema |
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

Python 3.12 was used for Windows verification. From the project directory:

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

Open http://127.0.0.1:5000. Stop the server with Ctrl+C. The Unix commands follow
the same Python entry points and have not been verified on those operating systems.

The app initializes `instance/portfolio-demo.sqlite` on first startup.
Seeding is optional and explicit. Repeating the seed command leaves an existing
Weekend Trip group unchanged. Without a seed, the home page starts empty.

### Existing databases

Stop the app before migrating an older database. Choose a backup path that does
not already exist.

~~~powershell
.\.venv\Scripts\python.exe -m splitsnap.migrate --database instance/portfolio-demo.sqlite --backup instance/portfolio-before-identity.sqlite
~~~

For a separate older `instance/splitsnap.sqlite`, substitute that database path
and a new backup path. The migration preserves existing IDs, shares and payments,
adds missing payment metadata and expense identities, and checks references.
Keep the backup. The app does not automatically migrate existing databases.

## Demo walkthrough

1. Run the seed command and start the app.
2. Open **Weekend Trip** to inspect expenditure and balances.
3. Choose **Add expense** and select participants and a split method.
4. Open an expense to edit it or confirm its permanent deletion.
5. Choose **Confirm a payment**, select a suggested transfer and record an
   amount already paid. No money is transferred by the application.
6. Review **Confirmed payments** and the updated settlement suggestions.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

On macOS or Linux, use `.venv/bin/python -m unittest discover -s tests -v`.
Tests use temporary databases and cover financial calculations, workflows,
migration preservation, stale forms, rollback and concurrent ledger reads.

## Limitations

This is a local portfolio demo using fictional data. It has no authentication,
private account isolation, group invitations or production multi-user
authorization. Anyone using the running app can view and change its data.
Expense deletion is permanent. Revision counters detect conflicts and do not
provide a complete historical revision log. There are no online payments,
synchronization or multiple currencies. Do not expose the development server.

## Future improvements

Possible future work includes an expense revision log and additional
accessibility testing. A multi-user version would require a separately designed
and reviewed account and access model.

## License

No open-source license has been selected. No license grant is implied.
