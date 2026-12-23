"""Your position on a date: one calculation for every figure the reporting tabs show.

Base figures are read from the ledger once; every other figure is a formula of them, so a tab
never re-adds balances its own way. The names match ai/GLOSSARY.md and the UI figure registry.

    In your accounts            = What you own + Held for others
    What you own                = Cash you own + Holdings value + Other you own (Owed to you included)
    Holdings value              = everything that is not cash, Deposits and Gam'eya paid in included
    Cash you own                = Bank and wallet cash + Brokerage cash
    What you owe                = Bills due (other than loan payments) + Loans still to pay + Gam'eya still to pay
                                  + You owe people
    Net worth                   = What you own − What you owe
    Kept apart                  = Cash you own in brokerages, other currencies or accounts set apart
    Counted as cash             = Holdings the person marked to count with cash (NF-7AU), at their value, unless locked
    Free cash                   = Cash you own − Kept apart + Counted as cash − Reserves − Bills due
                                  + Bill cash already set aside + Bills paid from money kept apart
    Portfolio value             = Holdings value + Brokerage cash
    Investments after sale      = Σ (Deposits and Holdings value by class × sale factor)
    If you sold today           = Free cash + Kept apart (less the bills it pays) + Investments after sale (holdings counted as cash left out:
                                  they are already in Free cash at their full value)

A gam'eya (savings circle) is one GAMEYA account per circle: its positive balance is Gam'eya paid in (a class of
Holdings value, sale factor 100%, not liquid so never in Cash you own or Free cash); its negative balance, the pot
taken early, is Gam'eya still to pay, in What you owe and out of What you own. An instalment or a payout moves cash
between your accounts, so Net worth never changes with either.

Money lent (NF-12G) sits in one RECEIVABLE account per person: above zero it is Owed to you, part of Other you own
(never a holding, never cash); below zero it is You owe people, in What you owe. Lending and repayment are transfers;
only forgiving (spending) moves Net worth.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import fmt_date, parse_date, today
from lightning.core.errors import NotFoundError
from lightning.core.figures import label
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, quantize, round_to_total
from lightning.core.working import Working, WorkingRow

from lightning.investments.domain import default_sale_factor
from lightning.investments.owned import counts_as_invested

from .domain import WhatYouOwe
from .kept_apart import kept_apart_bills
from .investment_figures import InvestmentBreakdown, OwnedRow, investment_breakdown

GAMEYA_CLASS = "GAMEYA"


@dataclass
class OwnedHolding:
    account_id: int
    account: str
    asset_id: int
    asset: str
    class_code: str
    quantity: Decimal
    value: Decimal | None
    unit: str
    cost: Decimal | None = None  # what you paid, where only the account's details say (a property, NF-12M1)
    marked_as_cash: bool = False  # NF-7AU: its investment is marked to count with cash

    cash_override: Decimal | None = None  # explicit share of owned value for this account
    protected_amount: Decimal | None = None

    @property
    def cash_percent(self) -> Decimal:
        if self.locked_until:
            return ZERO
        if self.cash_override is not None:
            return self.cash_override
        return Decimal(100) if self.marked_as_cash else ZERO

    @property
    def cash_value(self) -> Decimal:
        value = max(ZERO, self.value or ZERO)
        if self.protected_amount is not None and not self.locked_until:
            return max(ZERO, value - self.protected_amount)
        return value * self.cash_percent / 100

    @property
    def counts_as_cash(self) -> bool:
        """Marked to count with cash and not locked (a certificate in its lock-up never counts)."""
        return self.cash_value > ZERO

    @property
    def locked_until(self) -> str | None:
        return getattr(self, "_locked_until", None)

    def __getitem__(self, key):  # templates and older callers read rows as mappings
        return getattr(self, key)


@dataclass
class ClassValue:
    """Owned value of one asset class, and what it would fetch if sold."""
    id: int
    code: str
    name: str
    value: Decimal
    factor: Decimal
    items: list[OwnedHolding] = field(default_factory=list)

    @property
    def is_deposit(self) -> bool:
        return self.code.split(".")[0] == "DEPOSIT"

    @property
    def after_sale(self) -> Decimal:
        if self.items and any(hasattr(item, "_realization_factor") for item in self.items):
            return sum(((item.value or ZERO)
                        * getattr(item, "_realization_factor", self.factor) / 100
                        for item in self.items), ZERO)
        return self.value * self.factor / 100

    @property
    def counted_as_cash(self) -> Decimal:
        """NF-7AU: the value of this class's holdings that count with cash (in Free cash at full value)."""
        return sum((item.cash_value for item in self.items), ZERO)

    @property
    def remaining_value(self) -> Decimal:
        return self.value - self.counted_as_cash

    @property
    def remaining_sale_factor(self) -> Decimal | None:
        """One rate for the displayed remaining value, or None when redemption terms differ."""
        factors = {getattr(item, "_realization_factor", self.factor) for item in self.items
                   if item.value is not None and item.value != item.cash_value}
        return next(iter(factors), self.factor) if len(factors) <= 1 else None

    @property
    def after_sale_beyond_cash(self) -> Decimal:
        """What the holdings not counted as cash would fetch if sold: If you sold today's share of this class."""
        if not any(item.counts_as_cash for item in self.items):
            return self.after_sale
        return sum((((item.value or ZERO) - item.cash_value) * getattr(item, "_realization_factor", self.factor) / 100
                    for item in self.items), ZERO)

    @property
    def locked_until(self) -> str | None:
        """When every item is locked (a certificate in its lock-up), the last day it stays locked."""
        days = [getattr(item, "_locked_until", None) for item in self.items]
        return max(days) if days and all(days) else None

    def __getitem__(self, key):
        return getattr(self, key)


