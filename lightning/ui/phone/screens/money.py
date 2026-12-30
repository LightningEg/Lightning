"""Money (V2, owner's mockup 2026-12-23): "What do I have, what do I owe?". Net worth always today, then its parts, which add
up to it: Cash and banks (Home's figure), Invested (investing only), Also yours (a flat, dollars, cash at a broker, what
people owe you: none of it in Safe to spend), less You owe; then how it moved since the year's first month end, and the
pages behind. The Accounts, Bills and Activity pages read their rows here too. Services calculate; this module only
picks and orders."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import fmt_date
from lightning.core.figures import label
from lightning.core.money import fmt
from lightning.reporting.account_figures import in_own_currency
from lightning.reporting.period_compare import total as total_of
from lightning.deposits.gameya import installment_date
from lightning.investments.owned import counts_as_invested
from lightning.planning import bill_state
from lightning.planning.bill_state import BillRow, BillState
from lightning.planning.domain import PlanKind
from lightning.ui import river
from lightning.ui.phone.screens import invest
from lightning.ui.status import missing_rate
from lightning.ui.targets import target_plan
from lightning.ui.visuals import month_ends

ZERO = Decimal(0)
SHOWN = 3
LISTED = 5   # payments a group of bills shows before Other
BILLS_HORIZON_DAYS = 60   # BV-11L4: Coming up and Bills read the same window
TREND_MONTHS = 12
READY = "Cash, ready to invest"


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
class Line:
    """One named part of a sheet: an account, a thing you own, a debt."""
    name: str
    value: Decimal
    note: str = ""              # words to translate, with ``words`` in them
    words: dict = field(default_factory=dict)
    href: str = ""
    icon: str = ""
    kind: str = ""              # institution tile: the account's type; "" draws ``icon``
    institution: str = ""
    share: float | None = None  # the bar under it, in percent
    colour: str = ""
    category_id: int | None = None  # a debt's own drawing
    native: str = ""            # its own currency's amount, already in figures


@dataclass(frozen=True)
class Part:
    total: Decimal
    rows: tuple[Line, ...] = ()
    more: tuple[Line, ...] = ()
    more_total: Decimal = ZERO


@dataclass(frozen=True)
class MoneyScreen:
    has_accounts: bool                 # a fresh profile gets one first step instead of zero figures
    net_worth: Decimal
    since_start: Decimal | None        # net worth now less at the start of the month; None when it cannot be known
    cash: Part
    invested: Part
    also: Part
    owe: Part
    owe_until: str = ""                # the last planned payment of a loan or circle
    on_target: Decimal | None = None   # how much of what is invested sits where its targets want it, in percent
    trend: dict | None = None          # net worth at each month end; the last point is today
    grown: Decimal | None = None       # between that line's first point and today
    trend_start: str = ""
    units: tuple[dict, ...] = ()       # 3AY10 (owner 2026-11-11): Net worth in US dollars and grams of 21K gold, dated
    workings: tuple = ()               # NF-12AB4: how What you own, then Net worth, add up from the sheets above
    held_for_others: Decimal = ZERO
    zakat: bool = False
    zakat_due: Decimal | None = None   # None when below the nisab, or when it cannot be estimated
    left_out: LeftOut | None = None    # accounts the totals cannot count yet, behind the "!" beside Net worth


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



def _part(c, total: Decimal, rows: list[Line], shown: int = SHOWN, bars: bool = True, first=None) -> Part:
    """The biggest rows, each with its length against the biggest; the rest are one figure. A row that ``first`` picks is
    always among the ones shown."""
    rows = sorted((r for r in rows if r.value), key=lambda r: (-r.value, r.name.casefold()))
    if first and len(rows) > shown + 1:  # not money: rows. With nothing to hide, the biggest stay first
        kept = [r for r in rows if first(r)][:shown]
        kept += [r for r in rows if r not in kept][:shown - len(kept)]  # not money: rows
        rows = [r for r in rows if r in kept] + [r for r in rows if r not in kept]  # not money: rows
    if len(rows) == shown + 1:  # not money: one name is not worth an Other
        shown += 1  # not money: rows
    top = rows[0].value if rows else ZERO
    if bars and top > ZERO:
        rows = [replace(r, share=float(max(r.value, ZERO) / top * 100)) for r in rows]  # not money: a bar's length
    return Part(total, tuple(rows[:shown]), tuple(rows[shown:]), c.reporting.balances_total([r.value for r in rows[shown:]]))


def _cash(c, position) -> Part:
    rows = []
    for r in c.reporting.owned_spendable_cash_by_account(position.as_of):
        a = r["account"]
        rows.append(Line(a.name, r["value"], "{amt} more is held for others" if r["held"] else a.type_short, {"amt": fmt(r["held"], 0)} if r["held"] else {},
                         f"/accounts/{a.id}", kind="CASH_AT_HAND" if a.cash_at_hand else a.account_type.value, institution=a.institution or a.name))
    return _part(c, position.spendable_account_cash, rows)


def _invested(c, position) -> Part:
    rows = [Line(k["name"], k["value"], "{n} holdings" if len(k["items"]) > 1 else "", {"n": len(k["items"])}, f"/investments?kind={k['key']}", k["icon"], colour=k["colour"])
            if len(k["items"]) > 1 else Line(k["name"], k["value"], k["items"][0].asset, {}, f"/investments?kind={k['key']}", k["icon"], colour=k["colour"])
            for k in invest.kinds(c, position)]
    return _part(c, position.invested, rows)


def _also(c, position, day: date) -> Part:
    """What you own beside cash and investing, named one by one; the rows add up to the part."""
    accounts = {a.id: a for a in c.accounts.list()}
    rows = [Line(item.account, item.value, "Your price", {}, f"/accounts/{item.account_id}", "house" if cls.code.startswith("REAL_ESTATE") else "tag")
            for cls in position.classes if not counts_as_invested(cls.code) for item in cls.items if item.value]
    for r in c.reporting.owned_cash_kept_apart_by_account(position.as_of):
        broker = accounts[r["id"]].account_type.value == "BROKERAGE"
        foreign = r["currency"] != c.reporting.base_currency and not broker
        rows.append(Line(accounts[r["id"]].name, r["value"], READY if broker else "" if foreign else "Kept apart", {}, f"/accounts/{r['id']}",
                         "up" if broker else "globe" if foreign else "money", native=f"{fmt(c.reporting.account_balance(r['id'], day), 0)} {r['currency']}" if foreign else ""))
    if position.owed_to_you:
        rows.append(Line("Owed to you", position.owed_to_you, "", {}, "/money-from-others?return_to=/money", "in"))
    rest = position.also_yours_rest([r.value for r in rows])
    if rest:
        rows.append(Line("Other", rest, "", {}, "/money/accounts", "dot"))
    return _part(c, position.also_yours, rows, bars=False, first=lambda r: r.note == READY)  # cash to invest is never under "n more" (owner, 2026-12-30)


def _owe(c, position, day: date) -> tuple[Part, str]:
    """Every loan, circle, late bill and person you owe; the rows add up to What you owe. Bars are how much is paid."""
    rows, ends = [], []
    for item in c.planning.items((PlanKind.LOAN,)):
        p = c.planning.loan_progress(item)
        left = c.planning.amount_in_base(item, p["still_to_pay"], day)
        if not left:
            continue
        ends.append(p["last_date"] or "")
        rows.append(Line(item.name, left, "{n} of {total} paid", {"n": p["paid"], "total": p["total"]}, "/plan/loans?return_to=/money", "bill", category_id=item.category_id,
                         share=float(p["paid_amount"] / p["total_amount"] * 100) if p["total_amount"] else None))  # not money: the bar What you owe draws
    for account, terms in c.gameya.circles():
        owed = -c.reporting.account_value(account.id, day)
        if owed <= ZERO:
            continue
        p = c.gameya.progress(account.id, day)
        ends.append(fmt_date(installment_date(terms, terms.members)))
        rows.append(Line(account.name, owed, "{n} of {total} paid", {"n": p.paid, "total": terms.members}, f"/gameya/{account.id}?return_to=%2Fmoney", "people",
                         share=p.paid / terms.members * 100))  # not money: payments made
    if position.bills_due:
        rows.append(Line("Bills due now", position.bills_due, "", {}, "/money/bills?return_to=/money", "bill"))
    if position.you_owe_people:
        rows.append(Line("You owe people", position.you_owe_people, "", {}, "/money-from-others?return_to=/money", "people"))
    return _part(c, position.what_you_owe, rows, bars=False), max(ends, default="")


def build(c, day: date) -> MoneyScreen:
    now = c.position.at(day)
    try:  # the Overview's own figure: the day before the month began to today (PositionService, one home)
        since, _reason = c.position.change_in_net_worth(day.replace(day=1), day)
    except Exception:  # history that cannot be rebuilt: the hero then says nothing about change
        since = None
    points = [(key, c.position.net_worth_at(end).net_worth) for key, end in month_ends(day, TREND_MONTHS, c.reporting.first_activity_date())]
    owe, until = _owe(c, now, day)
    due = None
    if c.zakat.enabled():
        found = c.zakat.assess(day)
        due = (found.still_to_pay if found.still_to_pay is not None else found.zakat_due) if found.reaches_nisab else None
    plan = target_plan(c)
    return MoneyScreen(
        has_accounts=bool(c.accounts.list()), net_worth=now.net_worth, since_start=since, cash=_cash(c, now), invested=_invested(c, now),
        also=_also(c, now, day), owe=owe, owe_until=until, on_target=plan["on_target"], trend=river.trend([v for _, v in points]),
        grown=c.reporting.balances_total([points[-1][1], -points[0][1]]) if len(points) > 1 else None, trend_start=points[0][0] if points else "",
        units=tuple(c.position.in_other_units(now.net_worth, day, c.zakat.gold_price_24k(fmt_date(day)))), workings=now.money_workings,
        held_for_others=now.held_for_others, zakat=c.zakat.enabled(), zakat_due=due,
        left_out=_left_out(_balances(c, day), now))


@dataclass(frozen=True)
class AccountGroup:
    """Accounts that belong together on the Accounts page, under Money's own names; ``total`` is its rows added up."""
    key: str
    name: str
    kind: str                          # the sheet's colour
    total: Decimal
    rows: tuple[Line, ...]
    more: tuple[Line, ...] = ()        # past five, behind "N more"
    more_total: Decimal = ZERO
    note: str = ""
    words: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AccountsPage:
    rows: tuple[AccountRow, ...]       # every balance, largest first
    groups: tuple[AccountGroup, ...]   # the same accounts, what you own of each, as Money groups them
    total: Decimal
    held_for_others: Decimal
    left_out: LeftOut | None = None


