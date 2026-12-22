# SplitSnap v2 — Independent Release Verification & Test Report

**Verification Date:** 2026-12-22\
**Verifier Role:** Independent Senior QA Engineer & Software Release Verifier\
**Target Repository:** `https://github.com/a-dwaith-raj/SplitSnap`\
**Local Workspace:** `C:\adraj\pvt projects\splitsnap`\
**Published Baseline:** `d646aff` (`main` / `origin/main` unchanged)\
**Final Release Status:** **APPROVED WITH LIMITATIONS**

> **Sensitive-data note:** No passwords, secret keys, raw invitation tokens, session cookies, or personal data from local databases are included in this report. Public demo credentials referenced by the codebase are described generically without printing the literal password value.

---

## 1. Executive Summary

SplitSnap v2 was independently verified on Windows (`Python 3.12.1`) against the uncommitted working tree on top of published baseline commit `d646aff`. Verification covered repository and environment inspection, full automated test execution, static and functional code review, isolated database migration checks on temporary copies of legacy databases, defensive security checks, documentation review, and browser-based UI/responsive testing on an isolated temporary database.

- **Automated testing:** `131` of `131` tests passed in `49.304s` (`0` failed, `0` errors, `0` skipped).
- **Migrations & data integrity:** Fresh install, v1→v2 upgrade, backup creation, idempotent re-runs, foreign-key integrity, zero-sum balances, integer-paise precision, and startup refusal on unmigrated v1 databases all passed on isolated temporary copies.
- **Security & authorization:** Fail-closed auth middleware, active-membership checks (404 on private/non-member/missing groups), `@admin_required` (403 for members), CSRF protection on every POST, session invalidation via `session_version`, SHA-256 hashed invitation tokens, rate limiting, security headers, trusted hosts, and SQL parameterization were verified.
- **UI & browser verification:** Exercised core admin, member, registration, expense, payment, invitation, and keyboard/accessibility flows across `360px`, `390px`, `768px`, `1024px`, and `1366px` on an isolated QA server (`http://127.0.0.1:5055`) with zero horizontal overflow, zero console errors, and zero unexpected HTTP ≥ 400 responses.
- **Release decision:** **APPROVED WITH LIMITATIONS**. No release-blocking defects were found. Before Codex commits and publishes v2, it **must** exclude/remove the six untracked `milestone*.patch` files from staging and should consider updating the outdated Windows-verification note in `README.md`.

No application source files were modified during this verification, and no Git commits, pushes, or remote changes were performed.

---

## 2. Exact Commit and Working-Tree State Tested

- **Branch:** `main` tracking `origin/main` (`https://github.com/a-dwaith-raj/SplitSnap.git`)
- **HEAD commit:** `d646aff` (`Initial release of SplitSnap local portfolio demo`)
- **`origin/main` commit:** `d646aff` (published baseline untouched)
- **Diff stat (tracked modified files):** `23 files changed, 546 insertions(+), 107 deletions(-)`
- **Whitespace check (`git diff --check`):** Passed (`exit code 0`)

### Modified tracked files (23)
- Docs/config: `INTEGRATION.md`, `README.md`, `requirements.txt`
- App code: `splitsnap/__init__.py`, `splitsnap/db.py`, `splitsnap/migrate.py`, `splitsnap/routes.py`, `splitsnap/seed_demo.py`, `splitsnap/store.py`
- Static assets: `splitsnap/static/app.js`, `splitsnap/static/style.css`
- Templates: `add_expense.html`, `add_payment.html`, `base.html`, `create_group.html`, `delete_expense.html`, `expense_detail.html`, `group.html`, `index.html`
- Tests: `tests/test_demo_workflows.py`, `tests/test_ledger.py`, `tests/test_reliability.py`, `tests/test_routes.py`

