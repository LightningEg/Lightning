---
title: Pages on the phone and PC look unfinished and cluttered; one structure, one header, one figure per name
type: polish
look: visual
pillar: feel
size: L
model: opus
status: ready
created: 2026-12-18
by: Claude
github: 889
---

# Phone and PC polish pass (r65)

## Report

The owner: the app is still cluttered and several pages have no styling. [r65](r65-usability-blueprint-review/report.md)
checked two outside usability reports against the app and swept 141 phone and 207 PC pages on the sample household.
Only one page falls back to the browser's default styles (`/birdview/class/N`); the rest of "unstyled" is structural:
85 of 154 phone templates still open on the old big title under the app bar, the PC's section tabs leak onto phone
forms, inner pages lose their ‹, and one name ("Due before payday") holds two sums.

## Fix

Five steps, each one pull request (GitHub #890-#894 under #889). **Each visual step opens on a mockup the owner
approves before anything is built (owner rule, 2026-12-18).** Each ends with the owner's look on a phone or PC (the *Phone polish pass* rule:
screenshots in the default theme, one dark theme and Arabic; Mohab passes; A16 holds). The old path keeps working
until its replacement passes the same tests.

## 11AJ1 Phone structure: no PC tabs, one header, Back and the chosen slot · L
Mockup: [11AJ1-phone-structure.jpg](r65-usability-blueprint-review/mockups/11AJ1-phone-structure.jpg), approved by the owner on
2026-12-18 with the transaction named by its kind (*Money out*, *Money in*). Built: [11AJ1-built.jpg](r65-usability-blueprint-review/mockups/11AJ1-built.jpg)
(English and Arabic). How: `phone/base.html` gives ‹ to every page below a slot's top (`web._phone_back`), names the page
from its own `<h1>` (`lead_h1`), keeps the gear for a tab's own page; `partials/section_tabs.html` shows a row only on its
tab pages; `|prefill` drops a trailing .00 from form amounts; titles wrap to two lines, and under 360px ‹ drops its word.
`phone/base.html` stops including the PC's `partials/section_tabs.html`; a phone tab row comes from the sections
registry's phone tabs (C03.3) and shows only on a section's own tab pages, never on a form or a detail. The 85
templates that open on their own `<h1>` and seam move the name into the app bar ("‹ Section  Page", C03.2); forms
open on their first field, titled with a verb (C09.1). Inner pages that show the brand mark get their ‹. Every page
keeps its slot chosen (C03.4): Licences and Settings pages under Money, Reimbursements and Spending calendar under
their section. The transaction detail's app bar names the payee, not the reference, and drops the UTC time; form
fields prefill whole amounts. `/birdview/class/N` opened as a page gets the base layout. Done when:
`tools/phone_check.py` passes, a new test fails if any phone page renders `section-tabs` outside a section's tab
pages or a second `<h1>` under the app bar, and the owner approves the screenshots.

## 11AJ2 Spending journey: Spending, category, merchant, payment, and back · L
Mockup: [11AJ2-spending-journey.jpg](r65-usability-blueprint-review/mockups/11AJ2-spending-journey.jpg), approved by
the owner on 2026-12-18 once the PC Compare choices were two matching rows (Month · Quarter · Year, By category · By
payee) and Export CSV moved into the header; phone day tiles carry a dot on spending days. Built:
[11AJ2-built.jpg](r65-usability-blueprint-review/mockups/11AJ2-built.jpg). How: `sections.py` adds the Calendar tab
(`Tab.short` names Compare on the phone); `routes/analysis.py` reads the month from the period control and `?day=` for
the chosen day (`reporting.day_payments`), and Compare reads month, preset and the control's custom range; Age of money
is a card on Reports (`kind="days"`). A category opened from Spending carries `return_to`: its payment says ‹ Category,
both keep Money chosen, and `phone-nav.js` reopens a page reached by ‹ where it was scrolled to. Tests:
`tests/test_spending_journey_browser.py`, `test_cash_analytics.py`, `test_pc_analysis.py`, `test_phone_compare_dates_browser.py`.
The reports' pilot, inside the guideline. Spending gets four tabs: Spending · Compare · Calendar · Reports. Calendar
opens on the chosen month with no Show step, the selected day's payments under the grid (beside it on PC), "No
spending" on an empty day; Age of money moves into Reports. Compare drops the four always-open date fields for the
period control and a range in its picker, ranks by absolute change and says "New" when the earlier value was zero.
A category keeps the month it was opened in, lists that month's payments and keeps *Edit limit* as a separate action;
a merchant shows six comparable months and its payments; Back restores month, filters and scroll. The PC pages here
and the ones r65 F5 names get the answer-first header (A05). Done when: a browser test walks Spending → Food &
groceries → a payee → a payment and back twice with the month and scroll kept, on phone and PC. Needs 11AJ1 merged first.
The owner accepted Spending → category → payment and back as this journey on 2026-12-18; the payee page is left as
it is.

