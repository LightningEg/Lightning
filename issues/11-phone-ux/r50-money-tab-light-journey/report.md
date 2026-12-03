# Money on the phone: a light journey (taps, words, charts, flows)

Date: 2026-12-03 · Author/reviewer: Claude
Repository: app · Reviewed commit: 3f237dde9cec4532d503b59c989a408174e37041
Code: r50 · Pillar: everywhere · Status: audited; waiting for the owner's pick of P1–P5

First round of the owner's phone polish pass (owner decision "Phone polish pass", `ai/PROJECT_OVERVIEW.md`, 2026-12-03). Each phone tab is judged by what the user comes to do, how many taps that takes, which words and charts carry nothing, and how it looks. Up to five fixes, which the owner approves before any code. The status bar is fixed separately (BV-11Q).

## Owner direction (2026-12-03)

- "I don't want the user to click 3 times to reach somewhere important." Tap budget from opening the app: daily tasks on opening or 1 tap; weekly and monthly 2; occasional 3.
- Plain text-link pages ("Reports and reviews") are disliked: such pages are removed, and their links move to the parent as shortcuts with a live figure.
- Detect useless text and confusing charts. Text is cut hard; longer help goes behind a "what is this?" pop-up. A chart must read in 3 seconds, answer its page's question and carry its key figure.
- "What matters to me is that the user has a light, simple journey."

## Method

Phone app on a dummy profile with the sample household (`/demo`), 390 × 844, reduced motion. A crawler followed every link from `/money` two taps deep (199 screens) and recorded each screen's tap depth. Every screen was captured in the default theme, Dendera night and Arabic. The capture script (Playwright, the same profile setup as `tools/phone_check.py`) was a one-off and is not kept. Evidence:

- [money-first-screens.jpg](evidence/money-first-screens.jpg): the first screen of the ten pages discussed below, as a user sees them on opening.
- [money-three-looks.jpg](evidence/money-three-looks.jpg): Money in full, default, night and Arabic.
- [financial-health-full.jpg](evidence/financial-health-full.jpg), [investments-full.jpg](evidence/investments-full.jpg), [reserves-full.jpg](evidence/reserves-full.jpg): the three longest pages in full.

## What works and stays

- The ladder (What you own → What you owe → Net worth) answers first, and each rung opens its sheet.
- Accounts rows with bank marks, Activity with In and Out tiles, and Bills grouped by This week / Before payday / After payday all read at a glance.
- Night and Arabic: no clipping, mirrored correctly, figures in Arabic digits. Nothing to fix here beyond the shared findings.

## Journeys and taps (from opening the app)

| Journey | How often | Budget | Today | Path today |
|---|---|---|---|---|
| Log an expense | daily | 1 | 1 | Add |
| Balance of the cash wallet or Vodafone Cash | daily | 1 | **2** | Money → All 7 (the card shows only the four largest) |
| Where did the money go | weekly | 2 | **3** | Money → Reports and reviews → Spending |
| Weekly review | weekly | 2 | **3** | Money → Reports and reviews → Weekly review |
| How the month went | monthly | 2 | **3** | Money → Reports and reviews → Report |
| Bills before payday | monthly | 2 | 2 | Money → Coming up (Home links it too) |
| A goal or reserve | occasional | 3 | 2, but lands in Plan | Money → Goals and reserves |
| Fix an expense's category | occasional | 3 | 3 | Money → All transactions → the row |
| Read the year | occasional | 3 | **4** | Money → Reports and reviews → Report → Change |

Five journeys are over budget, and three of them are over only because of the "Reports and reviews" menu page. "How much can I spend today" is Home's and is measured in the Home round.

## Findings

### Flow: taps and getting lost

- **F1 A menu page costs a tap.** `/money/reviews` holds four text rows and nothing else (first-screens 2). Its "Cash planning" row repeats the Plan tab.
- **F2 Three Money rows send you into Plan, with no way back.** "What you owe" opens `/plan/loans`. Its header says *Plan* and the Plan tab lights up (3). "Goals and reserves" opens `/plan/reserves`. That page is titled **Financial health** and the Plan tab lights up (4). Spending (8) and Zakat (7) open with no back link either. The only way back is the system Back key or the tab bar, which loses your place.
- **F3 "Health and planning" is a drawer, not a section.** Seven plain rows with no marks (1): Financial health, What you owe, Goals and reserves, Money held for others, Zakat, Reports and reviews, Coming up. The other cards on the page have marks and figures. These rows are the "unstyled" look the owner objected to.
- **F4 The daily accounts hide.** Money's Accounts card lists the four largest balances. A locked 3-year certificate leads, and the cash wallet and Vodafone Cash, the accounts touched every day, sit behind "All 7".

### Figures that disagree (one figure, one home)

