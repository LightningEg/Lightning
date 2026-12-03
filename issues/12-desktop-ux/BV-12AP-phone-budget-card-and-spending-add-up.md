---
title: The phone's Budget category card and Spending view count what their labels say
type: bug
look: visual
severity: medium
pillar: plan
size: S
model: sonnet
status: new
created: 2026-12-03
by: Claude
github: 826
---

## Report
[r43](r43-budget-need-understand-clicks/report.md) U2, U3. The phone's *Personal* card header says "11,019 of 19,301 spent" (everyday only), but its rows include Housing & rent and Loan payments and add up to 26,109 of 37,761. The Spending view labels 26,559 *Everyday spending this month* while the hero says 11,469. The phone draws spending green until over plan where the PC draws it pink, and amounts left have no "left" word.

## Fix
The card lists everyday categories only (bills sit in *Fixed bills and savings*), so header and rows add up; the Spending view names its total for what it counts. One colour meaning for spent on both surfaces (guideline A03), and "left" or "over" beside each amount. Test: a phone test sums the card's rows against its header.
