# Integration notes

See [README.md](README.md) for setup, configuration, demo accounts, database
upgrades, legacy group onboarding, tests, production requirements and limitations.

## Data model

Accounts and financial participants are separate. `group_memberships` links one
account to one participant (`members`) in a group, with a role (`admin`,
`member`) and a status (`active`, `left`, `removed`). That link is permanent, so
history never passes to another account. Leaving or removal deactivates the
participant and deletes nothing.

## Schema versions

`001_payment_metadata`, `002_expense_identity` and `003_auth_groups`. A new
database is created complete with all three recorded. `schema.sql` stays the
version 1 baseline; version 3 tables are in `auth_schema.py`. Startup never
migrates: it refuses an outdated or unknown database.

## Authentication

- Werkzeug password hashes; passwords of 12 to 128 characters.
- A signed cookie holds the user ID, `session_version` and sign-in time. All are
  checked on every request, with a 12-hour limit.
- Sign-out, password change, email change and deactivation raise
  `session_version`, which invalidates earlier cookies.
- Flask-WTF checks a CSRF token on every POST. Failed sign-ins are rate limited.

## Authorization

Every endpoint needs sign-in unless listed in `auth.PUBLIC_ENDPOINTS`. Every URL
with a `group_id` needs an active membership, and others get 404. Admin routes
use `@admin_required` and give members 403. A new group route is protected by
default, and `tests/test_authorization.py` fails until you classify it.

| Action | Member | Admin |
| --- | --- | --- |
| View group, expenses, balances, payments | Yes | Yes |
| Add an expense | Yes | Yes |
| Edit or delete an expense | No | Yes |
| Record a payment | As sender or receiver | Any |
| Manage participants, access and invitations | No | Yes |
| Leave | Yes | If another admin remains |

## Invitations

1. An admin creates a link (default 7 days and 10 joins). Only a SHA-256 hash of
   the token is stored, and the link is shown once.
2. The token follows `#`, so browsers do not send it in the URL. JavaScript posts
   it with CSRF; the page also accepts a pasted link.
3. The session keeps the invitation ID through sign-in or registration.
4. The visitor must choose **Join**. One write transaction checks the
   invitation, adds the membership and counts the use.

A link can reserve one participant who has never had an account; it then works
once. Invitations are revoked when their creator stops being an admin. Existing
members consume no use. People who left can rejoin as the same participant;
removed people need an admin to restore them.

## Unchanged from version 1

Accounting, split and payment rules. Expense forms carry an identity and
revision, and stale writes are rejected. The dashboard is read in one SQLite
snapshot.
