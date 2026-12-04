# Budget on the phone: the look (figures, colours, words)

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: b170e6c (main after IV-11U)
Code: r55 · Pillar: plan · Status: built as IV-11W

This is the sixth round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md) (Money), [r51](../r51-home-tab-light-journey/report.md) (Home), [r52](../r52-plan-tab-light-journey/report.md) (Plan), [r53](../r53-add-tab-light-journey/report.md) (Add) and [r54](../r54-settings-light-journey/report.md) (Settings). Budget's journeys were reworked in r43, so this round is about the look only: figures, colours, words and the way back from Budget's own exits.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. Budget, and every page it opens in one tap, was captured in the default theme, Dendera night and Arabic (19 screens per look). Evidence:

- [budget-three-looks.jpg](evidence/budget-three-looks.jpg): Budget in full, default, night and Arabic.
- [budget-one-tap-pages.jpg](evidence/budget-one-tap-pages.jpg): the first screen of the pages Budget opens.

## What works and stays

- The hero answers first: what is left to spend this month and the pace against the month.
- Categories, Health and Next month sit one tap apart on the same page.
- A category opens as a sheet over Budget, so closing it lands back where the person was.
- Arabic is mirrored and its figures are whole.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| See what is left this month | Plan, Budget | 2 | Met |
| Look at one category | Plan, Budget, the category | 3 | Met |
| See next month | Plan, Budget, *Next month* | 3 | Met, but its figures carry .00 (F2) |
| Change amounts | Plan, Budget, *Change amounts* | 3 | Met, but the page has no Back and shows the PC's tabs (F1) |
| This month in detail | Plan, Budget, *This month in detail* | 3 | Met, but it jumps to Money with no way back (F1) |

## Findings

- **F1. Budget's exits do not come back to Budget (bug).** *Fixed bills and savings* opens `/plan/recurring` with no Back. *This month in detail* opens Spending (`/birdview/expenses`) on the Money tab, with no Back and the PC's tabs (Spending, Compare periods, Reports). *Change amounts* opens *Fund your payday plan* (`/payday`) with no Back and the PC's tabs (Cash planning, Recurring, Loans).
- **F2. Decimals on big figures (bug, A16).** Next month shows 45,000.00, 25,599.00, +19,401.00 and every scheduled bill with .00. Edit plan shows "Spent 3,250.75".
- **F3. One figure, two colours (bug, A03).** Spending bars are rose on Budget but green on a category's sheet. "Ahead of pace: 70% spent, 13% of the month gone" wears a green rising arrow, and Health's used-up bar is green, so overspending reads as good.
- **F4. Words where the screen should lead.** Under the hero: "Room you don't use this month stays in your accounts…". On confirming: "Confirming turns on cash funding: it gives cash you already own a job and moves no money." The "1 change to look at" line explains itself again below. Payday shows its sum as a chain of outlined chips (=, +) instead of one answer. Fill rows carry five grey facts each.
- **F5. Small look faults.** At night the chosen segment (*Categories*) is gold with white text and hard to read. Edit plan's category names are underlined like web links. The *Fixed bills* card repeats 15,980 in its subtitle and its value.

## Proposed items (owner picks; at most five)

- **P1 (F1).** Budget's three exits say "‹ Budget" and come back to it, with Plan chosen and no PC tabs. Size S, bug.
- **P2 (F2).** Whole EGP on Next month and on Edit plan's "Spent". Size S, bug.
- **P3 (F3).** One colour meaning for spending and pace: a sheet's bar matches Budget's, and the pace line and Health's bar warn when ahead of pace or used up. Size S, bug.
- **P4 (F4).** The explanation lines move behind "?"; Payday's chips become one answer with its parts below; fill rows keep two facts. Size S.
- **P5 (F5).** A readable chosen segment at night; category names not styled as links; 15,980 shown once. Size S.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.
- Tap counts start from opening the app on Home.
- Budget's journeys (r43, items A–E) are not reopened here.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five. Built as IV-11W on `claude/phone-budget-look`. Tests: `tests/test_phone_budget_look.py`.
