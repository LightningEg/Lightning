---
title: Bare pages: cards with no padding, squeezed lists, forms and names nobody can read
type: polish
look: visual
pillar: feel
size: L
model: opus
status: building
created: 2026-12-22
by: Claude
github: 913
---

# Bare pages polish (follows IV-11AL)

## Report

The owner, 2026-12-22, with a photo of From SMS (a card with no padding, a picker touching its Save): "go page by page
and look at things that are really unstylized, that are just text and rectangles, that can look better ... more user
friendly without losing functionality, without hiding things that are important ... the name itself might not be
self-explanatory." All 102 phone and 104 PC pages were crawled and looked at. Root cause: `.phone-section` got a card
skin but no top or bottom padding when it does not start with a header. Eight before/after sheets, all approved the same
day: `r65-usability-blueprint-review/mockups/11AM-1-cramped-1.jpg` to `11AM-8-pc.jpg`.

Owner's picks: the SMS choice saves on tap; every ••• menu, field and reference stays.

## Steps

- 11AM1 Cramped or broken pages: From SMS, Certificate interest, Mark a payment (phone and PC), Report, Import your data,
  a conversion. Done when: they match sheets 1, 2 and 8.
- 11AM2 Plain lists: Payees, Categories, Catch up, Needs you, Rules, Held for others. Done when: sheets 3 and 4.
- 11AM3 Forms, status, setup: Add gold, Reimbursements, Convert money, Import, Gam'eya, Emergency fund, Data checks,
  Deleted, Payday plan, Edit on two devices. Done when: sheets 5 to 7.
- 11AM4 A card can't lose its padding again: a test crawls the phone and fails on text touching a card's edge. Done when:
  it passes on every page and fails on the old From SMS.
