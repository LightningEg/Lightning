-- Owner, 2026-12-30: Lightning links a new refund by itself when only one set of the latest purchases adds up to it.
-- One row for each money back it has looked at, so it looks once: what the person undid or chose is never linked again.
CREATE TABLE refund_matches (
    payment_id INTEGER PRIMARY KEY REFERENCES transactions(id) ON DELETE CASCADE,
    linked     INTEGER NOT NULL CHECK (linked IN (0, 1)),      -- 1 Lightning linked it, 0 it was left to the person
    looked_at  TEXT NOT NULL
);
-- Money back recorded before this is only suggested, never linked by itself.
INSERT INTO refund_matches(payment_id,linked,looked_at)
SELECT id,0,created_at FROM transactions WHERE type='IN';
