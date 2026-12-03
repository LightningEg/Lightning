# Budget as a user lives it: need, understanding, clicks, then the look

Date: 2026-12-03 · Author/reviewer: Claude
Repository: app · Reviewed commit: 133c8deb8473c9f4083414cd694a73519e03bfde
Code: r43 · Status: gameplan agreed, audit in progress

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

## Findings

To follow.

## Validation and limits

To follow.

## Dated follow-ups

Append dated dispositions here; keep the findings above as written.
