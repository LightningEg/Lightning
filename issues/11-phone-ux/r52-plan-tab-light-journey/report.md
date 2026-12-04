# Plan on the phone: a light journey (taps, words, charts, flows)

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 2041e151eebb81746d099ad21b339aeef664d3df
Code: r52 · Pillar: everywhere · Status: owner picked P1–P5 (IV-11T)

This is the third round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md) (Money) and [r51](../r51-home-tab-light-journey/report.md) (Home). The direction, the method and the tap budget are the same. Plan answers "What is coming, and is it covered?" across four views: Coming up, Recurring, Loans and Reserves (guideline C11, screens 13–16).

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion, after IV-11S. Plan and every page it opens in one tap (14 screens) were captured in the default theme, Dendera night and Arabic. The forecast was also read directly on the same data, to check the figures each screen prints. Evidence:

- [plan-three-looks.jpg](evidence/plan-three-looks.jpg): Plan in full, default, night and Arabic.
- [plan-tabs.jpg](evidence/plan-tabs.jpg): Recurring, Loans, Reserves, *Due before payday* (`/plan/upcoming`) and Compare scenarios.

## What works and stays

- The hero leads with the answer: *Due before payday 3,980, Covered*. The timeline of dots puts the bills between today and payday.
- Before payday and After payday list each bill with one *Pay*, and a bill is paid in two taps.
- Recurring (*Every month 15,980*, then Bills and Income) and the loan card (2 of 24 paid, the next 2,500 on 5 Dec) read at a glance.
- Night and Arabic: no clipping, mirrored, the chosen tab in the theme's colour.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| What is due, and is it covered? | 1 (Plan) | 1 | Met, but the list leaves out the gam'eya (F1) |
| Pay a bill | 2 (Plan, Pay) | 2 | Met |
| See the month as a calendar | 2 (Plan, Calendar) | 2 | Met, but it lands on a second "Coming up" (F3) |
| See loans | 2 (Plan, Loans) | 2 | Met, but the ratios come before the loans (F5) |
| Refill the emergency fund | 3 (Plan, Reserves, Refill) | 2 | One over |
| Can I afford something? | 2, after scrolling past two screens | 2 | Below the fold, and on two entries (F4) |

## Findings

- **F1. *Due before payday* leaves out the gam'eya (figures disagree on screen).** The hero says "Due before payday 3,980 … After these you keep 51,420.11 safe to spend". The forecast takes off 3,980 of bills **and** the gam'eya's 2,000, due 5 Dec. The money is right: Safe to spend counts the gam'eya. The screen is not: 71,868 − 3,980 is not 51,420, and the instalment due tomorrow is not on the list. The figure also prints with piastres (51,420.11, A16: whole EGP).
- **F2. Three bill totals on neighbouring screens.** Plan's hero says 3,980 before payday, and its tiles say *Bills and loans · 30 days* 15,980. Their link, *Due before payday ›*, opens a page that leads with *Left to pay in December 5,980*. Each is right for its own window, but side by side they read as three answers to one question. The 30-day tiles also count January's rent, which falls after payday.
- **F3. Two pages claim *Coming up*.** `/plan` and `/plan/upcoming` both show the Coming up tab chosen. The second is titled *Cash planning*, has its own lead and the full tab row, and has no Back. Its one job is the calendar (the *Calendar ›* link), but it reads like a second Plan.
- **F4. Plan's second screen is a menu.** Under After payday sit five separate entries. *Would an extra purchase fit?*, then *Where cash is heading* (two text rows), *What is promised* (one row: *What you owe 71,000*, Money's figure, so one figure has two homes, A16), *Compare scenarios* (which repeats the purchase question) and *Forecast inputs*. Plan is 2.15 screens long, and the useful *Lowest point ahead 51,420* appears only inside the scenarios page.
- **F5. Loans and Reserves bury their answer.** Loans puts three debt ratios (35.6%, 76.9%, 5.6%) before the loans themselves. Its hero says 55,000 while the ratios say 71,000 owed, and the gam'eya is the difference (inbox r50 F6). Reserves is 2.25 screens. It prints *Set aside 20,000* three times and the top-up 5,404 twice, and it explains the target, the average spending and the Settings link in four more paragraphs.
- F6 (inbox). The Compare scenarios tabs (Cash planning, Recurring, Loans) lack Reserves. Its chart draws three unlabelled points under a top label of 71,889.
- F7 (inbox). Recurring's *Fixed costs to income 35.5%* sits alone in its card at the end (A16: pair it).

## Proposed items (owner picks; at most five)

- **P1 (F1).** *Due before payday* lists and counts the gam'eya instalment, so the hero reads 5,980 and "After these you keep 51,420" adds up. Figures in the line are whole EGP. Size S.
- **P2 (F2).** Plan keeps one window, *before payday*. The two 30-day tiles go, and payday's income already shows in After payday. Size S.
- **P3 (F3).** `/plan/upcoming` becomes the Calendar. It is titled *Calendar*, with Back to Plan, no tab row and no second lead, and it opens from *Calendar ›* and the hero's *›*. Size S.
- **P4 (F4).** One *Ahead* card replaces the five entries. *Lowest point ahead 51,420 · December* opens the forecast. *Can I afford it?* opens the one what-if page with *Buy something* chosen. *Forecast inputs* shows only when something is old or missing. *What you owe* goes, since Money is its home. Size M.
- **P5 (F5).** Loans and Reserves lead with their own answer. On Loans, the loans come first, the three ratios fold into one *How your debt compares ›* row, and the hero names the gam'eya it leaves out. On Reserves, each figure is printed once, and the explanations go behind a *?*. Size M.

## Validation and limits

- These are screenshots and a crawl on sample data, checked against the forecast on the same day (2026-12-04). Real devices check through #579 after the build.
- Tap counts start from opening the app on Home.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five, one pull request for the tab; built as IV-11T on `claude/phone-plan-light-journey`.
- 2026-12-04: built as IV-11T. Where the lowest point ahead equals Safe to spend (as on the sample data), the Ahead card's row reads *The months ahead* with no figure, the existing rule (IT-7BB) that the PC already follows. Budget's *Another date or account* link still answers on Plan until the Budget round.
