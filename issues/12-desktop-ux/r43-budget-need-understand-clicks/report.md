# Budget as a user lives it: need, understanding, clicks, then the look

Date: 2026-12-03 · Author/reviewer: Claude
Repository: app · Reviewed commit: 133c8deb8473c9f4083414cd694a73519e03bfde, with open pull requests #822 and #823 merged on top locally
Code: r43 · Status: need, understanding and clicks audited; the look's mockups follow

## Why this audit

[r32](../r32-budget-and-cash-planning/report.md) checked Budget's figures and bare pages; [r40](../../7-planning-import-and-search/r40-one-money-plan/report.md)
checked that figures agree across screens. This one asks the owner's four questions of every budgeting moment, in order:
**does the user need this? do they understand it? is it the cleanest and fastest way? is this the best it can look?**

## Owner direction (asked in this session, 2026-12-03)

| Question | Answer |
| --- | --- |
| Scope | **Budget plus its edges**: Budget on PC and phone, and where it hands off to Home, Cash planning and adding a spend |
| An element no question needs | **Hide, don't delete**: move it behind Budget settings or a "More" step; data and logic stay |
| Visual bar | **Free redesign mockups first**, then fit the guideline to the best design (guideline changes land in both repos, owner approves) |
| Who tests | **A first-week user and Mohab mid-year** |
| Base | **Main plus the open pull requests #822 and #823**, merged locally only; their authors fix their own CI failures |
| #822's new "plan is X above what you can plan" row | **One home, decided in this audit**: the figure gets one place and one name |

## Scope and method

1. **Moments and questions**, written before opening the app; each gets the place a user looks first and what a good answer is.

| # | Moment | User | The question |
|---|---|---|---|
| Q1 | Glance mid-month | Mohab | Am I OK this month? |
| Q2 | At the supermarket | Mohab | How much is left for groceries? |
| Q3 | Overspent | Mohab | I went over on eating out; now what? |
| Q4 | First run | new | Set me up a budget without homework |
| Q5 | Payday | both | Set next month's budget |
| Q6 | Tweak | Mohab | Raise transport by 500 |
| Q7 | Big one-off | Mohab | The fridge is not normal spending; leave it out |
| Q8 | Unspent | both | Where does what I did not spend go? |
| Q9 | Doubt | new | Why does it say this number? |
| Q10 | Look back | Mohab | Was this month better than last? |
| Q11 | Just spent | both | I added a spend; did the budget move? |
| Q12 | Boundary | both | Can I afford this? (Budget, Cash planning or Safe to spend: which answers?) |

2. **Four lenses, one score card per moment.**
   - *Need:* every element and concept on Budget (carryover, ceiling, rule, percentage, flexible, tracking, one-off, exclusions, suggestions, ...) maps to a question; one that maps to none is a hide candidate.
   - *Understand:* five-second test (answer readable on first screen, above the fold), jargon list, the same in Arabic.
   - *Clicks:* scripted Playwright journeys, PC 1366 x 768 and phone 390 x 800, counting clicks, keystrokes, screens and time to answer. Proposed targets: a question 0 clicks, a change 2 or fewer, a first budget 3 decisions or fewer.
   - *Look:* free mockups of the best budget screen (PC and phone), benchmarked against leading budgeting apps, then the guideline rules each mockup needs; A16 and Part C still gate what ships.
3. **Data:** Mohab's sample year on throwaway profiles, and a fresh profile for the first-week user. Evidence beside this report.

## Output and order of work

At most five items (the board holds 19 of 20); other findings are lines in `issues/INBOX.md`. Each moment becomes a Mohab step,
and the click counts a test that fails when a journey grows. Implementation order: hide and merge, then words, then flows, then the look;
one pull request each, checked with Mohab and A16.

## Assessment

The basics are good. The header sentence answers "am I OK?" with no clicks, the pace chart compares the month with
last month at a glance, and adding a spend on the phone takes three taps and a toast that says what it did to the
category ("Food & groceries: 1,729 over this month", with Undo). No figure is wrong in the ledger.

