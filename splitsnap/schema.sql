CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (group_id, id)
);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    expense_uuid TEXT UNIQUE,
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    group_id INTEGER NOT NULL REFERENCES groups(id),
    payer_id INTEGER NOT NULL,
    description TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    expense_date TEXT NOT NULL,
    category TEXT NOT NULL,
    split_type TEXT NOT NULL CHECK (split_type IN ('equal', 'custom')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (group_id, id),
    FOREIGN KEY (group_id, payer_id) REFERENCES members(group_id, id)
);
CREATE TABLE IF NOT EXISTS expense_shares (
    group_id INTEGER NOT NULL,
    expense_id INTEGER NOT NULL,
    member_id INTEGER NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    PRIMARY KEY (expense_id, member_id),
    FOREIGN KEY (group_id, expense_id) REFERENCES expenses(group_id, id),
    FOREIGN KEY (group_id, member_id) REFERENCES members(group_id, id)
);
CREATE TABLE IF NOT EXISTS confirmed_payments (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES groups(id),
    sender_id INTEGER NOT NULL,
    receiver_id INTEGER NOT NULL,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    confirmation_reference TEXT NOT NULL,
    payment_date TEXT,
    note TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (sender_id != receiver_id),
    UNIQUE (group_id, confirmation_reference),
    FOREIGN KEY (group_id, sender_id) REFERENCES members(group_id, id),
    FOREIGN KEY (group_id, receiver_id) REFERENCES members(group_id, id)
);
