-- NF-12AR1 (owner, 2026-12-03): "It was a one-off". A row keeps one expense outside its month's plan: Budget's
-- limits, pace and everyday figures stop counting it, as they stop counting the part a reserve pays. Spending,
-- cash flow and every balance still count it. Marking it also leaves it out of estimates (budget_estimate_exclusions).
-- Optional, never automatic. Marks a transaction; never posts.
CREATE TABLE budget_outside_plan (
    transaction_id  INTEGER NOT NULL PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
