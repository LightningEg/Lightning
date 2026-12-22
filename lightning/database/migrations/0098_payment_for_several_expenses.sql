-- NF-12AT (owner, 2026-12-22): one payment can pay back several expenses (a company sends 834 for two trips), so a
-- payment may now have several links. The two link tables are rebuilt with the same columns, ids and rows; only
-- "one link per payment" becomes "one link per payment and expense". No ledger entry is read or changed.
DROP VIEW work_claim_allocations;
DROP VIEW work_claim_refund_lines;
DROP VIEW reserve_spending;
DROP VIEW reserve_refunds;

CREATE TABLE refund_links_before AS SELECT * FROM refund_links;
DROP TABLE refund_links;
CREATE TABLE refund_links (
    id                      INTEGER PRIMARY KEY,
    refund_id               INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    expense_id              INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    amount_e6               INTEGER NOT NULL CHECK (amount_e6 > 0),
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL,
    estimate_date_override  TEXT,
    UNIQUE (refund_id, expense_id),
    CHECK (refund_id <> expense_id)
);
INSERT INTO refund_links(id,refund_id,expense_id,amount_e6,created_at,updated_at,estimate_date_override)
SELECT id,refund_id,expense_id,amount_e6,created_at,updated_at,estimate_date_override FROM refund_links_before;
DROP TABLE refund_links_before;
CREATE INDEX ix_refund_links_expense ON refund_links(expense_id, id);

CREATE TABLE reimbursement_receipts_before AS SELECT * FROM reimbursement_receipts;
DROP TABLE reimbursement_receipts;
CREATE TABLE reimbursement_receipts (
    id                      INTEGER PRIMARY KEY,
    claim_id                INTEGER NOT NULL REFERENCES reimbursement_claims(id) ON DELETE CASCADE,
    receipt_id              INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
    amount_e6               INTEGER NOT NULL CHECK (amount_e6 > 0),
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL,
    estimate_date_override  TEXT,
    UNIQUE (receipt_id, claim_id)
);
INSERT INTO reimbursement_receipts(id,claim_id,receipt_id,amount_e6,created_at,updated_at,estimate_date_override)
SELECT id,claim_id,receipt_id,amount_e6,created_at,updated_at,estimate_date_override FROM reimbursement_receipts_before;
DROP TABLE reimbursement_receipts_before;
CREATE INDEX ix_reimbursement_receipts_claim ON reimbursement_receipts(claim_id, id);
CREATE TRIGGER reimbursement_receipt_exclusive BEFORE INSERT ON reimbursement_receipts
WHEN EXISTS(SELECT 1 FROM cd_interest_receipt_links WHERE transaction_id=NEW.receipt_id)
BEGIN SELECT RAISE(ABORT,'This receipt is already matched to certificate interest.'); END;

-- Every link of a payment in one order, claims first. `before_e6` is what the earlier links took, so each link
-- reads its own slice of the payment; `live_e6` is what the payment can still cover of it after an edit.
CREATE VIEW payback_links AS
WITH every AS (
    SELECT 0 rank,'receipt' kind,rr.id link_id,rr.receipt_id payment_id,rc.expense_id,rr.claim_id,rr.amount_e6,
           rr.estimate_date_override
    FROM reimbursement_receipts rr JOIN reimbursement_claims rc ON rc.id=rr.claim_id WHERE rr.receipt_id IS NOT NULL
    UNION ALL
    SELECT 1,'refund',id,refund_id,expense_id,NULL,amount_e6,estimate_date_override FROM refund_links
), ordered AS (
    SELECT *, SUM(amount_e6) OVER (PARTITION BY payment_id ORDER BY rank,link_id) - amount_e6 before_e6 FROM every
)
SELECT kind,link_id,payment_id,expense_id,claim_id,amount_e6,estimate_date_override,before_e6,
       CASE WHEN before_e6=0 THEN amount_e6 ELSE MAX(0, MIN(amount_e6, (
           SELECT COALESCE(SUM(le.amount_base_e6),0) FROM ledger_entries le JOIN financial_assets a ON a.id=le.asset_id
           WHERE le.transaction_id=payment_id AND a.is_cash=1 AND le.owner_id IS NULL AND le.amount_base_e6>0
       ) - before_e6)) END live_e6