### Untracked files present before verification (26)
- Config example: `.env.example` (properly un-ignored by `!.env.example` in `.gitignore`)
- App modules: `splitsnap/access.py`, `splitsnap/accounts.py`, `splitsnap/auth.py`, `splitsnap/auth_schema.py`, `splitsnap/cli.py`, `splitsnap/invites.py`
- Templates: `error.html`, `invitations.html`, `invite.html`, `login.html`, `members.html`, `profile.html`, `register.html`
- Tests: `tests/helpers.py`, `tests/test_auth.py`, `tests/test_authorization.py`, `tests/test_hardening.py`, `tests/test_invitations.py`, `tests/test_migration_v2.py`, `tests/test_seed.py`
- **Release-hygiene finding:** `milestone1.patch`, `milestone2.patch`, `milestone3.patch`, `milestone4.patch`, `milestone5.patch`, `milestone6.patch` (untracked and **not** ignored by `.gitignore`)

### Ignored local artifacts verified via `git check-ignore`
- `instance/` is ignored (verified on `instance/portfolio-demo.sqlite` and `instance/portfolio-before-auth.sqlite`).
- `.venv/` and `.env` / `.env.*` (except `!.env.example`) are ignored.
- This report adds only `docs/release-verification-v2.md`.

---

## 3. Environment Details

- **Operating System:** Windows (PowerShell 5.1)
- **Virtual environment:** `.\.venv\Scripts\python.exe`
- **Python version:** `Python 3.12.1`
- **Dependency consistency (`pip check`):** `No broken requirements found.`
- **Direct dependencies (`requirements.txt`):**
  - `Flask>=3.1,<4` (installed: `3.1.3`)
  - `Flask-WTF>=1.3,<2` (installed: `1.3.0`)
  - `Flask-Limiter>=4.1,<5` (installed: `4.1.1`)
- **Installed transitive dependencies:** `blinker 1.9.0`, `click 8.5.1`, `Deprecated 3.0.1`, `itsdangerous 2.2.0`, `Jinja2 3.1.6`, `limits 5.8.0`, `MarkupSafe 3.0.4`, `ordered-set 4.1.0`, `packaging 26.4`, `pip 23.2.1`, `typing_extensions 4.16.0`, `Werkzeug 3.1.9`, `wrapt 2.5.2`, `WTForms 3.3.2`
- **Entry points verified:** `app.py` (uses `instance/portfolio-demo.sqlite`), `splitsnap:create_app`, `splitsnap.migrate`, `splitsnap.seed_demo`, Flask CLI group `splitsnap` (`legacy-groups`, `assign-admin`, `add-member`).

---

## 4. Automated Test Results

**Command executed:**
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

| Metric | Value |
| --- | --- |
| Total tests discovered & run | `131` |
| Passed | `131` |
| Failed | `0` |
| Errors | `0` |
| Skipped | `0` |
| Unittest execution time | `49.304s` (`50.82s` wall time) |
| Exit code | `0` (`OK`) |

All `14` test modules were discovered and executed (`test_auth.py`, `test_authorization.py`, `test_demo_workflows.py`, `test_expense_store.py`, `test_finance.py`, `test_hardening.py`, `test_invitations.py`, `test_ledger.py`, `test_migration.py`, `test_migration_v2.py`, `test_payments.py`, `test_reliability.py`, `test_routes.py`, `test_seed.py`).

### Coverage & Test Quality Observations
- Tests use real CSRF tokens via `tests/helpers.py` (`CsrfClient`); CSRF protection is **not** disabled in tests.
- Route-completeness meta-tests exist in `test_auth.py` (`test_every_private_route_refuses_anonymous_users`, `test_every_post_needs_a_valid_token`) and `test_authorization.py` (`test_every_group_route_is_classified`), preventing accidental unprotected routes.
- Concurrency and rollback are explicitly tested using `ThreadPoolExecutor` and fault injection in `test_invitations.py`, `test_ledger.py`, and `test_migration_v2.py`.
- Minor uncovered/weak areas (non-blocking):
  - No explicit test asserting `current_password` truncation/behavior with oversized password inputs on `/profile` and `/profile/password` (manually probed at `5000` chars → `HTTP 401`).
  - No automated test verifying the `Referrer-Policy` or `X-Frame-Options` headers individually (manually verified: `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`).
  - No automated test checking the demo banner text when `SPLITSNAP_ENV=production`.
  - No automated frontend/JS unit test (covered manually via browser QA).

