Last reviewed 2026-10-23 · app 1.4.4

# Glossary

One name and one meaning per term and figure. How things are built is in [Architecture](ARCHITECTURE.md), the product story in [Project Overview](PROJECT_OVERVIEW.md), history in [ai/changelog/](changelog/), the look in the [guideline](../guideline/). The figures tables are generated from `lightning/core/figures.py` (`python -m lightning.core.figures`); change a figure there, never here.

## Contents

Find a term: `grep -n -i '<term>' ai/GLOSSARY.md`.

| Section | When to read |
|---|---|
| Device authority | Lending write access |
| The basic model | Any core noun |
| Three layers: ledger, plan, report | What a layer may do |
| Reported figures: one name, one calculation, one function | A figure's formula or function |
| Category taxonomy (why the activity happened) | Category levels |
| Names and identifiers | Name, code, ID; input rules |
| Asset and account taxonomy (what vs where) | Account kinds, code patterns |
| Transaction and posting types | The ten type codes |
| العربية — المسرد العربي | Egyptian Arabic names |

## Device authority

Built v1 lending; planned replacement: [edit journal](../issues/4-edit-journal-and-devices/NF-4A-edit-journal.md).

| Term | Meaning |
|---|---|
| **Home node** | The device holding the accepted database and deciding which device may write. The phone is the intended default. |
| **Borrower** | A paired device (initially a PC) holding temporary write authority for one checkout. |
| **Checkout** | One grant of write authority, with a random checkout ID and increasing home epoch. |
| **Checkpoint** | An immutable, verified encrypted database version with an ID and ciphertext hash. |
| **Your records** | What lending moves between phone and PC: "lend your records to your PC", "take your records back" (Arabic السجل). "Ledger" stays in code and in this Glossary's layer name, never on screen (owner, 2026-11-22; IV-3BH3). |
| **Lend / Received** | Home goes read-only and records a grant before the borrower writes / home durably holds the complete returned candidate and has not resumed writing. |
| **Hand back** | Borrower freezes its copy and returns an encrypted candidate for home to verify and publish. |
| **Accepted** | Home verified and published the candidate and issued a durable receipt for the new checkpoint. |

## The basic model

**Instalment purchase (taqseet):** a loan plan for an outstanding purchase price plus any financed fee, with an exact final instalment. Creating it records no cash.

**Early loan payment:** actual extra cash paid to reduce an existing loan, clearing overdue amounts first and then shortening its end. A settlement fee is spending and does not reduce principal.

Layer: **Ledger** (real money moved), **Plan** (what-if, moves nothing) or **Report** (reads both).

