# The deeper pages on the phone: Investments, Financial health, Zakat, Reports

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 0d72ff3 (main after IV-11X)
Code: r56 · Pillar: understand · Status: built as IV-11Y

This is the seventh round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md) (Money), [r51](../r51-home-tab-light-journey/report.md) (Home), [r52](../r52-plan-tab-light-journey/report.md) (Plan), [r53](../r53-add-tab-light-journey/report.md) (Add), [r54](../r54-settings-light-journey/report.md) (Settings) and [r55](../r55-budget-look/report.md) (Budget). It covers the pages people open now and then: Investments, Financial health, Zakat and the money report.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. Each page, and every page it opens in one tap, was captured in the default theme, Dendera night and Arabic. Evidence:

- [deeper-pages-three-looks.jpg](evidence/deeper-pages-three-looks.jpg): the four pages in night and Arabic.
- [deeper-pages-one-tap-pages.jpg](evidence/deeper-pages-one-tap-pages.jpg): the first screen of the pages they open.

## What works and stays

- All four are two taps from opening the app (Money, then the row) and say "‹ Money".
- Investments leads with the portfolio value, its change and the mix; a holding leads with what it is worth today.
- Night and Arabic read well, the chosen segment included.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| See what my investments are worth | Money, Investments | 2 | Met, but the page is about 2,900 px long (F1) |
| Look at one holding | Money, Investments, the holding | 3 | Met |
| Dividends and interest | Money, Investments, *Income collected* | 3 | Met, but no Back and the PC's tabs (F5) |
| Am I financially healthy? | Money, Financial health | 2 | Met, but bars mislead (F2) |
| How much zakat is due? | Money, Zakat | 2 | Met, but the answer shows twice (F3) |

## Findings

- **F1. Investments is long and explains itself (A16).** The title is cut to "Investmen…". The "Last 2 months" chart labels its axis "10 2026 · 11". *What changed* lists zero rows (Exchange rates 0, Gain from sales 0) with paragraphs under them. *Intended horizon* reads "Unassigned 100%" with a hint. *Income collected* is a chart with one bar, and a footer says the planner is best on the PC.
- **F2. Financial health: colours off their meaning (bug, A03).** Every ratio bar is azure whether good or bad; Emergency fund 0.8 months is rose text over a blue bar. *Needs you* repeats Emergency fund, which *Cushion* shows just below. *Savings rate over time* repeats 45.2% three times and its header says June–November over two months. An "As of today" chip sits alone at the end. Its Reserves tab jumps to Plan.
- **F3. Zakat: one figure, two places (A16).** Zakat due 0 shows in the hero and again in the card. Zero rows (Gam'eya 0, Debts 0) fill the list. Opened without `return_to`, it shows the PC's tabs (Import, Accounts, Held for others, Zakat) and no Back.
- **F4. Reports: one name, two numbers.** The money report says Savings rate 66% for its period while Financial health says 45.2%, with nothing naming the period. An orphan line "Holdings valued at cost · NBE 3-year certificate" stands under the totals.
- **F5. Small faults on the one-tap pages.** Dividends and interest has no Back and the PC's tabs, with only "No matching posted transactions." Prices cuts a holding name over its price field. An account's card shows "In this month 0 · Out this month 0" and a broken bank logo. *Zakat settings* is cut in the title.

## Proposed items (owner picks; at most five)

- **P1 (F1).** Investments answer-first and shorter: full title, month names on the chart, zero rows and explanations behind "?", one-bar chart as a line. Size S.
- **P2 (F2).** Financial health bars tone by meaning (good, watch, bad); Emergency fund shown once; savings rate over time without repeats and a true header; Reserves stays on the phone. Size S, bug.
- **P3 (F3).** Zakat due once; zero rows folded; Back and no PC tabs when opened directly. Size S.
- **P4 (F4).** The money report names the savings rate's period and drops the orphan holdings line. Size S.
- **P5 (F5).** Dividends gets Back and no PC tabs; Prices fits its names; zero month figures and broken logos hidden; titles not cut. Size S, bug.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.
- Tap counts start from opening the app on Home.
- No figure was found wrong; F4 is about naming, not the calculation.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five. Built as IV-11Y on `claude/phone-deeper-pages`. Tests: `tests/test_phone_deeper_pages.py`. The NBE logo on an account was small, not broken; left as it is.
- 2026-12-04: the inbox line from this round (*See them* listed no certificate interest) fixed in `InvestmentService.report_transactions`; test `test_see_them_lists_the_income_the_card_adds_up`.
