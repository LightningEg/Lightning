-- Owner, 2026-12-26: a budget that sets itself. One amount covers everything but the bills, worked out from what the
-- person usually spends, a share of income, or an amount they typed, and it renews every month without them. A row in
-- `budget_rules` holds from its month on; OFF goes back to limits set one by one in `budgets`, which stay as they are.
CREATE TABLE budget_rules (
    id         INTEGER PRIMARY KEY,
    month      TEXT NOT NULL UNIQUE,                       -- yyyy-mm, the first month it holds for
    mode       TEXT NOT NULL CHECK (mode IN ('USUAL', 'PERCENT', 'FIXED', 'OFF')),
    value_e6   INTEGER CHECK (value_e6 IS NULL OR value_e6 >= 0),   -- a percent of income, or an amount
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((mode IN ('PERCENT', 'FIXED')) = (value_e6 IS NOT NULL))
);
-- What a category's share was when the person said yes: later months move from here, so an old month never drifts.
-- `kept_e6` is what they usually spent when they chose to keep the limit, so the same rise is not asked about twice.
CREATE TABLE budget_rule_limits (
    id          INTEGER PRIMARY KEY,
    month       TEXT NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    amount_e6   INTEGER NOT NULL CHECK (amount_e6 >= 0),
    kept_e6     INTEGER CHECK (kept_e6 IS NULL OR kept_e6 >= 0),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    UNIQUE (month, category_id)
);
-- A big one-time purchase leaves the usual by itself; one listed here counts again because the person said so.
CREATE TABLE budget_counted_purchases (
    id             INTEGER PRIMARY KEY,
    transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions(id) ON DELETE CASCADE,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