## 11AJ3 Due before payday means one sum · M
Mockup: [11AJ3-due-before-payday.jpg](r65-usability-blueprint-review/mockups/11AJ3-due-before-payday.jpg), approved by
the owner on 2026-12-18. Built: [11AJ3-built.jpg](r65-usability-blueprint-review/mockups/11AJ3-built.jpg). How: the
figure `payments_before_next_income` is `CashForecast.due_before_payday`, and the working's bills-only step is the new
figure `bills_and_loans_before_payday` (*Bills and loans*). Bills and Home's Pay a bill list the gam'eya rows from
`calendar.gameya_due` (`screens/money.py`), in Plan's Azure; a group holding one says *payments*. The PC card counts
and dots them (`visuals._gameya_before`). Test: `tests/test_due_before_payday_one_sum.py`.
`Due before payday` is `due_before_payday` (bills, loans and gam'eya instalments) on Plan, Money, Bills, Home and both
payday pages; the bills-only sum is named *Bills and loans* where it is still shown. Figure names in
`core/figures.py` and the glossary follow (IT-7BB: one name per figure). Done when: a fixture with a bill, a loan and
a gam'eya instalment before payday shows the same figure on every page that names it (skill `number-audit`).

## 11AJ4 Investments, de-cluttered · M
Mockup: [11AJ4-investments.jpg](r65-usability-blueprint-review/mockups/11AJ4-investments.jpg), approved by the owner
on 2026-12-18. Built: [11AJ4-built.jpg](r65-usability-blueprint-review/mockups/11AJ4-built.jpg). Owner decision
(2026-12-18): Planner and Targets count investments only; property and other owned assets (the family flat) stay in
What you own. How: both read `_investment_rows` (`owned.investment_holdings` drops class `OTHER`) and print the same
*Counted* line; the Planner's tick *Invest this every month* replaces the separate goal field. The holding page has
two cards (*Total return* only when sales or payouts make it differ); free cash and the risk-free rate are collapsed
and reached from More actions. *Old and new quote together* is a *was* beside a price that changed that day (the
online update saves directly, with no review step). Kept against the mockup, so nothing is lost: a fund or share can
still be valued by its total (folded under *Have the total instead?*), and *Each purchase* shows one purchase in another
currency, where its pound cost explains the return (BT-12AN). Tests: `tests/test_planner_targets_same_holdings.py`.
Holdings keeps its tabs (Holdings · Planner · Prices · Currencies). Holding detail shows the value once, the quote in
its currency beside the units, return labelled *since purchase*, and drops the repeated gain and return rows; a
missing cost never shows as zero. Prices: one heading, the date in the header, each currency beside its field, old
and new quote together at review. Income (`/investments/report-detail`) leads with its total and date range, newest
first, references inside the receipt. Planner: one editable amount, why one risk level gets the money, the excluded
holdings named before review. Done when: the owner approves the screenshots and the planner and targets pages name
the same holdings. Needs 11AJ1 merged first.

## 11AJ5 The landscape banner, done well · L
The owner likes the reports' artistic banner but not its execution. First a mockup (phone and PC, default theme, a
dark theme, Arabic): one landscape per section (the Nile for Home and Add, Cairo for Spending, Giza for Investments)
drawn in the brand's own palette, the title and figure on the calm side with the scene on the other, two heights
(overview and form), mirrored in Arabic, legible at 200% text, never behind the privacy eye. After the owner approves,
A05 and C04.1 change in both repos in the same session (`cmp` passes), then the header partials follow. Done when: the
guideline copies match and the header test checks both heights. Needs the owner's approval of the mockup, then 11AJ1
merged first.

Mockup: [11AJ5-landscape-banner.jpg](r65-usability-blueprint-review/mockups/11AJ5-landscape-banner.jpg), approved by the
owner on 2026-12-19, with the Prices day made one chip that opens the date picker (C04.6). Built:
[11AJ5-built.jpg](r65-usability-blueprint-review/mockups/11AJ5-built.jpg). How: `partials/landscape.html` draws the
Cairo and Giza scenes from theme tokens only; `partials/page_header.html` puts one at the end of the PC band
(`.topbar.has-landscape`), and the phone base places it inside the first `.phone-hero` once per page (filter
`with_landscape` in `web.py`), 96px in the hero's top corner, 116px in the `.phone-band` that opens Prices and Planner.
The Overview keeps its Nile scene; the Nile on Add is not built. Tests: `test_page_header.py`,
`test_phone_investments.py` (the scene once per page, mirrored in Arabic CSS).
