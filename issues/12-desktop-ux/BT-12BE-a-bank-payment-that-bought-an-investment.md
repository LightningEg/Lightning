---
title: A bank payment that bought an investment is counted twice once the investment is recorded
type: bug
look: technical
severity: high
pillar: own
size: M
model: opus
status: new
created: 2026-12-24
by: Claude
---

## Report
From [r66](r66-investing-in-egypt/report.md) F1. The bank message (30,000 to the gold shop) is recorded as money out, then
the gold is recorded as bought from the same account on the same day: net worth is 162,118 instead of 192,118. Nothing
warns, and *Merge* refuses the pair ("Only ordinary money in, money out, and transfer entries can be merged."). Deleting
the payment by hand is the only way out. The other order works: a bank line that arrives after the purchase is linked to
it by default. Reproduce: `python issues/12-desktop-ux/r66-investing-in-egypt/evidence/probe.py`, F1. Certificates, funds
and property bought this way were not tried.

## Fix
Saving a purchase paid from an account that already has an equal money out within a few days offers that payment as the
same money, and takes its place when the person agrees; two real purchases of the same amount stay two. Test: the payment
first, then the gold, gives the same net worth as the gold alone, and undo brings the payment back.