@dataclass(frozen=True)
class Position:
    as_of: str
    what_you_own: Decimal
    held_for_others: Decimal
    unvalued: tuple[str, ...]
    bank_and_wallet_cash: Decimal
    brokerage_cash: Decimal
    classes: tuple[ClassValue, ...]
    reserves: Decimal | None            # None when reserve history cannot be rebuilt for the date
    reserve_rows: tuple[dict, ...] | None
    owe: WhatYouOwe
    gameya_owed: Decimal = ZERO         # Gam'eya still to pay: circles with a negative balance
    owed_to_you: Decimal = ZERO         # NF-12G: people's accounts above zero (inside Other you own)
    you_owe_people: Decimal = ZERO      # NF-12G: people's accounts below zero
    kept_apart: Decimal = ZERO          # owned cash that is not spendable (brokerage, foreign, set apart)

    bill_reserve_coverage: Decimal = ZERO  # cash already counted under Reserves for bills due
    kept_apart_bills: Decimal = ZERO       # bills due that their own kept-apart account can pay (owner, 2026-12-22)

    # ------------------------------------------------------------ base parts
    @property
    def deposits(self) -> Decimal:
        return sum((c.value for c in self.classes if c.is_deposit), ZERO)

    @property
    def holdings_value(self) -> Decimal:
        # Owner decision 2026-10-04: everything that is not cash sits under one roof, deposits included.
        return sum((c.value for c in self.classes), ZERO)

    @property
    def gameya_paid_in(self) -> Decimal:
        return sum((c.value for c in self.classes if c.code == GAMEYA_CLASS), ZERO)

    @property
    def gameya_still_to_pay(self) -> Decimal:
        return self.gameya_owed

    @property
    def bills_due(self) -> Decimal:
        return self.owe.bills_due

    @property
    def loans_still_to_pay(self) -> Decimal:
        return self.owe.loans_still_to_pay

    # ------------------------------------------------------------- formulas
    @property
    def in_your_accounts(self) -> Decimal:
        # Owner decision 2026-11-05 (BV-3AQ): what the account rows add up to, a circle you still owe counted below zero.
        return self.what_you_own + self.held_for_others - self.gameya_owed - self.you_owe_people

    @property
    def cash_you_own(self) -> Decimal:
        return self.bank_and_wallet_cash + self.brokerage_cash

    @property
    def other_you_own(self) -> Decimal:
        return self.what_you_own - self.cash_you_own - self.holdings_value

    # V2 (owner's mockup, 2026-12-23): What you own in three parts that add up to it. Cash and banks is the figure Home
    # leads its ladder with (spendable_account_cash); Invested is what Planner and Targets count; Also yours is the rest.
    @property
    def invested(self) -> Decimal:
        return sum((c.value for c in self.classes if counts_as_invested(c.code)), ZERO)

    @property
    def also_yours(self) -> Decimal:
        return self.what_you_own - self.spendable_account_cash - self.invested

    def also_yours_rest(self, listed) -> Decimal:
        """What is left of Also yours after the parts a screen lists by name (a person who owes you, a balance)."""
        return self.also_yours - sum(listed, ZERO)

    @property
    def set_aside_or_due(self) -> Decimal:
        """IT-12AE4: owned cash that is not free: kept apart, in reserves, or owed to bills due."""
        return (self.kept_apart or ZERO) + (self.reserves or ZERO) + self.bills_due - self.bill_reserve_coverage - self.kept_apart_bills

    def by_family(self, keys, family_of) -> dict:
        """IT-12AE4: What you own by family (A04): cash you own under ``"cash"``, each holding class under
        ``family_of(code)``, and the rest under ``"other"``. ``keys`` are every family's key; the parts add to What you own."""
        totals = {key: ZERO for key in keys}
        totals["cash"] += self.cash_you_own
        for cls in self.classes:
            totals[family_of(cls.code)] += cls.value
        totals["other"] += self.what_you_own - sum(totals.values(), ZERO)
        return totals

    @property
    def what_you_owe(self) -> Decimal:
        return self.owe.total + self.gameya_owed + self.you_owe_people

    @property
    def net_worth(self) -> Decimal:
        return self.what_you_own - self.what_you_owe

    @property
    def net_worth_working(self):
        """NF-12AB2: what Net worth is made of, every part signed, adding up to it."""
        rows = [WorkingRow("Cash you own", self.cash_you_own, "/accounts"),
                WorkingRow("Holdings", self.holdings_value, "/investments"),
                WorkingRow("Other you own", self.other_you_own, "/accounts"),
                WorkingRow("Loans and bills", -self.owe.total, "/plan/loans"),
                WorkingRow("Gam'eya still to pay", -self.gameya_owed, "/accounts"),
                WorkingRow("You owe people", -self.you_owe_people, "/money-from-others")]
        return Working("net_worth", self.net_worth, tuple(r for r in rows if r.amount), home="/")

    @property
    def what_you_own_working(self):
        """Money's ladder (owner, 2026-11-25): What you own, part by part, adding up to it."""
        from lightning.core.working import Working, WorkingRow
        rows = [WorkingRow("Cash you own", self.cash_you_own, "/money/accounts"),
                WorkingRow("Holdings", self.holdings_value, "/investments"),
                WorkingRow("Other you own", self.other_you_own, "/money/accounts")]
        return Working("what_you_own", self.what_you_own, tuple(r for r in rows if r.amount))

    @property
    def what_you_owe_working(self):
        """Money's ladder: What you owe, part by part, adding up to it."""
        from lightning.core.working import Working, WorkingRow
        rows = [WorkingRow("Loans and bills", self.owe.total, "/plan/loans"),
                WorkingRow("Gam'eya still to pay", self.gameya_owed, "/money/accounts"),
                WorkingRow("You owe people", self.you_owe_people, "/money-from-others")]
        return Working("what_you_owe", self.what_you_owe, tuple(r for r in rows if r.amount))

    @property
    def portfolio_working(self):
        """NF-12AB2: Portfolio value by asset class."""
        return Working("portfolio_value", self.portfolio_value,
                       tuple(WorkingRow(c.name, c.value, "/investments") for c in self.classes if c.value), home="/investments")

    @property
    def free_cash(self) -> Decimal | None:
        return None if self.reserves is None else (self.spendable_cash - self.reserves - self.bills_due
                                                    + self.bill_reserve_coverage + self.kept_apart_bills)

    @property
    def free_cash_adjustments(self) -> list[WorkingRow]:
        """Signed adjustments from owned cash to free cash, valued on this position's date."""
        rows = []
        if self.kept_apart:
            rows.append(WorkingRow(label("kept_apart"), -self.kept_apart, "/accounts"))
        if self.counted_as_cash:
            rows.append(WorkingRow(label("counted_as_cash"), self.counted_as_cash, "/investments"))
        if self.reserves is not None:
            rows.append(WorkingRow(label("reserves"), -self.reserves, "/plan/reserves"))
        rows.append(WorkingRow(label("bills_due"), -self.bills_due, "/plan"))
        if self.bill_reserve_coverage:
            rows.append(WorkingRow(label("bill_reserve_coverage"), self.bill_reserve_coverage, "/plan/reserves"))
        if self.kept_apart_bills:
            rows.append(WorkingRow(label("kept_apart_bills"), self.kept_apart_bills, "/accounts"))
        return rows

    @property
    def free_cash_working(self):
        """Phone Home's ladder: from Cash and banks (Spendable cash: spendable accounts plus what counts as cash) to
        Free cash, each step signed, adding up to it. None while reserves are unknown."""
        if self.free_cash is None:
            return None
        rows = [WorkingRow("Cash and banks", self.spendable_cash, "/money/accounts"),
                # "Set aside", as the phone's Reserves page heads the same amount: there Reserves is it without the goals.
                WorkingRow("Set aside", -self.reserves, "/plan/reserves"),
                WorkingRow(label("bills_due"), -self.bills_due, "/plan")]
        if self.bill_reserve_coverage:
            rows.append(WorkingRow(label("bill_reserve_coverage"), self.bill_reserve_coverage, "/plan/reserves"))
        if self.kept_apart_bills:
            rows.append(WorkingRow(label("kept_apart_bills"), self.kept_apart_bills, "/accounts"))
        return Working("free_cash", self.free_cash, tuple(rows), home="/plan")

    @property
    def counted_as_cash(self) -> Decimal:
        """NF-7AU: holdings the person marked to count with cash, at their value (inside Holdings value too)."""
        return sum((item.cash_value for item in self.counted_as_cash_items), ZERO)

    @property
    def counted_as_cash_items(self) -> tuple[OwnedHolding, ...]:
        return tuple(item for cls in self.classes for item in cls.items
                     if getattr(item, "cash_value", ZERO) > ZERO)

    @property
    def excluded_cash_items(self) -> tuple[OwnedHolding, ...]:
        """Configured holdings whose rule currently adds nothing to Free cash."""
        return tuple(item for cls in self.classes for item in cls.items
                     if item.quantity > ZERO and not item.cash_value
                     and (item.cash_override is not None or item.protected_amount is not None or item.marked_as_cash))

    @property
    def spendable_account_cash(self) -> Decimal:
        return self.cash_you_own - self.kept_apart

    @property
    def spendable_cash(self) -> Decimal:
        return self.spendable_account_cash + self.counted_as_cash

    @property
    def portfolio_value(self) -> Decimal:
        # Owner decision 2026-10-04: brokerage cash is cash you own, never part of the portfolio.
        return self.holdings_value

    @property
    def holdings_after_sale(self) -> Decimal:
        return sum((c.after_sale for c in self.classes), ZERO)

    @property
    def holdings_after_sale_beyond_cash(self) -> Decimal:
        """Apply sale factors to the value remaining after each holding's cash share is removed."""
        return sum((c.after_sale_beyond_cash for c in self.classes), ZERO)

    @property
    def locked_holdings(self) -> tuple[OwnedHolding, ...]:
        """Owned certificate values excluded from cash available by selling today."""
        return tuple(item for cls in self.classes for item in cls.items if item.locked_until)

    @property
    def deposits_after_sale(self) -> Decimal:
        return sum((c.after_sale for c in self.classes if c.is_deposit), ZERO)

    @property
    def kept_apart_after_bills(self) -> Decimal:
        """Kept apart less the due bills it pays: Free cash leaves those bills to it, so the cash is counted once."""
        return self.kept_apart - self.kept_apart_bills

    @property
    def if_you_sold_today(self) -> Decimal | None:
        if self.free_cash is None or self.unvalued:
            return None
        return self.free_cash + self.kept_apart_after_bills + self.holdings_after_sale_beyond_cash

    @property
    def sale_parts(self) -> dict | None:
        """The "If you sold today" total and its parts in whole units, rounded (largest remainder) so the
        parts shown add up to the total shown: keys total, free_cash, kept_apart, holdings_after_sale, and
        classes (class id -> after-sale value, adding up to holdings_after_sale). Holdings counted as cash are in
        free_cash, so holdings_after_sale and the classes leave them out (NF-7AU)."""
        total = self.if_you_sold_today
        if total is None:
            return None
        total = quantize(total, 0)
        free, kept, holdings = round_to_total([self.free_cash, self.kept_apart_after_bills, self.holdings_after_sale_beyond_cash],
                                              total)
        shown = [c for c in self.classes if c.value]
        shares = round_to_total([c.after_sale_beyond_cash for c in shown], holdings) if shown else []
        return {"total": total, "free_cash": free, "kept_apart": kept, "holdings_after_sale": holdings,
                "classes": {c.id: v for c, v in zip(shown, shares)}}

    @property
    def unavailable_reason(self) -> str:
        if self.unvalued:
            return "A required valuation is missing for this date."
        if self.reserves is None:
            return "Reserve history is incomplete for this date."
        return ""