def _account_line(c, account, row: AccountRow, day: date) -> Line:
    """One account as its owner sees it: what they own of it, and one note (whose the rest is, its own currency, its kind)."""
    kind = row.type
    if kind == "GAMEYA" and (terms := c.gameya.find(account.id)):
        paid, total = c.gameya.progress(account.id, day).paid, terms.members
        return Line(row.name, abs(row.balance), "{n} of {total} paid", {"n": paid, "total": total},
                    f"/gameya/{row.id}?return_to=%2Fmoney%2Faccounts", kind=kind, institution=row.institution)
    held = c.reporting.custody_value_by_account(day).get(row.id, ZERO)
    note, words, native = row.kind, {}, ""
    if held:
        note, words = "{amt} more is held for others", {"amt": fmt(held, 0)}
    elif row.native_cash is not None:   # no rate or price: its own cash, never a 0
        native = f"{fmt(row.native_cash, 0)} {row.currency}"
    elif row.currency != c.reporting.base_currency:
        whole = in_own_currency(row.balance, c.reporting.valuer.fx(row.currency, fmt_date(day)))
        native = f"{fmt(whole, 0)} {row.currency}" if whole is not None else ""
    elif kind == "OTHER_ASSET":
        note = "Your price"
    return Line(row.name, row.balance if row.native_cash is not None else c.reporting.owned_account_value(row.id, day), note, words,
                f"/accounts/{row.id}", kind=kind, institution=row.institution, native=native)