---

## 5. Functional and Integration Test Results

Results below combine code inspection, automated test verification, isolated script checks, and browser QA.

### Authentication — **PASS**
- Registration normalizes email (`strip().casefold()`), validates name (`1–80`), email format/length (`<=254`), password length (`12–128`), and confirmation match.
- Duplicate emails rejected with generic message (`"That email cannot be used."`).
- Login uses constant-time dummy hash check when email is unknown and returns identical `401` responses for unknown email vs wrong password.
- Passwords hashed with Werkzeug `generate_password_hash` / `check_password_hash`; hashes never rendered in HTML.
- Sessions store `user_id`, `session_version`, and `signed_in_at`; cleared and replaced on sign-in (preserving only `pending_invite`). Hard 12-hour lifetime enforced server-side.
- `session_version` increments on logout, password change, email change, and account deactivation, immediately invalidating copied/other-device cookies.
- Profile updates allow only `name` and `email` (extra/protected fields ignored); email changes require current password.
- CSRF enforced globally via `Flask-WTF` `CSRFProtect` on all POST routes.
- Rate limits verified via `Flask-Limiter`: login (`5/15min` per IP+email, `30/15min` per IP on `401`s), registration (`10/hour`), profile updates (`20/hour`), shared current-password budget (`5/15min` across `/profile` and `/profile/password`), invitation lookups (`20/15min` on `400`s).

### Private Groups and Authorization — **PASS**
- Creating a group atomically creates the creator's participant record and `admin` membership.
- Every `group_id` route is checked in `access.require_membership` before execution; non-members, missing groups, and `>= 2**63` IDs return identical `404` responses.
- Admin-only endpoints (`add_member`, `remove_member`, `edit_expense`, `delete_expense`, `group_access`, `remove_membership`, `restore_membership`, `change_role`, `invites.manage`, `invites.revoke`) enforce `@admin_required` (`403` for members) and hide controls in UI templates.
- Cross-group IDOR attempts (foreign `expense_id`, `member_id`, `membership_id`, or foreign participant IDs in forms) are refused (`404` or validation rejection) with zero state change.
- Leaving sets status `'left'`, deactivates the linked participant, revokes invitations created by that user in that group, and preserves all financial records.
- Removal sets status `'removed'`; admins can restore `'removed'` memberships as `'member'`, while `'left'` users must rejoin themselves.
- Last-admin protection (`_keep_an_admin` inside `BEGIN IMMEDIATE`) blocks leaving, demoting, or self-removing when no other active admin with an active account remains.
- Legacy groups without an admin remain hidden (`404`) until assigned via shell-only Flask CLI (`assign-admin` / `add-member`).

### Invitations — **PASS**
- Tokens generated via `secrets.token_urlsafe(32)`; only SHA-256 hex digest is stored in `group_invitations.token_hash`. Raw link is rendered directly once and never redirected through session cookies or stored in DB.
- Raw token travels only after URL `#` fragment (or manual paste in POST body), stripped via `history.replaceState` in `app.js` and posted with CSRF token.
- Preview (`GET /invite`) does **not** join; explicit `POST /invite/join` is required.
- Existing and new users retain `pending_invite` through login/registration and then confirm explicitly.
- Targeted invitations bind to an unlinked active participant and enforce `max_uses = 1` both in code and SQLite `CHECK` constraint.
- Expiration, manual revocation (even after preview), creator demotion/deactivation, visitor deactivation, and exhausted `max_uses` are all enforced in SQL (`VALID` query).
- Already-active members consume zero uses; replay attempts and concurrent acceptances run under `BEGIN IMMEDIATE` and roll back cleanly on failure.

