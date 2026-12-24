# Does free cash reconcile when a bill uses reserved money?

Date: 2026-12-03 · Author/reviewer: Codex
Repository: app · Reviewed commit: 5028a5c0
Code: r45

## Findings

**Payday counted a future bill's reserve twice.** On 14 December a household had EGP 51,200 of spendable cash, a bill for EGP 1,000 on 20 December, and salary due on 25 December. The proposal included bills through 24 December but looked up reserve coverage only through 14 December. With EGP 800 set aside it reported another 1,000 under Bills protected. Only 200 needed protection. With 1,000 set aside the additional requirement was zero. Both the bill and its coverage now use the same cutoff. Paying early leaves 50,200 after the commitment in all three tested cases (no reserve, 800 reserved, or fully funded).

**Refreshing today's position could silently repay a reopened bill.** Mark unpaid removed the settlement while keeping its posted expense. The next automatic match could link that same receipt to the same occurrence, displaying zero due again. In the test, EGP 1,000 disappeared from Bills due and free cash rose from 49,200 to 50,200 without any new money. Reopening now records the rejected occurrence and receipt together. The user can explicitly relink it. Duplicate-transaction merging preserves the decision and paired devices receive it with the reopen command.

## Ledger check on 20 December 2026

A separate household starts with EGP 10,000 in one bank, EGP 800 reserved, and a bill for EGP 1,000 due. Each row below was checked against the account balance, the position and its itemized free-cash calculation.

| Action | Bank | Reserve remaining | Bills due | Due bill covered | Free cash |
| --- | ---: | ---: | ---: | ---: | ---: |
| Before linking the reserve | 10,000 | 800 | 1,000 | 0 | 8,200 |
| Link reserve to bill | 10,000 | 800 | 1,000 | 800 | 9,000 |
| Unlink reserve from bill | 10,000 | 800 | 1,000 | 0 | 8,200 |
| Relink and pay | 9,000 | 0 | 0 | 0 | 9,000 |
| Void the payment | 10,000 | 800 | 1,000 | 800 | 9,000 |
| Restore the payment | 9,000 | 0 | 0 | 0 | 9,000 |
| Remove the posted expense's reserve link | 9,000 | 800 | 0 | 0 | 8,200 |

**Lower payments have a specific meaning.** For an ordinary EGP 1,000 bill, recording EGP 600 with “Record and mark paid” settles that occurrence at its actual cost. An EGP 800 reserve then has 200 remaining. The bill shows zero due. A genuinely part-paid invoice with another 400 outstanding needs a separate representation. Ordinary bills currently have one settlement per occurrence. Loan instalments have separate partial-payment support.

## Evidence and limits

Desktop and phone payday pages both display the uncovered amount. The tests use disposable profiles, independently calculated amounts and the application's posting, matching, funding and reversal paths. The device test confirms the rejected link reaches both replicas. The payday fix changes planning advice. The schema addition starts empty and captures reopen decisions made from this version onward. A previous version deleted the old link when reopening, so historical rejections cannot be reconstructed. Existing paired profiles follow the usual ledger-schema upgrade procedure.

Run `python -m pytest tests/test_reserve_bills.py tests/test_journal_area_plans.py`. The audit concerns application behavior and excludes native release packaging. [Bill and reserve tests](../../../../tests/test_reserve_bills.py) · [Device replay test](../../../../tests/test_journal_area_plans.py)