def net_worth_bridge(change: Decimal | None, net_flow: Decimal, report: dict) -> dict | None:
    """Why net worth changed (OV-3): Change = Net flow (what you kept) + Market moves + Other changes.

    Market moves = Gain from sales + Price change on what you hold, from the period's investment report
    (lightning.investments.report.investment_period). Other changes is what is left, so the three always add up
    to the change: dividends and interest outside money in, fees, exchange rates on foreign cash, and values
    updated by hand. None when the change or a price is unknown."""
    moved = report.get("unrealized_change")
    if change is None or moved is None:
        return None
    market = report.get("realized", ZERO) + moved
    return {"net_flow": net_flow, "market_moves": market, "other_changes": change - net_flow - market,
            "change": change}


def whole_bridge_parts(bridge: dict) -> dict:
    """Whole-unit display rows that reconcile to the displayed change. The source bridge keeps its precision."""
    keys = ("net_flow", "market_moves", "other_changes")
    amounts = round_to_total([bridge[key] for key in keys], bridge["change"])
    return dict(zip(keys, amounts))


@dataclass(frozen=True)
class NetWorthPoint:
    """Net worth on one day: what a trend draws (PositionService.net_worth_at)."""
    what_you_own: Decimal
    what_you_owe: Decimal
    unvalued: tuple[str, ...]

    @property
    def net_worth(self) -> Decimal:
        return self.what_you_own - self.what_you_owe


