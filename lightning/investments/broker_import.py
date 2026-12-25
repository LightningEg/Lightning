"""Broker statements (NF-5G5, owner 2026-11-04: Interactive Brokers first): read an IBKR Activity Statement CSV,
show what it will record, post it into the broker's currency pockets, and check its open positions against the
ledger.

An Activity Statement is one CSV of sections. Each line starts with the section's name and a kind: "Header" gives
the columns for the "Data" lines after it (a section may change its columns, so the latest header is used), and
"Total" or "SubTotal" lines are skipped. The sections read here:

    Statement             the period, whose last day dates the positions check
    Trades                shares and ETFs (bought: positive quantity), and currency conversions (Asset Category Forex,
                          Symbol EUR.USD: euros bought with dollars)
    Dividends             the gross dividend; Withholding Tax, the tax taken from it (negative)
    Interest, Fees        interest on cash, and the broker's own charges
    Deposits & Withdrawals money moved in or out: recorded from your bank's side, so listed, not posted
    Financial Instrument Information   each symbol's name, listing exchange and type
    Open Positions        the units held at the end, checked against the ledger

Each row becomes one ledger event in the pocket of its currency (made on demand). Every posted event carries
"IBKR <reference>" in its notes, the reference being a hash of the row, so importing the same statement, or one
that overlaps it, records nothing twice. A row that cannot be posted (no exchange rate for its day, for example)
is reported and the rest are posted; importing again after fixing it posts only what is missing. On a synchronized
profile every row is an ordinary journal command (investments.buy_total, transactions.record_conversion, ...),
confirmed at once on the home device, which is the only device that runs an import.
"""
from __future__ import annotations

import csv
import hashlib
import io
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from lightning.accounts.domain import AccountType
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import ZERO

# IBKR's listing exchange -> ISO 10383 MIC (the exchanges Lightning prices; anything else keeps no MIC).
EXCHANGES = {"NASDAQ": "XNAS", "NYSE": "XNYS", "ARCA": "ARCX", "AMEX": "XASE", "BATS": "BATS", "LSE": "XLON",
             "LSEETF": "XLON", "IBIS": "XETR", "IBIS2": "XETR", "FWB": "XETR", "SBF": "XPAR", "AEB": "XAMS",
             "ENEXT.BE": "XBRU", "BVL": "XLIS", "BM": "XMAD", "BVME": "XMIL", "BVME.ETF": "XMIL", "EBS": "XSWX",
             "SFB": "XSTO", "CPH": "XCSE", "HEX": "XHEL", "TADAWUL": "XSAU", "DFM": "XDFM", "ADX": "XADS",
             "QE": "DSMQ", "KSE": "XKUW"}
MARK = "IBKR"
NUMBER_FIELDS = ("Quantity", "Proceeds", "Amount")


def _number(text) -> Decimal:
    try:
        return Decimal(str(text or "0").replace(",", "").strip() or "0")
    except InvalidOperation:
        raise ValidationError(f"“{text}” is not a number in the statement.", "file") from None


