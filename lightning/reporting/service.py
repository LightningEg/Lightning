"""ReportingService — net worth, the net-worth bridge, cash flow, spending, statements.

Everything is derived from ledger lines; nothing here writes to the database.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from lightning.accounts.domain import SIDEBAR_GROUPS, Account, AccountType
from lightning.accounts.service import AccountService
from lightning.accounts.property import REAL_ESTATE_CLASS, PropertyBook, is_property, property_cost
from lightning.accounts.valuations import OtherAssetValuationRepository
from lightning.assets.service import AssetService
from lightning.categories.domain import CategoryFamily, IncomeClass, Scope
from lightning.categories.service import CategoryService
from lightning.core.dates import fmt_date, parse_date, parse_month, previous_day
from lightning.core.matching import fold_search_text
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, fmt, from_e6, round_to_total
from lightning.money_from_others import MoneyFromOthersService
from lightning.core.refs import DOC_LABELS, DocType
from lightning.database.connection import Database

from .fx_positions import FxPositions
from .queries import ReportQueries
from .valuation import Valuer


# ---------------------------------------------------------------------------- results
@dataclass
class HoldingValue:
    account: Account
    asset_code: str
    asset_class_code: str
    asset_class_label: str
    quantity: Decimal
    value: Decimal | None
    asset_id: int = 0
    price: Decimal | None = None
    price_date: str | None = None
    price_source: str = ""
    cost: Decimal | None = None  # what you paid, in the profile currency, where the ledger does not say (a property)


@dataclass
class Group:
    code: str
    label: str
    value: Decimal
    children: list["Group"] = field(default_factory=list)
    id: int | None = None  # set for account rows in the sidebar
    institution: str = ""  # the account's institution, for its tile in the sidebar
    kind: str = ""  # the account's type (CASH_AT_HAND for cash at hand), for its tile's icon
    native_cash: Decimal | None = None  # its cash in its own currency, only when its value cannot be known (no rate or price)
    currency: str = ""


@dataclass
class NetWorth:
    as_of: str
    total: Decimal                  # the ledger's total: every account at its balance, a negative circle included
    by_account: list[tuple[Account, Decimal]]
    by_class: list[Group]
    unvalued: list[str]
    gameya_owed: Decimal = ZERO     # what circles you took the pot from still ask of you (negative balances)
    owed_to_you: Decimal = ZERO     # NF-12G: people's Owed to you accounts above zero
    you_owe_people: Decimal = ZERO  # NF-12G: those accounts below zero, as a positive amount

    @property
    def what_you_own(self) -> Decimal:
        """What you own: a circle's negative balance is a debt (Gam'eya still to pay), not a negative asset; so is a
        person's account below zero (what you owe them)."""
        return self.total + self.gameya_owed + self.you_owe_people


@dataclass
class Bridge:
    """closing = opening + inflows - outflows + revaluation + new_balances  (difference must be 0)."""

    date_from: str
    date_to: str
    opening: Decimal
    inflows: Decimal
    outflows: Decimal
    revaluation: Decimal
    new_balances: Decimal
    closing: Decimal
    custody_change: Decimal = ZERO

    @property
    def change(self) -> Decimal:
        return self.closing - self.opening

    @property
    def expected_closing(self) -> Decimal:
        return self.opening + self.inflows - self.outflows + self.revaluation + self.new_balances + self.custody_change

    @property
    def difference(self) -> Decimal:
        return self.closing - self.expected_closing


@dataclass
class CashFlow:
    date_from: str
    date_to: str
    inflows: Decimal
    household_inflows: Decimal
    investment_inflows: Decimal
    outflows: Decimal
    personal_outflows: Decimal
    work_outflows: Decimal
    investment_outflows: Decimal
    effective_shift: Decimal = ZERO  # money out that counts here on its effective date, less what counts elsewhere
    work_covered: Decimal = ZERO     # what work pays of that money out, less what it paid back

    @property
    def spent(self) -> Decimal:
        """Spent: Money out on its effective date, so money that pays an expense back lowers that expense's own
        month, without what work covers (NF-12AM): the total its categories add up to. Money out itself, Net flow and
        the savings rate keep every movement on the day it happened."""
        return self.outflows + self.effective_shift - self.work_covered

    @property
    def net(self) -> Decimal:
        """Net flow = Money in − Money out."""
        return self.inflows - self.outflows

    def invested_from_net(self, money_added: Decimal) -> Decimal:
        """The part of Net flow that went into investments: money added, never below zero and never more than
        Net flow (money from earlier savings is not part of what you kept). Zero when Net flow is not positive."""
        return min(max(money_added, ZERO), self.net) if self.net > ZERO else ZERO

    def kept_as_cash(self, money_added: Decimal) -> Decimal:
        """Kept as cash = Net flow − what of it went into investments; zero when Net flow is not positive."""
        return self.net - self.invested_from_net(money_added) if self.net > ZERO else ZERO

    @property
    def savings_rate(self) -> Decimal | None:
        """Savings rate = Net flow ÷ Money in, as a percentage; None without money in."""
        return self.net / self.inflows * 100 if self.inflows > ZERO else None

    @staticmethod
    def rate_gap(rate: Decimal, other: Decimal) -> Decimal:
        """IT-12AE4: one savings or investing rate less another, in percentage points."""
        return rate - other

    @property
    def savings_rate_working(self):
        """NF-12AB2: Savings rate is Net flow over Money in; the rows add up to Net flow."""
        from lightning.core.working import Working, WorkingRow
        return Working("savings_rate", self.savings_rate, (WorkingRow("Money in", self.inflows),
                                                           WorkingRow("Money out", -self.outflows)),
                       home="/birdview/expenses", ratio_of=(self.net, self.inflows))

    @property
    def rate_says_nothing(self) -> bool:
        """Money out more than twice money in (a rate below −100%, such as a month whose pay came early):
        screens say the gap in words instead of a rate like −1,177% (guideline A01)."""
        rate = self.savings_rate
        return rate is not None and (rate < -100 or self.refunds_beat_spending)

    @property
    def refunds_beat_spending(self) -> bool:
        """Refunds came back larger than spending, so Money out is below zero and Net flow is more than Money in:
        a rate above 100% would say nothing true (savings cannot exceed what came in)."""
        return self.outflows < ZERO

    @property
    def savings_picture_note(self) -> str:
        """Why a share-of-income graphic cannot represent these signed flows."""
        if self.refunds_beat_spending:
            return self.gap_sentence + "."
        if self.inflows < ZERO:
            return "More income was returned than received in this period."
        return ""

    @property
    def gap_sentence(self) -> str:
        """The words a screen shows in place of a rate that says nothing."""
        if self.refunds_beat_spending:
            return "Refunds were more than your spending, so there is no savings rate yet"
        return f"{fmt(-self.net, 0)} more went out than the {fmt(self.inflows, 0)} that came in"


@dataclass
class StatementRow:
    date: str
    txn_id: int
    ref: str
    type: str
    type_label: str
    counterparty: str
    description: str
    notes: str
    category_label: str  # plain names, or "Transfer ↔ <account>"
    amount: Decimal  # + deposit / - payment
    balance: Decimal | None  # running balance (single-account view only)
    account_id: int = 0
    account_label: str = ""
    category_id: int | None = None
    other_account_id: int | None = None
    other_account_label: str = ""
    amount_base: Decimal = ZERO
    currency: str = ""
    net_flow: Decimal | None = None  # owned income less spending, in the profile currency

    @property
    def payment(self) -> Decimal | None:
        return -self.amount if self.amount < 0 else None

    @property
    def deposit(self) -> Decimal | None:
        return self.amount if self.amount > 0 else None


@dataclass
class Statement:
    account: Account
    date_from: str
    date_to: str
    opening: Decimal
    rows: list[StatementRow]
    closing: Decimal


# ---------------------------------------------------------------------------- service
def flow_of(effect: str, amount: Decimal, category) -> tuple[Decimal, Decimal]:
    """The one rule for Money in and Money out (every report, chart and budget uses it).

    ``amount`` is a ledger line's signed base amount. A categorised line with an income class is signed Money in, including
    a negative income reversal. Every other categorised line is spending: a payment (negative amount)
    adds to Money out, and a refund (positive amount, whichever effect it was recorded with) takes
    from it. Returns (money_in, money_out); one of them is zero."""
    if category.income_class is not None:
        return amount, ZERO
    return ZERO, -amount


