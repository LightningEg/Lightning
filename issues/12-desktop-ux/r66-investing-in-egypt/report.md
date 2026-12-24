# Investing in Egypt: do we match how people invest here, and is it comfortable?

Date: 2026-12-24 · Author/reviewer: Claude
Repository: app · Reviewed commit: acd5ed21e03cc805e272c05b6db878dae4dd383a (and pull request 958 at b36ba72b67bf0c1d9d25cbc0508b89ada46f4c38)
Code: r66 · App version: 3.1.0

## Answer

**We match what Egyptians own. We do not yet match how they do it.** Certificates, gold by the piece, funds, shares,
property on instalments and gam'eya all have a real place, and their figures hold up. The discomfort is at the doors (a
first investment, Arabic names, paying from the bank) and at the end (the plan does not know you invest). One thing is
plainly broken: **prices for Egyptian funds did not arrive** when tried today (F8).

| Stage | Fits how Egyptians invest | Comfortable | Why |
| --- | --- | --- | --- |
| Recording | mostly | not for a beginner | Every main kind can be recorded. Arabic search finds nothing, a first fund takes three forms, and a purchase paid from the bank is refused |
| Analysis | yes | yes, except funds | Fund prices do not arrive (F8). The rest is strong: worth, mix, gain since you bought, what changed, honest making charge on gold, dollar view, the next interest payments |
| Planning | partly | no | The planner answers in risk levels, not in gold, certificates or funds; the monthly amount never reaches Plan or Safe to spend |

**Pull request 958 (Add › Invest) is the right direction.** For someone who already holds investments, a dividend is 3
taps and one figure from the Invest tab, and a fund bought by amount is the same. It does not fix the first-time path,
and makes it a dead end (F3).

## Scope and method

Question: from recording to analysis to planning, does Lightning match how Egyptians invest, is it comfortable, and what
would make it better? Builds on [r30](../r30-investments-beyond-stocks/report.md) (kinds beyond stocks) and
[r48](../../2-safe-for-real-money/r48-investment-workflows/report.md) (the accounting); it does not repeat them.

- **App:** demo household and an empty profile, phone at 390 px in English and Arabic, and the PC, driven through the real
  forms on 2026-12-24. Taps count from the page the form opens on. The same steps on pull request 958's build.
- **Behind the screens:** [probe.py](evidence/probe.py) repeats the findings in seconds, on disposable profiles; F8's refusal needs the
  network and has its own command.
- **Market:** public figures from September to December 2026, listed under *Sources*.

## How Egyptians invest, and what we have for it

