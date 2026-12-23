-- NF-12AT follow-up: a payment lowered after it was linked pays back only what it still holds. `live_e6` said so for
-- a payment's second link on, but gave the first one its full amount: a refund of 800 corrected to 300 still put 800
-- back in the reserve that paid, and the month's plan lost the difference. Only the view changes; no row does.
DROP VIEW payback_links;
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
       MAX(0, MIN(amount_e6, (
           SELECT COALESCE(SUM(le.amount_base_e6),0) FROM ledger_entries le JOIN financial_assets a ON a.id=le.asset_id
           WHERE le.transaction_id=payment_id AND a.is_cash=1 AND le.owner_id IS NULL AND le.amount_base_e6>0
       ) - before_e6)) live_e6
FROM ordered;
