# Local demo integration notes

See [README.md](README.md) for setup, the architecture, demo walkthrough and
financial rules.

The portfolio entry point uses `instance/portfolio-demo.sqlite`. The seed command
runs only when explicitly invoked and leaves an existing Weekend Trip group
unchanged. Use fictional data only.

Expense forms carry an identity and revision. Writes reject stale forms.
Historical inactive participants can be retained when editing an existing
expense. Dashboard data is read in one SQLite snapshot.

Use the explicit migration command in README.md for older databases. It creates
a new backup before making additive changes. Keep the backup for recovery.

The demo has no account-based access, private groups or invitations. Keep the
development server on loopback. It is not production-ready.