FROM ordered;

CREATE VIEW reserve_refunds AS
WITH funded AS (
    SELECT l.reserve_id, l.transaction_id expense_id, l.amount_e6,
           SUM(l.amount_e6) OVER (PARTITION BY l.transaction_id ORDER BY l.id) - l.amount_e6 before_e6
    FROM reserve_transaction_links l JOIN transactions t ON t.id=l.transaction_id WHERE t.status='POSTED'
), back AS (
    SELECT rl.payment_id refund_id, rl.expense_id, rl.live_e6 amount_e6, r.date,
           SUM(rl.live_e6) OVER (PARTITION BY rl.expense_id ORDER BY r.date, rl.payment_id) - rl.live_e6 before_e6
    FROM payback_links rl JOIN transactions r ON r.id=rl.payment_id JOIN transactions e ON e.id=rl.expense_id
    WHERE rl.kind='refund' AND r.status='POSTED' AND e.status='POSTED'
), shares AS (
    SELECT f.reserve_id, b.refund_id, b.expense_id, b.date,
           MIN(b.before_e6 + b.amount_e6, f.before_e6 + f.amount_e6) - MAX(b.before_e6, f.before_e6) amount_e6
    FROM back b JOIN funded f ON f.expense_id=b.expense_id
)
SELECT reserve_id, refund_id, expense_id, date, amount_e6 FROM shares WHERE amount_e6 > 0;

-- What each reserve has paid out, net of refunds that came back to it, dated by the movement.
CREATE VIEW reserve_spending AS
SELECT l.reserve_id, l.transaction_id, t.date, l.amount_e6
FROM reserve_transaction_links l JOIN transactions t ON t.id=l.transaction_id WHERE t.status='POSTED'
UNION ALL
SELECT reserve_id, refund_id, date, -amount_e6 FROM reserve_refunds;

CREATE VIEW work_claim_refund_lines AS
WITH work_expenses AS (
    SELECT rc.id claim_id,t.id expense_id,t.date expense_date,
           MAX(0,SUM(-le.amount_base_e6)-rc.expected_e6) personal_e6,
           MIN(SUM(-le.amount_base_e6),rc.expected_e6) work_capacity_e6
    FROM reimbursement_claims rc JOIN transactions t ON t.id=rc.expense_id
    JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id
    WHERE rc.paid_for_work=1 AND t.status='POSTED' AND t.type='OUT' AND a.is_cash=1
      AND le.effect='OUTFLOW' AND le.amount_base_e6<0 AND le.category_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM ledger_entries x WHERE x.transaction_id=t.id AND x.owner_id IS NOT NULL)
      AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id)
    GROUP BY rc.id
), refund_rows AS (
    SELECT e.claim_id,e.personal_e6,e.work_capacity_e6,le.transaction_id,le.line_no,le.category_id,le.date,
           le.amount_base_e6 capacity,rl.amount_e6,rl.before_e6
    FROM work_expenses e JOIN payback_links rl ON rl.kind='refund' AND rl.expense_id=e.expense_id
    JOIN transactions t ON t.id=rl.payment_id
    JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id
    JOIN categories c ON c.id=le.category_id
    WHERE t.status='POSTED' AND t.type='IN' AND t.date>=e.expense_date AND a.is_cash=1
      AND le.owner_id IS NULL AND le.effect='OUTFLOW' AND le.amount_base_e6>0
      AND c.movement='OUTFLOW' AND c.is_system=0
      AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id)
      AND EXISTS (SELECT 1 FROM ledger_entries x JOIN financial_assets xa ON xa.id=x.asset_id
                  WHERE x.transaction_id=e.expense_id AND x.category_id=le.category_id
                  AND xa.is_cash=1 AND x.effect='OUTFLOW' AND x.amount_base_e6<0)
), placed AS (
    SELECT *, SUM(capacity) OVER (PARTITION BY claim_id,transaction_id ORDER BY category_id,line_no) upto_e6
    FROM refund_rows
), linked AS (
    SELECT *, MAX(0, MIN(before_e6+amount_e6,upto_e6) - MAX(before_e6,upto_e6-capacity)) linked_e6 FROM placed
), running AS (
    SELECT *, SUM(linked_e6) OVER (PARTITION BY claim_id ORDER BY date,transaction_id,category_id,line_no) refunded_e6
    FROM linked
)
SELECT claim_id,transaction_id,line_no,category_id,date,linked_e6,
       MAX(0, MIN(refunded_e6-personal_e6,work_capacity_e6)
           - MAX(0,refunded_e6-linked_e6-personal_e6)) work_e6
