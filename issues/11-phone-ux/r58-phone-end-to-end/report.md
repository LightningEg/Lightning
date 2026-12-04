# The phone end to end: would a user like it, and is it easy?

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 9b1a644 (main after #858)
Code: r58 · Pillar: feel · Status: built as IV-11AA

This is the ninth round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md)–[r57](../r57-remaining-pages-look/report.md). Every tab and deeper page has had its own round, so this one walks the five tabs as one app. It asks the owner's question of each screen: would a user like this, and is it easy to use? It looks for text that adds little, text that should be a visual, visuals to swap, and colours off their meaning. The owner also asked for a warmer greeting than a small grey line.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. The five tabs were captured in the default theme, Dendera night and Arabic. Evidence: [five-tabs-three-looks.jpg](evidence/five-tabs-three-looks.jpg) (Home, Budget, Plan, Money, Add from left to right; default, night, Arabic from top to bottom).

## What works and stays

- Home's ladder answers "am I OK today" at a glance, and the quick actions sit under it.
- Plan's timeline of bills before payday reads in three seconds.
- Money leads with Net worth and its two parts; Add opens on the keypad with *Log again* chips.

## Findings

- **F1. The greeting is the quietest thing on Home.** "Good evening" is 13 px grey over the name; nothing about the welcome feels warm.
- **F2. Budget's salary card is a table to add up.** "Salary arrived 45,000" is followed by five rows (Bills protected, To your plan, Emergency and goals, This month's plan, 28,148 stays free): the reader does the sums.
- **F3. Budget speaks in the app's own terms.** "6 limits could follow what changed", "5 untouched" and "Where unused room goes" need a "?" to be understood.
- **F4. Add's empty amount is rose (A03).** The big "0" wears rose before anything is typed, so the first thing a user sees reads as a loss or an error.
- **F5. Plan: one alarming icon for every bill; Ahead reads like notes.** A car loan, a gam'eya and electricity share one rose receipt. Ahead says "Lowest in December 2026: your safe to spend" and "Forecast inputs · 6 are old or missing".
- **F6. Home's To do row runs to three lines.** "NBE 3-year certificate 3,667 · 2 interest payments arrived".

## Proposed items (owner picks)

- **P0 (F1).** A welcome on a soft band that follows the time of day, with the sun or moon drawn larger, the name big in Ink and the date and payday under it. Changes guideline C11; lands in both repos.
- **P1 (F2).** The salary as one bar split into bills, plan, goals and free, with what stays free as the answer.
- **P2 (F3).** Plain words on Budget for the three lines.
- **P3 (F4).** The empty amount in Ink; the typed amount takes its kind's colour.
- **P4 (F5).** Each bill wears its kind's icon and colour; Ahead's lines give a plain answer.
- F6 is a one-line cut, fixed in the same build.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.

## Dated follow-ups

- 2026-12-04: filed. The owner picked the time-of-day band for P0 and all of P1–P4.
- 2026-12-04: the owner asked for the welcome to be artistic and catchy, then for the felucca to move: the card became a scene of the Nile at the hour in the theme's tints (picked over a sky gradient), the name in the brand gradient (picked over a script face or a written-in name), and the felucca drifts (still under reduced motion). Guideline C11.1 and A03's vivid gradient row changed in both repos. Built as IV-11AA on `claude/phone-end-to-end`. Tests: `tests/test_phone_end_to_end.py`. Evidence: [welcome-scenes.jpg](evidence/welcome-scenes.jpg).
- 2026-12-04: inbox finding fixed at once (owner's pick): Budget's Personal header read "0 of −6,718 spent" when the bills in planned categories were more than the plan; the everyday plan is now at least 0 (`lightning/planning/forecast.py`, test in `tests/test_phone_end_to_end.py`).
