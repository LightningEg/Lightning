---
title: Budget hides what repeats another part of the page and the controls a monthly plan rarely needs
type: polish
pillar: plan
size: M
model: opus
status: new
created: 2026-12-03
by: Claude
github: 825
---

## Report
[r43](r43-budget-need-understand-clicks/report.md) N1-N3. The PC Budget answers the same questions two or three times: the *Everyday spending* card repeats the pace chart, *Spending by group* repeats *Spent of plan* (and holds the only edit links), *Plan leaves to save* is a savings-rate figure whose home is Limits. The toolbar has nine controls, among them *All time*, *This year* and *Custom* on a monthly plan. The phone lists categories with nothing planned and nothing spent, which the PC folds; Budget settings holds an Emergency fund setting that belongs in Safety.

## Fix
Owner rule: **hide, don't delete** (2026-12-03) — data, routes and logic stay.
- PC Budget keeps the hero, the chart, the suggestions and one category list (with each row's edit in its sheet); the *Everyday spending* card and *Plan leaves to save* go (the latter stays in Limits); *Spending by group* moves behind *Edit plan*.
- The period control shows the month only; *All time*, *This year* and *Custom* move under ⋯.
- The phone folds untouched categories as the PC does.
- The Emergency fund setting moves to Safety's settings (one home).
- Test: a page test lists Budget's sections on PC and phone; Mohab's year and the guideline audit pass.
