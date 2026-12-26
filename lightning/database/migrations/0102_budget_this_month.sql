-- Owner, 2026-12-26: the budget changed for this month only. A row replaces the choice in `budget_rules` for its month;
-- the next month goes back to that choice by itself, so nothing has to be undone.
CREATE TABLE budget_month_choices (
    id         INTEGER PRIMARY KEY,
    month      TEXT NOT NULL UNIQUE,                       -- yyyy-mm, the one month it holds for
    mode       TEXT NOT NULL CHECK (mode IN ('USUAL', 'PERCENT', 'FIXED')),
    value_e6   INTEGER CHECK (value_e6 IS NULL OR value_e6 >= 0),   -- a percent of income, or an amount
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((mode IN ('PERCENT', 'FIXED')) = (value_e6 IS NOT NULL))
);
