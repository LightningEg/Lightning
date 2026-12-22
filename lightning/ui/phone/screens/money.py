"""Money (IV-3AY10, guideline C11.5): "What do I have, what do I owe, what is coming?". Net worth always today, the
balances themselves (four, the accounts you spend from first, then "All n") so a daily balance is one tap from any slot,
then Activity, Investments, and two cards of places, each row with its own figure (IV-11R, r50): Reports (Report,
Spending, Weekly review) and Plans (Bills, Loans, Goals and reserves, Financial health, Zakat). No page only lists
links. Under Net worth, its trend at each month end and what you own as one bar by asset class (IV-11D4, C07.3.1 and
A04). Services calculate; this module only picks and orders."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from lightning.core.dates import fmt_date
from lightning.planning import bill_state
from lightning.planning.bill_state import BillRow, BillState
from lightning.ui import charts
from lightning.ui.status import missing_rate
from lightning.ui.visuals import month_ends

ZERO = Decimal(0)
ACCOUNTS_SHOWN = 4
COMING_UP = 2   # IV-11H: twelve rows at most under the hero; the head opens every bill
BILLS_HORIZON_DAYS = 60   # BV-11L4: Coming up and Bills read the same window
UPCOMING = (BillState.DUE_SOON, BillState.BEFORE_PAYDAY, BillState.LATER)
TREND_MONTHS = 12
INVEST_TYPES = ("DEPOSIT", "BROKERAGE", "PHYSICAL_ASSET", "OTHER_ASSET")
SPEND_FROM = ("BANK", "CASH", "CASH_AT_HAND")   # IV-11R (r50 F4): the accounts touched every day lead Money's card
# A04.1: what you own in a fixed order, four then Other; a fund joins its family (the bar has no room for shades).
FAMILIES = (("cash", "Cash"), ("deposits", "Deposits"), ("gold", "Gold"), ("equity", "Stocks"), ("other", "Other"))
FAMILY_OF_TONE = {"cash": "cash", "deposits": "deposits", "money-market": "deposits", "fixed-income": "deposits",
                  "gold": "gold", "gold-fund": "gold", "equity": "equity", "equity-fund": "equity",
                  "property": "other", "other": "other", "other-fund": "other"}


@dataclass(frozen=True)
class AccountRow:
    id: int
    name: str
    balance: Decimal
    kind: str = ""          # IV-11M7: the account's short kind ("Bank account", "Certificates")
    institution: str = ""   # for its tile (logo or monogram)
    type: str = ""          # AccountType value, for the tile's icon and which card it joins
    native_cash: Decimal | None = None  # IV-11AL1: its own-currency cash when no rate or price can value it (never a 0)
    currency: str = ""


@dataclass(frozen=True)
class LeftOut:
    """The accounts a total leaves out because a rate or price is missing, for the "!" beside it (owner, 2026-12-22)."""
    names: tuple[str, ...]
    currency: str       # the one rate that is missing; "" when a price, or more than one rate, is
    partly: bool        # some of their value is counted


@dataclass(frozen=True)
class MoneyScreen:
    net_worth: Decimal
    what_you_own: Decimal
    what_you_owe: Decimal
    since_start: Decimal | None        # net worth now less at the start of the month; None when it cannot be known
    accounts: tuple[AccountRow, ...]   # the first ACCOUNTS_SHOWN, largest first
    accounts_more: int
    accounts_total: Decimal
    held_for_others: Decimal           # the one quiet line when accounts differ from what you own
    coming_up: tuple[BillRow, ...]     # at most COMING_UP, never late
    late_count: int                    # late bills are one pointer to Home's catch-up, not rows here
    holdings_value: Decimal
    has_accounts: bool                # a fresh profile gets one first step instead of zero figures
    zakat: bool = False                # Zakat is on: its page is one of the places below
    goals_funded: int = 0              # goals and reserves at their target ("3 of 4 funded")
    goals_count: int = 0
    health_watch: int | None = None    # health figures outside their Good band; None when none has a limit
    working: object = None             # NF-12AB4: Net worth's working, for the hero's sheet
    trend: dict | None = None          # charts.trend of net worth at each month end; the last point is today
    own_working: object = None         # Money's ladder (owner, 2026-11-25): What you own, then What you owe, each with its parts
    owe_working: object = None
    own_split: tuple[dict, ...] = ()   # what you own by asset class family: {key, label, value, share}, A04 order
    strip: tuple[dict, ...] = ()       # NF-7AR3: today and the next 13 days of payments, each day a way into Upcoming
    units: tuple[dict, ...] = ()       # 3AY10 (owner 2026-11-11): Net worth in US dollars and grams of 21K gold, dated
    review_total: int = 0              # IV-11M1: Activity is reached from Money; To review's count, Activity's own figure
    month_count: int = 0               # IV-11M7: transactions this month so far (All transactions' note)
    investments: tuple[AccountRow, ...] = ()   # IV-11M7: the investment accounts (certificates, brokers, gold), largest first
    # IV-11R (r50 P1): each place Money opens carries its own figure, the one that place leads with
    in_this_month: Decimal | None = None      # Report's Money in for this month (the change itself is the hero's line)
    spent_this_month: Decimal | None = None   # Spending's Money out for this month so far
    review_count: int = 0                     # the Weekly review's decisions
    due_before_payday: Decimal | None = None  # Bills' lead; None when no payday is planned
    loans_left: Decimal = ZERO                # Loans' lead: Loans still to pay
    set_aside: Decimal = ZERO                 # Goals and reserves' lead: Set aside
    zakat_due: Decimal | None = None          # Zakat's answer; None when it cannot be estimated
    zakat_reaches: bool | None = None         # whether wealth reaches the nisab
    left_out: LeftOut | None = None           # accounts the totals cannot count yet, behind the "!" beside Net worth


def _goals(c) -> tuple[int, int]:
    rows = [r for r in c.reserves.list_active() if r["target"] > ZERO]
    return sum(1 for r in rows if r["remaining"] <= ZERO), len(rows)  # not money: a count of goals


def _health_watch(c, day: date) -> int | None:
    bands = [f.band for f in c.health.figures(day) if f.band]
    return sum(1 for b in bands if b != "good") if bands else None  # not money: a count of figures


def net_worth_trend(c, day: date, count: int = TREND_MONTHS) -> dict:
    """Net worth at the end of each month, the last point today (C07.3.1): the hero's own figure ends the line."""
    points = [(key, c.position.net_worth_at(end).net_worth) for key, end in month_ends(day, count, c.reporting.first_activity_date())]
    return charts.trend([k for k, _ in points], [{"name": "Net worth", "tone": "hold", "area": True,
                                                 "values": [v for _, v in points]}])


