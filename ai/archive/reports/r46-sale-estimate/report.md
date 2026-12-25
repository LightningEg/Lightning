# Can the published sale estimate be reproduced?

Date: 2026-12-03 · Author/reviewer: Codex
Repository: app · Reviewed commit: e00ef0a1
Code: r46

## Household and result

On 15 October 2026 the bank held EGP 50,000 and the brokerage held EGP 10,000 cash after buying 100 fund units. A dated price of EGP 120 valued the fund at EGP 12,000. The household counted 25% of the fund as cash and set its sale factor to 90%.

| Part of the estimate | Independent calculation | EGP |
| --- | --- | ---: |
| Free cash | Bank cash plus 25% of the fund | 53,000 |
| Kept apart | Uninvested brokerage cash | 10,000 |
| Remaining holdings after sale | 75% of 12,000 at 90% | 8,100 |
| If you sold today | Sum of these three amounts | **71,100** |

The portfolio-wide estimate for the fund alone is EGP 10,800. The previous glossary added that number to Free cash, which gave EGP 63,800. The position service gave the intended EGP 71,100. Lightning’s existing rule values the part counted as cash at full value and applies the sale factor to the rest. With the same assets and prices, counting 0%, 25% or 100% as cash gives combined estimates of EGP 70,800, 71,100 and 72,000. The portfolio-wide estimate stays at EGP 10,800 throughout.

## Findings and corrections

- The registry and in-app glossary omitted kept-apart cash and included holdings already counted in Free cash a second time. The registry now names the remaining-holdings calculation and builds the combined formula from its three inputs. The in-app glossary explains the assumptions in English and Egyptian Arabic.
- Desktop Overview used the portfolio-wide label for the remaining portion. Its class row showed 12,000 × 90% next to 8,100. It now shows 9,000 × 90%. For certificates in one class with different redemption terms, the row identifies the different factors. A matured 5,000 certificate and an early-redeemable 2,000 certificate at 65% together yield 6,300.
- Phone Investments displayed base-currency amounts under a USD portfolio. At EGP 50 per USD, the chart switched to dollars while the sale estimate and brokerage cash still showed 10,800 and 10,000. Both layouts now use the same currency-adjusted allocation data. The phone shows 216 and 200 in USD.
- The glossary chose its language before the rendering context had set it. Arabic profiles could see translated headings alongside English explanations. The route now reads the profile language before selecting the authored definitions.

## Verification

The tests post purchases and dated prices to disposable profiles and exercise real HTTP routes. They cover percentage rules, full-value cash treatment, certificate factors, whole-unit reconciliation, the selected display currency, and bilingual glossary delivery. These are planning estimates based on the user's assumptions. A broker's executable redemption quote is outside the calculation.

[Household and rendered figures](../../../../tests/test_counts_as_cash.py) · [Certificate terms](../../../../tests/test_deposit_sale_factor.py) · [Registry formulas](../../../../tests/test_figures.py) · [Glossary languages](../../../../tests/test_glossary.py)