### Financial Integrity — **PASS**
- Integer paise stored throughout (`expenses.amount_paise`, `expense_shares.amount_paise`, `confirmed_payments.amount_paise`) with `Decimal` parsing in `finance.py`.
- Equal splits allocate remainder paise deterministically by member ID; custom splits must be positive integers summing exactly to expense total.
- Payment recording validates current greedy settlement suggestion and unique `confirmation_reference` inside `BEGIN IMMEDIATE`.
- Members may only record payments where they are sender or receiver (enforced server-side with `403` on forged transfers); admins may record any current suggestion.
- Expense edits and deletions use UUID + revision optimistic concurrency checks (`409` on stale forms); confirmed payments are preserved across edits/deletions and invalid edit attempts do not refresh stale revisions.
- Group balances sum to `0` across all verified fresh, seeded, migrated, and local demo-copy databases.

---

## 6. Database and Migration Results

### Read-only inspection of existing local databases in `instance/` (untouched, no PII read)
| File | Schema versions | Tables & Row Counts | FK errors |
| --- | --- | --- | --- |
| `splitsnap.sqlite` | `[]` (unmigrated v1) | `groups: 1`, `members: 2`, `expenses: 1`, `expense_shares: 2` | `0` |
| `portfolio-before-identity.sqlite` | `[]` (pre-002 v1) | `groups: 1`, `members: 4`, `expenses: 4`, `expense_shares: 15`, `confirmed_payments: 2` | `0` |
| `portfolio-before-auth.sqlite` | `001_payment_metadata`, `002_expense_identity` | `groups: 1`, `members: 4`, `expenses: 4`, `expense_shares: 15`, `confirmed_payments: 3` | `0` |
| `portfolio-demo.sqlite` | `001`, `002`, `003_auth_groups` | `groups: 2`, `members: 6`, `expenses: 6`, `expense_shares: 19`, `confirmed_payments: 5`, `users: 1`, `group_memberships: 1`, `group_invitations: 0` | `0` |

### Isolated temporary-copy verification (all passed)
- **Fresh DB creation:** Creates baseline schema + `003_auth_groups` tables + records all three versions in `schema_migrations` inside `BEGIN IMMEDIATE`.
- **Demo seed idempotence:** First `seed(with_accounts=True)` returned `True`; repeat returned `False` with unchanged DB; zero-sum and integer-paise invariants passed.
- **Production refusal:** `seed(with_accounts=True)` raises `RuntimeError("The demo seed must never run in production.")` when `SPLITSNAP_ENV=production`.
- **Migration from temp copies of `portfolio-before-identity.sqlite` and `portfolio-before-auth.sqlite`:**
  - Exclusive backup file created (`open("xb")`) and matched pre-migration financial records.
  - All financial rows (`groups`, `members`, `expenses`, `expense_shares`, `confirmed_payments`) preserved identically.
  - Backfilled `expense_uuid` (`0` NULL rows).
  - Second migration run to a new backup path succeeded idempotently with zero changes.
  - `PRAGMA foreign_key_check` returned `0` errors; `schema_migrations` contained `['001_payment_metadata', '002_expense_identity', '003_auth_groups']`.
  - App started cleanly on both migrated copies with `sum(net) == 0`.
- **Startup refusal on unmigrated v1 DB:** App refused to start on a temp copy of `splitsnap.sqlite` with explicit migration instructions.
- **Demo DB zero-sum check (temp copy of `portfolio-demo.sqlite`):** Both groups verified `net_sum=0` (group 1: 4 members; group 2: 2 members).

---

## 7. UI and Browser Test Results

Tested via the browser subagent against an **isolated QA server** (`http://127.0.0.1:5055`) launched from a temporary seeded database (stopped immediately after testing). Host facts confirmed `visited_origins: http://127.0.0.1:5055` and `blocked_origins: none`.

> **Harness limitation:** The browser harness withheld screenshots (`latest_screenshot: none (withheld: sensitive page)`), so visual inspection claims below rely on the browser subagent's report, corroborated against CSS/HTML where applicable.

