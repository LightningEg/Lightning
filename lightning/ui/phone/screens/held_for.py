"""Investments you hold for other people (owner, 2026-12-30: a view of another person's holdings): who, on Investments,
and each person's own page. The figures are ``owned.held_for_others``'s; none of them is in what you own."""
from __future__ import annotations

from datetime import date

from lightning.core.dates import fmt_date, today
from lightning.core.money import ZERO
from lightning.investments import owned

SHOWN = 4


def _people(c, day: str) -> list[dict]:
    return owned.held_for_others(c.reporting, c.investments, c.money_from_others, day)


def people(c, day: date) -> dict | None:
    """The people on the Investments page, most held first: {rows, more, more_total, value}; None when there is nobody."""
    rows = _people(c, fmt_date(day))
    if not rows:
        return None
    cut = len(rows) if len(rows) <= SHOWN + 1 else SHOWN  # not money: a count
    total = lambda some: c.reporting.balances_total([p["value"] for p in some])  # noqa: E731
    return {"rows": rows[:cut], "more": len(rows[cut:]), "more_total": total(rows[cut:]), "value": total(rows)}


def build(c, owner_id: int) -> dict | None:
    """One person's page; None for someone who never held an investment here."""
    from .invest import FUND_ICONS, KINDS, kind_key
    day = fmt_date(today())
    history = c.money_from_others.investment_history(owner_id=owner_id)
    if not history:
        return None
    person = next((p for p in _people(c, day) if p["owner_id"] == owner_id), None)
    look = {key: (colour, icon) for key, _, colour, icon in KINDS}
    rows = []
    for h in person["holdings"] if person else []:
        asset, account = c.assets.get_asset(h["asset_id"]), c.accounts.get(h["account_id"])
        code = c.assets.get_class(asset.asset_class_id).code
        colour, icon = look[kind_key(code)]
        rows.append(h | {"name": asset.short_name, "unit": asset.unit, "colour": colour, "icon": FUND_ICONS.get(code, icon),
                         "key": f"asset:{asset.id}@{c.accounts.broker_of(account).id}~{owner_id}"})
    name = c.counterparties.get(owner_id)["name"]
    cash = [r["amount"] for r in c.money_from_others.by_owner(day) if r["owner"] == name and r["currency"] == c.base_currency]
    return {"owner_id": owner_id, "owner": name, "rows": rows, "history": history, "value": person["value"] if person else ZERO,
            "gain": person["gain"] if person else ZERO, "cash": c.reporting.balances_total(cash)}
