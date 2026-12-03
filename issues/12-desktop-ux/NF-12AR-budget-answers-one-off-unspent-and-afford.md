---
title: Budget answers three missing questions — a one-off purchase, where unspent money goes, can I afford this — and covers an overspend in one tap
type: feature
pillar: plan
size: L
model: opus
status: new
created: 2026-12-03
by: Claude
github: 828
---

## Report
[r43](r43-budget-need-understand-clicks/report.md) F2-F4. Of twelve budgeting moments, three have no answer on Budget: a one-off purchase (only a whole category can be left out, or the purchase paid from a reserve inside its transaction page), where unspent money goes (one Carryover checkbox in settings), and *can I afford this?* (only Ask AI's menu links to the check). The overspend button names its source, then a sheet asks again with eight options.

## Fix
Everything is a suggestion the person confirms (owner, 2026-11-09).

## 12AR1 It was a one-off · M · #829
An overspend row offers *It was a one-off*: pay it from a reserve, or keep that purchase out of this month's limit and the averages (as the averages' outlier prompt does). Done when a 25,000 fridge in Shopping can be marked one-off from Budget in two taps and Budget's figures move by exactly that amount.

Owner, 2026-12-03: *It was a one-off* offers two choices on the purchase: pay it from a reserve, or keep it outside this month's plan and the averages with a new per-purchase flag (migration 0096); it stays in Spending and cash flow.

Done: 12AR2 (where unspent money goes), 12AR3 (Can I afford this? on Budget), 12AR4 (one-tap cover), owner sign-off 2026-12-03; tests/test_budget_answers.py.
