-- Keep the exact receipt a person unlinked from an occurrence out of automatic matching.
CREATE TABLE reopened_payment_matches (
    planned_item_id INTEGER NOT NULL REFERENCES planned_items(id) ON DELETE CASCADE,
    due_date TEXT NOT NULL,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    PRIMARY KEY (planned_item_id, due_date, transaction_id)
);
