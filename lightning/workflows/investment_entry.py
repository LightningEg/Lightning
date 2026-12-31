"""Recording a buy, sell, dividend, fee, interest, move, split, capital paid back or starting holding typed into
an investment account's register row, and a certificate's interest received.

The route parses the form; this records it, each entry in one database transaction, and raises
LightningError (with the field) when the entry cannot be recorded.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from lightning.accounts.domain import AccountType, INVESTMENT_ACCOUNT_TYPES
from lightning.assets.catalog import instruments as catalog_instruments
from lightning.core.codes import slug
from lightning.core.dates import fmt_date, parse_date, today
from lightning.core.errors import ValidationError
from lightning.core.money import ZERO, to_decimal
from lightning.investments.service import INTEREST_CATEGORY

FIELDS = ("date", "instrument_key", "trade_action", "units", "total", "dividend_basis", "unit_price", "price_basis",
          "fees", "fees_included", "cash_account_id", "notes", "whom", "paid_from", "tax_withheld", "to_account_id")

HOLDING_ACTIONS = ("bonus_or_split", "return_of_capital", "holding")


def cash_account_id(value: str) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not text.isdigit() or int(text) <= 0:
        raise ValidationError("Choose a valid cash account.", "cash_account_id")
    return int(text)


def catalog_asset(assets, item):
    """The held asset behind a catalogue row: same ticker on the same exchange (U9)."""
    prefix = "STK" if item["class_code"] == "STOCK" else "FND"
    symbol, mic = slug(item["ticker"], 20), (item.get("mic") or "").upper()
    for asset in assets:
        if asset.code in (f"{prefix}:{symbol}", f"{prefix}:{symbol}-{mic}" if mic else ""):
            if not mic or not asset.mic or asset.mic.upper() == mic:
                return asset
    return None


def _record_on_holding(c, action, account, asset, values, cash_id, owner_id):
    """The events that change a holding without buying or selling: the units after a split, capital paid back, and
    units owned before tracking. A foreign listing sits in its broker's pocket."""
    if action == "holding":
        place, _ = c.investments.route(account.id, asset.id)
        before = c.transactions.opening_txn_id(place, asset.id)
        if before and (was := c.investments.values_of(before))["owner_id"] == owner_id and "quantity" in was:
            # More units from before tracking join the ones already recorded: one starting holding, both costs.
            return c.investments.update(before, account_id=place, asset_id=asset.id, owner_id=owner_id,
                                        quantity=was["quantity"] + to_decimal(values["units"], "units"),
                                        total_cost=was["total_cost"] + to_decimal(values["total"], "total"),
                                        date=min(was["date"], fmt_date(parse_date(values["date"], "date")) if values["date"] else was["date"]),
                                        notes=values["notes"] or was["notes"])
        return c.investments.add_holding(account.id, asset.id, values["units"], values["total"], values["date"] or None,
                                         values["notes"], owner_id)
    held_in, cash_id = c.investments.route(account.id, asset.id, cash_id)
    if action == "bonus_or_split":
        return c.investments.bonus_or_split(values["date"], held_in, asset.id, values["units"], values["notes"], owner_id)
    return c.investments.return_of_capital(values["date"], held_in, asset.id, values["total"], cash_id,
                                           values["notes"], owner_id)


def record_certificate_interest(c, certificate_id: int, account_id: int, day: str, amount, notes: str = ""):
    """Interest a certificate paid into ``account_id``: ordinary money in, matched to the payout it answers when that
    is clear (DepositReceiptService's own rule), so To do does not ask for it again. No other payout is matched."""
    terms = c.deposits.certificate(certificate_id).terms
    bank = c.accounts.get(terms.account_id).institution or ""
    with c.db.transaction():
        txn = c.transactions.record_inflow(day, account_id, amount, c.categories.get_by_code(INTEREST_CATEGORY).id,
                                           counterparty=c.transactions.own_name(bank), notes=notes)
        for payout in c.deposit_receipts.match_plan(terms.account_id):
            if payout["certificate_id"] == terms.id and payout["suggested"] == txn.id:
                c.deposit_receipts.confirm(terms.id, payout["event_date"], [txn.id])
    return txn


def record_dividend_out(c, account, asset_id: int, day: str, amount, tax, into_id: int, notes: str = "", owner_id: int | None = None):
    """A dividend the broker paid straight to a bank account: the dividend, then its net moved there, in one step."""
    with c.db.transaction():
        place, _ = c.investments.route(account.id, asset_id)
        txn = c.investments.dividend(day, place, asset_id, amount, notes, owner_id=owner_id, tax=tax or "0")
        net = sum((line.quantity for line in txn.lines), ZERO)
        c.transactions.record_transfer(day, place, into_id, net, notes=notes, owner_id=owner_id)
    return txn


def record_reinvested(c, account, asset_id: int, day: str, amount, tax, units, notes: str = "", owner_id: int | None = None):
    """A dividend taken as more units instead of cash."""
    place, _ = c.investments.route(account.id, asset_id)
    return c.investments.record("reinvested_dividend", day, place, asset_id, amount=amount, tax=tax or "0", quantity=units,
                                notes=notes, owner_id=owner_id)