FROM running;

CREATE VIEW work_claim_allocations AS
WITH expenses AS (
    SELECT rc.id claim_id, rc.expected_e6, rc.work_closed_on, le.transaction_id, le.line_no,
           le.category_id, le.date, -le.amount_base_e6 capacity
    FROM reimbursement_claims rc JOIN transactions t ON t.id=rc.expense_id
    JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id
    WHERE rc.paid_for_work=1 AND t.status='POSTED' AND t.type='OUT' AND a.is_cash=1
      AND le.effect='OUTFLOW' AND le.amount_base_e6<0 AND le.category_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM ledger_entries x WHERE x.transaction_id=t.id AND x.owner_id IS NOT NULL)
      AND NOT EXISTS (SELECT 1 FROM money_from_others m WHERE m.transaction_id=t.id)
), receipts AS (
    SELECT rr.claim_id, rr.amount_e6, rr.before_e6, le.transaction_id, le.line_no, le.category_id, le.date,
           le.amount_base_e6 capacity,
           CASE WHEN EXISTS (SELECT 1 FROM expenses e WHERE e.claim_id=rr.claim_id AND e.category_id=le.category_id)
                THEN 0 ELSE 1 END priority
    FROM payback_links rr JOIN transactions t ON t.id=rr.payment_id
    JOIN ledger_entries le ON le.transaction_id=t.id JOIN financial_assets a ON a.id=le.asset_id
    JOIN categories c ON c.id=le.category_id
    WHERE rr.kind='receipt' AND EXISTS (SELECT 1 FROM expenses e WHERE e.claim_id=rr.claim_id)
      AND t.type='IN' AND t.status='POSTED' AND a.is_cash=1 AND le.owner_id IS NULL
      AND le.effect IN ('INFLOW','OUTFLOW') AND le.amount_base_e6>0 AND c.code<>'EXP.SYSTEM.CUSTODY'
), placed AS (
    SELECT *, SUM(capacity) OVER (PARTITION BY claim_id,transaction_id ORDER BY priority,line_no) upto_e6
    FROM receipts
), receipt_lines AS (
    SELECT *, MAX(0, MIN(before_e6+amount_e6,upto_e6) - MAX(before_e6,upto_e6-capacity)) covered FROM placed
), expense_lines AS (
    SELECT *, CASE WHEN work_closed_on IS NULL THEN expected_e6 ELSE MIN(expected_e6,
        COALESCE((SELECT SUM(r.covered) FROM receipt_lines r WHERE r.claim_id=e.claim_id),0)
        + COALESCE((SELECT SUM(r.work_e6) FROM work_claim_refund_lines r WHERE r.claim_id=e.claim_id),0)) END covered
    FROM expenses e
)
SELECT claim_id,transaction_id,line_no,category_id,date,'receipt' kind,covered amount_e6 FROM receipt_lines
UNION ALL
SELECT claim_id,transaction_id,line_no,category_id,date,'expense',
       -MIN(capacity,MAX(0,covered + capacity - SUM(capacity) OVER (PARTITION BY transaction_id ORDER BY line_no)))
FROM expense_lines
UNION ALL
SELECT claim_id,transaction_id,line_no,category_id,date,'refund',work_e6
FROM work_claim_refund_lines
WHERE work_e6>0;

