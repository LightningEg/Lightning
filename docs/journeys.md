# Workflows (as built)

## WF-1 Record a payment

**Goal:** real money moves; balances and reports update. **Actors:** user. **Pre:** profile unlocked, account exists.

```mermaid
sequenceDiagram
  User->>Route: submit Money out form (+ submission token)
  Route->>TransactionService: build validated postings
  TransactionService->>Database: write transaction + lines + audit (one transaction)
  Database-->>User: redirect to register with new balance
```

Alternatives: transfer (`TRF`), conversion (`CNV`, executed rate, optional fee), investment buy/sell/dividend (`workflows/investment_entry.py`). **Failures:** below-zero cash, missing FX rate, overflow, duplicate submit → refusal in plain words; nothing saved; a resend returns the first save.

## WF-2 Import a bank file

1. Upload the bank's file (CSV, Excel or CIB text PDF) for an account (`/accounts/{id}/import`), map columns (`.../import/map`).
2. Rows are staged; rules and counterparty matching suggest categories; duplicates detected.
3. User reviews the batch (`.../import/{batch_id}`); only then rows post through `TransactionService`.
4. An import can be undone as a batch (`/import/{batch_id}/undo` in workbench).

SMS (phone): messages from supported bank and wallet senders are read into the same review; unknown wording is flagged *Check this*. Payments Lightning is sure about save by themselves (**⋯ → Save by itself** changes that, **Saved for you** undoes them); the rest wait in **From SMS**.

## WF-3 Month-end valuation

On unlock/start, due checkpoints value holdings at the latest price/rate and post only the **change** as a zero-quantity `VAL` journal. A missing price or rate stays pending in *Needs you*.

## WF-4 Plan versus real money

Budget limit → plan only. Reserve → lowers Free cash. Scheduled bill → counted in *What you owe*. "Record and mark paid" posts an ordinary transaction and links the plan item to it.

## WF-5 Unlock, lock, switch

```mermaid
flowchart TD
  A[Choose profile] --> B{Password ok?}
  B -- no --> C[Count attempt: 5 free then 1,5,15,60 min waits]
  C --> A
  B -- yes --> D[Unwrap data key, open SQLCipher on owning thread]
  D --> E{Migrations pending?}
  E -- yes --> F[Verified pre-upgrade backup, migrate]
  E -- no --> G[Daily backup, checkpoints, price packs]
  F --> G --> H[Serve; idle lock at 15 min]
```

Forgot password: recovery key **and** security-question answer set a new one. Losing the password and one other secret loses the data.

## WF-6 Edit on two devices (edit journal)

Phone is *home*; other devices pair (discover nearby home → pick matching number from three → enter password → home confirms). Edits become signed proposals; the home confirms in order; non-home devices show pending overlays and "Not taken" refusals. Cloud relay (free tier) is optional. Details: Architecture › Edit journal; plan `issues/4-edit-journal-and-devices/`.

## WF-7 Restore a backup

Choose a backup of the same named profile → password → private candidate migrated → hash manifest → promotion P0–P5 under lock. If a restore stops partway (power cut, crash), unlock says so and links to **Repair an interrupted restore**: one password, and Lightning undoes a restore that had not changed the profile yet or finishes one that had started. If neither is certain the profile stays locked, every file is kept, and **Restore needs checking** puts back the copy from before. Status: built; the owner waived the reboot drill on an ordinary PC (2026-11-22), so it has not been run there.