def record_item_sale(c, account_id: int, asset_id: int, day: str, pieces, total, cash_id: int | None, fees="", notes: str = ""):
    """Gold or another item sold by the piece: the sale, and its line in the item's own history."""
    if not cash_id:
        raise ValidationError("Choose the cash account that paid or received the money.", "cash_account_id")
    with c.db.transaction():
        txn = c.investments.sell_total(day, account_id, asset_id, pieces, total, cash_id, notes, fees or "0", True, None)
        c.physical_items.record_trade_details(txn.id, asset_id, "SEL", "0", notes)
    return txn


def record(c, account, values: dict):
    """Record the entry in `values` (FIELDS, plus is_others) on `account`; returns the posted transaction.
    `values` may be updated (price_basis) so a refused entry shows what was worked out."""
    if account.account_type not in INVESTMENT_ACCOUNT_TYPES:
        raise ValidationError("Investment entries can only be added to an investment account.")
    action = values["trade_action"] or "buy"
    if action not in {"buy", "sell", "dividend", "fee", "interest", "move", *HOLDING_ACTIONS}:
        raise ValidationError("Choose Buy, Sell, Dividend, Fee, Interest or Move.", "trade_action")
    if action in {"fee", "interest"}:  # the broker's own cash: no instrument
        day = fmt_date(parse_date(values["date"], "date"))
        with c.db.transaction():
            txn = (c.investments.broker_fee if action == "fee" else c.investments.broker_interest)(
                day, account.id, values["total"], values["notes"])
        return txn
    key = values["instrument_key"]
    if not key:
        raise ValidationError("Type a stock or fund and choose it from the results.", "instrument")
    if action == "move":
        if not values["to_account_id"].isdigit():
            raise ValidationError("Choose the broker to move the shares to.", "to_account")
        if not values["units"]:
            raise ValidationError("Enter how many units to move.", "units")
    if action in {"bonus_or_split", "holding"} and not values["units"]:
        raise ValidationError("Enter how many units you hold.", "units")
    if action in {"return_of_capital", "holding"} and not values["total"]:
        raise ValidationError("Enter the amount.", "total")
    units = (to_decimal(values["units"], "units")
             if values["units"] and action not in {"dividend", "return_of_capital"} else None)
    if units is not None and units < ZERO:
        raise ValidationError("Enter units as a positive quantity; choose Sell for a sale.", "units")
    if units is not None and action == "sell":
        units = -units
    signed_units = units or ZERO
    total = values["total"]
    unit_price = values["unit_price"]
    if (action == "dividend" or units is None) and not total:
        raise ValidationError("Enter a dividend amount, or add units for a buy or sell.", "total")
    if units == ZERO:
        raise ValidationError("Units must be greater than zero.", "units")
    ticker_row = None
    asset = None
    cash_id = cash_account_id(values["cash_account_id"])
    with c.db.transaction():
        if key.startswith("asset:") and key[6:].isdigit():
            asset = c.assets.get_asset(int(key[6:]))
            if asset.is_cash or not (asset.active or c.investments.holds(asset.id)):
                raise ValidationError("Choose an active investment.", "instrument")
        elif key.startswith("catalog:"):
            ticker, _, wanted_mic = key[8:].partition("@")
            ticker_row = next((row for row in catalog_instruments() if row["ticker"].casefold() == ticker.casefold()
                               and (not wanted_mic or (row.get("mic") or "").upper() == wanted_mic.upper())), None)
            if ticker_row is None:
                raise ValidationError("Lightning does not know that investment. Search for it and choose a result.",
                                      "instrument")
            asset = catalog_asset(c.assets.investments(), ticker_row)
            if asset is None:
                if units is not None and units < ZERO:
                    raise ValidationError(f"You do not hold {ticker_row['name']} in this account yet.", "units")
                asset = c.assets.create_investment(ticker_row["name"], ticker_row["class_code"],
                                                   ticker_row["ticker"], mic=ticker_row.get("mic", ""),
                                                   currency=ticker_row.get("currency", ""))
        else:
            raise ValidationError("Choose an investment from the results.", "instrument")
        if asset.currency != account.currency and account.account_type != AccountType.BROKERAGE:
            raise ValidationError(f"{asset.name} is priced in {asset.currency}; this account is in {account.currency}. "
                                  f"Use a {asset.currency} account.", "instrument")
        if action == "move":
            source_id, _ = c.investments.route(account.id, asset.id)  # a foreign listing sits in a pocket
            target_id, _ = c.investments.route(int(values["to_account_id"]), asset.id)
            txn = c.investments.move_units(values["date"], source_id, target_id, asset.id,
                                           values["units"], values["notes"])
            return txn
        owner = None
        owner_id = None
        if values["is_others"]:
            party = c.counterparties.resolve(values["whom"])
            if not party or not party["active"]:
                raise ValidationError("Choose an active saved payee in Held for.", "whom")
            owner, owner_id = party["name"], party["id"]
        if action in HOLDING_ACTIONS:
            return _record_on_holding(c, action, account, asset, values, cash_id, owner_id)
        if units is None and action != "dividend":
            # Bought or sold by amount (typical for a money market fund): units = amount ÷ price,
            # using the price typed here or the fund's latest price.
            price = to_decimal(unit_price, "unit_price") if unit_price else (
                c.reporting.value_of(asset.id, Decimal(1),
                                     fmt_date(parse_date(values["date"], "date")) if values["date"] else fmt_date(today())).price)
            if not price or not total:
                raise ValidationError("Enter the number of units, or a price per unit so they can be worked out.",
                                      "units")
            amount = to_decimal(total, "total")
            fee = to_decimal(values["fees"], "fees") if values["fees"] else ZERO
            # A cash total includes the buy fee but excludes the fee kept from a sale.
            gross = amount
            if values["fees_included"] != "0":
                gross += fee if action == "sell" else -fee
            units = (gross / price).quantize(Decimal(1).scaleb(-asset.quantity_decimals), rounding=ROUND_HALF_UP)
            if units <= ZERO:
                raise ValidationError("The amount is too small for one unit at that price.", "total")
            if action == "sell":
                units = -units
            signed_units = units
            values["price_basis"] = "total"
        if units is None:
            if not total:
                raise ValidationError("Enter the dividend amount.", "total")
            if values["dividend_basis"] not in {"", "total", "per_share"}:
                raise ValidationError("Choose total dividend or dividend per share.", "dividend_basis")
            dividend_amount = to_decimal(total, "total")
            if values["dividend_basis"] == "per_share":
                held_units = c.investments.holding_for_owner(
                    account.id, asset.id, fmt_date(parse_date(values["date"], "date")), owner_id)
                if held_units <= ZERO:
                    who = owner or "you"
                    raise ValidationError(f"{who.capitalize()} must hold shares of this investment on that date to receive a dividend.", "instrument")
                dividend_amount = (dividend_amount * held_units).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            txn = c.investments.dividend(values["date"], account.id, asset.id, dividend_amount,
                                         values["notes"], owner_id=owner_id, tax=values["tax_withheld"])
        elif units > ZERO and values["paid_from"] and asset.currency != c.accounts.broker_of(account).currency:
            # Convert, then buy (owner decision 2026-10-16): the broker's own cash pays, the pocket buys.
            if not total and unit_price:
                total = str(units * to_decimal(unit_price, "unit_price"))
            if not total:
                raise ValidationError(f"Enter the total in {asset.currency}.", "total")
            txn = c.investments.buy_converting(values["date"], account.id, asset.id, units, total,
                                               values["paid_from"], notes=values["notes"], fees=values["fees"],
                                               fees_included=values["fees_included"] != "0", owner_id=owner_id)
        elif units > ZERO:
            basis = values["price_basis"]
            if basis == "unit_price" or (unit_price and not total):
                if not unit_price:
                    raise ValidationError("Enter a price per unit or the total paid.", "unit_price")
                txn = c.investments.buy(values["date"], account.id, asset.id, units, unit_price,
                                        fees=values["fees"],
                                        cash_account_id=cash_id,
                                        notes=values["notes"], owner_id=owner_id)
            else:
                if not total:
                    raise ValidationError("Enter the total paid or a price per unit.", "total")
                txn = c.investments.buy_total(values["date"], account.id, asset.id, units, total,
                                              fees=values["fees"], fees_included=values["fees_included"] != "0",
                                              cash_account_id=cash_id,
                                              notes=values["notes"], owner_id=owner_id)
        else:
            units = -units
            basis = values["price_basis"]
            if basis == "unit_price" or (unit_price and not total):
                if not unit_price:
                    raise ValidationError("Enter a price per unit or the total received.", "unit_price")
                txn = c.investments.sell(values["date"], account.id, asset.id, units, unit_price,
                                         fees=values["fees"],
                                         cash_account_id=cash_id,
                                         notes=values["notes"], owner_id=owner_id)
            else:
                if not total:
                    raise ValidationError("Enter the total received or a price per unit.", "total")
                txn = c.investments.sell_total(values["date"], account.id, asset.id, units, total,
                                               fees=values["fees"], fees_included=values["fees_included"] != "0",
                                               cash_account_id=cash_id,
                                               notes=values["notes"], owner_id=owner_id)
        held_in = next((line.account_id for line in txn.lines if line.asset_id == asset.id), account.id)  # a pocket
        c.money_from_others.sync_investment(txn.id, txn.date, owner, held_in, asset.id, signed_units)
        if owner:
            cash_line = next((line for line in txn.lines if c.assets.get_asset(line.asset_id).is_cash), None)
            if cash_line:
                cash_amount = cash_line.quantity
                c.money_from_others.sync_transaction(txn.id, txn.date, owner, cash_line.account_id,
                                                     cash_amount, values["notes"])
    return txn
