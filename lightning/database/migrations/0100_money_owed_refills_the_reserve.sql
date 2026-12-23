-- Owner, 2026-12-23: what someone who owed you pays back goes back to the reserve that paid, as a refund already does
-- (NF-12AK4). `reserve_refunds` counted refunds only, so a reserve that lent 1,000 stayed 1,000 short after it was paid
-- back. It now reads every linked payment, on its date or the purchase's if that is later: money received ahead goes
-- back once the reserve has paid. Only views change; no row does.
DROP VIEW reserve_spending;
DROP VIEW reserve_refunds;

CREATE VIEW reserve_refunds AS
WITH funded AS (
    SELECT l.reserve_id, l.transaction_id expense_id, l.amount_e6,
           SUM(l.amount_e6) OVER (PARTITION BY l.transaction_id ORDER BY l.id) - l.amount_e6 before_e6
    FROM reserve_transaction_links l JOIN transactions t ON t.id=l.transaction_id WHERE t.status='POSTED'
), back AS (
    SELECT p.payment_id refund_id, p.expense_id, p.live_e6 amount_e6, MAX(r.date, e.date) date,
           SUM(p.live_e6) OVER (PARTITION BY p.expense_id ORDER BY r.date, p.payment_id, p.kind, p.link_id) - p.live_e6 before_e6
    FROM payback_links p JOIN transactions r ON r.id=p.payment_id JOIN transactions e ON e.id=p.expense_id
    WHERE r.status='POSTED' AND e.status='POSTED'
), shares AS (
    SELECT f.reserve_id, b.refund_id, b.expense_id, b.date,
           MIN(b.before_e6 + b.amount_e6, f.before_e6 + f.amount_e6) - MAX(b.before_e6, f.before_e6) amount_e6
    FROM back b JOIN funded f ON f.expense_id=b.expense_id
)
SELECT reserve_id, refund_id, expense_id, date, amount_e6 FROM shares WHERE amount_e6 > 0;

-- What each reserve has paid out, net of the money that came back to it, dated by the movement.
CREATE VIEW reserve_spending AS
SELECT l.reserve_id, l.transaction_id, t.date, l.amount_e6
FROM reserve_transaction_links l JOIN transactions t ON t.id=l.transaction_id WHERE t.status='POSTED'
UNION ALL
SELECT reserve_id, refund_id, date, -amount_e6 FROM reserve_refunds;