def _account_groups(c, rows: list[AccountRow], position, day: date) -> tuple[AccountGroup, ...]:
    """Money's own parts, account by account: the cash you can spend first (the figure Money's Cash and banks opened), then
    where you invest, what else is yours, and the circles you owe."""
    accounts = {a.id: a for a in c.accounts.list()}
    found: dict[str, list[Line]] = {"cash": [], "investing": [], "also": [], "owe": []}
    for row in rows:
        account = accounts[row.id]
        kind = account.account_type.value
        key = ("cash" if kind in ("CASH", "BANK") and account.counts_as_spendable(c.reporting.base_currency)
               else "investing" if kind in ("BROKERAGE", "DEPOSIT", "PHYSICAL_ASSET")
               else "owe" if kind == "GAMEYA" and row.balance < ZERO else "also")
        found[key].append(_account_line(c, account, row, day))
    groups = []
    for key, name, colour in (("cash", "Cash and banks", "b"), ("investing", "Investing", "b"), ("also", "Also yours", "g"), ("owe", "You owe", "p")):
        lines = sorted(found[key], key=lambda r: (-r.value, r.name.casefold()))
        if not lines:
            continue
        total, note, words = c.reporting.balances_total([r.value for r in lines]), "", {}
        if key == "investing":   # why it is more than Money's Invested: the cash that waits at a broker
            waiting = c.reporting.balances_total([r["value"] for r in c.reporting.owned_brokerage_cash_by_account(day) if r["value"]])
            if waiting and c.reporting.balances_total([position.invested, waiting]) == total:
                note, words = "{a} invested, {b} cash", {"a": fmt(position.invested, 0), "b": fmt(waiting, 0)}
        elif key == "also":
            note = "not in Safe to spend"
        cut = len(lines) if len(lines) <= LISTED + 1 else LISTED  # not money: a count
        groups.append(AccountGroup(key, name, colour, total, tuple(lines[:cut]), tuple(lines[cut:]),
                                   c.reporting.balances_total([r.value for r in lines[cut:]]), note, words))
    return tuple(groups)


