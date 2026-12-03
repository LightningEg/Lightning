---
title: Payday opens from Budget on PC and phone, plans the salary that arrived and confirms in one step
type: polish
pillar: plan
size: M
model: opus
status: new
created: 2026-12-03
by: Claude
github: 827
---

## Report
[r43](r43-budget-need-understand-clicks/report.md) F1 (r40 M3). On the phone, Budget's banner *Plan this month's 50,000* opens the Plan tab's payday page, which plans all free cash (133,201), not the salary, and asks to *Turn on cash funding* two screens down before *Confirm cash assignments* appears: 3 taps, two screens of scrolling and a setting the user never chose. The PC Budget has no way in; the banner stays on day 16.

## Fix
Budget shows the payday step on both surfaces while the salary's month has no saved plan; it opens in Budget, leads with the salary received, and its one primary button confirms (cash funding, if needed, is turned on by that confirmation with a line saying so). The banner goes once the month is planned or dismissed. Test: Mohab's year confirms October's payday in one step on PC and phone; nothing moves before confirmation.
