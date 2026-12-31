"""One action for "it is worth this much now" (owner, 2026-12-30): the new value of a holding, and the difference as a gain.

A Cloud's price does not move, so its growth is more units at the same price and the same cost. Anything else keeps its units
and takes the price that makes them worth the total; units typed as more than held are recorded first, at no cost. No cash
moves and nothing counts as income or spending.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from lightning.core.dates import fmt_date, parse_date
from lightning.core.errors import ValidationError
from lightning.core.money import ZERO, to_decimal
from lightning.investments.owned import unit_price

CLOUD = "FUND.CLOUD"
SHARP = Decimal("0.05")  # a fall of more than this in one update is worth a second look


@dataclass(frozen=True)
class NewValue:
    """What an update would record: figures in the investment's own currency."""
    held: Decimal            # this owner's units before it
    was: Decimal | None      # what they were worth that day; None without a price
    units: Decimal           # and after it
    price: Decimal           # one unit's price after it
    change: Decimal | None   # the gain, or the loss below zero
    cloud: bool

    @property
    def lost(self) -> Decimal:
        return max(ZERO, -(self.change or ZERO))

    @property
    def sharp(self) -> bool:
        """A fall that may be money taken out: any fall of a Cloud, more than 5% of anything else."""
        return self.change is not None and self.change < ZERO and (self.cloud or -self.change > self.was * SHARP)


def held_by(c, account_id: int, asset_id: int, day: str, owner_id: int | None) -> tuple[int, Decimal]:
    """The account the units sit in (a foreign listing is in a currency pocket) and how many are this owner's."""
    place, _ = c.investments.route(account_id, asset_id)
    return place, c.investments.holding_for_owner(place, asset_id, day, owner_id)


def sale(c, account_id: int, asset_id: int, day: str, units="", owner_id: int | None = None) -> tuple[Decimal, Decimal]:
    """For a sale being typed: the units held that day, and what it leaves (below zero when it is more than is held)."""
    held = held_by(c, account_id, asset_id, fmt_date(parse_date(day, "date")), owner_id)[1]
    return held, held - (to_decimal(units, "units") if str(units or "").strip() else ZERO)


@dataclass(frozen=True)
class Sale:
    """A sale while it is typed, in the investment's own currency; None where nothing can say it yet."""
    held: Decimal
    left: Decimal
    price: Decimal | None    # the latest price that day
    total: Decimal | None    # the money that arrives: typed, or the units at that price less the fees
    each: Decimal | None     # one unit's price in that money
    gain: Decimal | None     # over what these units cost


def half_of(c, asset_id: int, held: Decimal) -> Decimal:
    """Half a holding, rounded down: whole units when it is held in whole ones."""
    places = 0 if held == held.to_integral_value() else c.assets.get_asset(asset_id).quantity_decimals
    return (held / 2).quantize(Decimal(1).scaleb(-places), rounding=ROUND_DOWN)


def price_sale(c, account_id: int, asset_id: int, day: str, units="", total="", fees="", owner_id: int | None = None) -> Sale:
    """Units first (Mohamed, 2026-12-31): the money is filled in from the latest price, and what was typed wins."""
    day = fmt_date(parse_date(day, "date"))
    held, left = sale(c, account_id, asset_id, day, units, owner_id)
    count, fee = held - left, to_decimal(fees, "fees") if str(fees or "").strip() else ZERO
    price = c.reporting.value_of(asset_id, Decimal(1), day).price or None
    if count <= ZERO:
        return Sale(held, left, price, None, price, None)
    money = to_decimal(total, "total") if str(total or "").strip() else (
        (count * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) - fee if price else None)
    if money is None:
        return Sale(held, left, price, None, None, None)
    gain = money - c.investments.cost_of(account_id, asset_id, count, day, owner_id) if left >= ZERO else None
    return Sale(held, left, price, money, unit_price(money + fee, count), gain)


def new_price(c, account_id: int, asset_id: int, day: str, price, owner_id: int | None = None) -> NewValue:
    """What one unit's new price does to an owner's units."""
    day, each = fmt_date(parse_date(day, "date")), to_decimal(price, "amount")
    if each <= ZERO:
        raise ValidationError("Enter the price per unit.", "amount")
    held = held_by(c, account_id, asset_id, day, owner_id)[1]
    was = worth(c, asset_id, held, day)
    return NewValue(held, was, held, each, None if was is None else held * each - was, False)


def worth(c, asset_id: int, units: Decimal, day: str) -> Decimal | None:
    """What units are worth that day in the investment's own currency; None without a price."""
    price = c.reporting.value_of(asset_id, units, day).price
    return units * price if price else None


def work_out(c, account_id: int, asset_id: int, day: str, total, units="", owner_id: int | None = None) -> NewValue:
    """The units and the price that make a holding worth ``total`` on ``day``; refused when they make no sense."""
    day = fmt_date(parse_date(day, "date"))
    asset = c.assets.get_asset(asset_id)
    _, held = held_by(c, account_id, asset_id, day, owner_id)
    if held <= ZERO:
        raise ValidationError("Nothing was held on that date.", "date")
    value = to_decimal(total, "amount")
    if value <= ZERO:
        raise ValidationError("To empty it, record a sale.", "amount")
    price = c.reporting.value_of(asset_id, Decimal(1), day).price
    was = worth(c, asset_id, held, day)
    cloud = c.assets.get_class(asset.asset_class_id).code == CLOUD
    if cloud:
        price = price or Decimal(1)
        after = (value / price).quantize(Decimal(1).scaleb(-asset.quantity_decimals), rounding=ROUND_HALF_UP)
    else:
        after = to_decimal(units, "units") if str(units or "").strip() else held
        if after < held:
            raise ValidationError("Fewer units than you hold: record a sale instead.", "units")
        price = unit_price(value, after)
    return NewValue(held, was, after, price, None if was is None else value - was, cloud)


def record(c, account_id: int, asset_id: int, day: str, total, units="", notes: str = "", owner_id: int | None = None):
    """Save the new value; the posted transaction when units were added, None when only the price changed."""
    with c.db.transaction():
        new, txn = work_out(c, account_id, asset_id, day, total, units, owner_id), None
        if new.cloud and new.units == new.held:
            raise ValidationError("It is worth that already.", "amount")
        if new.units != new.held:
            place, _ = held_by(c, account_id, asset_id, day, owner_id)
            txn = c.investments.bonus_or_split(day, place, asset_id, str(new.units), notes, owner_id)
        if not new.cloud:
            c.assets.set_price(asset_id, day, new.price)
        return txn