def own_split(position) -> tuple[dict, ...]:
    """What you own as one bar (A04): cash you own, then each holding class in its family, and the rest (a flat, a
    car) in Other. The parts add to What you own; a part at zero or below is left out of the bar and the rows."""
    totals = position.by_family([key for key, _ in FAMILIES], lambda code: FAMILY_OF_TONE[charts.class_tone(code)])
    shown = [(key, label, totals[key]) for key, label in FAMILIES if totals[key] > ZERO]
    whole = sum((v for _, _, v in shown), ZERO)  # not money: the bar's length, for the shares
    return tuple({"key": key, "label": label, "value": value, "share": float(value / whole * 100)}  # not money
                 for key, label, value in shown) if whole > ZERO else ()


def _balances(c, day: date) -> list[AccountRow]:
    rows = []
    for account in c.accounts.list(active_only=True):
        if account.parent_id:      # a currency pocket is part of its broker's row
            continue
        value = c.reporting.account_value(account.id, day)
        if value is not None:
            rows.append(AccountRow(account.id, account.name, value, account.type_short, account.institution or account.name,
                                   "CASH_AT_HAND" if account.cash_at_hand else account.account_type.value,
                                   c.reporting.cash_when_unvalued(account.id, day), account.currency))
    rows.sort(key=lambda r: (-r.balance, r.name.casefold()))
    return rows


def _left_out(rows: list[AccountRow], position) -> LeftOut | None:
    missing = [r for r in rows if r.native_cash is not None]
    if not missing:
        return None
    rates = [missing_rate(reason.split(" — ")[-1]) for reason in position.unvalued]
    return LeftOut(tuple(r.name for r in missing), rates[0] if rates and len(set(rates)) == 1 else "",
                   any(r.balance for r in missing))


