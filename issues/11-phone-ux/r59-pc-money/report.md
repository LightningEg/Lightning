# The PC's Money pages: would a user like them, and are they easy?

Date: 2026-12-05 · Author/reviewer: Claude
Repository: app · Reviewed commit: 43c0dec (main after #862)
Code: r59 · Pillar: understand · Status: built as IV-11AB

The phone has had its rounds ([r50](../r50-money-tab-light-journey/report.md)–[r58](../r58-phone-end-to-end/report.md)); the owner then asked for the same pass on the PC, with its own layout, Money first. This round asks of each screen: would a user like it, and is it easy to use? It covers Transactions, one account, a gam'eya and Investments.

## Method

The PC app ran on a dummy profile with the sample household (`/demo`) at 1440 × 900. Each page was captured in the default theme, Dendera night and Arabic. Evidence: [pc-money-three-looks.jpg](evidence/pc-money-three-looks.jpg) (Transactions, CIB Payroll, Office gam'eya, Investments from left to right; default, night, Arabic from top to bottom).

## What works and stays

- The sidebar lists every account with its balance, grouped by kind, and In your accounts at the top.
- Transactions read well as a ledger: month headings, closing balances on an account, a colour edge by kind.
- Investments leads with the portfolio value and its allocation.

## Findings

- **F1. Transactions leads with a count.** "55 transactions. Every account · EGP · Held for others 10,000" is the page's answer; what a user wants (money in and out this month, against last month) is nowhere.
- **F2. The main button and the add row are unclear.** The primary button says "Choose an account". The add row's placeholders are cut ("Category — type to sear", "−450 or 1,20", "N…"), and "Estimate date" reads like a field label nobody asked for.
- **F3. Notes are cut where they matter.** "Gam'eya instalment 3 of 10" shows as "Gam'eya i…" on an account and the gam'eya; the Notes column is too narrow.
- **F4. An account's chart says little.** "Balance over time" has three points on an axis of "10 11 12 2026", month numbers, not names.
- **F5. Investments says things twice and shows zeros.** The value card has a four-part line ("Cost 167,050 · Unrealized gain +10,853 · Holdings value change +44,703 · … · Return since purchase +8.7%") and three footnotes; What changed lists "Exchange rates 0 EGP" and "Gain from sales 0 EGP"; Holdings shows "100,000.00" (A16: whole EGP on big figures). The phone fixed the same faults in IV-11Y.

## Proposed items (owner picks; at most five)

- **P1 (F1).** Transactions leads with this month's money in and out, each against last month.
- **P2 (F2).** The button says what it does (Add a transaction); the add row's hints fit and "Estimate date" goes.
- **P3 (F3).** A note shows under the payee, whole, instead of in a narrow column.
- **P4 (F4).** The balance chart uses month names and a point for every month of history.
- **P5 (F5).** Investments: the value card keeps its figure and one compared line, zero rows go, whole EGP in Holdings.

## Validation and limits

- These are screenshots on sample data at one window size.

## Dated follow-ups

- 2026-12-05: filed; waiting for the owner's pick of P1–P5.
- 2026-12-05: the owner picked all five and asked for months that read like "Jan 2026": chart months on the PC now read "Oct 2026, Nov, Dec" everywhere. Built as IV-11AB on `claude/pc-money-pass`. Tests: `tests/test_pc_money_pass.py`. Evidence: [pc-money-after.jpg](evidence/pc-money-after.jpg).
