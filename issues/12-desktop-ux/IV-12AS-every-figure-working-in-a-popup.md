---
title: Every headline figure opens its working in a pop-up, as Budget's lead does
type: polish
pillar: understand
size: M
model: opus
status: new
created: 2026-12-03
by: Claude
github: 839
---

## Report
Owner, 2026-12-03, signing off IV-12AN: Budget's calculation pops up from one *How it adds up* button; asked where that applies, the owner chose "every figure, every page". Today A08.1 opens a figure's working under it, inside its card, which pushes the page down (Overview, Cash planning, Safety, Investments, the KPI cards).

## Fix
- `working_panel(..., pop=True)` (`lightning/ui/templates/partials/charts.html`) everywhere a Lead or KPI opens its working: the figure stays the control (`popovertarget`), the working opens above the page and Escape or a click outside closes it.
- Guideline A08.1 *How it adds up* changes from "under the figure in its own card" to the pop-up, in both repos in the same pull requests; the inline script in `base.html` that opens panels goes once no page uses it.
- The phone keeps its sheets (C06.1): a sheet is already a pop-up.

## Done when
Every PC page with a Lead or KPI opens its working in the pop-up; `tests/test_figure_working.py` checks it; A08.1 says so in both guideline copies.