- **F5 The same label, two values.** Money's Investments row says *Portfolio value 177,903*. Investments' hero says *Portfolio value 168,840 as of 30 Nov*, and its own chart ends at 177,903. Codex PRs #843 and #844 are changing these figures now, so the fix waits for them.
- **F6 What you owe 71,000 opens "Loans still to pay 55,000".** The page doesn't count the gam'eya's 16,000, and nothing says so.
- **F7 Duplicates on Money itself.** What you owe 71,000 appears on the ladder and again in the drawer. Money held for others 10,000 appears in the Accounts note and again as a row.
- **F8 Spending repeats a line.** "Against your usual month +1,410 (+6%)" and "Against October 2026 +1,410 (+6%)" are identical when the usual month is last month (8).

### Text that says nothing (cut, or turn into a figure)

| Where | Text | Do |
|---|---|---|
| Money › Activity | "Everything that moved" | Cut; show "5 this month" |
| Money › Health and planning | "Where you stand overall" | Cut with the drawer (F3) |
| Money › Investments | "Portfolio value · Holdings, prices and what changed" | Cut to the figure and its change this month |
| Reports and reviews | "How a month or a year went", "Where the money went", "The week in a few minutes" | Removed with the page (F1); each becomes a live figure |
| Financial health | "Balances as of today · savings rate from November 2026"; the lone "As of today" chip; the closing note "Limits only compare figures you already have…" | Cut |
| Financial health › Emergency fund | "Needs you · As of today · months of average monthly spending · 3.7 months in cash you own", next to **0.8 months** | One line: "0.8 of 6 months" (0.8 and 3.7 side by side read as a contradiction) |
| Weekly review | "Native alerts require an unlocked app session and notification permission."; "I reviewed the remaining decisions. They stay visible until resolved." | Cut; a plain "Done for this week" button |
| Zakat | "As of today" | Cut |
| Reserves › Refill in instalments | Seven months of "Emergency fund after 78,677 EGP · Expected by payday after +1,743 EGP · Lowest point ahead +1 EGP" | Fold behind "See month by month"; lead with "Refill 5,404 a month, done by July" |

### Charts that confuse

- **F9 Savings rate over time** (Financial health) draws a two-point line under a "June 2026 · November 2026" header. Show it only from 3 months of data; until then, show the one figure against last month.
- **F10 Investments "Six months, from 0 to 177,903"** starts at zero for the months before the first holding, so it looks like a 177,903 jump. Start it at the first month with holdings.
- **F11 The allocation is drawn twice** on Investments: once as the hero's bar and once as a donut with the same three percentages. Keep the bar and drop the donut.

### Answers below the fold

- **F12 Zakat leads with a setup form** ("Your zakat day", an empty date field, Save). The answer, *Zakat due 0, below the nisab*, sits at the bottom. Lead with the answer; the zakat day is a setting.
- **F13 Reserves** (reserves-full.jpg) is 2,500 px long. Refill, the instalment table, the emergency fund details and the empty Goals card follow one another, and the only action is half-way down.

## Proposed items (owner picks; at most five)

| # | Item | Fixes | Journeys after |
|---|---|---|---|
| P1 | **Money without menus.** Replace "Health and planning" and the Reports and reviews page with two marked cards. **Reports**: Report (+37,645 this month), Spending (25,654 in November), Weekly review (1 to match). **Plans**: Bills (3,980 before payday), Goals and reserves (20,000 set aside), Financial health (2 to watch), Zakat (due or not). Each row gets a mark and a live figure. Duplicate rows go (What you owe, Held for others, Cash planning). `/money/reviews` is removed, with a redirect to `/money`. | F1, F3, F7 | Spending, Weekly review and Report 3 → 2; the year 4 → 3 |
| P2 | **You stay where you tapped.** Pages opened from Money keep Money's tab, a "‹ Money" back link and their own title: Loans, Reserves (no more "Financial health"), Spending, Zakat. Shared with the other tabs through the section registry. | F2 | No dead ends |
| P3 | **The accounts you use first.** Money's card shows the accounts with the most recent activity this month, not the largest balances. A locked certificate never leads. | F4 | Daily balance 2 → 1 |
| P4 | **Cut the words and charts that say nothing.** The text table above, F8–F11, and the "what is this?" pop-up for the help that stays. | F8–F11, text table | — |
| P5 | **Answers first on Zakat and Reserves.** Zakat leads with what is due. Reserves leads with "Refill 5,404 a month, done by July" and its button, and the instalment table folds away. | F12, F13 | — |

F5 and F6 are wrong-figure findings and get items at once, by the repo's rule. They wait for Codex PRs #843 and #844 to land so the same figures aren't changed twice. Until then they are lines in `issues/INBOX.md`.

## Validation and limits

- Sample household only. Tap counts are measured from links, not from a person's thumb.
- Paid themes other than Dendera night, and 320 px widths, are covered by `tools/phone_check.py`, which this audit didn't change.
- Home, Plan, Add and Budget are later rounds. Where a Money finding sits on a shared page (Spending, Reserves), its fix lands once and serves both.

## Dated follow-ups

- 2026-12-03: filed; waiting for the owner's pick of P1–P5.
- 2026-12-03: the owner picked all five, one pull request for the tab; built as IV-11R on `claude/phone-money-light-journey`, with the owner's later ask that tab tracks and row chips are never grey (guideline 3.48).