What lets the user down is **too many names for "what is left"** and **too many things on the page**. On one
mid-October day Budget, Home and Cash planning show eleven "left" figures under eleven names. The PC leads with
*Left in plan 11,652* while the phone leads with *Left for everyday 8,282*. *Not yet given a job −2,156*, *Plan 2,156 less*
and #822's *Your plan is 2,155.73 EGP above what you can plan* are one fact said three ways. Of the twelve
moments, three have **no answer on Budget at all**: payday (Q5), a one-off purchase (Q7) and unspent money (Q8).

Order: one name and one home per figure (U1); then take off what nobody asks for (N1); then the three missing answers (F1-F3).

## Score card

Mohab's sample, today pinned to 16 October 2026 (September 3-16's spending repeated in October, plus more eating out),
and 2 October for payday; a fresh profile for the first-week user. Clicks count taps and clicks, plus typed fields and
whether the answer sits above the fold (PC 1366 x 768, phone 390 x 800). Verdict: ✓ answers well, ◐ answers with friction, ✗ no answer on Budget.

| # | Moment | PC | Phone | Verdict and why |
|---|---|---|---|---|
| Q1 | Am I OK? | 0 | 0 | ◐ Answered at once, but the PC leads with 11,652 and the phone with 8,282 |
| Q2 | Groceries left? | 0 + scroll | 0 + 2 screens | ◐ The PC's category list starts below the fold; the phone lists the healthiest categories last |
| Q3 | Overspent | 3 | 2 + scroll | ◐ The PC folds the suggestions; the phone's one-tap "Move 1,366 from Entertainment" opens a sheet of eight sources with decimals ([q3](evidence/q3-overspend.jpg)) |
| Q4 | First budget | 1 + 1 field | 1 + plan page | ◐ The PC asks for a "Spending group" and shows nine toolbar controls and an empty "Spending by group" card on a page with no plan ([q4](evidence/q4-first-run.jpg)) |
| Q5 | Payday | none on Budget | 3 + 2 screens | ✗ The phone banner "Plan this month's 50,000" opens a plan of 133,201 in cash, under the Plan tab, and asks to "Turn on cash funding" before it can confirm ([q5](evidence/q5-payday.jpg)) |
| Q6 | Raise a limit | 3 + 1 field | 3 + 1 field | ◐ Works. The PC popup has four ways out (Back, Budget, expand, close); "Stop tracking" and "Leave outside the budget" sit side by side ([q6](evidence/q6-limit.jpg)) |
| Q7 | One-off purchase | none | none | ✗ Only a whole category can be left out, or the purchase paid from a reserve inside its transaction page. The averages' outlier prompt ("includes a 6,500 purchase on 20 July") is the right idea in the wrong place |
| Q8 | Where does unspent go? | none | none | ✗ The answer is one Carryover checkbox in Budget settings; Budget never says |
| Q9 | Why this number? | 1 | 1 | ◐ The PC's working shows a stray "Open its page" and then repeats "Spent 26,109 of 37,761"; the phone's sheet lists the parts but not the result, 8,282 ([q9](evidence/q9-why.jpg)) |
| Q10 | Better than last month? | 0 | 1 | ◐ PC ✓ (the chart's September line, "+3,856 against September by day 16"). The phone's Spending view has no same-day comparison and labels 26,559 "Everyday spending" while its hero says 11,469 |
| Q11 | Did my spend count? | not measured | 3 + 1 field | ✓ The toast names the category and what is left or over, with Undo ([q11](evidence/q11-just-spent.jpg)) |
| Q12 | Can I afford this? | 2 + 1 field | 3 + 1 field + scroll | ◐ Budget never links to the check (only Ask AI's menu does). Its answer gives two conditional answers in one sentence, with decimals: "You keep 81,455.49 safe to spend today. If this purchase is already budgeted…" |

## Findings

Severity: high = a wrong figure; medium = a contradiction, a dead end or a missing answer; low = polish.

### Understand

| ID | Severity | Observation and expected behaviour | Evidence |
|---|---|---|---|
| U1 | medium | **Eleven names for "left".** Left in plan 11,652 · for everyday 8,282 · Left for everyday 8,282 · Budget until payday 8,282 · spending allowance / spending budget 5,282 (afford) · Everyday plan 19,301 · Safe to spend 84,455 · Free cash · Cash available to assign 133,201 · Left unassigned 82,455 · Not yet given a job −2,156. "Not yet given a job −2,156" (PC hero), "Plan 2,156 less to keep 14,395 a month" (card) and "Your plan is 2,155.73 EGP above what you can plan this month" (#822, both surfaces) are one fact. **Expected:** one lead figure on both surfaces, one name each, one home for the plan-above-income fact; the Glossary decides the names | [q1](evidence/q1-glance.jpg), [q9](evidence/q9-why.jpg) |
| U2 | medium | **The phone's Personal card does not add up.** Its header says "11,019 of 19,301 spent" (everyday only), but its rows include Housing & rent and Loan payments and add up to 26,109 of 37,761. The Spending view's "Everyday spending this month 26,559" counts the bills too. **Expected:** the header and the rows count the same thing, and bills sit with "Fixed bills and savings" | [phone](evidence/phone-budget-full.jpg) |
| U3 | low | **Colours change meaning between surfaces.** The PC draws spending in pink; the phone draws it in green until over plan; amounts left on the phone have no "left" word ("23", "150") | [PC](evidence/pc-budget-full.jpg), [phone](evidence/phone-budget-full.jpg) |
| U4 | low | **Decimals on big figures (A16 "Whole EGP")**, added by #822 and #823: 2,155.73 and 81,455.49 in both languages; the cover sheet's "1,366.00 EGP" and "Entertainment → 3,706.00" too | [q3](evidence/q3-overspend.jpg) |

### Need

| ID | Severity | Observation and expected behaviour | Evidence |
|---|---|---|---|
| N1 | medium | **The PC Budget answers each question two or three times.** The "Everyday spending" card repeats the chart (11,019, 2,147 over pace); "Spending by group" repeats "Spent of plan" and hides the edit links there; "Plan leaves to save" is a savings-rate figure with its own home in Limits; the toolbar has nine controls, among them All time, This year and Custom on a monthly plan. **Expected (owner: hide, don't delete):** keep the hero, the chart, the suggestions and one category list; move the rest behind Budget settings or "More" | [PC](evidence/pc-budget-full.jpg) |
| N2 | low | The phone lists categories with nothing planned and nothing spent ("Fees & charges 0 of 23", "Zakat 0 of 333"), which the PC folds as "4 untouched". The phone's "Plan this month's 50,000" banner is still there on day 16 | [phone](evidence/phone-budget-full.jpg) |
| N3 | low | Budget settings holds an Emergency fund setting (months of income or spending), which belongs in Safety | settings text |

### Flow (missing answers and long paths)

| ID | Severity | Observation and expected behaviour | Evidence |
|---|---|---|---|
| F1 | medium | **Payday is a detour (Q5).** The phone: Budget banner → Plan tab → scroll two screens → "Turn on cash funding" → "Confirm cash assignments". It plans all free cash (133,201), not the salary the banner names (50,000). The PC Budget has no payday entry. **Expected:** payday opens from Budget on both surfaces, plans the salary that arrived, and confirms in one step with no opt-in setting in the way (r40 M3) | [q5](evidence/q5-payday.jpg) |
| F2 | medium | **No one-off (Q7).** A fridge in Shopping becomes an overspend whose only offer is moving money from other categories. **Expected:** the overspend row offers "It was a one-off": pay it from a reserve, or keep it out of this month's limit and the averages, as the averages' outlier prompt already does | code: `partials/budget_exclusion_action.html` |
| F3 | medium | **Budget never says where unspent money goes (Q8)**, and never offers the afford check (Q12). **Expected:** one line under the hero says what happens at month end (carry over or not, from the setting), and "Can I afford…?" opens the check, prefilled for the month | [PC](evidence/pc-budget-full.jpg) |
| F4 | low | **The overspend cover asks twice (Q3).** The button already names the source, then the sheet asks again with eight radio options. **Expected:** the named button confirms in one tap; "Other source" opens the list | [q3](evidence/q3-overspend.jpg) |
| F5 | low | **The working sheets miss the answer (Q9):** the phone's sheet ends without "= 8,282"; the PC's shows a stray "Open its page" and then repeats the line below it | [q9](evidence/q9-why.jpg) |

### Arabic (lines for the inbox)

"خلي الموعد زي ما هو" (*keep the appointment as it is*) is the button for keeping an estimate; "الملء بيوري" translates "Fill" word for word; "خطة اليومي" and "المنفق" mix formal and spoken Arabic beside "اتصرف" ([Arabic](evidence/phone-budget-arabic.jpg)).

### What works and stays

The answer-first header sentence; the pace chart with last month's line; the overspend suggestion that names its source;
the category sheet's pace line and last payments; the Add sheet's "Log again" chips; the toast after saving with its
budget effect and Undo; the averages' outlier prompt; Cash planning's "Budget until payday 8,282", which matches Budget.

## Proposed items (owner picks; at most five)

The board holds 19 open items against a limit of 20, so none is filed until it is picked. Everything not picked becomes a line in `issues/INBOX.md`.

| Item | What | Findings | Size |
|---|---|---|---|
| A | One lead figure and one name per "left" figure on Budget, Home and Cash planning; the plan-above-income fact in one place | U1, U4, F5 | M |
| B | Budget diet: hide the repeats and the toolbar's rare controls (owner: hide, don't delete) | N1, N2, N3 | M |
| C | The phone's Personal card and Spending view count what their labels say; one colour meaning | U2, U3 | S |
| D | Payday from Budget in one step on both surfaces | F1 | M |
| E | Three missing answers on Budget: "It was a one-off", where unspent money goes, "Can I afford…?"; the one-tap cover | F2, F3, F4 | L |

The look (free mockups, then the guideline rules they need) is the next step of this audit and builds on A and B.

## Validation and limits

Evidence: scripts in [evidence/flows/](evidence/flows/). `python host.py 2026-10-16 8771 8772` serves Mohab's year as PC and phone
(add `fresh` for an empty profile); `node flow.js <name> <base> <phone 0|1> go:/budget click:<text> …` counts clicks and
screenshots each step. Browser evidence: Chromium through Playwright, on the Linux server pages, not the Windows app or a phone.
Not checked: screen readers, the Windows WebView, a real Android device, Arabic beyond the phone's Budget page, and anything
after a full month closes (the month-end review).

## Dated follow-ups

Append dated dispositions here; keep the findings above as written.

- **2026-12-03, owner:** build all five, budget first, less important items parked. A = IV-12AN (#824): *Left in plan* and *Left for everyday* side by side at equal size. B = IV-12AO (#825), C = BV-12AP (#826), D = IV-12AQ (#827), E = NF-12AR (#828, steps #829-#832). The decimals point (U4) was raised on #822 and #823 for their author. Mockups: Budget on PC and phone.
- **2026-12-03, the look:** free mockups of Budget on PC and phone (a private design canvas shared with the owner) follow items A to E: two equal lead figures with the equation under one bar (11,652 left in plan − 3,370 bills still to pay = 8,282 left for everyday), *Needs you* rows whose named button covers in one tap beside *It was a one-off*, one *Everyday* list that adds up to its header, a *Bills* list (paid rows muted, due rows dated), the purchase check and the month-end line on the page, and a toolbar of the month and ⋯ only. Guideline rules they need: (1) a plan page may lead with two figures of equal size when one follows from the other by a printed equation (A08/A09); (2) a paid bill reads Muted with "Paid <date>", a due one Ink with "Due <date>" (A11); (3) Budget's period control is the month alone, other periods under ⋯ (A05). Each lands in both repos once the owner approves.