def _strip(c, day: date) -> tuple[dict, ...]:
    """Coming up's two weeks (NF-7AR3), the phone Upcoming tab's own strip; no forecast here, so no short mark."""
    if not c.planning.items():
        return ()
    from lightning.planning.calendar import payment_window
    from lightning.ui.phone.presenters.upcoming import STRIP_DAYS, strip_days
    return tuple(strip_days(payment_window(c.planning, c.gameya, day, STRIP_DAYS)))


def build(c, day: date) -> MoneyScreen:
    now = c.position.at(day)
    try:  # the Overview's own figure: the day before the month began to today (PositionService, one home)
        since, _reason = c.position.change_in_net_worth(day.replace(day=1), day)
    except Exception:  # history that cannot be rebuilt: the hero then says nothing about change
        since = None
    rows = _balances(c, day)
    bills = bill_state.unpaid_bills(c.planning, day, BILLS_HORIZON_DAYS)
    funded, goals = _goals(c)
    spend_first = [r for r in rows if r.type in SPEND_FROM] + [r for r in rows if r.type not in SPEND_FROM]  # not money: rows
    return MoneyScreen(
        working=now.net_worth_working, own_working=now.what_you_own_working, owe_working=now.what_you_owe_working,
        net_worth=now.net_worth, what_you_own=now.what_you_own, what_you_owe=now.what_you_owe, since_start=since,
        accounts=tuple(spend_first[:ACCOUNTS_SHOWN]), accounts_more=max(len(rows) - ACCOUNTS_SHOWN, 0),  # not money
        accounts_total=c.reporting.balances_total([r.balance for r in rows]), held_for_others=now.held_for_others,
        coming_up=tuple(b for b in bills if b.state in UPCOMING)[:COMING_UP],
        late_count=sum(1 for b in bills if b.state in (BillState.LATE, BillState.LATE_STALE)),  # not money
        holdings_value=now.holdings_value, has_accounts=bool(c.accounts.list()), zakat=c.zakat.enabled(),
        goals_funded=funded, goals_count=goals, health_watch=_health_watch(c, day),
        trend=net_worth_trend(c, day), own_split=own_split(now), strip=_strip(c, day),
        units=tuple(c.position.in_other_units(now.net_worth, day, c.zakat.gold_price_24k(fmt_date(day)))),
        review_total=_review_total(c, day),
        month_count=c.reporting.register_page(None, day.replace(day=1), day, 1, 1)[1],
        investments=tuple(r for r in rows if r.type in INVEST_TYPES)[:3], left_out=_left_out(rows, now), **_places(c, day))


def _places(c, day: date) -> dict:
    """The figure each of Money's places leads with (IV-11R, r50 P1), read from the service that page reads."""
    from lightning.core.dates import month_of
    from lightning.ui import spending_page
    from lightning.workflows.review import ReviewInbox
    out: dict = {"loans_left": c.planning.what_you_owe(day).loans_still_to_pay,
                 "in_this_month": c.reporting.cash_flow(day.replace(day=1), day).inflows}
    try:
        out["spent_this_month"] = spending_page.facts(c, {"period": "month", "month": month_of(day)})["spending_total"]
    except Exception:  # a period the spending page cannot read: the row keeps its name only
        out["spent_this_month"] = None
    try:
        out["review_count"] = len(ReviewInbox(c).items(day))  # not money: a count of decisions
    except ValueError:  # history the inbox cannot read yet: the row keeps its name only
        out["review_count"] = 0
    try:
        forecast = c.forecaster.forecast(day)
        out["due_before_payday"] = forecast.due_before_payday if forecast.next_income_date else None
    except ValueError:  # free cash unknown for this day (reserve history incomplete): Bills keeps its name only
        out["due_before_payday"] = None
    reserves = c.reserves.list_active()
    emergency = next((r for r in reserves if r["kind"] == "EMERGENCY"), None)
    out["set_aside"] = c.reserves.totals([r for r in reserves if r["kind"] != "EMERGENCY"],
                                         emergency["effective_allocated"] if emergency else ZERO)[2]
    if c.zakat.enabled():
        assessment = c.zakat.assess(day)
        out["zakat_due"] = assessment.still_to_pay if assessment.still_to_pay is not None else assessment.zakat_due
        out["zakat_reaches"] = assessment.reaches_nisab
    return out