class ReportingService:
    def __init__(self, db: Database, accounts: AccountService, assets: AssetService,
                 categories: CategoryService, base_currency: str, money_from_others: MoneyFromOthersService):
        self.q = ReportQueries(db)
        self.accounts = accounts
        self.assets = assets
        self.categories = categories
        self.money_from_others = money_from_others
        self.valuer = Valuer(self.q, base_currency)
        self.other_asset_values = OtherAssetValuationRepository(db)
        self.properties = PropertyBook(db)
        self.fx_positions = FxPositions(db, accounts, assets, base_currency, self._balance_and_owned)
        self.base_currency = base_currency

    @property
    def base_currency(self) -> str:
        return self._base_currency

    @base_currency.setter
    def base_currency(self, code: str) -> None:
        # The valuer and the FX-positions page keep their own copy; setting the base here moves all three (2I).
        self._base_currency = self.valuer.base = self.fx_positions.base = code

    def shared_cash(self, account_id: int, day: str) -> dict[str, Decimal] | None:
        """A cash account's ownership split in its own currency, independent of exchange rates."""
        balance, owned = self._balance_and_owned(account_id, day)
        if balance == owned:
            return None
        return {"balance": balance, "owned": owned, "held": balance - owned}

    def _balance_and_owned(self, account_id: int, day: str) -> tuple[Decimal, Decimal]:
        balance = self.account_balance(account_id, day)
        return balance, balance - self.money_from_others.cash_total_for_account(account_id, day)

    # -- holdings & net worth ---------------------------------------------
    def holdings(self, as_of: date | str) -> tuple[list[HoldingValue], list[str]]:
        return self._holdings(self._day(as_of))

    @request_cached
    def _holdings(self, day: str) -> tuple[list[HoldingValue], list[str]]:
        result, unvalued = [], []
        # Resolve ledger metadata in batches. The previous loop performed three
        # point reads for every account/asset pair even when many rows shared
        # the same account, asset, or class.
        accounts = {item.id: item for item in self.accounts.list()}
        assets = {item.id: item for item in self.assets.list_assets()}
        classes = {item.id: item for item in self.assets.list_classes()}
        rows = [dict(row) for row in self.q.holdings(day)]
        details = self.properties.details()
        real_estate = next((item for item in classes.values() if item.code == REAL_ESTATE_CLASS), None)
        # An Other asset valued by a dated estimate counts from that estimate, even when its cash quantity is zero or
        # it has no ledger row at all (opened at zero, valued afterwards): the estimate is not cash (BT-2AG).
        seen = {row["account_id"] for row in rows}
        for account in accounts.values():
            if account.account_type == AccountType.OTHER_ASSET and account.id not in seen \
                    and self.other_asset_values.latest(account.id, day):
                rows.append({"account_id": account.id, "asset_id": self.assets.cash_asset(account.currency).id,
                             "quantity_e6": 0})
        for row in rows:
            quantity = from_e6(row["quantity_e6"])
            account = accounts[row["account_id"]]
            manual = (self.other_asset_values.latest(account.id, day)
                      if account.account_type == AccountType.OTHER_ASSET and assets[row["asset_id"]].is_cash else None)
            if quantity == ZERO and not manual:
                continue
            asset = assets[row["asset_id"]]
            class_id = account.cash_class_id if asset.is_cash else asset.asset_class_id
            asset_class = classes[class_id]
            cost = None
            if account.account_type == AccountType.OTHER_ASSET and is_property(details.get(account.id)):
                # A flat, a house or land is Real estate, with the price you paid as its cost (NF-12M1).
                asset_class = real_estate or asset_class
                paid = property_cost(details[account.id], day, quantity)
                cost = None if paid is None else self.valuer.value(asset, paid, day).value
            valuation = self.valuer.value(asset, quantity, day)
            if manual:
                # The estimate plus what moved in or out after its date, so money taken out later still
                # lowers net worth (audit 2026-10-26).
                since = quantity - from_e6(self.q.account_quantity(account.id, as_of=manual["effective_date"]))
                valuation = self.valuer.value(asset, manual["value"] + since, day)
                valuation.price_date = manual["effective_date"]
                valuation.source = "MANUAL_VALUE"
            if valuation.value is None:
                unvalued.append(f"{account.label} — {valuation.reason}")
            result.append(HoldingValue(account, asset.code, asset_class.code, asset_class.name, quantity,
                                       valuation.value, asset.id, valuation.price, valuation.price_date,
                                       valuation.source, cost))
        return result, unvalued

    def stale_prices(self, as_of: date | str, days: int = 62) -> list[dict]:
        """Holdings valued from a price older than ``days`` (about two months): honest numbers need a
        recent price. Cash, holdings valued at what you paid and certificates (valued at principal)
        are left out: there is no market price to update. One entry per asset, oldest first."""
        day = self._day(as_of)
        cutoff = fmt_date(parse_date(day) - timedelta(days=days))
        stale: dict[int, dict] = {}
        for holding in self.holdings(day)[0]:
            if (holding.price_date is None or holding.price_source in ("CASH", "COST")
                    or holding.asset_class_code.startswith(("DEPOSIT", "GAMEYA")) or holding.price_date >= cutoff):
                continue
            asset = self.assets.get_asset(holding.asset_id)
            stale.setdefault(holding.asset_id, {"asset_id": holding.asset_id, "name": asset.name,
                                                "price_date": holding.price_date})
        return sorted(stale.values(), key=lambda row: (row["price_date"], row["name"]))

    def net_worth(self, as_of: date | str) -> NetWorth:
        return self._net_worth(self._day(as_of))

    @request_cached
    def _net_worth(self, day: str) -> NetWorth:
        holdings, unvalued = self.holdings(day)
        by_account: dict[int, tuple[Account, Decimal]] = {}
        roots: dict[str, Group] = {}
        classes_by_code = {item.code: item for item in self.assets.list_classes()}
        for h in holdings:
            value = h.value or ZERO
            acc, total = by_account.get(h.account.id, (h.account, ZERO))
            by_account[h.account.id] = (acc, total + value)
            root = classes_by_code[h.asset_class_code.split(".")[0]]
            group = roots.setdefault(root.code, Group(root.code, root.name, ZERO))
            group.value += value
            if h.asset_class_code != root.code:
                child = next((c for c in group.children if c.code == h.asset_class_code), None)
                if child is None:
                    child = Group(h.asset_class_code, h.asset_class_label, ZERO)
                    group.children.append(child)
                child.value += value
        # include active accounts with zero balance so the dashboard lists every account
        for account in self.accounts.list(active_only=True):
            by_account.setdefault(account.id, (account, ZERO))
        order = {c.code: i for i, c in enumerate(self.assets.list_classes())}
        by_class = sorted(roots.values(), key=lambda g: order.get(g.code, 999))
        for g in by_class:
            g.children.sort(key=lambda c: order.get(c.code, 999))
        accounts_sorted = sorted(by_account.values(), key=lambda item: (item[0].sort_order, item[0].code))
        total = sum((v for _, v in accounts_sorted), ZERO)
        custody, custody_unvalued = self._money_from_others_value(day)
        total -= custody
        unvalued.extend(custody_unvalued)
        if custody:
            by_class.append(Group("CUSTODY", "Less: money from others", -custody))
        gameya_owed = sum((-(h.value or ZERO) for h in holdings
                           if h.account.account_type == AccountType.GAMEYA and (h.value or ZERO) < ZERO), ZERO)
        people = [h.value or ZERO for h in holdings if h.account.account_type == AccountType.RECEIVABLE]
        return NetWorth(day, total, accounts_sorted, by_class, unvalued, gameya_owed,
                        sum((v for v in people if v > ZERO), ZERO), sum((-v for v in people if v < ZERO), ZERO))

    @request_cached
    def owned_valuation_gaps(self, day: str) -> tuple[str, ...]:
        """Which missing valuations affect the owner's position after excluding custody?"""
        if not self.net_worth(day).unvalued:
            return ()
        held = {}
        for row in self.money_from_others.totals_by_account(day):
            account = self.accounts.get(row["account_id"])
            held[account.id, self.assets.cash_asset(account.currency).id] = from_e6(row["amount_e6"])
        for row in self.money_from_others.investment_positions(day):
            key = row["account_id"], row["asset_id"]
            held[key] = held.get(key, ZERO) + row["units"]

        gaps = []
        for row in self.holdings(day)[0]:
            custody = held.pop((row.account.id, row.asset_id), ZERO)
            if row.value is not None:
                continue
            # An Other asset can have a dated estimate that replaces its ledger quantity.
            if row.quantity == custody and not (
                    row.account.account_type == AccountType.OTHER_ASSET and self.other_asset_values.latest(row.account.id, day)):
                continue
            reason = self.value_of(row.asset_id, row.quantity, day).reason
            gaps.append(f"{row.account.label} — {reason}")
        for (account_id, asset_id), custody in held.items():
            if custody:
                valuation = self.value_of(asset_id, -custody, day)
                if valuation.value is None:
                    gaps.append(f"{self.accounts.get(account_id).label} — {valuation.reason}")
        return tuple(gaps)

    def owned_liquid_cash(self, as_of: date | str) -> Decimal:
        """Owned wallet, bank, and brokerage cash; excludes custody balances and locked assets."""
        return (sum((self.owned_account_value(account.id, as_of) for account in self.accounts.list()
                     if account.account_type in {AccountType.CASH, AccountType.BANK}), ZERO)
                + self.owned_brokerage_cash(as_of))

    def owned_cash_kept_apart(self, as_of: date | str) -> Decimal:
        """Owned cash that does not count as spendable: brokerage and foreign-currency cash by default, or any
        account the person set apart (Account.counts_as_spendable). Free cash leaves it out."""
        return sum((row["value"] for row in self.owned_cash_kept_apart_by_account(as_of)), ZERO)

    def owned_cash_kept_apart_by_account(self, as_of: date | str) -> list[dict]:
        return [dict(row) for row in self._owned_cash_kept_apart_by_account(self._day(as_of))]

    @request_cached
    def _owned_cash_kept_apart_by_account(self, day: str) -> list[dict]:
        brokerage = {row["id"]: row["value"] or ZERO for row in self._owned_brokerage_cash_by_account(day)}
        rows = []
        for account in self.accounts.list():
            if account.counts_as_spendable(self.base_currency):
                continue
            if account.account_type == AccountType.BROKERAGE:
                value = brokerage.get(account.id, ZERO)
            elif account.account_type in {AccountType.CASH, AccountType.BANK}:
                value = self.owned_account_value(account.id, day)
            else:
                continue
            if value:
                rows.append({"id": account.id, "label": account.label, "currency": account.currency, "value": value})
        return rows

    def owned_spendable_cash_by_account(self, as_of: date | str) -> list[dict]:
        """The accounts behind Owned spendable cash, the mirror of owned_cash_kept_apart_by_account: their values
        add up to owned_spendable_cash (phone Home's Cash and banks lists them). ``in_account`` is the whole balance
        and ``held`` the part of it that belongs to others, so a screen can say why the two differ."""
        day = self._day(as_of)
        brokerage = {row["id"]: row["value"] or ZERO for row in self._owned_brokerage_cash_by_account(day)}
        rows = []
        for account in self.accounts.list():
            if not account.counts_as_spendable(self.base_currency):
                continue
            if account.account_type == AccountType.BROKERAGE:
                value = brokerage.get(account.id, ZERO)
            elif account.account_type in {AccountType.CASH, AccountType.BANK}:
                value = self.owned_account_value(account.id, day)
            else:
                continue
            if value:
                whole = self.account_value(account.id, day) if account.account_type != AccountType.BROKERAGE else value
                rows.append({"account": account, "value": value, "in_account": whole, "held": whole - value})
        return rows

    def owned_spendable_cash(self, as_of: date | str) -> Decimal:
        """Cash you own less cash kept apart: what Free cash starts from."""
        return self.owned_liquid_cash(as_of) - self.owned_cash_kept_apart(as_of)

    def owned_brokerage_cash(self, as_of: date | str) -> Decimal:
        """Cash inside brokerage accounts, valued at face value and excluded from spendable cash."""
        return sum((row["value"] or ZERO for row in self.owned_brokerage_cash_by_account(as_of)), ZERO)

    def owned_brokerage_cash_by_account(self, as_of: date | str) -> list[dict]:
        """Owned brokerage cash at an account boundary, for reconciled detail views."""
        return [dict(row) for row in self._owned_brokerage_cash_by_account(self._day(as_of))]

    @request_cached
    def _owned_brokerage_cash_by_account(self, day: str) -> list[dict]:
        rows = []
        # A deactivated brokerage still held its cash on earlier dates (audit 2026-10-05 #15); it is
        # listed only while it holds some.
        for account in self.accounts.list(active_only=False):
            if account.account_type != AccountType.BROKERAGE:
                continue
            amount = max(ZERO, self.account_balance(account.id, day)
                         - self.money_from_others.cash_total_for_account(account.id, day))
            if not account.active and not amount:
                continue
            valuation = self.valuer.value(self.assets.cash_asset(account.currency), amount, day)
            rows.append({"id": account.id, "label": account.label, "value": valuation.value,
                         "spendable": account.counts_as_spendable(self.base_currency)})
        return rows

    @request_cached
    def opening_balances_between(self, start: date | str, end: date | str) -> Decimal:
        """What you recorded as already owned (opening balances and existing holdings, at their recorded
        value) between two dates. Recording something you had is not a change in what you own."""
        return from_e6(self.q.opening_total(self._day(start), self._day(end)))

    def opening_balances_by_month(self, start: date | str, end: date | str) -> dict[str, Decimal]:
        """``opening_balances_between`` for each month (yyyy-mm) between two dates, months without any left out."""
        return {month: from_e6(e6) for month, e6 in self.q.opening_by_month(self._day(start), self._day(end)).items() if e6}

    def holdings_opened_between(self, start: date | str, end: date | str) -> Decimal:
        """The holdings part of ``opening_balances_between``: investments recorded as already owned."""
        return from_e6(self.q.holdings_opening_total(self._day(start), self._day(end)))

    def opening_by_holding(self, start: date | str, end: date | str) -> dict[tuple[int, int], Decimal]:
        """Opening balances recorded between two dates, per (account, asset): what you already had,
        so not a change in value when it is first recorded inside a period."""
        return {(row["account_id"], row["asset_id"]): from_e6(row["amount_e6"])
                for row in self.q.opening_by_holding(self._day(start), self._day(end))}

    @request_cached
    def has_income_or_spending(self) -> bool:
        """True once any income, spending or refund is posted (opening balances and moves between your
        own accounts are not history)."""
        return self.q.has_income_or_spending()

    @request_cached
    def first_activity_date(self) -> str | None:
        return self.q.first_entry_date()

    def money_from_others_total(self, as_of: date | str) -> Decimal:
        return self._money_from_others_value(as_of)[0]

    def money_from_others_by_owner(self, as_of: date | str) -> list[dict]:
        day = self._day(as_of)
        grouped: dict[tuple[str, str, int], dict] = {}
        for row in self.money_from_others.by_owner(day):
            key = (row["owner"], row["currency"], row["account_id"])
            grouped[key] = dict(row)
        for pos in self.money_from_others.investment_positions(day):
            asset = self.assets.get_asset(pos["asset_id"])
            valuation = self.valuer.value(asset, pos["units"], day)
            if valuation.value is None:
                continue
            account = self.accounts.get(pos["account_id"])
            key = (pos["owner"], self.base_currency, pos["account_id"])
            row = grouped.setdefault(key, {"owner": pos["owner"], "currency": self.base_currency,
                                           "account_id": pos["account_id"], "account_name": account.name,
                                           "amount": ZERO})
            row["amount"] += valuation.value
        return sorted(grouped.values(), key=lambda row: (fold_search_text(row["owner"]), fold_search_text(row["account_name"])))

    def money_from_others_history(self, limit: int = 100) -> list[dict]:
        return self.money_from_others.history(limit)

    def money_from_others_investments(self, as_of: date | str) -> list[dict]:
        day = self._day(as_of)
        rows = []
        for pos in self.money_from_others.investment_positions(day):
            asset = self.assets.get_asset(pos["asset_id"])
            account = self.accounts.get(pos["account_id"])
            valuation = self.valuer.value(asset, pos["units"], day)
            rows.append({"owner": pos["owner"], "account_name": account.name, "asset_name": asset.name,
                         "units": pos["units"], "unit": asset.unit, "value": valuation.value,
                         "currency": self.base_currency})
        return sorted(rows, key=lambda row: (fold_search_text(row["owner"]), fold_search_text(row["asset_name"])))

    def _money_from_others_value(self, as_of: date | str) -> tuple[Decimal, list[str]]:
        return self._money_from_others_value_on(self._day(as_of))

    @request_cached
    def _money_from_others_value_on(self, day: str) -> tuple[Decimal, list[str]]:
        totals = self.money_from_others.totals_by_account(day)
        total, unvalued = ZERO, []
        for row in totals:
            account = self.accounts.get(row["account_id"])
            local_amount = from_e6(row["amount_e6"])
            valuation = self.valuer.value(self.assets.cash_asset(account.currency), local_amount, day)
            if valuation.value is None:
                unvalued.append(f"Money from others — {account.label}: {valuation.reason}")
            else:
                total += valuation.value
        for position in self.money_from_others.investment_positions(day):
            asset = self.assets.get_asset(position["asset_id"])
            account = self.accounts.get(position["account_id"])
            valuation = self.valuer.value(asset, position["units"], day)
            if valuation.value is None:
                unvalued.append(f"Money from others — {position['owner']} / {asset.name}: {valuation.reason}")
            else:
                total += valuation.value
        return total, unvalued

    def custody_value_by_account(self, as_of: date | str) -> dict[int, Decimal]:
        """Market value held for others, partitioned by account for gross/owned comparisons."""
        return self._custody_value_by_account(self._day(as_of))

    @request_cached
    def _custody_value_by_account(self, day: str) -> dict[int, Decimal]:
        values: dict[int, Decimal] = {}
        for row in self.money_from_others.totals_by_account(day):
            account = self.accounts.get(row["account_id"])
            valuation = self.valuer.value(self.assets.cash_asset(account.currency), from_e6(row["amount_e6"]), day)
            if valuation.value is not None:
                values[account.id] = values.get(account.id, ZERO) + valuation.value
        for position in self.money_from_others.investment_positions(day):
            valuation = self.valuer.value(self.assets.get_asset(position["asset_id"]), position["units"], day)
            if valuation.value is not None:
                account_id = position["account_id"]
                values[account_id] = values.get(account_id, ZERO) + valuation.value
        return values

    def owned_account_value(self, account_id: int, as_of: date | str) -> Decimal:
        return self.account_value(account_id, as_of) - self.custody_value_by_account(as_of).get(account_id, ZERO)

    def other_asset_native_value(self, account_id: int, as_of: date | str) -> tuple[Decimal, str | None]:
        """An Other asset's value in the account's own currency, and the date of the estimate behind it (None when it is
        only cash): the latest dated estimate plus what moved in or out after it, the same rule as net worth (BT-2AF)."""
        day = self._day(as_of)
        quantity = self.account_balance(account_id, day)
        manual = self.other_asset_values.latest(account_id, day)
        if not manual:
            return quantity, None
        since = quantity - from_e6(self.q.account_quantity(account_id, as_of=manual["effective_date"]))
        return manual["value"] + since, manual["effective_date"]

    def account_balance(self, account_id: int, as_of: date | str | None = None) -> Decimal:
        return from_e6(self.q.account_quantity(account_id, as_of=self._day(as_of) if as_of else None))

    def account_balances(self, account_id: int, days: list[date]) -> list[Decimal]:
        """One account's balance at each day; the last day (today) comes from the cached position, the rest in one read."""
        if not days:
            return []
        past = self.q.account_quantity_at_days(account_id, [self._day(day) for day in days[:-1]])
        return [from_e6(q) for q in past] + [self.account_balance(account_id, days[-1])]

    def foreign_currency_accounts(self, as_of: date | str) -> list[dict]:
        """Native cash and profile-currency value, grouped for the Currencies tab."""
        day = self._day(as_of)
        groups: dict[str, dict] = {}
        for account in self.accounts.list():
            if (account.currency == self.base_currency or
                    account.account_type not in {AccountType.CASH, AccountType.BANK, AccountType.BROKERAGE}):
                continue
            balance = self.account_balance(account.id, day)
            held = self.money_from_others.cash_total_for_account(account.id, day)
            owned = balance - held
            valuation = self.valuer.value(self.assets.cash_asset(account.currency), owned, day)
            row = {"account": account, "balance": balance, "owned": owned,
                   "value": valuation.value, "reason": valuation.reason}
            group = groups.setdefault(account.currency, {"currency": account.currency, "rows": [],
                                                           "balance": ZERO, "owned": ZERO, "value": ZERO,
                                                           "available": True, "rate_as_of": None})
            group["rows"].append(row)
            if valuation.fx_as_of and (group["rate_as_of"] is None or valuation.fx_as_of < group["rate_as_of"]):
                group["rate_as_of"] = valuation.fx_as_of
            group["balance"] += balance
            group["owned"] += owned
            if valuation.value is None:
                group["available"] = False
            else:
                group["value"] += valuation.value
        return list(groups.values())

    # -- the net-worth equation --------------------------------------------
    def bridge(self, date_from: date | str, date_to: date | str) -> Bridge:
        start, end = parse_date(date_from), parse_date(date_to)
        before = fmt_date(previous_day(start))
        opening = self.net_worth(before).total
        closing = self.net_worth(end).total
        totals = self.q.effect_totals(fmt_date(start), fmt_date(end))
        inflows = from_e6(totals.get("INFLOW", 0))
        outflows = -from_e6(totals.get("OUTFLOW", 0))
        new_balances = from_e6(totals.get("OPENING", 0))
        revaluation = self._revaluation(before, fmt_date(start), fmt_date(end))
        custody_change = -(self.money_from_others_total(end) - self.money_from_others_total(before))
        return Bridge(fmt_date(start), fmt_date(end), opening, inflows, outflows, revaluation, new_balances, closing,
                      custody_change)

    def bridge_for_month(self, month: str) -> Bridge:
        first, last = parse_month(month)
        return self.bridge(first, last)

    def _revaluation(self, before: str, start: str, end: str) -> Decimal:
        """Per holding: value change not explained by money moving in or out of it.

        Profile-currency cash has no revaluation, except for Other assets with manual estimates.
        From M3/M4 this captures price and FX moves.
        """
        start_values = {(h.account.id, h.asset_id): h.value or ZERO for h in self.holdings(before)[0]}
        end_values = {(h.account.id, h.asset_id): h.value or ZERO for h in self.holdings(end)[0]}
        flows: dict[tuple[int, int], Decimal] = {}
        for row in self.q.flows_by_holding(start, end):
            key = (row["account_id"], row["asset_id"])
            flows[key] = from_e6(row["amount_base_e6"])
        base_cash = next((asset.id for asset in self.assets.list_assets()
                          if asset.is_cash and asset.currency == self.base_currency), None)
        accounts = {account.id: account for account in self.accounts.list()}
        total = ZERO
        for key in set(start_values) | set(end_values) | set(flows):
            if key[1] == base_cash and accounts[key[0]].account_type != AccountType.OTHER_ASSET:
                continue
            total += end_values.get(key, ZERO) - start_values.get(key, ZERO) - flows.get(key, ZERO)
        return total

    # -- cash flow & spending ----------------------------------------------
    @request_cached(deep=True)
    def cash_flow(self, date_from: date | str, date_to: date | str) -> CashFlow:
        start, end = self._day(date_from), self._day(date_to)
        inflow = household = investment = outflow = personal = work = investment_out = ZERO
        for row in self.q.category_totals(start, end):
            cat = self.categories.get(row["category_id"])
            money_in, signed_outflow = flow_of(row["effect"], from_e6(row["total"]), cat)
            if money_in:
                inflow += money_in
                if cat.family == CategoryFamily.INVESTMENT or cat.income_class == IncomeClass.INVESTMENT:
                    investment += money_in
                else:
                    household += money_in
            else:
                outflow += signed_outflow
                if cat.family == CategoryFamily.INVESTMENT:
                    investment_out += signed_outflow
                elif cat.family == CategoryFamily.WORK or cat.scope == Scope.WORK:
                    work += signed_outflow
                else:
                    personal += signed_outflow
        shift = sum((amount for day, _, amount in self._effective_shifts() if start <= day <= end), ZERO)
        covered = -sum((from_e6(row["total"]) for row in self.q.work_spending_offsets(start, end, 10)
                        if not self.categories.get(row["category_id"]).income_class), ZERO)
        return CashFlow(start, end, inflow, household, investment, outflow, personal, work, investment_out, shift, covered)

    def _effective_shifts(self) -> list[tuple[str, int, Decimal]]:
        """(day, category, change in money out) for each part that counts on another day than it was posted."""
        out = []
        for line in self.q.effective_lines():
            if line["posting_date"] != line["effective_date"]:
                amount = from_e6(line["amount_e6"])  # money back is positive, so it adds to its posting day's money out
                out += [(line["posting_date"], line["category_id"], amount),
                        (line["effective_date"], line["category_id"], -amount)]
        return out

    def usual_savings_rate(self, before: date | str, months: int = 6) -> Decimal | None:
        """Usual savings rate: the average savings rate of up to ``months`` whole months before the month of
        ``before``, counting only months that had money in and a rate that says something (CashFlow.savings_rate).
        None when no such month exists yet."""
        first = parse_date(before).replace(day=1)
        rates = []
        for _ in range(months):
            end = first - timedelta(days=1)
            first = end.replace(day=1)
            flow = self.cash_flow(first, end)
            if flow.inflows > ZERO and not flow.rate_says_nothing and flow.savings_rate is not None:
                rates.append(flow.savings_rate)
        return sum(rates, ZERO) / len(rates) if rates else None

    def flows_by_date(self, date_from: date | str, date_to: date | str, by: str = "day",
                      code_prefix: str = "") -> dict[str, dict]:
        """Money in, money out and net flow per day (``by="day"``) or month (``"month"``), counted the
        way cash_flow counts them; days with nothing are left out. ``spent`` is CashFlow.spent and ``spending``
        the same limited to categories under ``code_prefix`` (all of it when empty)."""
        start, end = self._day(date_from), self._day(date_to)
        out: dict[str, dict] = {}
        for row in self.q.category_totals_by_date(start, end, 10 if by == "day" else 7):
            cat = self.categories.get(row["category_id"])
            item = out.setdefault(row["key"], {"inflows": ZERO, "outflows": ZERO, "spending": ZERO, "spent": ZERO})
            money_in, signed_outflow = flow_of(row["effect"], from_e6(row["total"]), cat)
            if money_in:
                item["inflows"] += money_in
                continue
            item["outflows"] += signed_outflow
            item["spent"] += signed_outflow
            if not code_prefix or cat.code.startswith(code_prefix):
                item["spending"] += signed_outflow
        for row in self.q.work_spending_offsets(start, end, 10 if by == "day" else 7):
            cat = self.categories.get(row["category_id"])
            if cat.income_class:
                continue
            out[row["key"]]["spent"] += from_e6(row["total"])
            if not code_prefix or cat.code.startswith(code_prefix):
                out[row["key"]]["spending"] += from_e6(row["total"])
        for item in out.values():
            item["net"] = item["inflows"] - item["outflows"]
        for day, category_id, amount in self._effective_shifts():
            if not start <= day <= end:
                continue
            item = out.setdefault(day if by == "day" else day[:7], {
                "inflows": ZERO, "outflows": ZERO, "spending": ZERO, "net": ZERO, "spent": ZERO})
            item["spent"] += amount
            if not code_prefix or self.categories.get(category_id).code.startswith(code_prefix):
                item["spending"] += amount
        return out

    def money_out_by_category(self, date_from: date | str, date_to: date | str) -> dict[int, Decimal]:
        """Money out per category (positive; refunds reduce it), for the category itself only."""
        return self._money_out_by_category(self._day(date_from), self._day(date_to))

    @request_cached
    def _money_out_by_category(self, start: str, end: str) -> dict[int, Decimal]:
        totals: dict[int, Decimal] = {}
        for row in self.q.category_totals(start, end, personal=True):
            money_in, money_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            if not money_in:
                totals[row["category_id"]] = totals.get(row["category_id"], ZERO) + money_out
        return totals

    def money_out_by_category_by_day(self, date_from: date | str, date_to: date | str) -> dict[str, dict[int, Decimal]]:
        """Money out per day (yyyy-mm-dd) and category, counted as money_out_by_category counts it: how a category's
        spending falls across its months (NF-12AL2). Days with nothing are left out."""
        out: dict[str, dict[int, Decimal]] = {}
        for row in self.q.category_totals_by_date(self._day(date_from), self._day(date_to), 10, personal=True):
            money_in, money_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            if not money_in:
                day = out.setdefault(row["key"], {})
                day[row["category_id"]] = day.get(row["category_id"], ZERO) + money_out
        return out

    def money_in_by_category(self, date_from: date | str, date_to: date | str) -> list[Group]:
        """Income by category, excluding custody and expense refunds."""
        start, end = self._day(date_from), self._day(date_to)
        totals: dict[int, Decimal] = {}
        for row in self.q.category_totals(start, end, personal=True):
            category = self.categories.get(row["category_id"])
            money_in, _ = flow_of(row["effect"], from_e6(row["total"]), category)
            if money_in:
                totals[category.id] = totals.get(category.id, ZERO) + money_in
        groups = []
        for category_id, value in sorted(totals.items(), key=lambda item: -item[1]):
            category = self.categories.get(category_id)
            groups.append(Group(category.code, self.categories.display_name(category_id), value))
        return groups

    def monthly_flow_between(self, date_from: date | str, date_to: date | str) -> list[dict]:
        """Income and net expenses grouped by month for an exact date range."""
        first, last = parse_date(date_from), parse_date(date_to)
        cursor = first.replace(day=1)
        data: dict[str, dict] = {}
        while cursor <= last:
            key = cursor.strftime("%Y-%m")
            month_end = cursor.replace(day=calendar.monthrange(cursor.year, cursor.month)[1])  # December 9999 too
            data[key] = {"month": key, "inflows": ZERO, "outflows": ZERO, "spent": ZERO,
                         "date_from": fmt_date(max(first, cursor)), "date_to": fmt_date(min(last, month_end))}
            if cursor.year == 9999 and cursor.month == 12:
                break
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        # The same rows and rule as cash_flow, so a chart's month always equals the card for that month.
        for key, flow in self.flows_by_date(first, last, "month").items():
            if key in data:
                data[key]["spent"] = flow["spent"]
                data[key]["inflows"], data[key]["outflows"] = flow["inflows"], flow["outflows"]
        for item in data.values():
            item["net"] = item["inflows"] - item["outflows"]
        return list(data.values())

    def spending_by_category(self, date_from: date | str, date_to: date | str, depth: int = 2, *,
                             posted: bool = False) -> list[Group]:
        """Spending rolled up to a tree depth (1 = Personal/Work, 2 = Food, Transport, ...), on its effective date;
        ``posted`` counts it on the day money moved, for a chart that ends at Net flow."""
        return self._rolled_up(self.q.category_totals(self._day(date_from), self._day(date_to), personal=True, posted=posted), depth)

    def spending_by_category_by_month(self, date_from: date | str, date_to: date | str, depth: int = 2) -> dict[str, list[Group]]:
        """spending_by_category of each month (yyyy-mm) of the period, the end months clipped to it; months with
        nothing are left out. One read for a period of any length."""
        months: dict[str, list[dict]] = {}
        for row in self.q.category_totals_by_date(self._day(date_from), self._day(date_to), 7, personal=True):
            months.setdefault(row["key"], []).append(row)
        return {key: self._rolled_up(rows, depth) for key, rows in months.items()}

    def _rolled_up(self, rows: list[dict], depth: int) -> list[Group]:
        """Category totals added up at a tree depth, largest first."""
        groups: dict[str, Group] = {}
        for row in rows:
            cat = self.categories.get(row["category_id"])
            money_in, money_out = flow_of(row["effect"], from_e6(row["total"]), cat)
            if money_in:
                continue
            parts = cat.code.split(".")
            code = ".".join(parts[: depth + 1])
            if code not in groups:
                category_id = self.categories.get_by_code(code).id
                groups[code] = Group(code, self.categories.display_name(category_id), ZERO)
            groups[code].value += money_out
        return sorted((g for g in groups.values() if g.value != ZERO), key=lambda g: g.value, reverse=True)

    def spending_lines(self, date_from, date_to) -> list[dict]:
        """Each spending line with its transaction and date (positive = spent, a refund negative): the lines
        behind spending_by_category, for figures that leave some transactions out."""
        return self._spending(date_from, date_to)

    def _spending(self, date_from, date_to) -> list[dict]:
        """Spending lines (positive = spent; a refund in an expense category is negative), the same
        lines that make up spending_by_category."""
        return self._spending_between(self._day(date_from), self._day(date_to))

    @request_cached
    def _spending_between(self, start: str, end: str) -> list[dict]:
        out = []
        for row in self.q.spending_lines(start, end):
            money_in, money_out = flow_of(row["effect"], from_e6(row["amount"]), self.categories.get(row["category_id"]))
            if not money_in:
                out.append(row | {"value": money_out})
        return out

    def spending_by_counterparty(self, date_from, date_to) -> list[tuple[str, Decimal]]:
        """Money out per counterparty (who you paid), largest first."""
        totals: dict[str, Decimal] = {}
        for row in self._spending(date_from, date_to):
            name = (row["counterparty"] or row["description"] or "No counterparty").strip()
            totals[name] = totals.get(name, ZERO) + row["value"]
        return sorted(((k, v) for k, v in totals.items() if v > ZERO), key=lambda kv: -kv[1])

    def spending_by_account(self, date_from, date_to) -> list[tuple[int, Decimal]]:
        """Money out per account it was paid from, largest first."""
        totals: dict[int, Decimal] = {}
        for row in self._spending(date_from, date_to):
            totals[row["account_id"]] = totals.get(row["account_id"], ZERO) + row["value"]
        return sorted(((k, v) for k, v in totals.items() if v > ZERO), key=lambda kv: -kv[1])

    def largest_payments(self, date_from, date_to, limit: int = 5) -> list[dict]:
        """The biggest single payments in the period."""
        return [e for e in self._by_payment(date_from, date_to) if e["value"] > ZERO][:limit]

    def _by_payment(self, date_from, date_to) -> list[dict]:
        """The period's spending per transaction, biggest first; money back is below zero, at the end."""
        by_txn: dict[int, dict] = {}
        for row in self._spending(date_from, date_to):
            entry = by_txn.setdefault(row["transaction_id"], {"id": row["transaction_id"], "date": row["date"],
                                                              "ref": row["ref"], "counterparty": row["counterparty"] or row["description"] or "",
                                                              "category_id": row["category_id"], "account_id": row["account_id"],
                                                              "value": ZERO})
            entry["value"] += row["value"]
        return sorted((e for e in by_txn.values() if e["value"]), key=lambda e: -e["value"])

    def day_payments(self, day) -> tuple[list[dict], Decimal]:
        """One day's payments, biggest first, then money back that names no expense, and what they add up to: the
        day's own figure in the calendar (IV-11AJ2, Spending's Calendar tab)."""
        rows = self._by_payment(day, day)
        return rows, sum((row["value"] for row in rows), ZERO)

    def spending_vs_usual(self, date_from, date_to, months: int = 3, history: int = 6, depth: int = 2) -> list[dict]:
        """Each category's spending in the period against its usual month: the average of the
        ``months`` earlier months, using the same days for a partial month (only months after the first record count). Also
        the last ``history`` months for a mini trend. Largest first."""
        start, end = parse_date(self._day(date_from)), parse_date(self._day(date_to))
        first_record = self.first_activity_date()
        floor = parse_date(first_record).replace(day=1) if first_record else start

        def month_range(back_from: date, back: int) -> tuple[date, date]:
            index = back_from.year * 12 + back_from.month - 1 - back
            first = date(index // 12, index % 12 + 1, 1)
            last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            return first, last

        def by_code(first: date, last: date) -> dict[str, Decimal]:
            return {g.code: g.value for g in self.spending_by_category(first, last, depth)}

        prior = [month_range(start, k) for k in range(1, months + 1)]
        prior = [(a, b) for a, b in prior if a >= floor]
        from .spending import comparison_windows
        prior_values = [by_code(*comparison_windows(start, end, a.strftime("%Y-%m"))[0]) for a, b in prior]
        trend_months = [month_range(end, k) for k in range(history - 1, -1, -1)]
        trend_months = [(a, min(b, end)) for a, b in trend_months if a >= floor]
        trend_values = [by_code(a, b) for a, b in trend_months]
        rows = []
        for group in self.spending_by_category(start, end, depth):
            usual = (sum((v.get(group.code, ZERO) for v in prior_values), ZERO) / len(prior_values)) if prior_values else None
            rows.append({"code": group.code, "label": group.label, "value": group.value, "usual": usual,
                         "change": None if usual is None else group.value - usual,
                         "history": [v.get(group.code, ZERO) for v in trend_values],
                         "history_months": [a.strftime("%Y-%m") for a, _ in trend_months]})
        return rows

    def monthly_trend(self, end_month: str, months: int = 6) -> list[dict]:
        _, last = parse_month(end_month)
        first = last.replace(day=1)
        for _ in range(months - 1):
            first = (first - timedelta(days=1)).replace(day=1)
        data: dict[str, dict] = {}
        cursor = first
        while cursor <= last:
            key = cursor.strftime("%Y-%m")
            data[key] = {"month": key, "inflows": ZERO, "outflows": ZERO}
            if cursor.year == 9999 and cursor.month == 12:
                break
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        for key, flow in self.flows_by_date(first, last, "month").items():
            if key in data:
                data[key]["inflows"], data[key]["outflows"] = flow["inflows"], flow["outflows"]
        for item in data.values():
            item["net"] = item["inflows"] - item["outflows"]
        return list(data.values())

    # -- account statement & register ------------------------------------
    def statement(self, account_id: int, date_from: date | str, date_to: date | str) -> Statement:
        """One account, oldest first, with a running balance."""
        account = self.accounts.get(account_id)
        start, end = self._day(date_from), self._day(date_to)
        opening = from_e6(self.q.account_quantity(account_id, before=start))
        rows = self._rows(self.q.statement_lines(account_id, start, end), opening)
        closing = rows[-1].balance if rows else opening
        return Statement(account, start, end, opening, rows, closing)

    def category_transaction_ids(self, category_ids: set[int]) -> set[int]:
        return self.q.category_transaction_ids(category_ids)

    def register_day_nets(self, account_id: int | None, days: set[str], selected: list[int] | None):
        """Recompute only the page edges, preserving the register's filters across pages."""
        if not days:
            return {}
        wanted = set(selected) if selected is not None else None
        nets = {}
        for day in days:
            flows = [row["flow_e6"] for row in self.q.statement_day_flows(account_id, day)
                     if wanted is None or row["id"] in wanted]
            if len(flows) > 1 and any(flow is not None for flow in flows):
                nets[day] = from_e6(sum(flow for flow in flows if flow is not None))
        return nets

    def money_in_out(self, txn_ids: set[int], account_id: int | None = None) -> tuple[Decimal, Decimal]:
        """Money in and Money out of the given transactions (a tag's, say), by the one flow rule."""
        money_in = money_out = ZERO
        for row in self.q.category_totals_for(sorted(txn_ids), account_id):
            got_in, got_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            money_in, money_out = money_in + got_in, money_out + got_out
        return money_in, money_out

    def flows_by_account_and_category(self, txn_ids: set[int]) -> list[dict]:
        """Money in and Money out of the given transactions, one row per account and category, by the one flow
        rule: the rows add up to money_in_out (a tag's totals, 7T4)."""
        rows: dict[tuple[int, int], dict] = {}
        for row in self.q.account_category_totals_for(sorted(txn_ids)):
            got_in, got_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            entry = rows.setdefault((row["account_id"], row["category_id"]), {
                "account_id": row["account_id"], "category_id": row["category_id"], "money_in": ZERO, "money_out": ZERO})
            entry["money_in"] += got_in
            entry["money_out"] += got_out
        return list(rows.values())

    def counterparty_months(self, counterparty_id: int, date_from: date | str, date_to: date | str) -> list[dict]:
        """One counterparty's Money in and Money out by month, oldest first, every month of the range listed
        (a month with nothing is zero), by the one flow rule (7T2)."""
        start, end = parse_date(self._day(date_from)), parse_date(self._day(date_to))
        months: dict[str, dict] = {}
        at = start.replace(day=1)
        while at <= end:
            key = f"{at.year:04d}-{at.month:02d}"
            months[key] = {"month": key, "money_in": ZERO, "money_out": ZERO}
            at = (at.replace(day=28) + timedelta(days=4)).replace(day=1)
        for row in self.q.counterparty_month_totals(counterparty_id, fmt_date(start), fmt_date(end)):
            got_in, got_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            entry = months.get(row["month"])
            if entry:
                entry["money_in"] += got_in
                entry["money_out"] += got_out
        return list(months.values())

    def register_flows(self, account_id: int | None, date_from: date | str, date_to: date | str) -> tuple[Decimal, Decimal]:
        """Money in and Money out of a register's period: every account's by cash_flow, one account's by the same rule."""
        if account_id is None:
            flow = self.cash_flow(date_from, date_to)
            return flow.inflows, flow.outflows
        money_in = money_out = ZERO
        for row in self.q.category_totals_of_account(account_id, self._day(date_from), self._day(date_to)):
            got_in, got_out = flow_of(row["effect"], from_e6(row["total"]), self.categories.get(row["category_id"]))
            money_in, money_out = money_in + got_in, money_out + got_out
        return money_in, money_out

    def register_unsorted(self, account_id: int | None, date_from: date | str, date_to: date | str) -> set[int]:
        """The money in or out of a register's period nobody has sorted: filed as Unaccounted (an import posted it
        before a category was chosen) or with no category. Transaction ids; a split is sorted already."""
        found = (self.categories.repo.get_by_code(code) for code in ("EXP.UNACCOUNTED", "INC.UNACCOUNTED"))
        category_ids = [category.id for category in found if category]   # a profile without them has nothing filed there
        return self.q.statement_unsorted_txn_ids(account_id, self._day(date_from), self._day(date_to), category_ids)

    def unsorted_in_order(self, account_id: int | None, date_from: date | str, date_to: date | str) -> list[int]:
        """The rows nobody has sorted (``register_unsorted``) as transaction ids, newest first: the queue the
        phone's *To sort* walks, one row after another."""
        ids = self.register_unsorted(account_id, date_from, date_to)
        return self.q.newest_first(ids)

    def newest_first(self, txn_ids) -> list[int]:
        """Transaction ids in register order, newest first."""
        return self.q.newest_first(txn_ids)

    def rows_for_transactions(self, txn_ids: list[int]) -> list[StatementRow]:
        """The selected transactions' register rows, newest first, including both sides of a transfer."""
        return list(reversed(self._rows(self.q.transaction_statement_lines(txn_ids), None)))

    def register(self, account_id: int | None, date_from: date | str, date_to: date | str,
                 txn_ids: set[int] | None = None) -> list[StatementRow]:
        """Rows for the register view, newest first.

        One account: running balance included. All accounts (account_id None): one row per account touched.
        ``txn_ids`` limits rows to a search result; running balances are then left out (they would mislead).
        """
        start, end = self._day(date_from), self._day(date_to)
        opening = from_e6(self.q.account_quantity(account_id, before=start)) if account_id else None
        rows = self._rows(self.q.statement_lines(account_id, start, end, one_transfer_row=True),
                          opening if txn_ids is None else None)
        if txn_ids is not None:
            rows = [r for r in rows if r.txn_id in txn_ids]
        return list(reversed(rows))

    def register_search_page(self, account_id: int | None, date_from: date | str, date_to: date | str,
                             txn_ids: set[int], page: int, page_size: int, show_val: bool
                             ) -> tuple[list[StatementRow], int, int, list[int]]:
        lines, total, page, ids = self.q.matched_statement_page(
            account_id, self._day(date_from), self._day(date_to), txn_ids, page, page_size, show_val)
        return self._rows(lines, None), total, page, ids

    def register_value_updates(self, account_id: int | None, date_from: date | str, date_to: date | str) -> int:
        """How many rows of the register are system value updates (revaluations)."""
        return self.q.statement_value_updates(account_id, self._day(date_from), self._day(date_to))

    def entry_count(self, date_from: date | str, date_to: date | str) -> int:
        """How many register rows there are in every account, starting balances apart: those are not transactions."""
        start, end = self._day(date_from), self._day(date_to)
        return self.q.statement_count(None, start, end, True) - self.q.statement_openings(None, start, end)

    def register_page(self, account_id: int | None, date_from: date | str, date_to: date | str,
                      page: int, page_size: int = 50) -> tuple[list[StatementRow], int, int]:
        """One page of ``register`` (newest first) without reading the rest: (rows, total rows, page).

        The page is clamped to the pages there are. A single account's running balance starts from
        the opening balance plus the movement of every older row, summed in SQL."""
        start, end = self._day(date_from), self._day(date_to)
        total = self.q.statement_count(account_id, start, end, True)
        pages = max(1, -(-total // page_size))
        page = min(max(page, 1), pages)
        newest = total - (page - 1) * page_size          # rows are read oldest first
        first = max(0, newest - page_size)
        opening = None
        if account_id:
            opening = from_e6(self.q.account_quantity(account_id, before=start)
                              + self.q.statement_movement(account_id, start, end, first))
        lines = self.q.statement_lines(account_id, start, end, limit=newest - first, offset=first, one_transfer_row=True)
        return list(reversed(self._rows(lines, opening))), total, page

    def _rows(self, lines: list[dict], opening: Decimal | None) -> list[StatementRow]:
        running = opening
        rows = []
        # The ledger's memo of a trade names the asset by its code; a row shows its name.
        traded = ({asset.code: asset for asset in self.assets.list_assets()}
                  if any(r["type"] in ("BUY", "SEL") and r["memo"] for r in lines) else {})
        for r in lines:
            movement = from_e6(r["quantity_e6"])
            amount = from_e6(r["amount_e6"]) if r["effect"] == "REVALUATION" else movement
            if running is not None:
                running += movement
            other_label = self.accounts.get(r["other_account_id"]).label if r["other_account_id"] else ""
            account = self.accounts.get(r["account_id"])
            if r["memo"].startswith("Split · "):
                category = r["memo"]
            elif r["type"] in ("BUY", "SEL") and r["memo"]:
                asset = traded.get(r["memo"].split(" × ")[-1].split(" @ ")[0])
                category = r["memo"].replace(asset.code, asset.name) if asset else r["memo"]
            elif r["category_id"]:
                category = self.categories.display_name(r["category_id"])
            elif r["type"] == "TRF":
                category = "Transfer"
            else:
                category = DOC_LABELS[DocType(r["type"])]
            rows.append(StatementRow(
                r["date"], r["txn_id"], r["ref"], r["type"], DOC_LABELS[DocType(r["type"])], r["counterparty"],
                r["description"], r["notes"], category, amount, running, r["account_id"],
                account.label, r["category_id"], r["other_account_id"], other_label,
                from_e6(r["amount_base_e6"]), account.currency,
                from_e6(r["flow_e6"]) if r["flow_e6"] is not None else None))
        return rows

    def sidebar(self, as_of: date | str) -> tuple[Decimal, Decimal, list[Group]]:
        """Gross active-account balances, owned net worth, and accounts grouped by kind."""
        nw = self.net_worth(as_of)
        groups: dict[str, Group] = {}
        # One row per broker (owner decision 2026-10-16): a currency pocket adds to its broker's row.
        pocket_values: dict[int, Decimal] = {}
        for account, value in nw.by_account:
            if account.active and account.parent_id:
                pocket_values[account.parent_id] = pocket_values.get(account.parent_id, ZERO) + value
        for account, value in nw.by_account:
            if not account.active or account.parent_id:
                continue
            value += pocket_values.get(account.id, ZERO)
            name = SIDEBAR_GROUPS[account.account_type]
            group = groups.setdefault(name, Group(name, name, ZERO))
            group.value += value
            group.children.append(Group(account.code, account.name, value, id=account.id, institution=account.institution or "",
                                        kind="CASH_AT_HAND" if account.cash_at_hand else account.account_type.value,
                                        currency=account.currency))
        order = list(dict.fromkeys(SIDEBAR_GROUPS.values()))
        for group in groups.values():
            for row in group.children:
                row.native_cash = self.cash_when_unvalued(row.id, nw.as_of)
        gross_total = sum((value for account, value in nw.by_account if account.active), ZERO)
        return gross_total, nw.what_you_own, sorted(groups.values(), key=lambda g: order.index(g.code))

    def investment_lines(self, as_of: date | str, account_id: int | None = None) -> list[dict]:
        """Posted lines of investments (and dividends), oldest first — the input for positions."""
        return self.q.investment_lines(self._day(as_of), account_id)

    @request_cached(deep=True)
    def certificate_interest(self, as_of: date | str) -> list[dict]:
        """Interest a bank paid on its certificates, up to a date: each Investment › Interest payment into a bank
        or cash account whose payer is a CD portfolio's bank (its Institution, any case) belongs to the
        certificates held there that day, split by what they cost. [{date, account_id, asset_id, amount}]"""
        day = self._day(as_of)
        lines = iter(self.q.certificate_lines(day))
        line = next(lines, None)
        pools = {}
        out = []
        for row in self.q.interest_from_banks(day):
            while line is not None and line["date"] <= row["date"]:
                institution = line["institution"].strip().casefold()
                holdings = pools.setdefault(institution, {})
                key = (line["account_id"], line["asset_id"])
                units, cost = holdings.get(key, (0, ZERO))
                change = line["quantity_e6"]
                if change > 0:
                    holdings[key] = units + change, cost + from_e6(line["amount_base_e6"])
                elif change < 0 and units + change > 0:
                    holdings[key] = units + change, cost * (units + change) / units
                elif change < 0:
                    holdings.pop(key, None)
                line = next(lines, None)

            payer = row["payer"].strip().casefold()
            if not payer:
                continue
            held = [(key, cost) for key, (_, cost) in pools.get(payer, {}).items() if cost > 0]
            if not held:
                continue
            total = sum((cost for _, cost in held), ZERO)
            amount = from_e6(row["amount_base_e6"])
            # Preserve fractions of a base-currency cent on converted receipts.
            places = max(2, -amount.as_tuple().exponent)
            shares = round_to_total([amount * cost / total for _, cost in held], amount, places)
            for ((account_id, asset_id), _), share in zip(held, shares):
                out.append({"date": row["date"], "account_id": account_id, "asset_id": asset_id,
                            "amount": share})
        return out

    def value_of(self, asset_id: int, quantity: Decimal, as_of: date | str):
        """Market value of units of an asset on a date (see Valuer for where the price comes from)."""
        return self.valuer.value(self.assets.get_asset(asset_id), quantity, self._day(as_of))

    def account_value(self, account_id: int, as_of: date | str) -> Decimal:
        """Cash plus holdings at market value."""
        holdings, _ = self.holdings(as_of)
        return sum((h.value or ZERO for h in holdings if h.account.id == account_id), ZERO)

    def cash_when_unvalued(self, account_id: int, as_of: date | str) -> Decimal | None:
        """The account's cash in its own currency when a rate or price is missing for something it holds, so its value
        cannot be known (IV-11AL1): account_value counts that part as nothing, and a screen must not print it as 0.
        None when everything it holds has a value."""
        if any(h.account.id == account_id and h.quantity and h.value is None for h in self.holdings(as_of)[0]):
            return self.account_balance(account_id, as_of)
        return None

    @staticmethod
    def balances_total(balances: list[Decimal]) -> Decimal:
        """IT-12AE4: account balances (account_value each) added up: the total under a list of accounts."""
        return sum(balances, ZERO)

    def account_asset_class_breakdown(self, account_id: int, as_of: date | str) -> list[dict]:
        """Brokerage value, ownership and weight grouped by level-2 asset class."""
        account = self.accounts.get(account_id)
        day = self._day(as_of)
        groups: dict[int, dict] = {}

        def level_two(class_id: int):
            asset_class = self.assets.get_class(class_id)
            while asset_class.parent_id is not None:
                parent = self.assets.get_class(asset_class.parent_id)
                if parent.parent_id is None:
                    break
                asset_class = parent
            return asset_class

        def add(class_id: int, value: Decimal, held: Decimal = ZERO):
            asset_class = level_two(class_id)
            group = groups.setdefault(asset_class.id, {"code": asset_class.code, "name": asset_class.name,
                                                        "total": ZERO, "held": ZERO})
            group["total"] += value
            group["held"] += held

        holdings, _ = self.holdings(day)
        for holding in holdings:
            if holding.account.id == account_id:
                add(self.assets.get_class_by_code(holding.asset_class_code).id, holding.value or ZERO)

        cash_amount = self.money_from_others.cash_total_for_account(account_id, day)
        if cash_amount:
            cash_value = self.valuer.value(self.assets.cash_asset(account.currency), cash_amount, day).value
            if cash_value is not None:
                add(account.cash_class_id, ZERO, cash_value)
        for position in self.money_from_others.investment_positions(day):
            if position["account_id"] != account_id:
                continue
            asset = self.assets.get_asset(position["asset_id"])
            held_value = self.valuer.value(asset, position["units"], day).value
            if held_value is not None:
                add(asset.asset_class_id, ZERO, held_value)

        total = self.account_value(account_id, day)
        held_total = sum((group["held"] for group in groups.values()), ZERO)
        yours_total = total - held_total
        result = []
        for group in groups.values():
            yours = group["total"] - group["held"]
            result.append({"code": group["code"], "name": group["name"], "total": group["total"],
                           "held": group["held"], "yours": yours,
                           "weight_total": group["total"] / total * 100 if total else ZERO,
                           "weight_yours": yours / yours_total * 100 if yours_total else ZERO,
                           "weight_held": group["held"] / held_total * 100 if held_total else ZERO})
        return sorted(result, key=lambda group: (-group["total"], group["name"].casefold()))

    def first_date(self) -> str | None:
        return self.q.first_entry_date()

    @staticmethod
    def _day(value: date | str) -> str:
        return fmt_date(parse_date(value))


    def cash_age(self, as_of):
        from .cash_analytics import cash_age
        return cash_age(self.q.db, self._day(as_of), self.base_currency)

    def spending_pattern(self, month_keys: list[str], today_: date) -> dict:
        """Net spending in each of ``month_keys`` (yyyy-mm, oldest first, the last one is the month being read, up to
        ``today_``), the usual month (the average of the earlier months that had spending), this month's daily average
        and daily usual, and its biggest day. One home for the phone's Spending tab."""
        first, last = parse_month(month_keys[0])[0], parse_month(month_keys[-1])[1]
        current_first = parse_month(month_keys[-1])[0]
        end = min(last, today_)
        days = self.spending_calendar(first, end) if end >= first else []
        months = {key: ZERO for key in month_keys}
        for d in days:
            key = str(d["date"])[:7]
            if key in months:
                months[key] += d["amount"]
        current = month_keys[-1]
        earlier = {k: v for k, v in months.items() if k != current and v > ZERO}
        earlier_total = sum(earlier.values(), ZERO)
        earlier_days = sum(parse_month(k)[1].day for k in earlier)
        usual = earlier_total / len(earlier) if earlier else None
        elapsed = max((end - current_first).days + 1, 0)
        this = [d for d in days if str(d["date"])[:7] == current and d["amount"] > ZERO]
        return {"months": months, "usual": usual,
                "daily": months[current] / elapsed if elapsed > 0 else None,
                "daily_usual": earlier_total / earlier_days if earlier_days else None,
                "biggest": max(this, key=lambda d: d["amount"]) if this else None}

    def spending_calendar(self, date_from, date_to):
        """Daily net spending, including refunds, with register links built by the UI."""
        days = {}
        for line in self.spending_lines(date_from, date_to):
            row = days.setdefault(line['date'], {'date': line['date'], 'amount': ZERO, 'transactions': set()})
            row['amount'] += line['value']
            row['transactions'].add(line['transaction_id'])
        return [row | {'transactions': len(row['transactions'])} for _, row in sorted(days.items())]
