"""Count as cash (owner, 2026-12-31: "its own page [...] it shows me my financial assets and i have a toggle"): every
account's cash and every investment, each with its switch. The rules are the ones the account's and the holding's own
pages keep (``accounts.spendable``, ``holding_cash_shares``); the total is Home's Cash and banks."""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from lightning.core.dates import fmt_date, today
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import ZERO, to_decimal
from lightning.investments.owned import counts_as_invested
from lightning.ui.phone.screens.invest import FUND_ICONS, KINDS, kind_key

SHOWN = 5


@dataclass(frozen=True)
class Choice:
    key: str                    # "account:4" or "holding:4:13", what a switch sends
    name: str
    note: str
    words: dict
    value: Decimal              # all of it
    counted: Decimal            # what of it counts now
    can: bool = True            # a certificate can't be counted: no switch
    kind: str = ""              # an account's, for its logo
    institution: str = ""
    icon: str = ""
    colour: str = ""
    first: int = 0              # what is nearest to cash comes first

    @property
    def on(self) -> bool:
        return self.counted > ZERO


@dataclass(frozen=True)
class Group:
    rows: tuple[Choice, ...]
    more: tuple[Choice, ...]
    more_total: Decimal
    counted: Decimal
    total: Decimal


def _accounts(c, day) -> list[Choice]:
    counted = {r["account"].id: r["value"] for r in c.reporting.owned_spendable_cash_by_account(day)}
    apart = {r["id"]: r["value"] for r in c.reporting.owned_cash_kept_apart_by_account(day)}
    rows = []
    for a in c.accounts.list():
        if a.id not in counted and a.id not in apart:
            continue
        broker = a.account_type.value == "BROKERAGE"
        value = counted.get(a.id, apart.get(a.id, ZERO))
        rows.append(Choice(f"account:{a.id}", a.name, "Cash at your broker" if broker else a.type_short, {}, value, counted.get(a.id, ZERO),
                           kind="CASH_AT_HAND" if a.cash_at_hand else a.account_type.value, institution=a.institution or a.name))
    return rows


def _holdings(c, position) -> list[Choice]:
    look = {key: (colour, icon) for key, _, colour, icon in KINDS}
    items = [(cls, item) for cls in position.classes if counts_as_invested(cls.code) for item in cls.items if item.value]
    held_twice = {item.asset_id for _, item in items if sum(other.asset_id == item.asset_id for _, other in items) > 1}  # not money: which rows, in what order
    rows = []
    for cls, item in items:
        kind = kind_key(cls.code)
        if kind == "circle" and not item.counts_as_cash:
            continue  # a gam'eya pays on its own day; nobody can sell it
        fixed = bool(item.locked_until) or c.deposits.certificate_for_asset(item.asset_id) is not None
        colour, icon = look[kind]
        name = c.assets.get_asset(item.asset_id).short_name
        if item.locked_until:
            note, words = "Locked until {date}", {"date": item.locked_until}
        elif fixed:
            note, words = "Break it to spend it", {}
        elif item.counts_as_cash and item.cash_value < item.value:
            note, words = "{amt} of it counts", {"amt": item.cash_value}
        else:
            note, words = "Sell it to spend it", {}
        rows.append(Choice(f"holding:{item.account_id}:{item.asset_id}", f"{name} · {item.account}" if item.asset_id in held_twice else name,
                           note, words, item.value, item.cash_value, can=not fixed or item.counts_as_cash, icon=FUND_ICONS.get(cls.code, icon), colour=colour,
                           first=2 if fixed else 0 if kind == "fund" else 1))
    return rows


def _group(c, rows: list[Choice], changed: str) -> Group:
    """What counts, and the row just switched, are always among the ones shown; the rest are one tap away."""
    rows = sorted(rows, key=lambda r: (not (r.on or r.key == changed), r.first, -r.value, r.name.casefold()))
    cut = len(rows) if len(rows) <= SHOWN else SHOWN  # not money: a count
    total = lambda values: c.reporting.balances_total(list(values))  # noqa: E731
    return Group(tuple(rows[:cut]), tuple(rows[cut:]), total(r.value for r in rows[cut:]),
                 total(r.counted for r in rows), total(r.value for r in rows))


def _before(asked) -> Decimal | None:
    try:
        return to_decimal(asked) if asked else None
    except (LightningError, ArithmeticError, ValueError):
        return None


def build(c, asked) -> dict:
    """``asked`` is the address: after a switch it names the row (changed) and the two figures before it."""
    day = today()
    position = c.position.at(day)
    safe = c.forecaster.forecast().safe_to_spend
    changed = asked.get("changed", "")
    cash, invested = _accounts(c, day), _holdings(c, position)
    total = position.spendable_cash
    row = next((r for r in cash + invested if r.key == changed), None)  # not money: which rows, in what order
    total_before, safe_before = _before(asked.get("cash")), _before(asked.get("safe"))
    return {"total": total, "safe": safe, "cash": _group(c, cash, changed), "invested": _group(c, invested, changed),
            "changed": row, "moved": c.reporting.balances_total([total, total_before.copy_negate()]) if row and total_before is not None else ZERO,
            "safe_before": safe_before if row and safe_before is not None and safe_before != safe else None}


def switch(c, key: str, on: bool) -> dict:
    """Save one switch, through the same rules as its own page; back come the figures as they were."""
    day = today()
    kind, _, rest = key.partition(":")
    ids = rest.split(":")
    if not all(part.isdecimal() for part in ids) or (kind, len(ids)) not in (("account", 1), ("holding", 2)):
        raise ValidationError("Choose something you have.")
    before = {"cash": c.position.at(day).spendable_cash, "safe": c.forecaster.forecast().safe_to_spend}
    if kind == "account":
        account = c.accounts.get(int(ids[0]))
        usual = replace(account, spendable=None).counts_as_spendable(c.base_currency)
        c.accounts.set_spendable(account.id, None if on == usual else on)  # the default: store no override
        return before
    account_id, asset_id = int(ids[0]), int(ids[1])
    holdings, _ = c.position.owned_holdings(day)
    item = next((h for h in holdings if (h.account_id, h.asset_id) == (account_id, asset_id) and h.quantity > ZERO), None)
    if item is None or (on and c.deposits.certificate_for_asset(asset_id)):
        raise ValidationError("Choose an open investment holding.")
    if on != item.counts_as_cash:
        c.assets.set_holding_cash_percent(account_id, asset_id, fmt_date(day), None if on == item.marked_as_cash else Decimal(100) if on else ZERO)
    return before
