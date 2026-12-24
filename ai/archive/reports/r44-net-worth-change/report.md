# Does the period report explain the change in net worth?

Date: 2026-12-03 · Author/reviewer: Codex
Repository: app · Reviewed commit: 3f237dde9cec4532d503b59c989a408174e37041
Code: r44

## Findings

1. **Desktop understated the gain by EGP 700 after the last debt was repaid.** When closing debt was zero, Overview substituted the change in assets for the change in net worth. The phone used net worth at both dates. For October the desktop showed a gain of 1,150 and Other changes of −700. The ledger and phone showed a gain of 1,850 and Other changes of zero. The debt repayment reduced cash and debt equally. Overview now uses the net worth service for its period comparison regardless of closing debt.
2. **The rounded explanation could disagree with its headline.** In a second household, cash flow of 10.40 and a foreign-cash revaluation of 1.45 produced a gain of 11.85. Rounding the three rows separately showed 10 + 0 + 1 under a headline of 12. Both templates now use Lightning's largest-remainder rounding for the three displayed rows. The displayed parts are 10 + 0 + 2. The underlying report retains the exact amounts.

## Ledger check

The test fixes today at 31 October 2026. At 30 September the household had 10,700 in the bank, 200 in a wallet, ten shares worth 100 each and a personal debt of 700. Opening net worth was 11,200. Each row below is a cumulative October result in EGP, checked against the services immediately after the event.

| Event | Expected and observed net worth | Net flow | Market moves | Other changes |
| --- | ---: | ---: | ---: | ---: |
| Opening position | 11,200 | 0 | 0 | 0 |
| Salary of 2,000 | 13,200 | 2,000 | 0 | 0 |
| Food expense of 350 | 12,850 | 1,650 | 0 | 0 |
| Move 500 from bank to wallet | 12,850 | 1,650 | 0 | 0 |
| Ten shares rise from 100 to 120 | 13,050 | 1,650 | 200 | 0 |
| Sell four shares at 120 | 13,050 | 1,650 | 200 | 0 |
| Repay the final 700 of debt | 13,050 | 1,650 | 200 | 0 |

The transfer left 11,850 in the bank and 700 in the wallet. Selling four shares realized 80 of the existing gain and left 120 unrealized. The second household independently checked a nonzero Other changes amount using one dollar of cash and dated exchange rates of 50 and 51.45.

## Validation and limits

The regression tests build disposable profiles, post transactions through the application services and request both the desktop Overview and phone Report. They check independently calculated amounts, the report contexts and rendered HTML. Other changes remains a residual, so agreement with the headline alone cannot establish correct attribution for an untested transaction type. Coverage here is for these households and web routes. Native app packaging and customer profiles are outside this audit.

Run `python -m pytest tests/test_net_worth_bridge.py` from the repository root. [Regression tests](../../../../tests/test_net_worth_bridge.py)