def _day(text: str) -> str:
    """'2026-09-03, 10:15:02', '2026-09-03' or '20260903' -> '2026-09-03'."""
    text = str(text or "").split(",")[0].strip()
    for pattern in ("%Y-%m-%d", "%Y%m%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValidationError(f"“{text}” is not a date in the statement.", "file")


@dataclass
class Event:
    kind: str                 # buy, sell, convert, dividend, interest, fee, deposit, withdrawal
    date: str
    currency: str
    amount: Decimal           # cash, in `currency`: paid for a buy, received for a sale, the gross dividend
    symbol: str = ""
    quantity: Decimal = ZERO  # units; for a conversion, the amount of `to_currency` bought (negative: sold)
    fee: Decimal = ZERO       # commission, in `fee_currency`
    fee_currency: str = ""
    tax: Decimal = ZERO       # dividend tax withheld
    to_currency: str = ""     # a conversion's other currency
    text: str = ""
    reference: str = ""
    legacy_reference: str = ""

    @property
    def note(self) -> str:
        note = f"{MARK} {self.reference}"
        return f"{note} [row {self.legacy_reference}]" if self.legacy_reference else note


@dataclass
class Instrument:
    symbol: str
    name: str
    mic: str
    fund: bool


@dataclass
class Statement:
    events: list[Event] = field(default_factory=list)
    instruments: dict[str, Instrument] = field(default_factory=dict)
    positions: dict[tuple[str, str], Decimal] = field(default_factory=dict)   # (symbol, currency) -> units
    period_end: str = ""
    positions_present: bool = False
    positions_partial: bool = False
    cash: dict[str, Decimal] = field(default_factory=dict)


def _reference(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def read_ibkr(data: bytes) -> Statement:
    """An IBKR Activity Statement CSV as events, instruments and positions (see the module's notes)."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationError("The statement is not a UTF-8 CSV file. Download it again as CSV.", "file") from None
    headers: dict[str, list[str]] = {}
    statement = Statement()
    taxes: dict[tuple[str, str, str], Decimal] = {}
    seen = False
    lots = set()
    try:
        lines = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error:
        raise ValidationError("The statement is not a UTF-8 CSV file. Download it again as CSV.", "file") from None
    for line in lines:
        if len(line) < 3:
            continue
        section, kind, values = line[0].strip(), line[1].strip(), line[2:]
        if kind == "Header":
            if section == "Open Positions":
                statement.positions_present = True
                if not {"Asset Category", "Currency", "Symbol", "Quantity"}.issubset(v.strip() for v in values):
                    statement.positions_partial = True
            headers[section] = [v.strip() for v in values]
            continue
        if kind != "Data" or section not in headers:
            continue
        seen = True
        row = dict(zip(headers[section], (v.strip() for v in values)))
        if section == "Statement" and row.get("Field Name") == "Period":
            end = (row.get("Field Value") or "").split(" - ")[-1].strip()
            try:
                statement.period_end = datetime.strptime(end, "%B %d, %Y").date().isoformat()
            except ValueError:
                pass
        elif section == "Financial Instrument Information":
            symbol = row.get("Symbol", "")
            if symbol:
                statement.instruments[symbol] = Instrument(
                    symbol, row.get("Description") or symbol, EXCHANGES.get((row.get("Listing Exch") or "").upper(), ""),
                    row.get("Asset Category") == "Stocks" and (row.get("Type") or "").upper() == "ETF")
        elif section == "Cash Report" and row.get("Currency Summary") == "Ending Cash":
            currency = row.get("Currency", "")
            if len(currency) == 3 and row.get("Total"):
                statement.cash[currency] = _number(row["Total"])
        elif section == "Trades":
            _trade(statement, row)
        elif section in ("Dividends", "Withholding Tax", "Interest", "Fees", "Deposits & Withdrawals"):
            currency = row.get("Currency", "")
            if not currency or currency.startswith("Total"):
                continue
            day = _day(row.get("Date") or row.get("Settle Date"))
            amount, description = _number(row.get("Amount")), row.get("Description", "")
            symbol = description.split("(")[0].strip() if section in ("Dividends", "Withholding Tax") else ""
            if section == "Withholding Tax":
                taxes[(day, symbol, currency)] = taxes.get((day, symbol, currency), ZERO) - amount
                continue
            if section == "Dividends":
                kind_ = "dividend"
            elif section == "Interest":
                kind_ = "interest" if amount > 0 else "fee"
            elif section == "Fees":
                kind_ = "fee" if amount < 0 else "interest"
            else:
                kind_ = "deposit" if amount > 0 else "withdrawal"
            statement.events.append(Event(kind_, day, currency, abs(amount), symbol=symbol, text=description,
                                          reference=_reference(section, day, currency, description, amount)))
        elif section == "Open Positions" and row.get("DataDiscriminator", "") in ("Summary", ""):
            if row.get("Asset Category") in ("Stocks", "Funds") and row.get("Symbol"):
                key = (row["Symbol"], row.get("Currency", ""))
                if row.get("Quantity") and row.get("Currency"):
                    statement.positions[key] = statement.positions.get(key, ZERO) + _number(row["Quantity"])
                else:
                    statement.positions_partial = True
            elif row.get("Symbol"):
                statement.positions_partial = True
        elif section == "Open Positions" and row.get("Symbol"):
            if row.get("DataDiscriminator") == "Lot":
                lots.add((row["Symbol"], row.get("Currency", "")))
            else:
                statement.positions_partial = True
    if lots.difference(statement.positions):
        statement.positions_partial = True
    if not seen:
        raise ValidationError("This is not an Interactive Brokers activity statement: it has no Header and Data lines.",
                              "file")
    dividends = Counter((e.date, e.symbol, e.currency) for e in statement.events if e.kind == "dividend")
    repeats = Counter()
    for event in statement.events:
        # The earliest importer used the row hash alone. Keep it for the first fill, and count
        # identical fills in a statement when IBKR did not supply an execution ID.
        fallback = event.legacy_reference or event.reference
        repeats[fallback] += 1
        if repeats[fallback] > 1:
            occurrence = _reference(fallback, repeats[fallback])
            if event.legacy_reference:
                event.legacy_reference = occurrence
            else:
                event.reference = occurrence
        if event.kind == "dividend" and dividends[event.date, event.symbol, event.currency] == 1:
            event.tax = taxes.pop((event.date, event.symbol, event.currency), ZERO)
    for (day, symbol, currency), amount in taxes.items():
        statement.events.append(Event("withholding", day, currency, amount, symbol=symbol))
    statement.events.sort(key=lambda e: (e.date, ["deposit", "convert", "buy", "sell", "dividend", "interest", "fee",
                                                  "withdrawal", "withholding"].index(e.kind)))
    return statement


def _trade(statement: Statement, row: dict) -> None:
    if row.get("DataDiscriminator") not in ("Order", "Trade", None):
        return
    category, symbol, currency = row.get("Asset Category", ""), row.get("Symbol", ""), row.get("Currency", "")
    quantity, proceeds = _number(row.get("Quantity")), _number(row.get("Proceeds"))
    fee_column = next((k for k in row if k.startswith("Comm")), "")
    fee = abs(_number(row.get(fee_column)))
    fee_currency = fee_column.rsplit(" ", 1)[-1] if fee_column.startswith("Comm in ") else currency
    day = _day(row.get("Date/Time"))
    reference = _reference("Trades", category, symbol, row.get("Date/Time"), quantity, proceeds)
    legacy_reference = reference
    execution = row.get("Exec ID") or row.get("Trade ID") or row.get("Transaction ID")
    if execution:
        reference = _reference("Trades", category, execution)
    if category == "Forex":
        bought, _, paid_in = symbol.partition(".")
        statement.events.append(Event("convert", day, paid_in or currency, -proceeds, quantity=quantity, fee=fee,
                                      fee_currency=fee_currency, to_currency=bought, text=symbol, reference=reference,
                                      legacy_reference=legacy_reference if execution else ""))
    elif category in ("Stocks", "Funds") and quantity:
        kind = "buy" if quantity > 0 else "sell"
        statement.events.append(Event(kind, day, currency, abs(proceeds), symbol=symbol, quantity=abs(quantity), fee=fee,
                                      fee_currency=fee_currency, reference=reference,
                                      legacy_reference=legacy_reference if execution else ""))


@dataclass
class Row:
    event: Event
    status: str               # new, imported, listed (deposits), problem
    message: str = ""


@dataclass
class Preview:
    rows: list[Row]
    currencies: list[str]
    new_instruments: list[str]

    def count(self, status: str) -> int:
        return sum(1 for r in self.rows if r.status == status)


class BrokerImport:
    """Posts a read statement into one broker account (and its pockets) through the investment services."""

    def __init__(self, c):
        self.c = c

    def _broker(self, account_id: int):
        account = self.c.accounts.get(account_id)
        if account.account_type != AccountType.BROKERAGE:
            raise ValidationError("Import a broker statement into a brokerage account.", "account")
        return self.c.accounts.broker_of(account)

    def _legs(self, broker, event):
        """A foreign commission is a separate expense, including on older partial imports."""
        reference = f"{MARK} {event.reference}"
        legacy = f"{MARK} {event.legacy_reference}" if event.legacy_reference else reference
        # A later export can omit execution IDs. Keep the fallback on the main and fee
        # postings, but never merge two different known execution IDs.
        pattern = reference + " [row %]" if event.legacy_reference else f"{MARK} % [row {event.reference}]"
        rows = self.c.db.all(
            "SELECT DISTINCT t.type FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
            "JOIN accounts a ON a.id=le.account_id WHERE t.status<>'VOID' AND (t.notes IN (?,?) OR t.notes LIKE ?) "
            "AND (a.id=? OR a.parent_id=?)", (reference, legacy, pattern, broker.id, broker.id))
        types = {row["type"] for row in rows}
        paying = event.to_currency if event.kind == "convert" and event.quantity < 0 else event.currency
        separate_fee = event.kind in ("buy", "sell", "convert") and event.fee and event.fee_currency not in ("", paying)
        if separate_fee:
            return bool(types - {"OUT"}), "OUT" in types
        return bool(types), True

    def _asset(self, statement: Statement, symbol: str, currency: str, create: bool):
        info = statement.instruments.get(symbol) or Instrument(symbol, symbol, "", False)
        ticker = symbol.replace(" ", ".").upper()
        for asset in self.c.assets.investments():
            code = asset.code.split(":", 1)[-1]
            if code in (ticker, f"{ticker}-{info.mic}") and asset.currency == currency and (
                    not info.mic or not asset.mic or asset.mic == info.mic):
                return asset
        if not create:
            return None
        return self.c.assets.create_investment(info.name, "FUND.EQUITY" if info.fund else "STOCK", ticker,
                                               mic=info.mic, currency=currency)

    def _withholding(self, broker, statement, event):
        """Only an unambiguous imported gross dividend can absorb a later statement's tax."""
        asset = self._asset(statement, event.symbol, event.currency, False)
        pocket = self.c.accounts.pocket_for(broker, event.currency)
        if asset and pocket:
            rows = self.c.db.all(
                "SELECT DISTINCT t.id,t.notes FROM transactions t JOIN investment_dividend_assets x ON x.transaction_id=t.id "
                "JOIN ledger_entries le ON le.transaction_id=t.id WHERE t.type='DIV' AND t.status='POSTED' "
                "AND t.date=? AND x.asset_id=? AND le.account_id=? AND t.notes LIKE 'IBKR %'",
                (event.date, asset.id, pocket.id))
            if event.kind == "dividend":
                rows = [r for r in rows if r["notes"] == event.note]
            if len(rows) == 1:
                txn_id = rows[0]["id"]
                values = self.c.investments.values_of(txn_id)
                tax = event.amount if event.kind == "withholding" else event.tax
                if tax == values["tax"]:
                    return "imported", txn_id, values
                if values["tax"] == ZERO and ZERO < tax <= values["amount"]:
                    return "new", txn_id, dict(values, tax=tax)
        return "problem", None, {}

    def preview(self, account_id: int, statement: Statement) -> Preview:
        broker = self._broker(account_id)
        rows, new = [], []
        for event in statement.events:
            if event.kind in ("deposit", "withdrawal"):
                rows.append(Row(event, "listed", "Record it from your bank's side, as a transfer to this broker."))
            elif event.kind == "withholding" or (event.kind == "dividend" and event.tax and all(self._legs(broker, event))):
                status, _, _ = self._withholding(broker, statement, event)
                rows.append(Row(event, status, "Check this withholding against the adjoining statement. Import this file again after recording the matching dividend."
                                if status == "problem" else ""))
            elif all(self._legs(broker, event)):
                rows.append(Row(event, "imported"))
            else:
                if event.symbol and self._asset(statement, event.symbol, event.currency, False) is None \
                        and event.symbol not in new:
                    new.append(event.symbol)
                rows.append(Row(event, "new"))
        currencies = sorted({currency for e in statement.events for currency in (e.currency, e.to_currency, e.fee_currency)
                             if currency})
        return Preview(rows, currencies, new)

    def post(self, account_id: int, statement: Statement) -> Preview:
        """Record every new row; returns the rows with what happened to each. On a synchronized profile each row is
        its own command, confirmed at once on the home, so the import runs there only."""
        broker = self._broker(account_id)
        if getattr(self.c, "is_journal", False) and not self.c.history_is_home:
            raise ValidationError("Import broker statements on your home device; it records them for every device.",
                                  "file")
        done = []
        for row in self.preview(account_id, statement).rows:
            if row.status != "new":
                done.append(row)
                continue
            try:
                with self.c.db.transaction():
                    main, fee = self._legs(broker, row.event)
                    if row.event.kind == "withholding" or (row.event.kind == "dividend" and row.event.tax and main):
                        status, txn_id, values = self._withholding(broker, statement, row.event)
                        if status == "new":
                            self.c.investments.set_dividend_tax(txn_id, values["tax"])
                        done.append(Row(row.event, "posted" if status == "new" else status))
                        continue
                    if not main:
                        self._post(broker, statement, row.event)
                    if not fee:
                        e = row.event
                        self.c.investments.broker_fee(e.date, self._pocket(broker, e.fee_currency).id, e.fee, notes=e.note)
                done.append(Row(row.event, "imported" if main and fee else "posted"))
            except LightningError as exc:
                done.append(Row(row.event, "problem", exc.message))
        return Preview(done, [], [])

    def _pocket(self, broker, currency: str):
        """The broker's pocket in `currency`, added through accounts.add_pocket (a journal command) when missing."""
        return self.c.accounts.pocket_for(broker, currency) or self.c.accounts.add_pocket(broker.id, currency)

    def _post(self, broker, statement: Statement, e: Event) -> None:
        inv, note = self.c.investments, e.note
        if e.kind == "convert":
            paying, bought = self._pocket(broker, e.currency), self._pocket(broker, e.to_currency)
            if e.quantity > 0:   # bought `to_currency` with `currency`
                sent, received, src, dst = e.amount, e.quantity, paying, bought
            else:
                sent, received, src, dst = -e.quantity, -e.amount, bought, paying
            fee_here = e.fee if e.fee and e.fee_currency == src.currency else None
            self.c.transactions.record_conversion(e.date, src.id, dst.id, sent, received, fee=fee_here,
                                                  description=f"Converted {e.text}", notes=note)
            return
        pocket = self._pocket(broker, e.currency)
        if e.kind in ("buy", "sell"):
            asset = self._asset(statement, e.symbol, e.currency, True)
            fee_here = e.fee if e.fee_currency in ("", e.currency) else ZERO
            if e.kind == "buy":
                inv.buy_total(e.date, pocket.id, asset.id, e.quantity, e.amount + fee_here, fees=fee_here,
                              fees_included=True, notes=note)
            else:
                inv.sell_total(e.date, pocket.id, asset.id, e.quantity, e.amount - fee_here, fees=fee_here,
                               fees_included=True, notes=note)
        elif e.kind == "dividend":
            asset = self._asset(statement, e.symbol, e.currency, False)
            if asset is None:
                raise ValidationError(f"No holding of {e.symbol} to pay this dividend.", "asset")
            inv.dividend(e.date, pocket.id, asset.id, e.amount, notes=note, tax=e.tax)
        elif e.kind == "interest":
            inv.broker_interest(e.date, pocket.id, e.amount, notes=note)
        elif e.kind == "fee":
            inv.broker_fee(e.date, pocket.id, e.amount, notes=note)

    def check_positions(self, account_id: int, statement: Statement) -> list[dict]:
        """Each open position against the units the ledger holds in that currency's pocket on the statement's last
        day: [{symbol, currency, statement, ledger, matches}]."""
        broker = self._broker(account_id)
        day = statement.period_end
        out = []
        if not statement.positions_present or not day:
            return out
        checked = set()
        for (symbol, currency), units in sorted(statement.positions.items()):
            pocket = self.c.accounts.pocket_for(broker, currency)
            asset = self._asset(statement, symbol, currency, False)
            held = self.c.investments.holding(pocket.id, asset.id, day) if pocket and asset else ZERO
            if pocket and asset:
                checked.add((pocket.id, asset.id))
            out.append(dict(symbol=symbol, currency=currency, statement=units, ledger=held, matches=held == units))
        if statement.positions_partial:
            return out
        for pocket in [broker, *self.c.accounts.pockets(broker.id)]:
            for holding in self.c.investments.portfolio(day, pocket.id).open:
                if (pocket.id, holding.asset_id) not in checked:
                    out.append(dict(symbol=holding.asset_code, currency=pocket.currency, statement=ZERO,
                                    ledger=holding.quantity, matches=False))
        return out

    def check_cash(self, account_id, statement):
        broker = self._broker(account_id)
        if not statement.period_end:
            return []
        balances = dict(statement.cash)
        if balances:
            for pocket in [broker, *self.c.accounts.pockets(broker.id)]:
                balances.setdefault(pocket.currency, ZERO)
        rows = []
        for currency, amount in sorted(balances.items()):
            pocket = self.c.accounts.pocket_for(broker, currency)
            ledger = self.c.reporting.account_balance(pocket.id, statement.period_end) if pocket else ZERO
            rows.append(dict(currency=currency, ledger=ledger, statement=amount, matches=ledger == amount))
        return rows
