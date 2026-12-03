---
title: Budget, Home and Cash planning give each "left" figure one name, and Budget shows its two lead figures side by side
type: polish
pillar: plan
size: M
model: opus
status: new
created: 2026-12-03
by: Claude
github: 824
---

## Report
[r43](r43-budget-need-understand-clicks/report.md) U1, U4, F5. On 16 October (Mohab's sample) Budget, Home and Cash planning show eleven "left" figures under eleven names. The PC Budget leads with *Left in plan 11,652*, the phone with *Left for everyday 8,282*; Cash planning calls the same 8,282 *Budget until payday*, and the purchase check calls it *spending allowance* and *spending budget*. *Not yet given a job −2,156*, *Plan 2,156 less to keep 14,395 a month* and *Your plan is 2,155.73 EGP above what you can plan this month* are one fact. The working sheets miss their result (phone) or repeat the line below them (PC).

## Fix
- **Two lead figures, equal size, on PC and phone (owner, 2026-12-03):** *Left in plan* (the whole plan less what is spent) and *Left for everyday* (that, less bills still to pay), one beside the other, each opening its working.
- **One name each**, registered in the Glossary: every screen that shows 8,282 calls it *Left for everyday* (Cash planning's working line, the purchase check, Home's cards).
- **The plan-above-income fact has one home:** the Budget hero's row, named *Planned above income* when negative (*Not yet given a job* when positive). The suggestion row and the plan check link to it instead of restating the figure; whole EGP everywhere (A16).
- **Working sheets end with the result** (= 8,282); the PC's stray "Open its page" line goes.
- Test: `tests/test_figures_agree.py` checks that each figure appears under one name on Budget, Home and Cash planning; Mohab's year reads both lead figures.
