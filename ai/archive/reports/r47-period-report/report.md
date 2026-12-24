# Can a historical report be reproduced after the ledger changes?

Date: 2026-12-03 · Author/reviewer: Codex
Repository: app · Reviewed commit: 26ccce0d
Code: r47

## Point 4 · Dates, ownership and valuation

The phone offered day pickers but truncated both selections to months. September 30 through October 1 included an October 2 expense and price change. Even September 31 could pass validation. The report now honors exact days, preserves month-only bookmarks, and caps the end at today. An invalid range shows a notice, the actual dates and the current-month selection together.

| Reopened report | Independent expectation | Result after correction |
| --- | --- | --- |
| First recorded day, September 30 | Bank opening 1,000 and existing shares costing 100 are opening wealth. Salary 70 is the entire increase. | +70 EGP |
| September 30 to October 1 | A 25 expense reduces the gain. Another person's 400 receipt adds nothing to income or owned wealth. | +45 EGP |
| September 30 to October 2 | A further 5 expense and a 50 price gain enter on October 2. | +90 EGP |
| Invalid or reversed range, with today set to November 5 | Current month through today, visibly identified | November 1–5 |
| A holding has a booked cost, then receives its first market price | A dated cost fallback permits an estimate. Later quotes apply only from their date. | The report names the holding valued at cost. |
| USD wallet, stale opening rate | The closing quote alone cannot establish the change. Posted income 70, outflow 0 and savings rate 100% remain known. | Missing date and currency pair shown. Supplying the opening rate yields +80 EGP, including 10 of FX gain. |
| Foreign fund, missing required rate | Both net worth change and investment result depend on the rate. | An explanation replaces the figure. Cash flow remains visible. |
| All USD 20 held for someone else, missing FX, personal EGP expense of 25 | No personal USD to convert. Repeat with one additional personally owned dollar to verify the boundary. | Change is −25 EGP in the first case and unavailable in the second. |

Previously, a missing valuation anywhere in the account could suppress the owner's change. The comparison now checks which quantities belong to the owner at each endpoint. Gross holdings can still need a price for the same date. Savings rate requires income and the optional gold comparison requires a gold price at both endpoints.

## Point 6 · Edits, retries and recalculation

The check reopened both October and November after every write. It independently summed the posted, owned expense lines in integer millionths of EGP for each period, then compared the HTTP report's money in, money out, net flow and change in net worth with those sums.

| Action | October expense | November expense |
| --- | ---: | ---: |
| Post a November 1 expense | 0 | 40 |
| Backdate it to October 31 | 40 | 0 |
| Correct the amount | 65 | 0 |
| Void the transaction | 0 | 0 |
| Import an October 31 bank expense | 19 | 0 |
| Submit the same confirmation again | 19 | 0 |
| Upload the same statement again and accept the proposed duplicate match | 19 | 0 |

The completed batch rejected the repeated confirmation. The re-upload proposed skipping the duplicate. Neither retry changed the ledger or the reopened totals.

## Profile

The benchmark uses the same September HTTP report before and after adding 3,000 balanced bank-to-broker transfers (6,000 ledger lines). Each size includes an expense edit from 31 to 42 EGP. The benchmark checks the returned figures on every request and measures five renders after a warm-up. Across two Cloud runs the smaller household had median times of 30–34 ms and the larger one 107–139 ms. The two investment snapshots accounted for 82 of 102 ms in the first instrumented build and 109 of 131 ms in the second. The HTTP timings include server-side rendering. Device drawing, concurrent writers and native storage encryption are outside this measurement.

[Regression scenarios](../../../../tests/test_period_report_ledger.py) · [Reproducible profiler](evidence/profile_report.py)
