# Two outside usability reports, checked against the app: what holds, what does not, and the polish plan

Date: 2026-12-18 · Author/reviewer: Claude
Repository: app · Reviewed commit: dbc7eab469d7523a31119357c5d6e800251232e1
Code: r65 · Pillar: feel · Status: built as IV-11AJ (merged #896–#900); small elements built in IV-11AK (#902)

## Scope and method

The owner shared two outside reports and asked for a plan that makes the app usable, uncluttered and styled on every
page, without taking the reports for granted: the *Lightning usability blueprint* (66 pages, reviewed commit
`c6b05ce0`) and *Spending and investments: a simpler Lightning* (18 pages; the blueprint's pages 16 to 31 repeat it).
Neither is kept in the repo; this report quotes what it uses.

Each claim was checked in the code and in the running app on the sample household:

- **Phone.** A dummy profile with `/demo` at 390 × 844. A crawl from Home plus `tools/phone_check.py`'s page list
  visited 141 pages, screenshotted each and measured browser-default styling (serif text, outset buttons, inset
  fields, default blue links) and sideways overflow.
- **PC.** `python -m lightning --demo` at 1440 × 900. A crawl visited 207 pages with the same measures, and 40
  main pages were screenshotted.
- **Code.** The figure definitions (`planning/domain.py`), the phone screens, the phone base template and the
  sections registry; the guideline sections A05, C01, C03, C04 and C09.

## Verdict on the reports

| Claim in the reports | Checked | Verdict |
|---|---|---|
| "Due before payday" differs between Plan and Money because of the gam'eya instalment | `planning/domain.py` `due_before_payday` adds the gam'eya instalments; `phone/screens/money.py`, `money_bills.html` and both `payday.html` show `payments_before_income_total` under the same label | **True.** Owner decision below. |
| A Spending category opens the budget sheet, not the month's payments | `ui/visuals.py:416`, `routes/birdview.py:68` link to `/budget/category/N/sheet` | **True but deliberate** (3G6, one sheet per category). The sheet already lists the month's payments and has *Edit limit*. Keep it; add *All payments* and keep the month on Back. |
| Phone headers stack an app bar, a title and tabs in three rows | 85 of 154 phone templates still open on their own big `<h1>` and seam, under the app bar's title | **True, and wider than the reports say** (F2). |
| Spending's calendar needs a typed month and *Show*; Compare shows four date fields | `/spending/calendar`, `/spending/compare` on phone and PC | **True.** Both break A05 and C04.6 ("never a typed date with a Show button"). |
| Holding detail repeats gain and return; Prices repeats its heading; investment income shows raw references | `/investments/holding/N`, `/investments/prices`, `/investments/report-detail` | **True.** |
| Dark landscape header on every page | Guideline A05 and C04.1: a soft brand wash, no meaning colour | **Conflicts with the guideline.** The owner likes the idea, not the execution (decision below). |
| Investments tabs become Portfolio · Returns · Planner · Prices | C03.3 and `ui/sections.py` | **Not adopted** (owner). |
| Three different counts (13 Home tasks, 7 Activity cards, 12 Weekly review) | The sample shows To do 6, Activity *To review 1*, Needs you 6 | **Partly true.** Home and Needs you agree; Activity's *To review* counts another set under a similar name (F6). |
| Activity slows 8.7× with 5,000 extra transfers; duplicate matching takes 4/5 of the time | Not re-measured | **Plausible, unverified.** Measure with skill `perf-check` before changing the matcher. |
| 59 controls under 24 px at 390 px; Goals has 31 | The crawl found at most 6 per page (Prices) | **Overstated for today's main.** Recheck with `tools/phone_check.py` after the structure pass. |
| "Prove one journey before redesigning all"; keep Back's selection; P0 trust before P1 design | Matches the owner's *Phone polish pass* rule (one tab per round, owner approves) | **Adopted.** |

The reports describe their HTML prototype; its fixed periods, page selector and whole-page privacy mask are not
product behaviour and are not copied.

## Findings of this review

| ID | Severity | Observation and expected behaviour | Evidence | Follow-up |
|---|---|---|---|---|
| F1 | medium | **The PC's section tabs leak onto phone pages.** `phone/base.html` includes `partials/section_tabs.html` on every page not opened from Budget, so phone forms show *Cash planning · Recurring · Loans* (Plan's phone tabs are Coming up · Recurring · Loans · Reserves) and *Import · Accounts · Held for others* (Money has no tabs). Phone tabs belong only on a section's own tab pages (C03.3); a leaf page has none. | `evidence/phone-2-pc-tabs-on-phone-forms.jpg` (pages 46, 47, 57, 65, 66, 71, 80) | IV-11AJ1 |
| F2 | medium | **Two page layouts on the phone.** The main slots open on the v2.0 hero; 85 templates open on a big title with a seam under the app bar's own title, so the name shows twice and the first field sits low. Some inner pages show the brand mark and no ‹ (Buy, Convert money, New account, Adjust balance, Cover this month, Change limit, Reimbursements, Compare periods, Fund your payday plan). C03.2: an inner page says "‹ Section  Page" in the app bar; C09.1: input is a sheet titled with a verb. | `evidence/phone-1-main-and-old-headers.jpg`, `phone-3-settings-and-forms.jpg` | IV-11AJ1 |
| F3 | low | **The chosen slot is wrong on some pages.** Licences, Reimbursements (Home chosen), the transaction sheet from Search and Spending calendar do not keep their section chosen (C03.4). | `evidence/phone-4-money-subpages.jpg` | IV-11AJ1 |
| F4 | medium | **One PC page has no styling.** `/birdview/class/N` (the class popup opened as a page) renders in the browser's default serif with a blue link. Every other crawled page uses the stylesheet. | `evidence/pc-1-unstyled-class-popup.jpg` | IV-11AJ1 |
| F5 | low | **PC pages without the answer-first header** (A05): Weekly review, Needs you, Reimbursements, Import your data, Financial assets, Target allocation and *Age of money and spending calendar* show a title alone, with no answer sentence and no dates. | `evidence/pc-2-headers-without-answer.jpg` | IV-11AJ2 |
| F6 | low | **Raw values on the phone.** The transaction detail's app bar is its reference (`OUT-2026-10-16-001`) and it shows "Recorded Today 13:59:54 UTC+00:00"; form fields prefill "650.00", "50,000.00"; Value updates shows "+2,400.00" (A16: whole EGP); Activity's *To review* reads like Home's *To do* but counts another set. | `evidence/phone-3-settings-and-forms.jpg`, `phone-4-money-subpages.jpg` | IV-11AJ1, IV-11AJ4 |

## Owner decisions (2026-12-18)

- **The banner.** The owner likes the artistic landscape banner but not the reports' version: "you do it better".
  The guideline changes first (A05 and C04.1, both repos), from an approved mockup; then the pages follow (IV-11AJ5).
- **Due before payday** includes the gam'eya instalments everywhere, as Plan and Safe to spend already count them;
  the bills-only figure is named *Bills and loans* (IV-11AJ3).
- **Tracking.** One item with steps (IV-11AJ), so the board stays under its cap of 20 open items.
- **Today.** Phone structure first (IV-11AJ1).
- **Tabs.** Investments keeps Holdings · Planner · Prices · Currencies. Spending gets a fourth tab, Calendar, which
  opens on the chosen month with no Show step; Age of money moves into Reports.

## Validation and limits

Browser evidence only, on sample data, in the default theme and English. Not checked: Arabic, dark themes, 200%
text, a real Android phone, TalkBack, and the performance figures (the reports' timings were not repeated). The style
crawl detects browser-default styling, not taste; "looks unfinished" was judged by eye from the screenshots.

## Dated follow-ups

None yet.
