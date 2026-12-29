-- Owner, 2026-12-29: Spending's Days shows the usual spending apart from one-offs. Lightning works out which purchase is a
-- one-off each time it is asked; only what the person says is stored, about one purchase or about a whole category.
-- Budget's own marks stay where they are: an answer here moves no limit and no Safe to spend.
CREATE TABLE one_off_answers (
    id             INTEGER PRIMARY KEY,
    transaction_id INTEGER UNIQUE REFERENCES transactions(id) ON DELETE CASCADE,
    category_id    INTEGER UNIQUE REFERENCES categories(id) ON DELETE CASCADE,
    one_off        INTEGER NOT NULL CHECK (one_off IN (0, 1)),       -- 1 a one-off, 0 usual
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    CHECK ((transaction_id IS NULL) <> (category_id IS NULL))
);