-- One row per ledger line, so a payment shared by several work claims joins its line once.
CREATE VIEW work_claim_line_totals AS
SELECT transaction_id,line_no,SUM(amount_e6) amount_e6 FROM work_claim_allocations GROUP BY transaction_id,line_no;

-- Two dates (owner, 2026-12-22): the posting date is when money moved, the effective date is when it counts. They are
-- the same unless one was chosen by hand or the money pays an expense back, which then counts on that expense's day.
-- One row per ledger line part that counts on its own terms: 'receipt' and 'refund' rows are the linked parts of a
-- payment (never more than the line, less what work covers), 'own' rows are what is left of an entry with a chosen
-- date. Cash, balances and cash flow never read this.
CREATE VIEW effective_lines AS
WITH money AS (
    SELECT le.transaction_id,le.line_no,le.category_id,le.date posting_date,
           le.amount_base_e6-COALESCE(w.amount_e6,0) amount_e6
    FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id JOIN categories c ON c.id=le.category_id
    LEFT JOIN work_claim_line_totals w ON w.transaction_id=le.transaction_id AND w.line_no=le.line_no
    WHERE t.status='POSTED' AND t.type IN ('IN','OUT') AND le.owner_id IS NULL AND le.effect IN ('INFLOW','OUTFLOW')
      AND c.movement='OUTFLOW' AND c.income_class IS NULL AND c.family<>'INVESTMENT' AND c.code<>'EXP.SYSTEM.CUSTODY'
      AND (t.id IN (SELECT payment_id FROM payback_links) OR t.id IN (SELECT transaction_id FROM budget_estimate_dates))
), links AS (
    SELECT p.kind,p.link_id,p.payment_id,p.expense_id,
           COALESCE(p.estimate_date_override,d.estimate_date,e.date) effective_date,
           p.live_e6-CASE p.kind WHEN 'refund' THEN COALESCE((
               SELECT SUM(x.work_e6) FROM work_claim_refund_lines x JOIN reimbursement_claims rc ON rc.id=x.claim_id
               WHERE x.transaction_id=p.payment_id AND rc.expense_id=p.expense_id),0) ELSE 0 END own_e6
    FROM payback_links p JOIN transactions e ON e.id=p.expense_id AND e.status='POSTED'
    LEFT JOIN budget_estimate_dates d ON d.transaction_id=e.id
    WHERE p.kind='refund' OR p.claim_id IN (SELECT id FROM reimbursement_claims WHERE paid_for_work=0)
), ordered AS (
    SELECT *, SUM(own_e6) OVER (PARTITION BY payment_id ORDER BY kind,link_id)-own_e6 before_e6 FROM links
), placed AS (
    SELECT m.*,l.kind,l.link_id,l.expense_id,l.effective_date,l.own_e6,l.before_e6,
           SUM(m.amount_e6) OVER (PARTITION BY l.kind,l.link_id ORDER BY m.category_id,m.line_no) upto_e6
    FROM ordered l JOIN money m ON m.transaction_id=l.payment_id AND m.amount_e6>0
    WHERE l.kind='receipt' OR m.category_id IN (SELECT category_id FROM ledger_entries WHERE transaction_id=l.expense_id)
), linked AS (
    SELECT *, MAX(0, MIN(before_e6+own_e6,upto_e6)-MAX(before_e6,upto_e6-amount_e6)) part_e6 FROM placed
)
SELECT kind,link_id,transaction_id,line_no,category_id,expense_id,posting_date,effective_date,part_e6 amount_e6
FROM linked WHERE part_e6>0
UNION ALL
SELECT 'own',NULL,m.transaction_id,m.line_no,m.category_id,NULL,m.posting_date,d.estimate_date,
       m.amount_e6-COALESCE((SELECT SUM(part_e6) FROM linked x
                             WHERE x.transaction_id=m.transaction_id AND x.line_no=m.line_no),0)
FROM money m JOIN budget_estimate_dates d ON d.transaction_id=m.transaction_id WHERE d.estimate_date<>m.posting_date;
