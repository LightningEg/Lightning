---
title: Small elements read like a typed document; summaries above charts take a card's worth of space
type: polish
look: visual
pillar: feel
size: L
model: opus
status: building
created: 2026-12-19
by: Claude
github: 901
---

# Small elements, styled (follows IV-11AJ)

## Report

The owner, 2026-12-19, on two phone screens: the savings-rate card spends a sentence and a long list saying what its
line already shows ("mark the latest in one colour and the lowest in another, instead of occupying this much space"),
and "Includes 6,900 held for others." on Money "looks like something someone wrote in a Word file". Go file by file
and style these small elements. About 295 `phone-note` paragraphs sit in 113 phone templates.

Mockup: [small-elements.jpg](r65-usability-blueprint-review/mockups/small-elements.jpg), approved by the owner on
2026-12-19 ("approve all and look for more small elements simplification").

## The five styles

1. **A chart marks its own points.** The latest gets an Ink dot with its value, the lowest a Rose dot (Meadow where
   low is good); a small key under the chart. The month list folds under *Show the months*; "over time" leaves the
   title; the summary sentence goes.
2. **A fact with a figure is a soft-well row:** an icon tile, the figure bold first, › when it links, 44px tall.
3. **Help sentences move behind the heading's ? tip.**
4. **An empty card** has an icon tile, a bold line, one short sentence and one action.
5. **Good news** is a Positive tick line; a field hint sits tight under its field.

## Steps

- 11AK1 The five styles built once (macros, CSS), applied on Financial health and Money. Done when: both owner
  screens match the mockup on the phone, tests pin the marks and the row. (The PC's health chart already has axes,
  end labels and folded numbers; the marks are for the phone's small lines.)
- 11AK2 Spending, Budget and Plan pages, file by file. Done when: no `phone-note` there states a figure or a help line.
- 11AK3 Investments, Accounts, Gam'eya and Reserves. Same done-when.
- 11AK4 Settings, import and the rest; other small simplifications found on the way. Same done-when, and Mohab passes.

Built (2026-12-19): [11AK-built.jpg](r65-usability-blueprint-review/mockups/11AK-built.jpg). How: `partials/charts.html`
`marked_spark` and `charts.sparkline`'s `low`; `partials/facts.html` `fact_row`, `empty_card`, `good_line`; help moved
into the existing `phone/partials/tip.html`. Applied on Financial health, Money, Home, Bills, Plan, Recurring, Loans,
Coming up, Budget, Holding, Gam'eya, Reserves, Currencies, Change ownership, Settings, Ask AI, Payees, Rules, Import,
Compare, Reports, Activity, Catch up, Reimbursements, Held for others and physical accounts. Notes that stay are short
field hints, dates and statuses. Tests: `tests/test_small_elements.py`.