| What people do | How big | In Lightning today |
| --- | --- | --- |
| Bank certificates and deposits | 7.39 trillion EGP held by households in October [1] | Good: interest forecast, matching, maturity. Stepped and variable rates are hard to enter |
| Gold bars, coins, jewellery | 17.8 t of bars and coins and 13.9 t of jewellery, January to September [2] | Good: by piece and karat, making charge kept apart. The shop's buy-back is not known |
| Gold by app, from fractions of a gram | Gold funds: 383,200 clients [3]; Thndr Gold since June [4] | Works as grams at the broker, once you know to do it that way |
| Funds, mostly money market | 505 billion EGP in 232 funds, 60% money market [3] | Partly: 57 funds are listed, and their prices do not arrive today (F8) |
| Egyptian shares by phone | 550,000 new investors in 2026, 79% aged 18 to 45 [5]; Thndr has over 5.5 million users [6] | Good once a broker account exists. No Thndr import (Interactive Brokers only) |
| Property on instalments | Offers run 4 to 12 years; no household figure found | Good: counts what was paid, instalments, rent |
| Gam'eya | No current figure found | Good, and linked to the plan |
| Treasury bills | Open to individuals on the exchange since February, from 25,000 EGP [7] | *Something else* with a typed value (owner's decision, 2026-11-09), through a form made for shares |

What makes this market different: high rates (deposit rate 20%, inflation 14.3% in November [8]), so a certificate's
date matters as much as its rate; gold bought for safety, with the shop's margin as the real cost; and small, frequent
first purchases on a phone, in Arabic.

## Findings

Severity: high = wrong money or a job that cannot be done; medium = a wrong or misleading answer; low = polish.

| ID | Severity | Observation and expected behavior | Evidence | Follow-up |
| --- | --- | --- | --- | --- |
| F1 | high | **A purchase counted twice.** The bank message (30,000 to the gold shop) is read first, then the gold is recorded: net worth is 30,000 short until the person finds and deletes the payment. Nothing warns, and *Merge* refuses the pair. The other order is right: the bank's line links to the gold | [probe](evidence/probe.py) | [BT-12BE](../BT-12BE-a-bank-payment-that-bought-an-investment.md) |
| F2 | medium | **A purchase paid from the bank is refused.** The form offers bank accounts as the money's source, then answers "Brokerage purchases must use cash already in that brokerage account." The person must leave, record a transfer, and start again. Same on pull request 958 | [Screens](evidence/paid-from-the-bank-pr958.png), probe | [Inbox](../../INBOX.md) |
| F3 | high, in 958 only | **A first share or fund cannot be added from Add › Invest.** With no broker account, *New investment* › *Stock or fund* returns to the same empty list, and typing COMI or AZG finds nothing. Nothing says a broker is needed | [Screens](evidence/first-investment-pr958.png), probe | Pull request 958 |
| F4 | medium | **Arabic search finds nothing.** بلتون, ذهب and التجاري الدولي give no result, in the Arabic app too, though its own example in the name field is البنك التجاري الدولي. None of the 353 Egyptian names has Arabic letters | [Screens](evidence/arabic-search.png), probe | [Inbox](../../INBOX.md) |
| F5 | medium | **A certificate with no withdrawal date is saved as locked until it matures.** Bought today for three years, its page says "Cashing it in today: Not before 24 Dec 2029". Egyptian banks usually allow it after six months, with a deduction [9] | probe | [Inbox](../../INBOX.md) |
| F6 | medium | **A savings fund is filed as shares.** B-Yawmy (BYA) starts as an equity fund, Medium risk; Mubasher classes it as money market [10]. The mix and the planner then read it wrong. B-Couponat (BCU) looks the same, not confirmed | probe | [Inbox](../../INBOX.md) |
| F7 | medium | **The monthly investing amount changes nothing.** After *Invest this every month* with 10,000, Safe to spend stayed 51,420 and the payday proposal stayed the same. Only the planner reads it | probe; `investment_monthly_goal` is read in `routes/investments.py` and `phone/screens/invest.py` only | [Inbox](../../INBOX.md) |
| F8 | high | **Egyptian fund prices do not arrive.** The app reads every fund's price from one Mubasher list, which now answers "401 Session invalid token". The site's own pages open from the same machine, so it does not look like a block on the place asking; not tried from a home connection. None of the 57 funds is tied to its Mubasher number, so nothing else can fetch its price. AZ Gold Fund would be missed even with the list back: it is there as "Azimut Gold Islamic 1 fund" | `python -m tools.market.fund_links`, 2026-12-24; probe | [IT-6G](../../6-market-data/IT-6G-mubasher-prices-for-bwa-and-azg.md) |
| F9 | low | **The fund list is one broker's.** 57 of 232 Egyptian funds; the banks' own funds, such as CIB Osoul, are missing. Money-market funds are filed as fixed income, so the emergency fund does not know they can be reached in days | probe, `planning/emergency_context.py` | [Inbox](../../INBOX.md) |

## Where it is uncomfortable, though nothing is wrong

- **A first Thndr fund:** open a broker, add the fund to the list, then *I already own it*: three forms, 10 taps, 5
  fields. With a broker already there, 958 brings it to 3 taps and 3 fields from the Invest tab, which is excellent.
- **A stepped certificate** (Banque Misr's pays 22%, 17.5%, then 13.25% [12]): the form takes one rate. The other years
  need *Change its terms*, twice. The forecast is then right.
- **Gold's making charge** sits under *More options*, though on a small bar it is the main cost
  ([screens](evidence/gold-and-planner.png)). Selling assumes 95% of value for every kind until changed in Settings; a
  sealed bar usually returns much closer to its value.
- **The planner** answers "Low risk 5,792 · Medium risk 3,215 · High risk 994". People here ask "gold, a certificate or a
  fund?"
- **What to do with a maturing certificate** is asked only after the redemption is recorded, not in the weeks before.
- **Goals hold cash only.** Saving for marriage or a flat in gold or a certificate cannot be shown as that goal.
- **Prices update by themselves only after a month ends,** by the owner's decision; 21K gold fell from 5,790 to 5,595
  between 21 and 23 December [11].

## What would make it better

F8 comes before all of these: it is a repair, and IT-6G already holds it. The rest are new ideas for the owner to pick
from; none is started. In the order I would build them:

| # | Idea | Why it comes here | Size |
| --- | --- | --- | --- |
| 1 | **"What did this buy?"** on a payment or bank message: turn it into gold, a certificate or a fund in one step | Fixes F1. Buying starts with the bank's message | M |
| 2 | **A first investment in one go:** search works before any broker exists, then asks "Where do you keep it?" and opens the account in the same save. Paying from the bank records the transfer too | Fixes F2 and F3 | M |
| 3 | **Arabic names and everyday names in search,** and the full fund list with the right kinds | Fixes F4, F6, F9 | M |
| 4 | **Certificates the way banks sell them:** fixed, stepped or variable, with the six-month rule filled in | Fixes F5 | M |
| 5 | **Investing inside the plan:** the monthly amount becomes a line on payday and leaves Safe to spend | Fixes F7 | M |
| 6 | *Dropped 2026-12-24: the owner plans by risk.* **A planner that names things:** under each risk level, the gold, certificate or fund you already hold | Uses the split we have | S |
| 7 | **Gold the shop's way:** making charge in view, buy-back per gram, a sale estimate from both | Honest gain on the most common purchase | S |
| 8 | **What frees up, and when:** certificates maturing over the next three years, asked about a month before | Rates are moving; the choice comes early | M |
| 9 | **Goals held in gold or a certificate** | Marriage and property savings are rarely cash | L |
| 10 | **Read Thndr's monthly statement** | The largest group of new investors; needs a real sample with the private details removed | L |

## Risk first: the biggest fall and the 52-week range

Added 2026-12-24 at the owner's request. The owner thinks in risk more than in the asset, likes the biggest fall as the
way to say it, and wants each holding's 52-week high and low beside it. Two figures, one question each:

- **52-week range:** where does today's price stand between the year's lowest and highest?
- **Biggest fall:** what is the most it lost, from a high to the low that came after it, in those 52 weeks?

The past year's prices show why the pair is worth having ([script](evidence/daily_prices.py)):

| Holding | Starts at | Price | 52-week low to high | Below its high | Biggest fall | Month-ends alone would say |
| --- | --- | --- | --- | --- | --- | --- |
| Gold, 21K a gram, world price | Medium | 5,539 | 5,319 to 7,780 | 29% | 32%, 10 March to 20 November | 23% |
| Fawry (FWRY) | High | 17.81 | 15.25 to 21.25 | 16% | 26%, 10 May to 2 November | 17% |
| CIB (COMI) | High | 129.97 | 100.52 to 143.51 | 9% | 18%, 15 February to 16 March | 15% |
| AZ Gold Fund (AZG) [10] | Medium | 22.13 | 21.17 to 29.11 | 24% | no daily prices | |
| Beltone B-Secure (BSC) [13] | Low | 2.09 | 1.77 to 2.09 | at its high | no daily prices | |

**Gold starts at Medium risk, yet this year it fell further than two shares that start at High.** A level alone does not
say that; these two figures do. In money: a gold fund bought at the year's high for 70,000 EGP is worth about 53,200 today.

**What Lightning has.** A holding's page already has *Fall from its high*, *Worst month* and *Typical move*, under *More
about it*. They use month-end prices, and only from the day of the first purchase (`investments/journey.py`), so a fall
inside a month, or before you bought, is not seen: Fawry would show 17% instead of 26%. There is no 52-week figure and
nothing for the whole portfolio.

**What it needs**

| Holding | Where the year's prices come from | Checked 2026-12-24 |
| --- | --- | --- |
| Shares | Yahoo's daily closes: the app already asks for them and keeps the month-ends only | Works: 241 days for COMI and FWRY |
| Gold | The world price and the dollar, day by day, as the app prices gold now | Works: 251 days; 5,539 against 5,595 in the shops a day earlier |
| Funds | Mubasher's history file for each fund | Does not work: none for AZG and B-Yawmy, and B-Secure's stops in May 2025 |
| Certificates, property | No range: they have no daily price, so nothing is shown | |

**Rules that keep it honest**

1. The range alone does not give the biggest fall, since the low may have come before the high. It needs the daily prices.
2. Closing prices only. Other sites use the day's highest and lowest trade: TradingView gives COMI 98.30 to 145.01, the
   closes 100.52 to 143.51.
3. Adjust for splits and bonus shares, or a split looks like a crash. The app's Yahoo reader turns adjusted prices back
   into the ones really traded, so this must be done again here.
4. Less than a year of prices: say since when, never "52 weeks".
5. For the whole portfolio, use today's holdings at the past year's prices. The real history would show money you added
   or took out as gains and falls.
6. Near its low is a fact, not a reason to buy. No advice, and the "?" popup explains the words.

**Order.** Shares and gold can start now. Funds, and so the gram idea, wait for a price source (F8). Each is shown as a
mockup first:

| # | Idea | From | Size |
| --- | --- | --- | --- |
| 11 | **Each holding:** a bar from the year's low to its high with today on it, and the biggest fall | The owner | M |
| 12 | **The whole portfolio:** its biggest fall in percent and pounds, and how much of it each risk level explains | Suggested | M |
| 13 | **A gold fund in grams:** what it is worth in gold today, beside what the same money would have bought | The owner | S |
| 14 | **Money needed soon in high risk:** a goal or instalment due within a year that leans on High | Suggested | M |

## Validation and limits

- `python issues/12-desktop-ux/r66-investing-in-egypt/evidence/probe.py`, on main and on pull request 958
  (`R66_ROOT=<its checkout>`): the same answers, except F3, which exists only in 958.
- Ten investment test files pass on main (100 tests): doors, certificates, property, targets, prices, phone, silver,
  reconciliation, items.
- Screens were a phone-sized browser, not a real phone. No tester was asked. Of the live prices, the fund list was
  tried, and a year of prices for two shares, gold and three funds.
- Market figures were read from search results, not always the full article, so check one before quoting it in public.
- Pull request 958 was tried for investing only; this is not a review of its code.

## Sources

1. Household pound deposits and certificates, October 2026: [Al Taameer](https://eltaameer.com/archives/489710), [where Egyptians keep their savings](https://eltaameer.com/archives/484680)
2. Gold demand, World Gold Council, Q3 2026: [Arab Finance](https://arabfinance.com/egypt-gold-jewelry-demand-falls-12-percent-in-q3-2026), [Al Taameer](https://eltaameer.com/archives/484680)
3. Funds, end of September 2026: [Al Taameer](https://eltaameer.com/archives/479916), [Al Mawqe](https://almawq3.com); gold funds: [Egyin](https://www.egyin.com/article/163731/)
4. Thndr Gold: [Arab Finance](https://arabfinance.com/thndr-launches-digital-gold-investment-service)
5. New investors: [Arab Finance](https://arabfinance.com/egx-attracts-new-investors-since-start-of-2026)
6. Thndr's users: [Invest-Gate](https://invest-gate.me/news/thndr-consolidates-its-position-as-egypts-largest-digital-platform-for-savings-and-investment-more-than-5-5-million-users-and-a-threefold-growth-in-assets-under-management/)
7. Treasury bills for individuals: [El Folos](https://elfolos.com/treasury-bills-individuals-egypt-guide)
8. Rates and inflation: [Daily News Egypt, 2026-12-19](https://dailynewsegypt.com/2026/12/19/cbe-explains-decision-to-keep-interest-rates-unchanged-amid-inflation-risks/)
9. Cashing in after six months: [Banker](https://www.banker.news/164645)
10. [B-Yawmy on Mubasher](https://english.mubasher.info/countries/EG/funds/4163799), read 2026-12-24. AZ Gold Fund: [its page](https://english.mubasher.info/countries/EG/funds/3968601)
11. Gold price, 23 December 2026: Youm7, story 7666395
12. Banque Misr's certificates: [Banks Egypt](https://banksegypt.com/banque-misr-certificates)
13. B-Secure: [its page on Mubasher](https://english.mubasher.info/countries/EG/funds/6035), read 2026-12-24

## Dated follow-ups

- 2026-12-24, later: the owner opened Mubasher's site to this session. Confirmed on its pages: B-Yawmy is money market
  (F6), and AZ Gold Fund is number 3968601, 22.1325 EGP, classed as Commodity. The fund list answered 401, so F8 went from
  medium to high. Still to check: the same list from a home connection, and a fund's own history file, which the app can
  read without the list once the fund has its number.
- 2026-12-24, the owner's answers: of the repairs, F8 (IT-6G) and F1 (BT-12BE) come first; F3 is left as it is on pull
  request 958; no new idea is picked, "I only want the report". Nothing was started from this report.
- 2026-12-24, the owner thinks in risk more than in the asset itself, so idea 6 (a planner that names the asset) is
  dropped. The owner's own idea: a gold fund also shows what it is worth in grams of gold. Suggested beside it, none picked
  yet: a bad month for the whole portfolio in pounds, which risk level the swings come from, and money needed soon that
  sits in high risk. Each holding already shows its worst month and its fall from its high (`investments/journey.py`);
  nothing adds them up. Gram and risk figures for funds wait for F8, since they need a fresh fund price.
- 2026-12-24, later: the owner likes the biggest fall as a concept and wants the 52-week low and high with it: see *Risk
  first*. That section also holds the gram idea and the risk ideas of the line above.
- 2026-12-24, later: the owner opened Yahoo, TradingView and Mubasher's file host. Shares and gold have a year of daily
  prices; funds do not. So linking the funds to their numbers would not repair F8, as an earlier line hoped: Mubasher's
  list is refused, its files are missing or old, and its site began to refuse this session's requests. Fund prices need
  another source, or Mubasher's agreement.