def _review_total(c, day: date) -> int:
    """To review's count, as Activity counts it (one card per decision)."""
    from lightning.ui.phone.screens.activity import review_items
    from lightning.ui.phone.screens.review_cards import review_cards
    try:
        return len(review_cards(c, day, review_items(c, day)))  # not money
    except ValueError:  # history the inbox cannot read yet (free cash unknown): Money still opens, without the count
        return 0


@dataclass(frozen=True)
class AccountsPage:
    rows: tuple[AccountRow, ...]       # every balance, largest first
    total: Decimal
    held_for_others: Decimal
    left_out: LeftOut | None = None


def accounts_page(c, day: date) -> AccountsPage:
    """Every balance (the page behind Money's "N more"): the list is the balances themselves, no fields."""
    rows = _balances(c, day)
    position = c.position.at(day)
    return AccountsPage(tuple(rows), c.reporting.balances_total([r.balance for r in rows]), position.held_for_others,
                        _left_out(rows, position))


@dataclass(frozen=True)
class BillsPage:
    late: tuple[BillRow, ...]          # one question, not a wall of red rows
    week: tuple[BillRow, ...]
    before_payday: tuple[BillRow, ...]
    after_payday: tuple[BillRow, ...]
    due_before_payday: Decimal = Decimal(0)   # the forecaster's Due before payday, the page's lead (2026-11-25)
    late_total: Decimal = Decimal(0)          # what is still owed on the Late group; due today is not late (BT-12AZ)
    payday: str = ""                          # the next income date, "" when none is planned
    # IV-11AJ3: the gam'eya instalments Due before payday counts, as rows beside the bills (owner, 2026-12-18),
    # keyed by the group they sit in: late, week or before (dicts: name, date, amount, late_days, href).
    gameya: tuple = ()

    owed: dict = field(default_factory=dict)  # still owed on each bill in the profile currency, by item and due date

    def amount(self, b: BillRow) -> Decimal:
        return self.owed[(b.payment.item.id, b.due_date)]

    def gameya_in(self, group: str) -> tuple:
        return tuple(g for g in self.gameya if g["group"] == group)


def bills_page(c, day: date) -> BillsPage:
    """The one bill state, grouped for the phone (C11.5): Late first as a block, then this week, before payday and after.
    The same open bills Home's To do and Money's Coming up read, so a bill is counted once everywhere."""
    rows = bill_state.unpaid_bills(c.planning, day, BILLS_HORIZON_DAYS)
    pick = lambda *states: tuple(b for b in rows if b.state in states)  # noqa: E731
    forecast = c.forecaster.forecast(day)
    late, gameya = pick(BillState.LATE, BillState.LATE_STALE), _gameya_rows(c, forecast, day)
    return BillsPage(late, pick(BillState.DUE_SOON),
                     pick(BillState.BEFORE_PAYDAY), pick(BillState.LATER),
                     due_before_payday=forecast.due_before_payday, owed={(b.payment.item.id, b.due_date): c.planning.still_owed_in_base([b.payment], day) for b in rows},
                     late_total=c.planning.late_total([b.payment for b in late], [g["amount"] for g in gameya if g["group"] == "late"], day),
                     payday=forecast.next_income_date or "", gameya=gameya)


def _gameya_rows(c, forecast, day: date) -> tuple:
    """IV-11AJ3: the gam'eya instalments behind Due before payday (the same rows Plan lists), grouped as bills are."""
    from lightning.core.dates import parse_date
    from lightning.planning.calendar import gameya_due
    from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
    until = forecast.next_income_date
    if not until or not forecast.taken_off(GAMEYA_BEFORE_PAYDAY) or getattr(c, "gameya", None) is None:
        return ()
    rows = []
    for e in gameya_due(c.planning, c.gameya, day, parse_date(until)):
        days = (parse_date(e.date) - day).days  # not money
        group = "late" if days < 0 else "week" if days <= bill_state.SOON_DAYS else "before"
        rows.append({"name": e.name, "date": e.date, "amount": e.left, "late_days": max(-days, 0), "group": group,
                     "href": f"/gameya/{e.circle_id}"})
    return tuple(rows)