| Term | Layer | Meaning |
|---|---|---|
| **Account** | Ledger | Where value is held (CIB, Cash wallet, THNDR brokerage). |
| **Adjust balance** | Ledger | Set an account to a balance you know on a date; the difference is recorded as one adjustment row (`reconciliation.ReconciliationService.adjust`). Was "Check against bank". CDs and physical items say **Update value** instead. |
| **Payday** | The day of the month your salary usually arrives (1-31; 29-31 mean the last day of a shorter month). Lightning expects the salary then in the cash plan and forecast; it records nothing until the money arrives. Payday is the salary only (owner, 2026-11-14): other income before it is money in and never moves Safe to spend's window; with no salary set up, the largest regular income is payday. Shown as "Salary arrives on day N of each month". | Read directly from the salary setup | `planning` salary setup |
| **Gam'eya** | Ledger | A rotating savings circle: one account per circle; every instalment and your payout is an internal transfer, never income or spending; balance = paid in − received (positive: Gam'eya paid in; negative: Gam'eya still to pay). |
| **Paid in** | Ledger | A purchase made in another currency on a pound account (NF-7AK3): the entry keeps the currency and amount paid (USD 12.99) beside its pounds, which are the day's rate until the bank's pound debit arrives and then that debit. One expense, never two. Arabic: المدفوع بعملته. |
| **Owed to you** | Ledger | Money you lent a person (NF-12G): one Owed to you account (`RECEIVABLE`) per person; lending and being paid back are internal transfers, forgiving is spending. Above zero it counts in What you own (under Other you own, never a holding or cash); below zero it is what you owe them, in What you owe. Arabic: ليك عند الناس. |
| **Financial asset** | Ledger | What an account holds or counts (EGP cash, COMI share, fund unit, CD, gold gram). |
| **Asset class** | Ledger | The kind of wealth an asset is; not where held or why paid. |
| **Exposure** | Ledger | What an asset economically tracks, apart from its class (a gold fund is a Fund with Gold exposure). |
| **Holding / position** | Ledger | Calculated quantity of one asset in one account at a date. |
| **Balance** | Ledger | Calculated value or quantity of an account or position at a date; never typed in. |
| **Physical item** | Ledger | A named tangible asset tracked by pieces, net gold weight, karat, cost and valuation; not a security. |
| **Net gold weight** | Ledger | Grams of gold alloy per piece, excluding stones. Fine-gold exposure = pieces × net grams × karat/24; the karat-specific price applies to alloy grams, never adjusted again. Manual item valuation is a user-entered dated value. |
| **Acquisition cost** | Ledger | Total paid for the item's current quantity, including workmanship and fees; price updates never change it. |
| **Worn** | Ledger | A flag on a physical gold piece: gold you wear. Zakat counts it only if the setting is on. |
| **Zakat day** | Plan | The date the user picked once for counting zakat; each next one is 354 days later (a lunar year). Hijri dates are not built. |
| **Zakat category** | Ledger | The system spending category `EXP.SYSTEM.ZAKAT`; zakat paid is ordinary spending in it and lowers Still to pay for its zakat year. |
| **Category** | Ledger | Label for the activity behind a transaction. Payee, account and asset have their own fields. |
| **Payee** | Ledger | The person, business, institution or own account on the other side (counterparty in code). Use **Who** as a table heading. Each payee can have up to ten confirmed aliases. Typo matches are only suggestions. |
| **Transaction** | Ledger | A dated user or system event in the main ledger. |
| **Main ledger** | Ledger | The single ledger every register, budget actual and report is derived from. |
| **Profile currency** | Ledger + Report | Currency of ledger amounts and report totals; fixed once history exists. |
| **FX revaluation** | Ledger + Report | Month-end change in the profile-currency value of foreign cash held; changes no units, is not income or spending. |
| **Owner ID** | Ledger | Optional saved name on a line, shown as **Held for**; blank means the user owns it. |
| **Held for** | Ledger | Who owns money or units in the user's account when not the user; separate from the payee (formerly Whom / Owned by / Owner). |
| **Change ownership** | Ledger | Zero-sum entry moving part of an account's balance between the user and one saved person. The phone calls it **Whose money is it?** |
| **Expense paid for you** | Ledger | An expense another person paid, recorded as the user's and paired with equal custody for the payer; gross cash unchanged. |
| **Money in / money out** | Ledger | Direction value crosses an account boundary; direction never decides category. |
| **Transfer** | Ledger | Value moved between the user's own accounts; not income or expense. |
| **Investment trade** | Ledger | Brokerage cash for units (buy) or units for cash (sell), entered in that brokerage's register. |
| **Pocket** | Ledger | A broker's cash and holdings in one currency: a child brokerage account ("IBKR · EUR") shown inside the broker's one row, one tab per pocket on its page. Arabic: جيب. |
| **Opening balance** | Ledger | Separately dated entry for an account's value at a chosen point; earlier transactions may still be added. When they come from bank SMS it moves back to before them, so the balance you typed stays. |
| **Revaluation** | Ledger | Change in investment value from price, not deposits or withdrawals. On screen: **value update** (the page is **Value updates**); "reevaluation" stays in code only (IV-3BH3). |
| **Reevaluation ledger** | Ledger | Monthly per-account, per-asset units, prices, values and returns; each account total is one system-generated `VAL` journal in the main ledger. |
| **Void / delete** | Ledger | Recoverable correction: leaves active balances, keeps history. |
| **Linked (import row)** | Ledger | A statement row tied to an already recorded transaction instead of posting again; moves no money. |
| **Realized / unrealized return** | Report | Gain from units sold / change in value of units held. |
| **XIRR** | Report | Annualized money-weighted return from dated cash flows and an ending value; unavailable results need an explanation. |
| **Return on a purchase** (ROI) | Report | What one purchase has made so far over what it cost: (units × price − cost) ÷ cost. Shown per purchase on a holding's page; XIRR stays the headline. Unavailable when nothing was paid. |
| **Per year** (CAGR) | Report | The yearly rate that turns one purchase's cost into its value over the days held, counted in 365-day years like XIRR. Unavailable for less than a day or a zero cost. |
| **Risk-free rate** | Report | A yearly rate you type, with the date it starts (a T-bill or bank certificate yield, Settings key `investment_risk_free_rates`). A rate holds until a newer one is typed. A holding's page compares its dated cash flows with it: what the same money would be worth today at that rate, the gap in EGP, and the yearly gap against XIRR. Nothing is compared for dates before the first typed rate. |
| **Since you bought it** | Report | A property or vehicle's value now less what you paid. Shown on its Other asset account page once you type the price; the loan that paid for it adds what is left to pay and the value less that. |
| **Financial health** | Report | Read-only profile of named figures, periods and personal-limit comparisons; no score. |
| **Financial health limit** | Report | Profile-owned minimum (passes at or above) or maximum (at or below) for a figure; unavailable figures get no judgement. |
| **Budget** | Plan | Planned spending for a category and month; not a reserve or a transaction. |
| **Monthly base budget** | Plan | A category's monthly plan before carryover: fixed EGP, a percentage of Average monthly income, or an observed-month average. Shown as **Base budget**. |
| **Refund link** | Plan | A refund that names the purchase it returns (*This refunds…* on a refund, *Record a refund* on a purchase; `refund_links`, NF-12AK3). Spent, Budget and estimates count it in the purchase's month (NF-12AT); cash and cash flow keep its own date. |
| **Effective date for spending estimates** | Plan | The calendar date used to assign an eligible amount to a spending-estimate period. Since NF-12AT every spending figure reads it, not only estimates. See the [attribution rules](ARCHITECTURE.md#two-dates-posting-and-effective-nf-12ak-nf-12at). |
| **Observed-month average** | Plan | 3m/6m average of the estimate basis (`BudgetService.estimate_spending`: linked money back counted in its expense's month, no month below zero). Once the profile covers the whole window every month counts, so a quiet month is zero; while it is newer, only months with spending count (owner 2026-11-13, NF-12AK1). |
| **Left out of estimates** | Plan | One expense the person chose to leave out of budget averages and Fill, with the refunds and claim receipts linked to it (`budget_estimate_exclusions`, NF-12AK2). Optional, never automatic; Cash flow and Spent still count it. The switch reads *Leave out of estimates*; Arabic: استبعده من التقديرات. Not **Outside the budget**, which leaves out a whole category. |
| **Kept outside the plan** | Plan | One expense the person called a one-off and kept outside its month's plan: Budget's limits, pace and everyday figures stop counting it, as they stop counting what a reserve pays, and it is also **Left out of estimates** (`budget_outside_plan`, NF-12AR1, owner 2026-12-03). Spending, cash flow and balances still count it, and money back for it stays outside too. Offered on Budget as *It was a one-off*; Arabic: كانت مرة واحدة. Not **Outside the budget**, which leaves out a whole category. |
| **Expected back** | Plan | What personal claims on a category's purchases still expect to receive; with *Paid*, *Returned* and *Yours* on the Budget category sheet (`BudgetService.recoveries`). Work claims are not in it (Paid for work). |
| **What changed** | Plan | The card leading Budget: changes in income, bills and spending to accept or dismiss; "Your plan continues" when there are none (`ReviewInbox.changes`). |
| **Outside the budget** | Plan | A category (its subcategories with it) left out of the budget, its averages and the forecast: its limit, scheduled payments and spending leave Planned and Spent together, and the limit is kept for when it is put back (owner, 2026-12-23); its spending still counts in Cash flow and Spending (Settings › Budget, or Budget's Not tracked list). Was "One-off" until owner 2026-11-14. Arabic: بره الميزانية. Not a limit for this month only, which Budget tags **This month only**. |
| **Everyday budget** | Plan | One amount for everything but the bills, chosen once and renewed every month: *My usual* (the average of the last three completed months), *% of income* or *Fixed* (`budget_rules`, `BudgetService.one`, owner 2026-12-26). It splits itself between categories the way the person usually spends; a category with a limit of its own (its average, a share of income or a fixed amount) comes out of it first, and *Everything else* is what the other categories share. My usual comes down by itself and goes up only with a yes. Any change can be for **This month only** and goes back by itself on the 1st. Arabic: ميزانية مصروف الشهر |
| **One-time purchase** | Plan | A big purchase the everyday budget leaves out of the usual by itself, until the person counts it (`OneNumber.one_time`, `budget_counted_purchases`, owner 2026-12-26). It still counts in Spent and Spending |
| **One-off** | Spending | An everyday purchase that is big for this person and does not repeat, left out of the usual on Spending › Days (`OneOffService`, `one_off_answers`, owner 2026-12-29). Lightning works it out; *It's usual* or *One-off* on its sheet, or Usual / Auto / One-off on a category, puts it right. Only Days reads it: it never moves Budget, Pace or Safe to spend. It follows Budget's **Kept outside the plan** and **One-time purchase** answers until the person says otherwise here. Arabic: مرة واحدة. |
| **Budget carryover** | Plan | Optional unused room added to a later month's limit; sets aside no cash and does not reduce free cash. |
| **Reserve** | Plan | Already-owned cash assigned to an emergency fund or goal; moves no money, does not change net worth. A refund, or what someone owed you, for something it paid goes back to it first. |
| **Emergency fund** | Plan | The permanent reserve section. Coverage = emergency Reserves ÷ Average monthly income (or spending, per Settings › Budget), in months; aim six. |
| **Plan** | Plan | Section for what is coming and whether it is covered: Coming up, Recurring, Loans, Reserves, Forecast, Limits (called Cash planning and Safety before V2). Posts nothing by itself. |
| **Month report** | Report | The PC's detailed page for any period: net worth, free cash, cash flow, rates (called the Overview before V2). Home is today only. |
| **Budget** | Plan | The month's plan and limits, category by category, opened from Plan and Spending (called All categories until 2026-12-28). |
| **Bills this month** | Plan | Bills, subscriptions, loan payments and gam'eya instalments due in the month, paid or not: one total on Budget, Change budget and Recurring (`workflows.month_bills`). Budget leaves out categories set outside it. |
| **Sky · Sheet** | Every screen | The coloured top of a page with its one answer · a block under it whose colour says what the money is (guideline A05, A07.1). |
| **Recurring item** | Plan | Bill, subscription or income repeating weekly, monthly, every 3 months, yearly or once. |
| **Loan** | Plan | Entered as its payments (amount, next date, payments left, optional amount borrowed, optional yearly rate, flat or reducing). Each payment is spending when paid (System Categories › Loan payments unless changed); paying lowers cash, spending room and loans still to pay together, so net worth is unchanged. |
| **Payment status** | Plan | **Paid** (a posted transaction settles it), **Skipped**, **Due** (today or earlier, unsettled) or **Upcoming**; voiding the transaction makes it Due again. |
| **Cash forecast** | Plan | Free cash carried month by month with scheduled payments, projected CD proceeds and savings lines. Changes neither net worth nor free cash. |
| **Scheduled cash checks** | Plan | Dated day-end checks of owned cash after scheduled payments and projected deposit/circle cash. Flags total and individual-account shortages. Includes reserved cash; excludes variable spending, savings goals and overdue income. Changes no balance. |
| **CD terms** | Plan | Start, earliest withdrawal, maturity, principal, rate, simple payout or compounding, destination. Forecast cash, never post it. |
| **Paying by instalments** | Own | A property bought off plan (NF-12M3): the contract price is its purchase price, what you paid so far is its balance and cost, and the instalments still to pay are a planned bill paid from your bank. Each instalment is a transfer into the property. *Left to pay the developer* (price less paid) is not a debt: it stays out of What you owe; coming instalments are in the forecast and Safe to spend, and one already due counts in Bills due like any bill. |
| **Property return** | Own | A property's gain (value less cost) plus its rent less its running costs since you bought it, also as a share of the cost; *yield* is the last twelve months' rent less costs over the value now (NF-12M4). Rent is recorded under Investment › Rent received (investment income), costs under Investment › Property costs. |
| **Real estate** | Own | The class of an Other account whose kind is flat, house or land (NF-12M1). Its cost is the purchase price, its gain the value less that cost; it counts 0 in Holdings after sale unless you set a sale factor. A car and anything else stay Other Investments. |
| **Sale factor** | Plan | 0-100% estimate of what an asset class fetches if sold today; 95% if unset (Real estate: 0% if unset, as it cannot be sold at short notice). Feeds Holdings after sale and If you sold today. A CD uses it only after its earliest withdrawal date (first date it can be redeemed early), 100% at maturity. Formerly *liquidation factor*. |

| **Action history** | Plan | Up to twenty undo/redo action groups in the current database connection; nested changes and links replay together, with stale-state checks. Expires when the profile/session closes; not backed up. |
| **Checked history** | Ledger | Bank-confirmed cash balance/date protecting that account’s earlier ledger rows and headers. Corrections require explicit unlock. |
| **Activity review** | Plan | One transaction and its source evidence, category, planned settlement, reserve use and reimbursement actions. Linking never posts it again. |
| **Reimbursement claim** | Plan | An explicit amount expected back for an existing owned expense. Outstanding = the eligible claimed amount minus valid explicitly linked receipts; not cash before receipt. |
| **Saved view** | Report | Named account/category/search/tag filters with live date presets or a custom range; reused by register, summary report and CSV export. |
| **To do** | Every screen | The one list of what waits on the person (`workflows.todo`, IV-11AR): the same rows and count on Home, Activity, Money, the PC and `/todo`. **Needs review** first, **Suggestions** below; **One by one** walks it as cards; the X forgets a row, **Forget all** a group, and **Forgotten** brings them back; records and balances never change. It replaced Overview's Needs you page, the Weekly review and Activity's To review; *Needs you* stays the name of a page's own alert rows and of a figure past its limit. |
| **Running out** | Plan | A Needs you row (`BudgetService.running_out`): a category's flexible part, its limit less this month's bills, passes its limit before the month ends at its own pace. Expected spending by today follows the category's share-by-day curve from two of the last three months; with less history a straight line, and the row says "may run out". Shown after day 5, only past that curve by more than 10% of the flexible limit. |
| **Day's net** | Report | On a phone list, a day's money in less its money out, beside the day's header; transfers and value updates are left out. |
| **Investments moved** | Report | One phone row for a day's value updates (revaluations): their count and their sum. The rows themselves stay in the ledger. |

**Overspent** in the Savings waffle means spending beyond income, shown as a positive amount and percentage. See the [display rules](ARCHITECTURE.md#budget-and-reserve-contract).

<!-- figures:start (generated by python -m lightning.core.figures) -->
## Three layers: ledger, plan, report

Lightning keeps real money and plans apart, and reports on both:

| Layer | What it holds | Where in the code | Moves money? |
|---|---|---|---|
| **Ledger** (real money) | Real money: posted transactions and the balances and prices they give. | `lightning.accounts`, `lightning.transactions`, `lightning.assets`, investment trades in `lightning.investments` | Yes. Every posted transaction. |
| **Plan** (what-if) | What-if: budgets, reserves, scheduled bills and loans, sale factors and forecasts. Moves no money. | `lightning.budgeting`, `lightning.reserves`, `lightning.planning` (items, payments, forecast), sale factors | No. Recording a payment from the plan posts an ordinary ledger transaction. |
| **Report** | Reads the ledger and the plan and presents them; stores nothing. | `lightning.reporting`, `lightning.planning.position`, `lightning.investments.report`, `lightning.integrity`, every screen in `lightning.ui` | No. It only reads the other two. |

The plan reads the ledger; the report reads both. A plan figure never changes a ledger balance, and a report figure is always a formula of ledger and plan figures.

## Reported figures: one name, one calculation, one function

Every figure a screen shows is listed here once. **From** says which layer its inputs come from. A figure with a calculation is a formula of other figures in these tables and is never computed a second way; **Function** is the one piece of code that computes it. Screens show the calculation under the figure.

### From the ledger — real money

| Figure | Meaning | How it is calculated | Function |
|---|---|---|---|
| **Age of money** | Amount-weighted days from receipt to use of owned cash, consumed oldest first, over the last ten cash expense transactions in profile currency. Unknown opening cash makes the sample unavailable. This is historical timing, not a runway estimate. | Read directly from the ledger | `reporting.cash_analytics.cash_age` |
| **In your accounts** | What your account balances add up to: what you hold for other people is in it, and a savings circle you still owe counts below zero. | What you own + Held for others − Gam'eya still to pay | `planning.position.Position.in_your_accounts` |
| **Held for others** | Money and units in your accounts that belong to other people. | Read directly from the ledger | `reporting.service.ReportingService.money_from_others_total` |
| **What you own** | The value of everything in your accounts that is yours. | Cash you own + Holdings value + Other you own | `reporting.service.ReportingService.net_worth` |
| **Bank and wallet cash** | Your cash in bank accounts and wallets. | Read directly from the ledger | `planning.position.Position.bank_and_wallet_cash` |
| **Brokerage cash** | Your uninvested cash inside brokerage accounts. | Read directly from the ledger | `reporting.service.ReportingService.owned_brokerage_cash` |
| **Cash you own** | Your cash in banks, wallets and brokerage accounts. | Bank and wallet cash + Brokerage cash | `planning.position.Position.cash_you_own` |
| **Deposits** | Your certificates and time deposits, at their balance; a certificate paid at maturity also counts the interest it has earned so far, an estimate. They are part of Holdings value. | Read directly from the ledger | `planning.position.Position.deposits` |
| **Gam'eya paid in** | What you have paid into your savings circles and not yet taken out: a circle's balance while it owes you. It is part of Holdings value, a circle cannot be sold early (100%). | Read directly from the ledger | `planning.position.Position.gameya_paid_in` |
| **Holdings value** | Everything you own that is not cash, at its latest value: certificates and deposits, Gam'eya paid in, stocks, funds, gold and other assets. Assets that are not cash sit under one roof (owner decision 2026-10-04). | Read directly from the ledger | `planning.position.Position.holdings_value` |
| **Other you own** | Anything you own that is neither cash nor a holding. | What you own − Cash you own − Holdings value | `planning.position.Position.other_you_own` |
| **Gam'eya still to pay** | What you owe a savings circle you took the pot from early: its balance while it is below zero. Net worth does not change when you take the pot. | Read directly from the ledger | `planning.position.Position.gameya_still_to_pay` |
| **Kept apart** | Cash you own that is not ready to spend: cash in a brokerage, cash in another currency, or an account you set apart. It stays in what you own and in If you sold today. | Read directly from the ledger | `reporting.service.ReportingService.owned_cash_kept_apart` |
| **Counted as cash** | The share of your investments you include in Free cash. Each holding uses its investment default until you choose a percentage or an amount to keep invested for that account. Only your owned share counts. Locked certificates contribute zero, and the counted amount requires redemption before you can spend it. | Read directly from the ledger | `planning.position.Position.counted_as_cash` |
| **Portfolio value** | Holdings value under the name the Investments tab uses: everything you own that is not cash. Cash waiting in a brokerage account counts in Cash you own (owner decisions 2026-10-04). | Holdings value | `planning.position.Position.portfolio_value` |
| **Valued by you** | The part of Portfolio value known only by its balance, with no cost or market price (a share of a flat with no purchase price; a property with one counts in Cost and Unrealized gain). The Investments Lead is Cost + Unrealized gain + Valued by you (BT-12AC). | Portfolio value − Cost − Unrealized gain | `planning.investment_figures.LeadParts` |
| **Shares and funds** | Your stocks and funds at their latest value, counted in full for zakat. | Read directly from the ledger | `zakat.ZakatService.assess` |
| **Gold held as savings** | Your gold pieces and gold by the gram that you keep as savings, at the gold price. Pieces marked as worn are left out. | Read directly from the ledger | `zakat.ZakatService.assess` |
| **Gold you wear** | Your gold pieces marked as worn. Zakat counts them only if you turn that on. | Read directly from the ledger | `zakat.ZakatService.assess` |
| **Gam'eya instalments due now** | Instalments dated today or earlier and not yet recorded, on a savings circle you took the pot from early. Zakat takes them off with the debts due now. | Read directly from the ledger | `zakat.ZakatService.gameya_due_now` |
| **Nisab** | The least wealth zakat applies to: 85 g of 24K gold at the gold price of the day by default, 595 g of silver at the silver price you typed, or the lower of the two, as you choose; the amount you typed when that price is missing. | Read directly from the ledger | `zakat.ZakatService.nisab` |
| **Zakat rate** | The share of zakatable wealth that is due: 2.5% by the common rule. | Read directly from the ledger | `zakat.ZAKAT_RATE` |
| **Paid this zakat year** | What you spent in the Zakat category since your last zakat day, up to the next. | Read directly from the ledger | `zakat.ZakatService.paid_between` |
| **Money in** | Your posted income in the period. Transfers, trades and money held for others are left out. | Read directly from the ledger | `reporting.service.CashFlow.inflows` |
| **Money out** | Your posted spending in the period, after refunds. Transfers, trades and money held for others are left out. | Read directly from the ledger | `reporting.service.CashFlow.outflows` |
| **Net flow** | What was left of money in after money out. | Money in − Money out | `reporting.service.CashFlow.net` |
| **Savings rate** | The share of money in that you kept. When money out is more than twice money in (below −100%, such as a month whose pay came early), the Month report and Limits say the gap in words instead. | Net flow ÷ Money in | `reporting.service.CashFlow.savings_rate` |
| **Opening balances in the period** | Money and assets you recorded as already yours (opening balances and existing holdings) during the period. They were yours before, so they are not a change. | Read directly from the ledger | `reporting.service.ReportingService.opening_balances_between` |
| **Change in what you own** | How much what you own grew or shrank in the period. | What you own at the end − What you own the day before the start − Opening balances in the period | `planning.position.PositionService.change_in_what_you_own` |
| **Market moves** | What your investments gained or lost in the period: sales, and the price of what you still hold. | Gain from sales + Price change on what you hold | `planning.position.net_worth_bridge` |
| **Per month** | A period's money out divided by the calendar months it covers, so a year to date compares with a single month. | Read directly from the ledger | `reporting.spending.spending_profile` |
| **Usual month** | The average money out of the last six earlier months, using matching calendar days for a partial period. | Read directly from the ledger | `reporting.spending._against_history` |
| **Usual savings rate** | The average savings rate of the last six earlier whole months that had money in; a month whose rate says nothing is left out. | Read directly from the ledger | `reporting.service.ReportingService.usual_savings_rate` |
| **Usual range** | The lowest, middle and highest money out of the twelve earlier months, using matching calendar days for a partial period. It needs three of them. | Read directly from the ledger | `reporting.spending._against_history` |
| **Investing rate** | The share of what you kept (net flow) that you moved into investments. Money from earlier savings does not count, so it is never more than 100%. | Money added ÷ Net flow | `investments.report.investing_rate` |
| **Of what came in** | Where each 100 that came in went: invested, kept as cash, and spent. Whole percentages of money in that add up to 100. Money invested beyond what you kept came from earlier savings and is not counted. | Read directly from the ledger | `investments.report.income_split` |
| **Kept as cash** | The part of what you kept (net flow) that you did not move into investments; the last band of the money flow chart. Money added beyond what you kept came from earlier savings, so it is never below zero. | Net flow − Money added | `reporting.service.CashFlow.kept_as_cash` |
| **Average monthly income** | Income in your chosen income categories, averaged over the last 3 or 6 completed months that had any (Settings › Budget). Until a completed month has income, the income set up in Recurring stands in. When scheduled pay falls and you plan on it, the lower pay counts from its month. The budget, reserves and the cash forecast all use it. | Read directly from the ledger | `budgeting.service.BudgetService.income_average` |
| **Average monthly spending** | Money out in your budget categories, leaving out investments and categories outside the budget, averaged over the same 3 or 6 completed months as Average monthly income. The emergency fund can be counted in it (Settings › Budget). | Read directly from the ledger | `budgeting.service.BudgetService.spending_average` |
| **Spent** | What you spent, on the date it counts. Money that pays an expense back lowers that expense's own month, whenever it arrives; Money out and Net flow stay on the day the money moved. | Read directly from the ledger | `budgeting.domain.BudgetLine.actual` |
| **Cost** | What you paid for the units you still hold. | Read directly from the ledger | `investments.report.build_investment_report` |
| **Unrealized gain** | Gain or loss on units you still hold. | Holdings value − Cost | `investments.report.build_investment_report` |
| **Price change on what you hold** | How unrealized gain moved in the period. | Unrealized gain at the end − Unrealized gain at the start | `investments.report.investment_period` |
| **Gain from sales** | Sale proceeds less the cost of the units sold. | Read directly from the ledger | `investments.report.build_investment_report` |
| **Dividends and interest** | Distributions and interest received. | Read directly from the ledger | `investments.report.build_investment_report` |
| **Net gain or loss** | What your investments earned or lost in the period: sales, price changes and payouts. | Gain from sales + Price change on what you hold + Dividends and interest | `investments.report.investment_period` |
| **Money added** | Cash moved into investment accounts from outside, less cash taken out. | Read directly from the ledger | `investments.report.build_investment_report` |
| **Typical move** | How much a holding's month-end price usually moves in a month: the spread (standard deviation) of its monthly price changes, once there are three. | Read directly from the ledger | `investments.journey.holding_history` |
| **Fall from its high** | How far a holding's month-end price sits below the highest month-end price before it, in percent. | Read directly from the ledger | `investments.journey.holding_history` |
| **Average cost** | What you paid for each unit you still hold, fees included. | Cost ÷ Units | `investments.domain.Position.average_cost` |
| **Time-weighted return** | Portfolio performance including brokerage cash. Compound the interval returns between external flows at each day’s close. | Read directly from the ledger | `investments.report.period_performance` |
| **Average rate** | What each unit of a foreign currency you still hold cost you, in the profile currency: conversions count at the rate you got, money in at the day’s rate, and money out takes units at this rate. | Read directly from the ledger | `reporting.fx_positions.Position.average_rate` |
| **Unrealized FX gain** | Today’s value of the foreign money you hold minus what it cost: the exchange-rate gain or loss not yet locked in. | Read directly from the ledger | `reporting.fx_positions.Position.unrealized` |
| **Realized FX gain** | For foreign money that left in the period (spent or converted), what it fetched minus what it cost at the average rate. | Read directly from the ledger | `reporting.fx_positions.Position.realized` |
| **Spread paid** | What conversions in the period cost beyond the market rate of their day: the market value of what you sent minus the market value of what you received. Fees are separate. | Read directly from the ledger | `fx.spread_cost` |
| **Price part** | The part of a foreign holding’s unrealized gain that comes from its price in its own currency, at today’s rate. | Read directly from the ledger | `investments.report.foreign_gain_split` |
| **FX part** | The part of a foreign holding’s unrealized gain that comes from the exchange rate. | Unrealized gain − Price part | `investments.report.foreign_gain_split` |

### From the plan — what-if

| Figure | Meaning | How it is calculated | Function |
|---|---|---|---|
| **Reserves** | Cash you set aside for emergencies and dated goals, less what linked payments already used. It stays in your accounts and in what you own. | Read directly from the plan | `reserves.CashReserveService.breakdown_at` |
| **Bills due** | Bills, subscriptions and loan payments dated today or earlier that nothing has paid yet. | Read directly from the plan | `planning.domain.WhatYouOwe.bills_due` |
| **Loans still to pay** | Every loan payment not paid yet, due or upcoming. | Read directly from the plan | `planning.domain.WhatYouOwe.loans_still_to_pay` |
| **Bills and subscriptions a month** | What your recurring bills and subscriptions come to in a month: a weekly one counts 52 times a year, a yearly one once, a one-off payment not at all. | Read directly from the plan | `planning.health.HealthService.bills_a_month` |
| **Loan payments a month** | What your loan payments come to in a month, counting only loans with payments still to make. | Read directly from the plan | `planning.health.HealthService.loans_a_month` |
| **Total interest** | What a loan with a rate charges in interest over its whole term: on the amount borrowed for the whole term when the rate is flat, on what is still owed each month when it is reducing (monthly payment × months less the amount borrowed). Shown only when the loan has a rate; payments stay spending. | Read directly from the plan | `planning.loan_cost.loan_cost` |
| **Cost of this loan** | The amount borrowed plus its total interest: what the loan costs in all. | Read directly from the plan | `planning.loan_cost.loan_cost` |
| **Bill cash already set aside** | Saved cash in a reserve explicitly linked to a bill, covering its earliest unpaid payments once. Added back when those payments are deducted, because Reserves already holds the same cash. | Read directly from the plan | `planning.service.PlanningService.bill_reserve_coverage` |
| **Bills paid from money kept apart** | Unpaid bills whose own account is kept apart (a dollar or broker account), up to the cash that account holds. Added back when those bills are deducted, because Free cash already leaves that cash out. | Read directly from the plan | `planning.kept_apart.kept_apart_bills` |
| **Debts due now** | What you must pay today or earlier: your bills due. Zakat takes it off unless you turn that off. | Bills due | `planning.position.Position.bills_due` |
| **Base budget** | The amount the budget rule gives: fixed, a share of income or an average. | Read directly from the plan | `budgeting.domain.BudgetLine.budget` |
| **Everyday plan** | Planned less the bills and loan payments scheduled in planned categories: the plan's money for everyday spending, never below zero when the bills are more than the plan. Planned always names the whole plan, bills included (IT-7BB). | Planned − Bills inside the plan | `planning.domain.EverydayBudget.everyday_plan` |
| **Plan leaves to save** | What this month's plan leaves of average monthly income. | Average monthly income − Planned | `planning.health.PlanCheck.plan_saves` |
| **Not yet given a job** | Income no plan, goal or emergency top-up has claimed this month; Fill this month and the goals can give it one. | Average monthly income − Planned − Saving for goals − Emergency fund top-up | `planning.health.PlanCheck.unassigned` |
| **Planned above income** | Not yet given a job when it is below zero: the plan, goals and emergency top-up claim more than average monthly income, by this much (IV-12AN, owner 2026-12-03). One row in Budget's lead is its home; other screens link to it. | Planned + Saving for goals + Emergency fund top-up − Average monthly income | `planning.health.PlanCheck.unassigned` |
| **Planned savings rate** | The share of average monthly income this month's plan leaves unspent. Financial health compares it with your Savings rate limit; the budget and Needs you warn when it falls short. | Plan leaves to save ÷ Average monthly income | `planning.health.PlanCheck.planned_savings_rate` |
| **Savings target** | What your Savings rate limit (Financial health) asks you to keep each month: Average monthly income times that limit. | Read directly from the plan | `planning.health.PlanCheck.savings_target` |
| **Emergency fund top-up** | What the emergency fund lacks to reach six months, spread over two years (owner request 2026-10-05). Nothing once the fund is full. This month's is fixed on the 1st, less what you moved in since, never below zero; money taken out shows from next month (owner, 2026-11-14). | Read directly from the plan | `budgeting.domain.EmergencyFund.top_up` |
| **Saving needed** | What this month's plan must leave: the Savings target, or Saving for goals plus Emergency fund top-up when they need more. | Read directly from the plan | `planning.health.PlanCheck.to_save` |
| **Most you can plan** | The largest plan that still leaves what you need to save. It replaced the budget's separate spending ceiling (2026-10-05). | Average monthly income − Saving needed | `planning.health.PlanCheck.spending_room` |
| **Bills inside the plan** | This month's scheduled bills, due or upcoming, in a category that has a budget. They are part of that budget. | Read directly from the plan | `planning.forecast.CashForecaster.forecast` |
| **Left to pay** | What the month's bills, subscriptions, loan payments and gam'eya instalments still ask, late ones included, in your profile currency (Upcoming). | Read directly from the plan | `planning.calendar.PaymentMonth.left_to_pay` |
| **Already paid** | What of the month's bills, subscriptions, loan payments and gam'eya instalments is settled (Upcoming). | Read directly from the plan | `planning.calendar.PaymentMonth.already_paid` |
| **Due before payday** | What you still have to pay before your next payday: bills late or due today, then Bills and loans and the gam'eya instalments due by then. Safe to spend today leaves all of it out, and every page shows this one sum (owner, 2026-12-18, IV-11AJ3; late bills since 2026-12-22, BT-12AZ). | Bills due + Bills and loans + gam'eya instalments before next income | `planning.domain.CashForecast.due_before_payday` |
| **Bills and loans** | Scheduled bills, subscriptions and loan payments that are not due yet, up to your next payday: the part of Due before payday that is neither late nor a gam'eya instalment. | Read directly from the plan | `planning.forecast.CashForecaster._safe_to_spend` |
| **Income before payday** | Scheduled income other than the salary that arrives before the next payday (BT-7AZ). | Read directly from the plan | `planning.forecast.CashForecaster._safe_to_spend` |
| **Lowest point ahead** | The lowest month-end free cash in the cash forecast, everyday spending and savings included. What if? shows the same figure, day by day: each day is its month's closing moved by what the scenario changes in scheduled cash that day, so a late salary shows on its lowest day (IV-12P, BV-7AW). | Read directly from the plan | `planning.domain.CashForecast.lowest` |
| **Saving for goals** | What dated reserve goals still need this month, spread over the months left. This month's is fixed on the 1st, less what you moved in since (owner, 2026-11-14). | Read directly from the plan | `planning.forecast.CashForecaster._goal_need` |
| **Rest of savings target** | What the Savings target asks a month beyond Saving for goals and Emergency fund top-up (never below zero), so Safe to spend today never counts what you mean to save (owner decision 2026-10-05). What you moved into the emergency fund and goals this month and still hold counts as saved (owner, 2026-11-14). | Savings target − Saving for goals − Emergency fund top-up | `planning.forecast.CashForecaster.forecast` |

### Ledger + Plan — real money after your plans

| Figure | Meaning | How it is calculated | Function |
|---|---|---|---|
| **Lowest scheduled cash** | The lowest projected day-end owned cash balance from confirmed cash and scheduled payments. Excludes variable spending and savings goals; reserves remain in cash. Missing FX makes it unavailable. | Read directly from the plan | `planning.dated_cash.lowest_scheduled_balance` |
| **Cash to share out** | Actual owned liquid cash left after reserves and funded spending. The payday proposal shares it out in four parts that add up to it: Bills protected (bills, loan payments and gam'eya instalments due before payday that those funds do not cover), To your plan, Emergency and goals, Left unassigned. Missing FX makes it unavailable; expected income never contributes. | Read directly from the plan | `planning.funding.CashFundingService.preview` |
| **Spending money left this month** | This month's assigned category cash after owned spending and refunds, floored at zero. Unused funding does not carry automatically. | Read directly from the plan | `planning.funding.CashFundingService.preview` |
| **Outstanding reimbursement** | The eligible amount claimed for an owned expense that valid explicitly linked repayments or refunds have not covered. A claim is not cash before receipt. | Read directly from the plan | `reimbursements.ReimbursementService._claim_summary` |
| **What you owe** | Payments you are certain to make: bills already due, loans and what you owe a savings circle. | Bills due (other than loan payments) + Loans still to pay + Gam'eya still to pay | `planning.position.Position.what_you_owe` |
| **Net worth** | What you own after what you owe. | What you own − What you owe | `planning.position.Position.net_worth` |
| **Debt to net worth** | What you owe for each pound of net worth. None when net worth is zero or less. | What you owe ÷ Net worth | `planning.health.Ratio.percent` |
| **Debt to cash** | What you owe for each pound of cash you own: could your cash clear it today? | What you owe ÷ Cash you own | `planning.health.Ratio.percent` |
| **Loan payments to income** | The share of your income that goes to loan payments, counting only loans with payments still to make. | Loan payments a month ÷ Average monthly income | `planning.health.Ratio.percent` |
| **Fixed costs to income** | The share of your income already promised to bills, subscriptions and loan payments. | (Bills and subscriptions a month + Loan payments a month) ÷ Average monthly income | `planning.health.Ratio.percent` |
| **Free cash** | Money available after reserves and bills due. Includes cash in spendable accounts and the share of investments you have chosen to redeem if needed. | Cash you own − Kept apart + Counted as cash − Reserves − Bills due + Bill cash already set aside + Bills paid from money kept apart | `planning.position.Position.free_cash` |
| **Holdings after sale (estimate)** | What your holdings, deposits included, might fetch if sold or cashed in today, after each class's sale factor. CDs before their earliest withdrawal count 0; early-redeemable CDs count their balance × the CD sale factor; matured CDs count their balance. | Σ Holdings value of each holding × its sale factor | `planning.position.Position.holdings_after_sale` |
| **Remaining holdings after sale (estimate)** | Estimated proceeds from the portion of each owned holding outside Free cash, using its applicable sale factor. | Σ (Holdings value − Counted as cash) of each holding × its sale factor | `planning.position.Position.holdings_after_sale_beyond_cash` |
| **If you sold today (estimate)** | Free cash already includes the share of investments you count as cash at full value. Add cash kept apart and the estimated sale proceeds from the remaining holdings. | Free cash + Kept apart + Remaining holdings after sale (estimate) | `planning.position.Position.if_you_sold_today` |
| **Zakatable wealth** | What zakat is worked out on: what you hold, less the debts due now. | Cash you own + Deposits + Gam'eya paid in + Shares and funds + Gold held as savings + Gold you wear − Debts due now − Gam'eya instalments due now | `zakat.Assessment.zakatable_wealth` |
| **Zakat due** | An estimate by the common rule, for a scholar to confirm: the zakat rate of Zakatable wealth when it is at or above the Nisab, else nothing. | Zakatable wealth × Zakat rate | `zakat.Assessment.zakat_due` |
| **Still to pay** | What is left of Zakat due after what you paid this zakat year; never below zero. | Zakat due − Paid this zakat year | `zakat.Assessment.still_to_pay` |
| **Change in net worth** | How much net worth grew or shrank in the period. | Net worth at the end − Net worth the day before the start − Opening balances in the period | `planning.position.PositionService.change_in_net_worth` |
| **Other changes** | Everything else that moved net worth in the period: loan and circle payments (money out counts them, but they lower what you owe), dividends and interest outside money in, fees, exchange rates on foreign cash, and values you updated by hand (a flat, a car). | Change in net worth − Net flow − Market moves | `planning.position.net_worth_bridge` |
| **Carryover** | Unused plan from last month, added to this month when carryover is on. | Left in plan last month | `budgeting.domain.BudgetLine.opening_carryover` |
| **Planned** | What you plan to spend this month. The month's total also counts background estimates for untracked categories; one from a single month of spending is low confidence and shows a "!" that says why. | Base budget + Carryover | `budgeting.domain.BudgetLine.available` |
| **Left in plan** | What is left of the plan; the Month report and Budget show the same month figure, and a negative one reads "Over plan". Categories outside the budget are in neither. | Planned − Spent | `budgeting.domain.BudgetLine.remaining` |
| **Left in limits** | The plan's remaining money after unpaid planned bills and loans, floored at zero this month. Other months use Left in plan. It leads Budget on the phone and stands beside Left in plan on the PC (owner, 2026-11-09); a day of it is Home's Everyday money. | Read directly from the plan | `planning.domain.EverydayBudget.everyday_left` |
| **Safe to spend today** | What you can spend now without leaning on money that has not arrived: Free cash after what is promised before your next payday. Income that is only expected, the salary included, is not counted. Budget until payday, Saving for goals, Emergency fund top-up and Rest of savings target count for every month until payday (only the days before it in the month it lands), so a long gap between pays is covered. An estimate. Home leads with it, and Can I afford this? checks against it (owner, 2026-11-18). | Expected by payday − Income before payday | `planning.domain.CashForecast.safe_to_spend` |
| **Expected by payday** | What Safe to spend today becomes once the income expected before your next payday arrives (the salary itself ends the window and is not counted). It is shown with the payday date, how payday was chosen (salary, highest recurring income or estimated) and each expected income with its amount and date. It was called Safe to spend until 2026-11-18; the formula has not changed. | Free cash + Income before payday − Due before payday + Bill cash already set aside + Bills paid from money kept apart − Budget until payday − Saving for goals − Emergency fund top-up − Rest of savings target | `planning.forecast.CashForecaster._safe_to_spend` |
| **Budget until payday** | This month's left in plan less the scheduled bills it already covers, so a bill is never counted twice. | Left in plan − Bills inside the plan | `planning.domain.ForecastMonth.budget_spending` |
| **Everyday spending** | This month's Spent less the plan's bills and loan payments already paid (or paid to that bill's payee in its category): what Budget's day rate is about. Budget compares it with the plan's straight-line pace and with last month by the same day. | Read directly from the plan | `planning.domain.EverydayBudget.everyday_spent` |
| **Spent on bills** | Bills on Spending: what a bill or a loan in the plan took, told apart as Everyday spending does, and always rent (Housing & rent) and Loan payments, with no plan too. For any period. | Read directly from the plan | `reporting.spending_parts.split` |
| **Spent day to day** | Everyday money on Spending: all of Spent that is not a bill. Its charts read this one, so rent does not hide the rest (owner, 2026-12-28). | Spent − Spent on bills | `reporting.spending_parts.split` |
| **A usual day** | What a day usually takes: spending day to day with one-offs left out, over the days of the period so far. | Read directly from the plan | `reporting.spending_weeks.average_day` |
| **A usual week** | The average of the last eight whole weeks (Saturday to Friday) before the first one shown, one-offs left out. A week that crosses the month's end is counted whole; the running one says how many of its days have passed. | Read directly from the plan | `reporting.spending_weeks.weeks` |

### Entry-form fields

Forms that record values use the same field names everywhere.

| Field | Layer | Meaning | Replaces |
|---|---|---|---|
| **Date** | Ledger | The day money moved. | Date paid, Date received |
| **As of** | Ledger | The day a balance, holding, price or value is true. | Price date, Statement date |
| **Amount** | Ledger + Plan | Money moved, in the account's currency. A trade's amount includes fees unless *Fees are extra* is ticked; a scheduled item's amount is each payment. | Total paid, Total paid / received, Each payment, Total amount received |
| **Balance** | Ledger | An account balance on the As of date. | Statement closing balance |
| **Value** | Ledger | What a holding or item is worth on the As of date. | Total item value, Current value |
| **Cost** | Ledger | What you paid in total for units you already hold, fees included. | What you paid in total, Invested capital |
| **Units** | Ledger | Shares, fund units, grams or pieces. | Quantity, Pieces, Units you hold |
| **Account** | Ledger + Plan | Where the money moves or the holding sits. | Held in, Received into, Paid from, Paid into |
| **Cash account** | Ledger | The account that pays or receives the cash for a trade in another account. | Paid from / received into, Money goes to |
| **Payee** | Ledger + Plan | Who you paid or who paid you. | Counterparty, Paid to, From |
| **Held for** | Ledger | The person the money or units belong to, if not you. | Whom, Owned by, Owner, Money held for someone else |
| **Category** | Ledger + Plan | What the money was for. | Search category |
| **Type** | Ledger + Plan | The kind of record. | Kind, Action |
| **Name** | Ledger + Plan | The record's name. | Item name |
| **Notes** | Ledger + Plan | Free text. | Details |
| **Fees** | Ledger | Fees inside the amount (tick *Fees are extra* when they are not). | Fees included in total, Fees are excluded from the total |
| **Due date** | Plan | When a scheduled payment is due; when adding, the next one; when editing, the first. | Next date, Next payment date |
| **Last due date** | Plan | The last scheduled payment, when a recurring item ends. | Last date |
| **Payments left / Number of payments** | Plan | How many loan payments; counted from the first due date. | — |
| **Amount set aside** | Plan | Cash assigned to a reserve. It stays in your account. | Cash reserved, Cash assigned |
| **Target amount** | Plan | What a reserve is saving towards. | — |
| **Sale factor** | Plan | The share of its value a holding could fetch today. Classes inherit a parent setting. Without a setting the default is 95%, or 0% for real estate. Certificate redemption terms and savings circles have their own rules. | Liquidation factor |

### Retired names

These names no longer appear on screens. Each is now called:

| Old name | Now |
|---|---|
| Bills and loan payments before next income | Due before payday |
| All accounts | In your accounts |
| Gross balances | In your accounts |
| Money from others | Held for others |
| Cash held for others | Held for others |
| Owned value | What you own |
| Owned net worth | What you own |
| What I own | What you own |
| Liquid cash | Cash you own |
| Owned liquid cash | Cash you own |
| Investment cash | Brokerage cash |
| Investments and deposits | Deposits |
| Investment holdings | Holdings value |
| Current owned value | Holdings value |
| Other owned assets | Other you own |
| Assigned reserves | Reserves |
| Assigned to reserves | Reserves |
| Cash reserved | Reserves |
| Estimated liquid investments | Holdings after sale (estimate) |
| Estimated cash after sale | Holdings after sale (estimate) |
| Estimated available value | If you sold today (estimate) |
| Yours | What you own |
| Safe to spend | Expected by payday |
| Total spending | Money out |
| Net income less spending | Net flow |
| Cashflow | Net flow |
| Average monthly salary | Average monthly income |
| Budgeted | Planned |
| Current budget | Planned |
| Invested capital | Cost |
| What you paid in total | Cost |
| Unrealized gain/loss | Unrealized gain |
| Change in unrealized value | Price change on what you hold |
| Realized gain or loss | Gain from sales |
| Distributions | Dividends and interest |
| Investment result | Net gain or loss |
| Period result | Net gain or loss |
| Period gain/loss | Net gain or loss |
| Result | Net gain or loss |
| Realized gain | Gain from sales |
| Change in unrealized gain | Price change on what you hold |
| New money in | Money added |
| Left in plan after bills | Budget until payday |
| Deposits and holdings after sale (estimate) | Holdings after sale (estimate) |
| Investments if sold (estimate) | Holdings after sale (estimate) |
| New money added this period | Money added |
| Cash added and withdrawn | Money added |
<!-- figures:end -->

## Category taxonomy (why the activity happened)

| Level | Meaning |
|---|---|
| **L1 Activity family** | Personal, Work, Investment. |
| **L2 Broad category** | The analysis bucket inside one family (Personal › Food & groceries, Work › Salary, Investment › Dividends). |
| **L3 Detail** | Unused and empty; add only when a user chooses more detail. |

Categories are not split into income and expense trees: pick the activity that explains the event whatever its sign (a refund keeps the original category). A payee may suggest a category; the user can change it. Categories are picked from a list, never created by typing. A used category is archived, not deleted: readable on old transactions, not selectable for new ones. Sibling names are unique; one name may sit under different families.

## Names and identifiers

| Term | Rule |
|---|---|
| **Name** | Human label on screens; account codes never show under it. Edit headings use the name without its code; transaction edits say "Edit transaction" with the date and payee below. Payee names are unique, other taxonomy names may repeat under different parents. |
| **Code** | Stable machine identifier for links, imports and technical search; not shown in ordinary UI. |
| **ID** | Internal database key; never shown. |
| **Cash and banks** | The first step of the phone Home's ladder (Cash and banks, Free cash, Safe to spend; owner, 2026-11-25): where Free cash starts, Spendable cash: every spendable account (`reporting.service.ReportingService.owned_spendable_cash_by_account`) plus the share of holdings Counted as cash (`planning.position.Position.spendable_cash`). Its rows add up to it; what Free cash then takes off for reserves and goals reads Set aside (owner, 2026-12-23), as *Reserves* is a page of its own; its sheet lists them, and Free cash's working starts from it (`Position.free_cash_working`). Deposits and other holdings are not in it, so it is never called In your accounts (owner, 2026-11-22, r38). |
| **Money's ladder** | Money's hero (owner, 2026-11-25): What you own → What you owe → Net worth in a Nile tile, each opening its sheet (`Position.what_you_own_working`, `Position.what_you_owe_working`, `Position.net_worth_working`), the same shape as Home's ladder. |
| **Ticker / symbol** | Public exchange symbol; not Lightning's code or ID. Optional ISIN also matches sources. |
| **Exchange** | Where a stock or ETF trades, stored as ISO 10383 MIC, shown by common name; no exchange means EGX; funds and gold have none. |
| **Price file** | One market's closing prices, published as a checked folder and refreshed after close; Settings › Price files picks them. Code: pack. |
| **Profile file** | One `<name>-<date>.lightning` file holding a whole encrypted profile: its key file and a fresh encrypted copy of its database. A fresh device opens it with the profile password as a new profile; a backup alone cannot do that. Settings › Save a copy makes one. |
| **Starter workbook** | A fill-in Excel file (Settings › Move your data › Fill it in yourself) with examples: accounts, categories and entries written by name; rows marked Example are ignored. Lightning previews it, adds what is new, and returns the same file with every Code and Reference filled in. Not the onboarding workbook (a full export of an empty profile). |
| **Suggested category** | A proposed category for an unanswered statement row, based on local rules, filing history or a known merchant or word. Use it for one row or the category group, choose a different category, or leave the row in review. |
| **Update manifest** | `UPDATE.json` in a release: version, ZIP name, SHA-256, size, date and key id, with `UPDATE.json.sig` (Ed25519 over `lightning-update-v1:` plus its exact bytes). The app trusts an update only if the pinned key in `update_keys.json` verifies it. Not a licence. |
| **Update prices** | Asks the sources for each held investment's latest close and missing month-end closes (source `ONLINE`); automatic only on the first open after a month ends; shared price files are the backup after two failed tries. |
| **Market key** | A price file's permanent name for an instrument: ISO 3166 country and ticker, `EG:FUND:<id>`, or a currency pair; stored on the matched asset. |
| **Unit** | What is counted for an asset. |
| **Transaction reference (ref)** | Fixed human ID, unchanged when the date is edited; a line adds `/n`. |
| **Date input** | ISO, day/month/year or day/month (current year); stored as ISO; ambiguous dates are day-first. |
| **Amount input** | A number (`1,250.50`, Arabic-Indic digits) or a sum with + - * / ^ and brackets, evaluated brackets, ^, * and /, then + and -; a bracket after a number multiplies. Unclear input is refused with the reason. |
| **Tag** | A #word in notes (letters, digits, - or _, at least one letter, case-insensitive); links to every transaction with it; same as the exact register search. |
| **Rule** | Settings › Rules: when payee, notes, amount, account or direction fit, set a category, add tags or split money out. The most specific wins; it applies before the payee's usual category; the past changes only on request. |
| **Ask AI** | One Excel file Lightning builds on this device for a person to give to an AI tool: the first sheet is the request (the question, what the answer needs, the rules), then Totals to check, then the records. The window asks What about? and When?; it opens from the button on an analysis tab, set to that tab, or from Settings › Your data. The PC saves it; the phone shares it to the app the person picks, or saves it. Lightning sends nothing itself. Code: `workflows/ask_ai.py`. |
| **Hide payees and notes** | Ask AI's switch, on until switched off: a payment keeps its date, category and amount only, and the names a person gave accounts, holdings and bills become labels such as Bank account 1 in every sheet. Off, payees, account names and notes are in the file. Ids, refs, descriptions and card digits never are. |
| **Privacy mode** | Blurs every money amount (not percentages, dates, names); hover shows it. The eye beside Search or "Hide amounts" in the command bar; remembered per profile. |

## Asset and account taxonomy (what vs where)

Asset class and exposure are separate. **Risk level** (Low, Medium or High risk) is what target allocation and the investment planner split by (owner, 2026-11-14, NF-12AM): a holding starts in its class's level (`lightning/assets/risk.py` `DEFAULT_RISK`: stocks High; gold, silver, equity, gold and other funds, real estate and other investments Medium; fixed income, money market and Cloud funds, deposits and gam'eya Low) and can be moved on its own page; cash in a deposit account takes that account's class's level. Account kinds describe the container: cash wallet, bank, deposit, brokerage (cash plus holdings), physical-asset location, other asset account. Code patterns: account `INSTITUTION-TYPE-CURRENCY` (`THNDR-BRK-EGP`); asset `CLASS:SYMBOL` (`STK:COMI`, `GLD:21K`).

## Transaction and posting types

`OPN` opening · `IN` inflow · `OUT` outflow · `TRF` internal transfer · `BUY` buy · `SEL` sell · `DIV` dividend · `VAL` system valuation · `ADJ` reconciliation adjustment · `CNV` currency conversion. Buy, sell and dividend are entered in the brokerage register.

## العربية — المسرد العربي

الأسماء العربية المصرية المعتمدة في التطبيق (صوت طبيعي وكلام الناس، اختاره صاحب المشروع يوم 2026-12-24، وكلمة واحدة لكل حاجة). الاسم الإنجليزي هو اسم الجدول أعلاه؛ المعنى والصيغة هناك.

| Term | Arabic |
|---|---|
| Ledger | السجل |
| Plan | الخطة |
| Report | التقرير |
| Account | الحساب |
| Financial asset | استثمار |
| Asset class | نوع الاستثمار |
| Exposure | مرتبط بإيه |
| Holding / position | استثمار |
| Balance | الرصيد |
| Transaction | معاملة |
| Main ledger | السجل الرئيسي |
| Transfer | تحويل |
| Investment trade | صفقة استثمار |
| Budget | ميزانيتك |
| Category | الفئة |
| Payee | لمين / من مين |
| Who (column heading) | مين |
| Held for | أمانة لـ |
| Name | الاسم |
| Code | الرمز |
| ID | المعرّف |
| Date | التاريخ |
| As of | لحد |
| Amount | المبلغ |
| Units | الوحدات |
| Notes | ملاحظات |
| Due date | تاريخ الاستحقاق |
| Sale factor | نسبة البيع |
| Financial health | صحتك المالية |
| Home node / Home | الجهاز الرئيسي |
| Borrower | الجهاز المستعير |
| Checkout | إعارة الصلاحية |
| Checkpoint | نقطة المراجعة |
| Lend | سلّف |
| Hand back | رجّع |
| Received | مستلَم |
| Accepted | مقبول |
| L1 — Activity family | المستوى الأول — عائلة النشاط |
| L2 — Broad category | المستوى الثاني — الفئة العامة |
| L3 — Detail | المستوى الثالث — التفصيل |
| Personal | شخصي |
| Work | عمل |
| Investment | استثمار |
| Opening | رصيد افتتاحي |
| Inflow | فلوس داخلة |
| Outflow | فلوس خارجة |
| Investment buy / sell | شراء / بيع استثمار |
| Dividend | توزيع أرباح |
| Valuation | تقييم |
| Reconciliation adjustment | تسوية رصيد |
| Conversion | تحويل عملة |
| Physical item | القطعة |
| Net gold weight | وزن الدهب الصافي |
| Fine-gold exposure | الدهب الصافي اللي عندك |
| Acquisition cost | تكلفة الشراء |
| Manual item valuation | سعر كتبته بنفسك للقطعة |
| Confirmed alias | اسم بديل مؤكد |
| Search suggestion | اقتراح بحث |
| Privacy mode | وضع الخصوصية |
| Amount input | إدخال المبلغ |
| Amount set aside | المبلغ المحجوز |
| CD terms | شروط شهادة الإيداع |
| Cash account | حساب كاش |
| Cash forecast | توقع الكاش |
| Cash planning | تخطيط الكاش |
| Change ownership | الفلوس دي بتاعة مين؟ |
| Cost basis / average cost | أساس التكلفة / متوسط التكلفة |
| Date input | إدخال التاريخ |
| Earliest withdrawal date | أقرب تاريخ للسحب |
| Exchange | البورصة |
| Expense paid for you | مصروف حد دفعه عنك |
| Fees | الرسوم |
| Financial health limit | حد الصحة المالية |
| ISIN | رقم ISIN |
|Karat-specific gold price | سعر الذهب حسب العيار |
| Last due date | آخر تاريخ استحقاق |
| Ledger-line reference | رقم الحركة |
| Linked (import row) | مرتبط (صف مستورد) |
| Market key | مفتاح السوق |
| Observed-month average | متوسط الشهور المتسجلة |
| Opening adjustment | تسوية افتتاحية |
| Owner ID | رقم صاحب الفلوس |
| Payment status | حالة الدفع |
| Payments left / Number of payments | الدفعات المتبقية / عدد الدفعات |
| Price file | ملف الأسعار |
| Realized / unrealized return | عائد محقق / غير محقق |
| Recurring item | بند متكرر |
| Reevaluation ledger | سجل إعادة التقييم |
| Revaluation | إعادة تقييم |
| Rule | قاعدة |
| Saving needed | المطلوب ادخاره |
| System-generated posting | حركة سجّلها لايتنينج |
| Tag | وسم |
| Target amount | المبلغ المستهدف |
| Ticker / symbol | رمز التداول |
| Transaction reference (ref) | مرجع المعاملة |
| Type | النوع |
| Update prices | تحديث الأسعار |
| Value | القيمة |
| Void / delete | إلغاء / حذف |
| XIRR | العائد السنوي |
| عائد الشراء | ما حققته عملية شراء واحدة حتى الآن مقسومًا على تكلفتها |
| في السنة | المعدل السنوي الذي يحوّل تكلفة عملية شراء إلى قيمتها خلال مدة الاحتفاظ |
| In your accounts | في حساباتك |
| Held for others | أمانة لغيرك |
| What you own | اللي تملكه |
| Bank and wallet cash | كاش البنك والمحفظة |
| Brokerage cash | الكاش اللي عند السمسار |
| Cash you own | الكاش اللي تملكه |
| Deposits | الودايع والشهادات |
| Gam'eya paid in | جمعية مدفوعة |
| Gam'eya still to pay | جمعية لسه عليك |
| Holdings value | قيمة الاستثمارات |
| Other you own | حاجات تانية تملكها |
| Reserves | المبالغ المحجوزة |
| Bills due | فواتير مستحقة |
| Loans still to pay | قروض لسه عليك |
| What you owe | اللي عليك |
| Net worth | صافي ثروتك |
| Bills and subscriptions a month | الفواتير والاشتراكات شهريًا |
| Loan payments a month | أقساط القروض شهريًا |
| Debt to net worth | الديون مقارنة بصافي ثروتك |
| Debt to cash | الديون مقارنة بالكاش |
| Loan payments to income | أقساط القروض من دخلك |
| Fixed costs to income | المصاريف الثابتة من دخلك |
| Free cash | الكاش المتاح |
| Portfolio value | قيمة المحفظة |
| Holdings after sale (estimate) | قيمة الاستثمارات بعد البيع (تقديري) |
| Remaining holdings after sale (estimate) | قيمة الاستثمارات الباقية بعد البيع (تقديري) |
| If you sold today (estimate) | لو بعت النهارده (تقديري) |
| Zakat | الزكاة |
| Zakat day | يوم الزكاة |
| Zakatable wealth | المال اللي بتتحسب عليه الزكاة |
| Nisab | النصاب |
| Zakat rate | نسبة الزكاة |
| Zakat due | الزكاة المستحقة |
| Paid this zakat year | اللي دفعته السنة دي |
| Shares and funds | الأسهم والصناديق |
| Gold held as savings | دهب محوّشه |
| Gold you wear | الدهب اللي بتلبسه |
| Debts due now | ديون مستحقة دلوقتي |
| Money in | فلوس داخلة |
| Money out | فلوس خارجة |
| Net flow | الداخل ناقص الخارج |
| Savings rate | نسبة الادخار |
| Opening balances in the period | الأرصدة الافتتاحية خلال الفترة |
| Change in what you own | التغير في اللي تملكه |
| Change in net worth | التغير في صافي ثروتك |
| Per month | شهريًا |
| Usual month | الشهر المعتاد |
| Usual savings rate | نسبة الادخار المعتادة |
| Usual range | النطاق المعتاد |
| Investing rate | نسبة الاستثمار |
| Average monthly income | متوسط الدخل الشهري |
| Average monthly spending | متوسط المصروفات الشهرية |
| Base budget | الميزانية الأساسية |
| Carryover / Budget carryover | المبلغ المرحّل |
| Planned | المخطط |
| Spent | المصروف |
| Left in plan | المتبقي في الخطة |
| Plan leaves to save | المتبقي للادخار من الخطة |
| Planned savings rate | نسبة الادخار المخططة |
| Savings target | هدف الادخار |
| Emergency fund top-up | زيادة صندوق الطوارئ |
| Most you can plan | أقصى مبلغ تقدر تخطط له |
| Cost | التكلفة |
| Unrealized gain | ربح غير محقق |
| Price change on what you hold | التغيّر في قيمة استثماراتك |
| Gain from sales | أرباح البيع |
| Dividends and interest | توزيعات وفوايد |
| Net gain or loss | صافي الربح أو الخسارة |
| Money added | فلوس مضافة |
| Typical move | الحركة المعتادة |
| Fall from its high | الانخفاض من أعلى قيمة |
| Average cost | متوسط التكلفة |
| Growth | النمو |
| Average rate | متوسط السعر |
| Unrealized FX gain | ربح فروق العملة غير المحقق |
| Realized FX gain | ربح فروق العملة المحقق |
| Spread paid | فرق السعر المدفوع |
| Price part | جزء السعر |
| FX part | جزء العملة |
| Safe to spend today | المتاح للصرف النهارده |
| Expected by payday | المتوقع لحد القبض |
| Day’s net | صافي اليوم |
| Investments moved | حركة الاستثمارات |
| Bills inside the plan | الفواتير ضمن الخطة |
| Budget until payday | الميزانية لحد المرتب |
| Everyday spending | المصاريف اليومية |
| Due before payday | المستحق قبل القبض |
| Saving for goals | الادخار للأهداف |
| Rest of savings target | باقي هدف الادخار |
| Activity | النشاط |
| Loan | قرض |
| Reserve | مبلغ محجوز |
| Opening balance | رصيد افتتاحي |
| Unit | وحدة |
| Paid | مدفوع |
| Skipped | متخطّى |
| Due | مستحق |
| Upcoming | قادم |
| From | من |

**Paid for work** marks the part of an expense the employer owes. It is excluded from personal spending until the user absorbs an unpaid balance.