def accounts_page(c, day: date) -> AccountsPage:
    """Every balance (the page behind Money's Cash and banks), in Money's own groups: balances only, no fields."""
    rows = _balances(c, day)
    position = c.position.at(day)
    return AccountsPage(tuple(rows), _account_groups(c, rows, position, day), c.reporting.balances_total([r.balance for r in rows]),
                        position.held_for_others, _left_out(rows, position))


@dataclass(frozen=True)
class OwePage:
    """The lead of What you owe (/plan/loans on the phone): Money's figure, and the parts it adds up from."""
    total: Decimal
    until: str
    parts: tuple[tuple[str, Decimal], ...]


def owe_page(c, day: date) -> OwePage:
    position = c.position.at(day)
    _, until = _owe(c, position, day)
    parts = (("Loans", position.loans_still_to_pay), ("Gam'eya", position.gameya_still_to_pay),
             (label("bills_due"), position.bills_due), ("You owe people", position.you_owe_people))
    return OwePage(position.what_you_owe, until, tuple(p for p in parts if p[1]))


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
    # keyed by the group they sit in: late, week, before or after (dicts: name, date, amount, late_days, href).
    gameya: tuple = ()

    owed: dict = field(default_factory=dict)  # still owed on each bill in the profile currency, by item and due date

    def amount(self, b: BillRow) -> Decimal:
        return self.owed[(b.payment.item.id, b.due_date)]

    def listed(self, group: str) -> tuple[tuple[dict, ...], tuple[dict, ...], Decimal]:
        """A group's payments, bills and gam'eya together by day: five, then the rest behind Other and what they come to."""
        bills = {"late": self.late, "week": self.week, "before": self.before_payday, "after": self.after_payday}[group]
        rows = [{"bill": b, "date": b.due_date, "amount": self.amount(b)} for b in bills]
        rows.extend({"gameya": g, "date": g["date"], "amount": g["amount"]} for g in self.gameya if g["group"] == group)
        rows.sort(key=lambda r: r["date"])
        cut = len(rows) if group in ("late", "week") or len(rows) <= LISTED + 1 else LISTED  # not money: a count; what is urgent never hides
        return tuple(rows[:cut]), tuple(rows[cut:]), total_of(r["amount"] for r in rows[cut:])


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
    """IV-11AJ3: the gam'eya instalments, grouped as bills are; those in late, week and before are in Due before payday."""
    from lightning.core.dates import parse_date
    from lightning.planning.calendar import gameya_due
    from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
    if getattr(c, "gameya", None) is None:
        return ()
    until = parse_date(forecast.next_income_date) if forecast.next_income_date and forecast.taken_off(GAMEYA_BEFORE_PAYDAY) else None
    counted = {(e.circle_id, e.date) for e in gameya_due(c.planning, c.gameya, day, until)} if until else set()
    rows = []
    for e in gameya_due(c.planning, c.gameya, day, day + timedelta(days=BILLS_HORIZON_DAYS)):  # not money: the bills' own window
        days = (parse_date(e.date) - day).days  # not money
        group = "late" if days < 0 else "after" if (e.circle_id, e.date) not in counted else "week" if days <= bill_state.SOON_DAYS else "before"
        rows.append({"name": e.name, "date": e.date, "amount": e.left, "late_days": max(-days, 0), "group": group,
                     "href": f"/gameya/{e.circle_id}"})
    return tuple(rows)