### Responsive Layout & Horizontal Overflow (`360px` – `1366px`)
All tested pages reported `scrolledX=0` and `maxRight <= innerWidth` across all five viewports:
- `360×844`: `/login`, `/`, `/groups/1`, `/groups/1/invitations`, `/groups/1/access`, `/groups/1/expenses/new`, `/groups/1/payments/new` — header wraps cleanly to 2 rows (`91px`) on signed-in pages; no overflow.
- `390×844`: All 7 pages — header wraps cleanly (`91px`) on signed-in pages; no overflow.
- `768×844`: All 7 pages — single-row header (`60.8px`); no overflow. **Minor polish issue:** currency amount in Settlement suggestions wraps mid-number (`₹1,775.` / `50`), corroborated directly by `overflow-wrap: anywhere` on `.row` in `splitsnap/static/style.css` without `white-space: nowrap` on amount cells.
- `1024×844`: All 7 pages — clean layout; no overflow.
- `1366×900`: All 7 pages — clean layout; no overflow.
- **Subagent visual note (unverified from withheld screenshots):** On `/groups/1/invitations` and `/groups/1/expenses/new`, the browser subagent reported native `<select>` dropdown carets rendering below the selected option text. Recommend a quick visual spot-check in desktop Chrome/Edge.

### Functional UI Workflows
| Workflow | Result |
| --- | --- |
| Admin sign-in (`alex@example.com`), `ADMIN` badge & Weekend Trip dashboard | PASS |
| Admin controls visible (`Manage members`, `Invite people`, `Access and roles`, `Edit`/`Delete expense`) | PASS |
| Expense creation (Custom split toggle shows share inputs; Equal split `"QA Coffee"` created & updated balances) | PASS |
| Expense editing (`"QA Coffee Edited"` saved and shares updated) | PASS |
| Payment form dropdown sync + partial payment confirmation (`"QA check"` recorded in history) | PASS |
| Invitation creation (fragment link shown once, gone after reload, listed as `Active 0 of 5 used`) | PASS |
| Sign out & Member sign-in (`sam@example.com`: `MEMBER` badge, admin controls hidden, payment dropdown restricted to Sam's transfers) | PASS |
| New user registration + group creation (`"QA New Group"` created with `ADMIN` role) | PASS |
| Invalid invitation (`400`, `"Invitation unavailable"`), valid preview (`"Join Weekend Trip?"` before joining), and explicit join | PASS |

### Keyboard Navigation & Basic Accessibility
- Skip link (`Skip to content`) present and visible on first `Tab` focus.
- Visible `:focus-visible` outlines confirmed on nav links and form inputs.
- `aria-current="page"` present on active nav links (`Your groups` on `/`, `Account` on `/profile`).
- Form inputs wrapped in `<label>` elements; `<html lang="en">` and descriptive `<title>` elements present.

### Console Errors & Network Requests
- **Browser console errors/warnings:** `0`
- **Unexpected failed network requests (`HTTP >= 400`):** `0` (only intentional `POST /invite` → `400` during invalid invitation test).

---

## 8. Defensive Quality-Check Results

| Area | Status | Evidence |
| --- | --- | --- |
| CSRF protection | PASS | Global `CSRFProtect` + token on every POST form; verified by `test_every_post_needs_a_valid_token` |
| Auth & authorization | PASS | Fail-closed `PUBLIC_ENDPOINTS` allowlist, `require_membership`, `@admin_required`, route-classification tests |
| IDOR prevention | PASS | Composite `(group_id, id)` lookups and FK constraints; foreign IDs return `404` or validation errors |
| Input validation | PASS | Length/format/range checks across auth, groups, expenses, payments, invitations; `>= 2**63` URL args return `404` |
| Session security | PASS | Signed cookie, `HttpOnly`, `SameSite=Lax`, `Secure` in production, 12h expiry, `session_version` revocation |
| Password storage | PASS | Werkzeug salted hashes; constant-time dummy check on missing email; hashes never rendered |
| Secret configuration | PASS | Env-driven `SPLITSNAP_SECRET_KEY`; production refuses missing or `<32`-char secret; static scan found no hardcoded keys |
| Security headers | PASS | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, strict `CSP`, `Cache-Control: no-store` on HTML, `HSTS` in production |
| Trusted hosts | PASS | `SPLITSNAP_TRUSTED_HOSTS` parsed and enforced (`400` on untrusted Host in test) |
| Request size limits | PASS | `MAX_CONTENT_LENGTH = 64 * 1024`; `413` handler verified |
| Error handling | PASS | Custom clean HTML error pages (`400`, `403`, `404`, `413`, `429`) with no stack traces |
| SQL parameterization | PASS | Static scan found only one f-string (`accounts.py:76`) using module-internal constant column fragments |
| Template XSS safety | PASS | Zero `|safe`, `autoescape`, `innerHTML`, `outerHTML`, or `document.write` matches across `splitsnap/templates/` |
| Debug output | PASS | No `debug=True`; `print()` appears only in CLI scripts (`migrate.py`, `seed_demo.py`) |
| Dependency vulnerabilities | **NOT FULLY VERIFIED** | `pip check` passed, but `pip-audit`/`safety`/`bandit`/`ruff` are not installed locally and sandbox has no PyPI network access |

---

## 9. Documentation Review

Inspected `README.md` and `INTEGRATION.md` against the actual codebase:

- **Accurate & verified:** Overview, feature list, tech stack, architecture table, financial logic (integer paise, greedy settlement, optimistic revision checks), install/run commands for Windows & Linux, demo account table & production guardrails, environment variables (`.env.example`), v1→v2 migration command, legacy-group CLI commands (`legacy-groups`, `assign-admin`, `add-member`), demo walkthrough, test command, production requirements, and honest known-limitations list.
- **Discrepancies / updates needed:**
  1. `README.md` lines 74–75 state *"Version 2 was tested on Linux with Python 3.12 and has not yet been verified on Windows."* — **Outdated after this report**; Codex can update this line to note Windows + Python 3.12 verification.
  2. `README.md` lines 10–17 show **v1 screenshots** (`dashboard.jpg`, `home.jpg`, `mobile-dashboard.jpg`, `payment.jpg`, dated Dec 20). The README openly discloses they are from v1 before accounts were added, so this is honest rather than misleading, though updated v2 screenshots would improve polish.

---

## 10. Issues Found and Severity

| ID | Severity | Area | Finding | Recommended Action |
| --- | --- | --- | --- | --- |
| HYG-01 | **Medium (Release Hygiene)** | Git / Repo | Untracked `milestone1.patch`–`milestone6.patch` are present in the repo root and **not** ignored by `.gitignore`. | Exclude or remove them before staging/committing so patch artifacts are not pushed to GitHub. |
| DOC-01 | **Low (Docs)** | `README.md` | States v2 has not yet been verified on Windows (lines 74–75). | Update after publishing verification (keep macOS note unverified). |
| UI-01 | **Low (UI Polish)** | `splitsnap/static/style.css` | `.row` sets `overflow-wrap: anywhere`, allowing currency figures (e.g., `₹1,775.50`) to wrap mid-number around `768px`. | Optional minimal fix: add `white-space: nowrap` to amount cells (`>.balance`, `>b:last-child`). |
| UI-02 | **Low (UI Polish)** | Browser subagent report | Native `<select>` dropdown caret reportedly wrapped below option text on `/groups/1/invitations` and `/groups/1/expenses/new`. | Spot-check manually in desktop browser (screenshots were withheld by harness). |
| UX-01 | **Low (UX)** | `splitsnap/templates/group.html` | Admin sees a `Remove` button beside their own row in `Manage members` (safe: backend flashes `"Use Leave group to remove yourself."`). `members.html` already hides self-removal. | Optional minimal consistency tweak matching `members.html`. |
| UX-02 | **Low (Config/UX)** | `splitsnap/templates/base.html` | `"Local portfolio demo · Fictional data only"` banner renders unconditionally even when `SPLITSNAP_ENV=production`. | Optional: gate banner when `SPLITSNAP_ENV == 'production'` if ever deployed publicly. |
| SEC-01 | **Informational** | `splitsnap/auth.py` | `profile()` and `change_password()` do not slice `current_password` to `[:128]` as `login()` does (`MAX_CONTENT_LENGTH` caps total body at 64 KB; `5000`-char probe returned `401`). | Optional consistency slice `[:128]`. |
| SEC-02 | **Informational** | Dependencies | No local CVE scanner (`pip-audit`/`safety`) available offline. | Run `pip-audit` in CI or networked env before any public deployment. |

---

## 11. Unverified Areas and Limitations

- **Dependency CVE scanning & PyPI outdated check:** Not performed (tools missing locally, offline sandbox).
- **HTTPS / production WSGI server / reverse-proxy headers:** App was verified under Flask dev server on `http://127.0.0.1:5055` and Flask `test_client()` for `production` config checks; no Gunicorn/Waitress + TLS proxy integration test was run.
- **Shared rate-limit backend (`RATELIMIT_STORAGE_URI`):** Only in-memory storage (`memory://`) was exercised.
- **macOS / Linux execution:** Only Windows (`Python 3.12.1`) was verified in this run.
- **Browser screenshot pixels:** Withheld by harness privacy filter; visual layout verified via browser subagent bounding-box/scroll checks, console/network logs, and direct CSS review.
- **Full WCAG/screen-reader audit:** Basic keyboard navigation, skip link, focus outlines, labels, and `aria-current` were checked; full screen-reader and color-contrast audit was not performed.

---

## 12. Evidence and Relevant Test Commands

Commands executed during this verification (all passed unless noted):
- `git branch -a; git log -n 5 --oneline; git remote -v; git status --short --branch; git diff --stat` → `HEAD` and `origin/main` at `d646aff`, 23 modified, 26 untracked.
- `.\.venv\Scripts\python.exe --version; .\.venv\Scripts\python.exe -m pip list; .\.venv\Scripts\python.exe -m pip check` → `Python 3.12.1`, `No broken requirements found.`
- `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` → `Ran 131 tests in 49.304s` / `OK`
- `git diff --check` → exit code `0`
- `git check-ignore -v instance/portfolio-demo.sqlite instance/portfolio-before-auth.sqlite milestone1.patch .env.example` → confirmed `instance/` ignored, `milestone*.patch` **not** ignored, `.env.example` tracked.
- Read-only SQLite inspection of `instance/*.sqlite` → zero FK errors, versions and row counts recorded without reading PII.
- Isolated temporary-copy Python verification script → fresh DB + seed idempotence + production refusal + v1/pre-auth migrations + backup integrity + idempotent rerun + zero-sum balances + unmigrated DB startup refusal + `5000`-char password probe (`401`) + security header check (`X-Frame-Options: DENY`, `Referrer-Policy: same-origin`).
- Static `Select-String` scans across `splitsnap/*.py` and `splitsnap/templates/*.html` → no unsafe SQL interpolation, XSS sinks, hardcoded secrets, or `debug=True`.
- Isolated QA server (`http://127.0.0.1:5055`) via browser subagent → responsive, workflow, accessibility, console, and network checks completed; server terminated afterwards.

---

## 13. Final Release Recommendation

**Status: APPROVED WITH LIMITATIONS**

SplitSnap v2 is **ready for Codex to stage, commit, and push to GitHub** as a local portfolio demo release, **provided Codex performs these pre-commit checks**:

1. **Do not commit** `milestone1.patch`–`milestone6.patch` (either delete or leave unstaged/ignored per user preference).
2. **Do not commit** `instance/`, `.venv/`, `.env`, or any temporary artifacts (already covered by `.gitignore`).
3. **Verify `git status` and `git diff --cached`** before committing to confirm only intended v2 source, templates, tests, `.env.example`, `README.md`, `INTEGRATION.md`, and `docs/release-verification-v2.md` are included.
4. **Optional doc tweak before commit:** Update lines 74–75 of `README.md` to reflect that v2 has now been verified on Windows with Python 3.12 (noting any remaining items listed in Section 11).

Note: Consistent with `README.md`, this approval covers release of SplitSnap v2 as a **local portfolio demo** on GitHub, **not** public production deployment (which requires TLS, a production WSGI server, shared rate-limit storage, proxy header configuration, and dependency vulnerability scanning).
