"""Ask AI: one Excel file with the person's records and, on its first sheet, the question to answer (owner, 2026-12-29).

The person picks what it is about and the dates; the file is built on this device from Lightning's own services and is
never sent anywhere by this module. Every figure comes from a reporting, planning, budgeting or investment service; this
module only chooses, orders and names them. The words, English and Egyptian Arabic, are in ask_ai_words.py.

Privacy: ids, refs, descriptions and card digits are never in the file. "Hide payees and notes" (on unless the person
switches it off) leaves a payment its date, category and amount: no payee and no note, and the names a person typed for
accounts, holdings and bills become plain labels (Bank account 1, Gold 1, Bill 1).
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from lightning.assets.catalog import fund_links, fund_sources
from lightning.assets.risk import RISK_LEVELS
from lightning.categories.domain import SYSTEM_CODE
from lightning.core.dates import fmt_date, month_of, parse_date, today
from lightning.core.errors import ValidationError
from lightning.core.money import ZERO, from_e6
from lightning.core.refs import DocType
from lightning.investments import owned
from lightning.investments.report import allocation_plan, results_by_asset
from lightning.planning.domain import FREQUENCY_LABELS
from lightning.reporting.xlsx import Page, Table, report_workbook_bytes
from lightning.workflows.ask_ai_words import PASTE_LINE, file_title, heading, note, request_lines, sheet_name, word

QUESTION_LIMIT = 800
AHEAD_DAYS = 45
CENT = Decimal("0.01")

# What the person can ask about, and the sheets each one holds, in reading order.
EVERYTHING = ("months", "categories", "payments", "income", "limits", "ahead", "holdings", "gains", "trades", "targets",
              "accounts", "balances", "moves")
TOPICS = {
    "spending": ("months", "categories", "payments", "limits", "ahead"),
    "investments": ("holdings", "gains", "trades", "targets"),
    "accounts": ("accounts", "balances", "moves"),
    "everything": EVERYTHING,
    "budget": ("limits", "months", "categories", "payments", "ahead"),
    "payday": ("due", "accounts", "limits", "ahead"),
    "own": EVERYTHING,
}
# The topic each tab's Ask AI button opens on (keys are lightning.ui.sections tab keys).
PAGE_TOPICS = {"summary": "everything", "spending": "spending", "budget": "budget", "plan": "payday", "recurring": "payday",
               "holdings": "investments", "accounts": "accounts"}
_OPENING, _INCOME, _SPENDING, _MOVES, _PRICES, _OTHERS = "opening", "income", "spending", "moves", "prices", "others"


@dataclass
class AskOptions:
    period: object                       # lightning.ui.periods.Period: start_text, end_text
    topic: str = "everything"
    hide: bool = True                    # leave out payees and notes
    question: str = ""
    locale: str = "en"
    say: Callable[[str], str] = str      # Lightning's own names (categories, kinds) in the app's language

    def checked(self) -> AskOptions:
        if self.topic not in TOPICS:
            raise ValidationError("Choose what the file is about.")
        self.question = " ".join(str(self.question or "").split())[:QUESTION_LIMIT]
        if self.topic == "own" and not self.question:
            raise ValidationError("Write your question first.")
        return self


@dataclass
class AskFile:
    data: bytes
    filename: str
    line: str                            # the one line to paste if the AI tool asks what to do with the file


def line_kind(line: dict) -> str:
    """What a ledger line is, in the words the file uses (ask_ai_words.KINDS)."""
    kind, effect, description = line["type"], line["effect"], line["description"] or ""
    if kind == DocType.ADJ.value and line["has_custody_entry"] and effect == "OUTFLOW":
        return "spending"                                      # someone paid it for you, out of money they hold
    if kind == DocType.ADJ.value and description.startswith("Ownership:") or line["category_code"] == "EXP.SYSTEM.CUSTODY":
        return "others"
    if kind in (DocType.TRF.value, DocType.BUY.value, DocType.SEL.value, DocType.OPN.value):
        return {DocType.TRF.value: "move", DocType.BUY.value: "buy", DocType.SEL.value: "sell"}.get(kind, "opening")
    if kind == DocType.VAL.value or effect == "REVALUATION":
        return "price"
    if kind == DocType.IN.value and effect == "OUTFLOW":
        return "refund"
    if kind == DocType.DIV.value or (effect == "INFLOW" and line["income_class"]):
        return "income"
    return "spending" if effect == "OUTFLOW" else "move"


class AskAIService:
    """Build the file. Reads only; never writes, never contacts anything."""

    def __init__(self, container):
        self.c = container

    def build(self, options: AskOptions) -> AskFile:
        options = options.checked()
        book = _Book(self.c, options)
        sheets = [(key, getattr(book, key)()) for key in TOPICS[options.topic]]
        sheets = [(key, sheet) for key, sheet in sheets if sheet.rows]
        start, end, lang = options.period.start_text, options.period.end_text, options.locale
        request = Page(sheet_name("start", lang), request_lines(
            options.topic, lang, start, end, self.c.base_currency, options.question, options.hide, [key for key, _ in sheets],
            stopped_early=parse_date(end) >= today()))
        pages = [request, book.totals([key for key, _ in sheets]), *(sheet for _, sheet in sheets)]
        return AskFile(report_workbook_bytes(pages, rtl=lang == "ar"), file_title(options.topic, lang, start, end) + ".xlsx",
                       PASTE_LINE[lang])


class _Book:
    """The sheets of one file. Each method returns one Table; a figure used twice is read once."""

    def __init__(self, container, options: AskOptions):
        self.c, self.o, self.r = container, options, container.reporting
        self.start, self.end = options.period.start_text, options.period.end_text
        self.lang, self.say, self.hide, self.base = options.locale, options.say, options.hide, container.base_currency
        self.before = fmt_date(parse_date(self.start) - timedelta(days=1))
        self.flow = self.r.cash_flow(self.start, self.end)
        self.net = self.r.net_worth(self.end)
        self._labels: dict[str, dict] = defaultdict(dict)
        self._kept: dict[str, object] = {}

    # -- shared reads -----------------------------------------------------------------------------------------------
    def _once(self, key: str, read):
        if key not in self._kept:
            self._kept[key] = read()
        return self._kept[key]

    def lines(self) -> list[dict]:
        return self._once("lines", lambda: [row | {"what": line_kind(row), "base": from_e6(row["amount_base_e6"])}
                                            for row in self.r.q.ai_analysis_lines(self.start, self.end)])

    def account_lines(self, account_id: int) -> list[dict]:
        """An account's lines, and what it already held: enough to tell money from things that have a price."""
        held = [{"asset_code": "CASH:" if row.class_code.split(".")[0] in ("CASH", "RECEIVABLE") else ""} for row in self.c.position.owned_holdings(self.end)[0]
                if row.account_id == account_id]
        return held + [row for row in self.lines() if row["account_id"] == account_id]

    def spent_lines(self) -> list[dict]:
        return self._once("spent", lambda: sorted(self.r.spending_lines(self.start, self.end),
                                                  key=lambda row: (row["date"], row["transaction_id"])))

    def flows(self) -> list[dict]:
        return self._once("flows", lambda: self.r.monthly_flow_between(self.start, self.end))

    def holdings_now(self) -> list:
        return self._once("holdings", lambda: self.held_on(self.end))

    def held_on(self, day: str) -> list:
        """The investments Lightning counts (a flat or a car is not one of them)."""
        return [row for row in owned.investment_holdings(self.c.position.owned_holdings(day)[0]) if row.quantity > ZERO]

    def payouts_of_holdings(self) -> tuple[Decimal, Decimal]:
        """What holdings paid in the dates, (after tax withheld, before it): the part Investment gain counts, and its
        share of the investment income in Money in. The rest of that income came from no holding (a bank's interest)."""
        after = before = ZERO
        for day, sign in ((self.end, 1), (self.before, -1)):
            for held in self.c.investments.portfolio(day).positions:
                after += sign * held.owned_net_dividends
                before += sign * held.owned_dividends
        return after, before

    def gained(self, start: str, end: str) -> Decimal:
        classes, _ = results_by_asset(self.c.investments, self.c.money_from_others, self.r, start, end)
        return sum(classes.values(), ZERO)

    # -- names ------------------------------------------------------------------------------------------------------
    def _label(self, group: str, key, kind: str) -> str:
        """"Bank account 1": the same thing keeps its label across every sheet."""
        known = self._labels[group]
        if key not in known:
            known[key] = f"{kind} {sum(1 for label in known.values() if label.rsplit(' ', 1)[0] == kind) + 1}"
        return known[key]

    def account(self, account_id: int) -> str:
        account = self.c.accounts.get(account_id)
        return self._label("account", account_id, self.say(account.type_short)) if self.hide else account.name

    def holding(self, asset_id: int) -> str:
        """A listed share or fund stays itself, by its ticker; anything the person named becomes its kind."""
        asset = self.c.assets.get_asset(asset_id)
        if not self.hide:
            return asset.name
        ticker = asset.code.split(":", 1)[-1]
        if asset.market_key or ticker in fund_links() or ticker in fund_sources():
            return ticker
        return self._label("holding", asset_id, self.asset_kind(asset_id))

    def asset_kind(self, asset_id: int) -> str:
        return self._once("classes", lambda: {row.id: self.say(row.name) for row in self.c.assets.list_classes()}).get(
            self.c.assets.get_asset(asset_id).asset_class_id, "")

    def category(self, category_id: int | None) -> tuple[str, str]:
        """(category, the group it sits in); a sub-category is counted in its category."""
        if not category_id:
            return "", ""
        path = self.c.categories.display_name(category_id).split(" › ")
        if self.c.categories.get(category_id).code.startswith(SYSTEM_CODE):    # loan payments: the app's own, in no group
            return self.say(path[-1]), self.say(path[-1])
        return self.say(path[1] if len(path) > 1 else path[0]), self.say(path[0])

    @staticmethod
    def _notes(row: dict) -> str:
        return " · ".join(dict.fromkeys(text for text in (" ".join(str(row.get(key) or "").split()) for key in ("notes", "memo")) if text))

    def table(self, key: str, columns: list[tuple[str, str]], rows: list[tuple], total: tuple | None = None) -> Table:
        """``columns`` are (heading key, format); money is shown whole and kept to the piastre."""
        def kept(row):
            return tuple(value.quantize(CENT) if isinstance(value, Decimal) and kind == "money" else value
                         for value, (_, kind) in zip(row, columns, strict=True))
        return Table(sheet_name(key, self.lang), [heading(name, self.lang, self.base) for name, _ in columns],
                     [kind for _, kind in columns], [kept(row) for row in rows], kept(total) if total and rows else None)

    def _w(self, key: str) -> str:
        return word(key, self.lang)

    # -- spending ---------------------------------------------------------------------------------------------------
    def months(self) -> Table:
        rows = []
        for m in self.flows():
            first = parse_date(m["month"] + "-01")
            whole = m["date_from"] == fmt_date(first) and m["date_to"] == fmt_date(
                first.replace(day=monthrange(first.year, first.month)[1]))
            rows.append((m["month"], self._w("yes") if whole else note("part_month", self.lang, m["date_from"], m["date_to"]),
                         m["inflows"], m["spent"], m["inflows"] - m["spent"], self.r.net_worth(m["date_to"]).total))
        return self.table("months", [("month", "text"), ("whole", "text"), ("in", "money"), ("spent", "money"),
                                     ("kept", "money"), ("net_end", "money")], rows,
                          (self._w("total"), None, self.flow.inflows, self.flow.spent, self.flow.inflows - self.flow.spent, None))

    def categories(self) -> Table:
        months = [m["month"] for m in self.flows()]
        spent: dict[tuple, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
        for row in self.spent_lines():
            spent[self.category(row["category_id"])][row["date"][:7]] += row["value"]
        order = sorted(spent, key=lambda key: -sum(spent[key].values(), ZERO))
        whole = self.flow.spent
        rows = [(*key, *(spent[key][m] for m in months), sum(spent[key].values(), ZERO),
                 sum(spent[key].values(), ZERO) / whole if whole > ZERO else None) for key in order]
        columns = [("category", "text"), ("group", "text"), *((f"={m}", "money") for m in months), ("spent", "money"), ("share", "percent")]
        return self.table("categories", columns, rows,
                          (self._w("total"), None, *(sum((spent[key][m] for key in order), ZERO) for m in months), whole,
                           Decimal(1) if whole > ZERO else None))

    def payments(self) -> Table:
        linked, regular = self.c.schedules.view().bill_payments()
        notes = {} if self.hide else self._once("notes", lambda: {(row["transaction_id"], row["line_no"]): self._notes(row) for row in self.lines()})
        rows = []
        for row in self.spent_lines():
            bill = row["transaction_id"] in linked or (row["counterparty_id"], row["category_id"]) in regular
            category, group = self.category(row["category_id"])
            kept = (parse_date(row["date"]), row["date"][:7], category, group, self._w("bill" if bill else "everyday"), row["value"])
            rows.append(kept if self.hide else (*kept, row["counterparty"] or "", self.account(row["account_id"]),
                                                notes.get((row["transaction_id"], row["line_no"]), "")))
        columns = [("date", "date"), ("month", "text"), ("category", "text"), ("group", "text"), ("bill", "text"), ("spent", "money")]
        return self.table("payments", columns if self.hide else [*columns, ("payee", "text"), ("account", "text"), ("note", "text")], rows)

    def income(self) -> Table:
        rows = []
        for row in self.lines():
            if row["what"] == "income":
                category, group = self.category(row["category_id"])
                kept = (parse_date(row["date"]), row["date"][:7], category, group, row["base"])
                rows.append(kept if self.hide else (*kept, row["counterparty"] or "", self.account(row["account_id"]), self._notes(row)))
        columns = [("date", "date"), ("month", "text"), ("category", "text"), ("group", "text"), ("in", "money")]
        return self.table("income", columns if self.hide else [*columns, ("payer", "text"), ("account", "text"), ("note", "text")], rows)

    # -- the plan ---------------------------------------------------------------------------------------------------
    def limits(self) -> Table:
        month, schedule = month_of(parse_date(self.end)), self.c.schedules.view()
        columns = [("category", "text"), ("limit", "money"), ("spent_so_far", "money"), ("left", "money")]
        if not self.c.budgets.has_plan(month, schedule=schedule):
            return self.table("limits", columns, [])
        view = self.c.budgets.month_view(month, schedule=schedule)
        rows = [(self.say(line.name), line.available, line.planned_actual, line.remaining)
                for section in view.sections for line in section.lines if line.depth == 2 and line.budget is not None]
        return self.table("limits", columns, rows)

    def _planned(self, item) -> str:
        return self._label("planned", item.id, self.say(item.kind_label)) if self.hide else item.name

    def ahead(self) -> Table:
        """What repeats, whatever the dates of the file."""
        items = sorted(self.c.planning.items(active_only=True), key=lambda item: (item.is_income, -item.amount))
        return self.table("ahead", [("name", "text"), ("kind", "text"), ("category", "text"), ("each", "exact"), ("currency", "text"),
                                    ("often", "text"), ("every", "whole"), ("first", "date"), ("last", "date"), ("count", "whole")],
                          [(self._planned(item), self.say(item.kind_label), self.category(item.category_id)[0], item.amount,
                            self.c.accounts.get(item.account_id).currency if item.account_id else self.base, self.say(FREQUENCY_LABELS[item.frequency]), item.interval_count,
                            parse_date(item.start_date), parse_date(item.end_date) if item.end_date else None, item.payment_count)
                           for item in items])

    def due(self) -> Table:
        """Every payment still to make or receive from now to 45 days on, late ones first."""
        horizon, found = fmt_date(today() + timedelta(days=AHEAD_DAYS)), []
        for payment in self.c.planning.all_payments(horizon, today()):
            if payment.outstanding:
                item, value = payment.item, self.c.planning.payment_value(payment, today())
                found.append((parse_date(payment.due_date), self._planned(item), self.say(item.kind_label), self.category(item.category_id)[0],
                              None if item.is_income else value, value if item.is_income else None,
                              self._w("late") if payment.due_date < fmt_date(today()) else ""))
        return self.table("due", [("date", "date"), ("name", "text"), ("kind", "text"), ("category", "text"), ("to_pay", "money"),
                                  ("to_receive", "money"), ("state", "text")], sorted(found, key=lambda row: (row[0], row[1])))

    # -- investments ------------------------------------------------------------------------------------------------
    def holdings(self) -> Table:
        positions = {(p.account_id, p.asset_id): p for p in self.c.investments.portfolio(self.end).positions}
        preferences = self.c.assets.all_investment_preferences()
        rows, held = [], sorted(self.holdings_now(), key=lambda row: -(row.value or ZERO))
        whole = sum((row.value or ZERO for row in held), ZERO)
        for row in held:
            p = positions.get((row.account_id, row.asset_id))
            asset = self.c.assets.get_asset(row.asset_id)
            if p is None:                     # cash inside a deposit or a gam'eya: worth what it is, with no units to price
                rows.append((self.account(row.account_id), self.say(self.c.accounts.get(row.account_id).type_short),
                             self.say(owned.risk_level(preferences, row.asset_id, row.class_code)), self.account(row.account_id), None, None,
                             row.value, row.value / whole if row.value is not None and whole else None, *(None,) * 5, asset.currency,
                             None, None, None, ""))
                continue
            result = p.owned_result(row.quantity, row.value, p.owned_cost_basis)
            remark = "no_price" if row.value is None else "at_cost" if p.price_source == "COST" else ""
            rows.append((self.holding(row.asset_id), self.asset_kind(row.asset_id), self.say(owned.risk_level(preferences, row.asset_id, row.class_code)),
                         self.account(row.account_id), row.quantity, p.owned_cost_basis, row.value,
                         row.value / whole if row.value is not None and whole else None,
                         None if row.value is None else row.value - p.owned_cost_basis, p.owned_realized or ZERO, p.owned_net_dividends,
                         result["gain"], result["gain"] / p.owned_invested if result["gain"] is not None and p.owned_invested else None,
                         asset.currency, p.price, parse_date(p.price_date) if p.price_date else None,
                         parse_date(min(lot.opened for lot in p.lots)) if p.lots else None, self._w(remark) if remark else ""))
        add = [sum((row[i] or ZERO for row in rows), ZERO) for i in range(5, 12)]
        return self.table("holdings", [("holding", "text"), ("kind", "text"), ("risk", "text"), ("account", "text"), ("units", "exact"),
                                       ("paid", "money"), ("worth", "money"), ("share", "percent"), ("price_gain", "money"),
                                       ("sale_gain", "money"), ("payouts", "money"), ("gain", "money"), ("gain_share", "percent"),
                                       ("currency", "text"), ("price", "exact"), ("price_date", "date"), ("since", "date"), ("note", "text")],
                          rows, (self._w("total"), None, None, None, None, add[0], add[1], Decimal(1) if whole else None, *add[3:7],
                                 None, None, None, None, None, None))

    def gains(self) -> Table:
        """Each month's money in, gain and worth: the same result Lightning shows for those dates."""
        columns = [("month", "text"), ("put_in", "money"), ("month_gain", "money"), ("worth_end", "money")]
        if not self.has_investments():
            return self.table("gains", columns, [])
        put: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for row in self.lines():
            if row["what"] in ("buy", "sell") and row["asset_code"].startswith("CASH:"):
                put[row["date"][:7]] -= row["base"]
        rows = []
        for m in self.flows():
            opened = fmt_date(parse_date(m["date_from"]) - timedelta(days=1))
            worth = sum((row.value or ZERO for row in self.held_on(m["date_to"])), ZERO)
            rows.append((m["month"], put[m["month"]], self.gained(opened, m["date_to"]), worth))
        return self.table("gains", columns, rows, (self._w("total"), sum(put.values(), ZERO), sum((row[2] for row in rows), ZERO), None))

    def has_investments(self) -> bool:
        return bool(self.holdings_now()) or any(row["what"] in ("buy", "sell") for row in self.lines())

    def trades(self) -> Table:
        actions = {"buy": "buy", "sell": "sell", "opening": "owned_before"}
        rows = []
        for row in self.lines():
            cash = row["asset_code"].startswith("CASH:")
            payout = row["what"] == "income" and row["type"] == DocType.DIV.value
            if (row["what"] in actions and not cash) or payout:
                rows.append((parse_date(row["date"]), self._w("payout" if payout else actions[row["what"]]),
                             self.category(row["category_id"])[0] if cash else self.holding(row["asset_id"]),
                             None if cash else abs(from_e6(row["quantity_e6"])), abs(row["base"]), row["currency"],
                             abs(from_e6(row["amount_e6"])), self.account(row["account_id"])))
        return self.table("trades", [("date", "date"), ("action", "text"), ("holding", "text"), ("units", "exact"), ("amount", "money"),
                                     ("currency", "text"), ("own_amount", "exact"), ("account", "text")], rows)

    def targets(self) -> Table:
        columns = [("risk", "text"), ("worth", "money"), ("share_now", "percent"), ("share_target", "percent"), ("to_move", "money")]
        weights = self.c.investments.target_weights()
        if not weights:
            return self.table("targets", columns, [])
        preferences = self.c.assets.all_investment_preferences()
        rows = self.held_on(fmt_date(today()))
        values = owned.values_by_bucket(rows, lambda row: owned.risk_level(preferences, row.asset_id, row.class_code))
        return self.table("targets", columns, [
            (self.say(row["name"]), row["value"], row["current"] / 100, None if row["target"] is None else row["target"] / 100, row["adjust"])
            for row in allocation_plan(dict(values), weights, list(RISK_LEVELS))["rows"]])

    # -- accounts ---------------------------------------------------------------------------------------------------
    def _shown_accounts(self) -> list:
        """Accounts that hold something of yours now or moved in the dates, the largest first."""
        moved = {row["account_id"] for row in self.lines()}
        return [(account, value) for account, value in sorted(self.net.by_account, key=lambda pair: -pair[1])
                if value or account.id in moved]

    def value_on(self, account_id: int, day: str) -> Decimal:
        return self._once(f"value {account_id} {day}", lambda: self.r.owned_account_value(account_id, day))

    def price_moves(self) -> list[dict]:
        """The price and rate changes the ledger has not recorded yet, one row an account and month, so the movements add
        up to every month's balance. Lightning records a month's change once that month is over and every holding has a
        price near its end; until then the balance is already worked out at the newest price and nothing posted says so.
        Only an account with a price or a rate gets one: for plain money a difference is a fault, shown as Not explained."""
        def read():
            moved: dict[tuple, Decimal] = defaultdict(lambda: ZERO)
            for row in self.lines():
                moved[row["account_id"], row["date"][:7]] += row["base"]
            found = []
            for account, _ in self._shown_accounts():
                if account.currency == self.base and all(row["asset_code"].startswith("CASH:") for row in self.account_lines(account.id)):
                    continue
                opened = self.value_on(account.id, self.before)
                for m in self.flows():
                    closed = self.value_on(account.id, m["date_to"])
                    change = closed - opened - moved[account.id, m["month"]]
                    if change.quantize(CENT):
                        found.append({"date": m["date_to"], "account_id": account.id, "currency": account.currency, "base": change})
                    opened = closed
            return found
        return self._once("price moves", read)

    def accounts(self) -> Table:
        """Start, everything that moved it, end. "Not explained" is zero unless something is wrong, and the file says so.
        Only money in the base currency can be proved this way: anything with a price or a rate moves with it."""
        group = {"opening": _OPENING, "income": _INCOME, "spending": _SPENDING, "refund": _SPENDING, "move": _MOVES, "buy": _MOVES,
                 "sell": _MOVES, "price": _PRICES, "others": _OTHERS}
        moved: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
        for row in self.lines():
            moved[row["account_id"]][group[row["what"]]] += row["base"]
        for row in self.price_moves():
            moved[row["account_id"]][_PRICES] += row["base"]
        rows = []
        for account, value in self._shown_accounts():
            first, last = (self.value_on(account.id, day) for day in (self.before, self.end))
            parts = [moved[account.id][key] for key in (_OPENING, _INCOME, _SPENDING, _MOVES, _PRICES, _OTHERS)]
            rows.append((self.account(account.id), self.say(account.type_short), account.currency, first, *parts, last,
                         last - first - sum(parts, ZERO), value - last))
        return self.table("accounts", [("account", "text"), ("kind", "text"), ("currency", "text"), ("start", "money"), ("already", "money"),
                                       ("in", "money"), ("out", "money"), ("moves", "money"), ("price_change", "money"),
                                       ("others_moved", "money"), ("end", "money"), ("unexplained", "money"), ("not_mine", "money")], rows,
                          (self._w("total"), None, None, *(sum((row[i] for row in rows), ZERO) for i in range(3, 13))))

    def balances(self) -> Table:
        months, shown = self.flows(), [account for account, _ in self._shown_accounts()]
        rows = [(self.account(account.id), *(self.value_on(account.id, m["date_to"]) for m in months)) for account in shown]
        return self.table("balances", [("account", "text"), *((f"={m['month']}", "money") for m in months)], rows,
                          (self._w("total"), *(sum((row[i] for row in rows), ZERO) for i in range(1, len(months) + 1))))

    def moves(self) -> Table:
        rows = []
        for row in self.lines():
            cash, named = row["asset_code"].startswith("CASH:"), row["what"] in ("income", "spending", "refund")
            kept = (parse_date(row["date"]), row["date"][:7], self._w("kind_" + row["what"]), self.category(row["category_id"])[0] if named else "",
                    self.account(row["account_id"]), row["base"], row["currency"], from_e6(row["amount_e6"]),
                    "" if cash else self.holding(row["asset_id"]))
            rows.append(kept if self.hide else (*kept, row["counterparty"] or "", self._notes(row)))
        for row in self.price_moves():
            kept = (parse_date(row["date"]), row["date"][:7], self._w("kind_price"), "", self.account(row["account_id"]), row["base"],
                    row["currency"], row["base"] if row["currency"] == self.base else None, "")
            rows.append(kept if self.hide else (*kept, "", note("price_move", self.lang)))
        rows.sort(key=lambda row: row[0])
        columns = [("date", "date"), ("month", "text"), ("kind", "text"), ("category", "text"), ("account", "text"), ("amount", "money"),
                   ("currency", "text"), ("own_amount", "exact"), ("holding", "text")]
        return self.table("moves", columns if self.hide else [*columns, ("payee", "text"), ("note", "text")], rows)

    # -- what the rows must add up to -------------------------------------------------------------------------------
    def totals(self, shown: list[str]) -> Table:
        flow, base, rows = self.flow, self.base, []

        def add(key: str, value: Decimal | None, unit: str = base):
            if value is not None:
                rows.append((self._w("t_" + key), value, unit, note("t_" + key, self.lang)))
        if "months" in shown or "accounts" in shown:
            add("in", flow.inflows)
            add("spent", flow.spent)
            add("kept", flow.inflows - flow.spent)
        if "due" in shown or self.o.topic == "payday":
            now = self.c.forecaster.forecast(today(), match_payments=False)
            add("safe", now.safe_to_spend)
            add("free", now.free_cash)
            add("due", now.due_before_payday)
            if now.next_income_date:
                rows.append((self._w("t_payday"), parse_date(now.next_income_date), "", note("t_payday", self.lang)))
                add("by_payday", now.expected_by_payday)
        if "holdings" in shown or "gains" in shown:
            held = self.holdings_now()
            add("worth", sum((row.value or ZERO for row in held), ZERO))
            add("gain", self.gained(self.before, self.end))
            after_tax, before_tax = self.payouts_of_holdings()
            add("payouts", after_tax)
            add("other_returns", flow.investment_inflows - before_tax)
        if "accounts" in shown or "months" in shown:
            add("own", self.net.what_you_own)
            add("gameya", self.net.gameya_owed or None)
            add("people", self.net.you_owe_people or None)
            add("net", self.net.total)
        table = self.table("totals", [("figure", "text"), ("value", "money"), ("unit", "text"), ("meaning", "text")],
                           [row for row in rows if isinstance(row[1], Decimal)])
        table.rows += [(name, fmt_date(value), unit, text) for name, value, unit, text in rows if isinstance(value, date)]
        return table