class PositionService:
    def __init__(self, reporting, assets, investments, money_from_others, reserves, planning, deposits=None):
        self.reporting = reporting
        self.assets = assets
        self.investments = investments
        self.money_from_others = money_from_others
        self.reserves = reserves
        self.planning = planning
        self.deposits = deposits

    def investment_breakdown(self, as_of: date | str, owned_rows: list[OwnedRow],
                             report: dict) -> InvestmentBreakdown:
        """Owned investment table figures and lifetime gains, using this position's holdings total."""
        return investment_breakdown(owned_rows, self.at(as_of), report, self.reporting.base_currency)

    def owned_holdings(self, as_of: date | str) -> tuple[list[OwnedHolding], list[str]]:
        """Owned units and value per holding (not cash), after money held for others."""
        day = fmt_date(as_of) if isinstance(as_of, date) else str(as_of)
        rows, unvalued = self.reporting.holdings(day)
        custody = self.money_from_others.investment_units_by_holding(day)
        rules = self.assets.holding_cash_rules(day)
        result = []
        for row in rows:
            asset = self.assets.get_asset(row.asset_id)
            if asset.is_cash and row.asset_class_code.split(".")[0] in ("CASH", "RECEIVABLE"):
                continue  # cash, and money lent (Owed to you, inside Other you own), are not holdings
            held = custody.get((row.account.id, row.asset_id), ZERO)
            if asset.is_cash:
                held = self.money_from_others.cash_total_for_account(row.account.id, day)
            quantity = max(ZERO, row.quantity - held)
            # Part of the holding is someone else's: value only your own units. (This used to value your
            # units and then subtract them from the whole holding, leaving the other owner's share as yours.)
            if held:
                valuation = self.reporting.value_of(row.asset_id, quantity, day)
                value = valuation.value if valuation else None
            else:
                value = row.value
            if row.asset_class_code == GAMEYA_CLASS and (value or ZERO) < ZERO:
                continue  # the pot taken early is Gam'eya still to pay (What you owe), not a negative holding
            default, _ = rules.get((None, row.asset_id), (asset.counts_as_cash, None))
            percent, floor = rules.get((row.account.id, row.asset_id), (None, None))
            result.append(OwnedHolding(row.account.id, row.account.label, row.asset_id, asset.name,
                                       row.asset_class_code, quantity, value, asset.unit,
                                       None if held else row.cost, bool(default), percent, floor))
        return result, unvalued

    def foreign_holdings(self, as_of: date | str, base_currency: str) -> dict[str, tuple[Decimal, bool]]:
        """Owned holdings priced in another currency, by currency: (value in the profile currency, any unpriced)."""
        holdings, _ = self.owned_holdings(as_of)
        out: dict[str, tuple[Decimal, bool]] = {}
        for h in holdings:
            currency = self.assets.get_asset(h.asset_id).currency
            if currency == base_currency or not h.quantity:
                continue
            value, unpriced = out.get(currency, (ZERO, False))
            out[currency] = (value + (h.value or ZERO), unpriced or h.value is None)
        return out

    def portfolio_value_at(self, as_of: date | str) -> Decimal:
        """Portfolio value on a date, as Position.portfolio_value gives it, without the plan reads a whole
        Position needs (for a trend of month ends)."""
        classes, _ = self.class_values(fmt_date(parse_date(as_of)))
        return sum((c.value for c in classes), ZERO)

    def portfolio_value_in(self, as_of: date | str, divisor: Decimal) -> Decimal:
        """IT-12AE4: Portfolio value on a date in another unit (the US dollar lens): the value over ``divisor``."""
        return self.portfolio_value_at(as_of) / divisor

    @request_cached
    def class_values(self, as_of: date | str) -> tuple[list[ClassValue], list[str]]:
        holdings, unvalued = self.owned_holdings(as_of)
        factors = self.investments.liquidation_factors()
        if self.deposits is not None:
            day = parse_date(as_of)
            for item in holdings:
                if item.class_code != "DEPOSIT.CD":
                    continue
                try:
                    certificate = self.deposits.certificate_for_asset(item.asset_id)
                except NotFoundError:
                    continue
                if certificate is None:
                    try:
                        terms = self.deposits.get(item.account_id)
                    except NotFoundError:
                        continue  # Legacy deposit account: retain its class factor.
                else:
                    terms = certificate.terms
                if day < parse_date(terms.lockup_end_date):
                    item._realization_factor = ZERO
                    item._locked_until = terms.lockup_end_date
                elif day >= parse_date(terms.maturity_date):
                    item._realization_factor = Decimal(100)
        for item in holdings:
            if item.class_code == GAMEYA_CLASS:
                item._realization_factor = Decimal(100)  # a circle cannot be sold early: paid in is paid in
        by_code = {cls.code: cls for cls in self.assets.list_classes()}
        rows: dict[int, ClassValue] = {}
        for item in holdings:
            cls = by_code.get(item.class_code)
            if cls is None:
                continue
            row = rows.setdefault(cls.id, ClassValue(cls.id, cls.code, cls.name, ZERO,
                                                     factors.get(cls.id, default_sale_factor(cls.code))))
            row.value += item.value or ZERO
            row.items.append(item)
        for cls in self.assets.investment_classes():
            rows.setdefault(cls.id, ClassValue(cls.id, cls.code, cls.name, ZERO,
                                               factors.get(cls.id, default_sale_factor(cls.code))))
        return sorted(rows.values(), key=lambda r: (-r.value, r.name.casefold())), unvalued

    def reserve_rows(self, as_of: date | str) -> list[dict] | None:
        """Effective reserve assignments on the date; today's are always known."""
        day = fmt_date(as_of) if isinstance(as_of, date) else str(as_of)
        rows = self.reserves.breakdown_at(day)
        if rows is None and day == fmt_date(today()):
            rows = [{"id": r["id"], "name": r["name"], "kind": r["kind"],
                     "effective_allocated": r["effective_allocated"]} for r in self.reserves.list_active()]
        return rows

    def change_in_what_you_own(self, start: date | str, end: date | str,
                               since_first_record: bool = False) -> tuple[Decimal | None, str]:
        """Change in what you own = What you own at the end − What you own the day before the start
        − opening balances recorded in the period (recording what you already had is not a change).

        Returns (change, reason); change is None, with the reason, when a valuation is missing."""
        start_day, end_day = parse_date(start), parse_date(end)
        closing = self.reporting.net_worth(fmt_date(end_day))
        if closing.unvalued and self.reporting.owned_valuation_gaps(closing.as_of):
            return None, "A required valuation is missing from the ending position."
        if since_first_record and not self.reporting.first_activity_date():
            return None, "No recorded position is available for comparison."
        opening = self.reporting.net_worth(fmt_date(start_day - timedelta(days=1)))
        if opening.unvalued and self.reporting.owned_valuation_gaps(opening.as_of):
            return None, ("The first recorded position is missing a required valuation." if since_first_record
                          else "The position immediately before this period is missing a required valuation.")
        # Opening balances recorded inside the period were already yours: not a change.
        return (closing.what_you_own - opening.what_you_own
                - self.reporting.opening_balances_between(start_day, end_day)), ""

    def change_in_gold(self, start: date | str, end: date | str, gold_start: tuple[Decimal, str] | None,
                       gold_end: tuple[Decimal, str] | None) -> Decimal | None:
        """Change in net worth counted in grams of 21K gold (NF-7BF), the gold side of net_worth_bridge: net worth at
        the end, less opening balances recorded in the period, ÷ the 21K gram price at the end, minus net worth the day
        before the start ÷ the 21K gram price then. ``gold_*`` are ZakatService.gold_price_24k for those days. None
        when a price or a valuation is missing: richer in pounds can be poorer in gold, so a guess is never shown."""
        if not (gold_start and gold_start[0] and gold_end and gold_end[0]):
            return None
        start_day, end_day = parse_date(start), parse_date(end)
        closing = self.at(end_day)
        opening = self.at(start_day - timedelta(days=1))
        if any(pos.unvalued and self.reporting.owned_valuation_gaps(pos.as_of) for pos in (closing, opening)):
            return None
        karat = Decimal(21) / Decimal(24)
        recorded = self.reporting.opening_balances_between(start_day, end_day)
        return ((closing.net_worth - recorded) / (gold_end[0] * karat)
                - opening.net_worth / (gold_start[0] * karat))

    def change_in_net_worth(self, start: date | str, end: date | str,
                            since_first_record: bool = False) -> tuple[Decimal | None, str]:
        """Change in net worth = Net worth at the end − Net worth the day before the start.

        Returns (change, reason) like change_in_what_you_own: None, with the reason, when a
        valuation is missing at either end."""
        start_day, end_day = parse_date(start), parse_date(end)
        closing = self.at(end_day)
        if closing.unvalued and self.reporting.owned_valuation_gaps(closing.as_of):
            return None, "A required valuation is missing from the ending position."
        if since_first_record and not self.reporting.first_activity_date():
            return None, "No recorded position is available for comparison."
        opening = self.at(start_day - timedelta(days=1))
        if opening.unvalued and self.reporting.owned_valuation_gaps(opening.as_of):
            return None, ("The first recorded position is missing a required valuation." if since_first_record
                          else "The position immediately before this period is missing a required valuation.")
        return closing.net_worth - opening.net_worth - self.reporting.opening_balances_between(start_day, end_day), ""

    def in_other_units(self, amount: Decimal, as_of: date | str, gold_24k: tuple[Decimal, str] | None) -> list[dict]:
        """An amount in the profile currency in US dollars and in grams of 21K gold (OV-8), at the dated rate and
        gold price on or before the day that the app already stores: amount ÷ the price of one dollar, and amount
        ÷ (the 24K gram price × 21/24). A unit without a stored price is left out. ``gold_24k`` is
        ZakatService.gold_price_24k for the day, the one home of the gold price."""
        day = fmt_date(parse_date(as_of))
        out = []
        dollar = (None if self.reporting.base_currency == "USD"  # a dollar profile already reads in dollars
                  else self.reporting.valuer.fx("USD", day))  # the same dated rate every valuation uses
        if dollar is not None and dollar.rate:
            out.append({"unit": "US dollars", "value": amount / dollar.rate, "price": dollar.rate, "date": dollar.date})
        if gold_24k and gold_24k[0]:
            gram = gold_24k[0] * Decimal(21) / Decimal(24)
            out.append({"unit": "grams of 21K gold", "value": amount / gram, "price": gram, "date": gold_24k[1]})
        return out

    def at(self, as_of: date | str | None = None, *, match_payments: bool = True) -> Position:
        """Read a position; read-only profiles can skip today's automatic payment matching."""
        return self._at(fmt_date(parse_date(as_of) if as_of is not None else today()), match_payments)

    @request_cached
    def net_worth_at(self, as_of: date | str) -> NetWorthPoint:
        """Net worth on a past or present day without the parts only today's screens show (reserves, bill cover,
        cash splits): a trend asks for twelve month-ends, and each full Position costs about twenty reads.
        Equal to ``at(day)``'s own figures (tests/test_net_worth_trend_reads.py)."""
        text = fmt_date(parse_date(as_of))
        if self._has_full(text):
            full = self.at(text)
            return NetWorthPoint(full.what_you_own, full.what_you_owe, full.unvalued)
        wealth = self.reporting.net_worth(text)
        _, unvalued = self.class_values(text)
        owe = self.planning.what_you_owe(parse_date(text))
        return NetWorthPoint(wealth.what_you_own, owe.total + wealth.gameya_owed + wealth.you_owe_people,
                             tuple(dict.fromkeys(wealth.unvalued + unvalued)))

    def _has_full(self, text: str) -> bool:
        """Today's full Position is read by every screen anyway: reuse it rather than ask twice."""
        return text == fmt_date(today())

    @request_cached
    def _at(self, text: str, match_payments: bool = True) -> Position:
        day = parse_date(text)
        if match_payments and day == today():
            # Settle bills that a posted transaction already paid before counting what is due.
            self.planning.match_payments(day)
        wealth = self.reporting.net_worth(text)
        classes, unvalued = self.class_values(text)
        brokerage = self.reporting.owned_brokerage_cash(text)
        rows = self.reserve_rows(text)
        return Position(
            as_of=text, what_you_own=wealth.what_you_own,
            held_for_others=self.reporting.money_from_others_total(text),
            unvalued=tuple(dict.fromkeys(wealth.unvalued + unvalued)),
            bank_and_wallet_cash=self.reporting.owned_liquid_cash(text) - brokerage,
            brokerage_cash=brokerage, classes=tuple(classes),
            reserves=None if rows is None else sum((r["effective_allocated"] for r in rows), ZERO),
            reserve_rows=None if rows is None else tuple(rows),
            owe=self.planning.what_you_owe(day), gameya_owed=wealth.gameya_owed,
            owed_to_you=wealth.owed_to_you, you_owe_people=wealth.you_owe_people,
            kept_apart=self.reporting.owned_cash_kept_apart(text),
            bill_reserve_coverage=sum(self.planning.bill_reserve_coverage(day, day).values(), ZERO),
            kept_apart_bills=sum(kept_apart_bills(self.planning, self.reporting, day, day).values(), ZERO))


def class_group_totals(classes) -> tuple[Decimal, Decimal]:
    """A group of asset classes together (a top-level class and its children; a class you hold nothing of is None):
    their owned value and what they would fetch if sold (IT-12AE4: Settings' sale factors read it)."""
    present = [cls for cls in classes if cls is not None]
    return sum((cls.value for cls in present), ZERO), sum((cls.after_sale for cls in present), ZERO)
