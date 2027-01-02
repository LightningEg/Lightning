"""What the Add button may enter into, shared by the PC route and the phone router (3AY18), so the phone layer never
imports the PC routes; and a broker's pockets, which the register and the broker's page both show."""
from __future__ import annotations

from decimal import Decimal

from lightning.accounts.domain import AccountType
from lightning.core.dates import fmt_date, today
from lightning.reporting import account_figures


def entry_accounts(c) -> list:
    """The accounts a hand-entered transaction can go to: every active one that holds money, not a thing you own."""
    return [a for a in c.accounts.list(active_only=True) if a.account_type.value not in ("PHYSICAL_ASSET", "OTHER_ASSET")]


def pocket_cash(c, account):
    """A broker's pockets, its own currency first (one row per broker, owner 2026-10-16), as the overview and tabs
    of its page (owner 2026-11-04): each pocket's cash and investments in its own currency and its value in the
    profile currency. Empty for a broker with one pocket, which keeps the ordinary account page."""
    if not account or account.account_type != AccountType.BROKERAGE:
        return []
    broker = c.accounts.broker_of(account)
    pockets = c.accounts.pockets(broker.id)
    if not pockets:
        return []
    day = today()
    rows = []
    for a in [broker, *pockets]:
        cash = c.reporting.account_balance(a.id, day)
        value = c.reporting.account_value(a.id, day)
        if a.currency == c.base_currency:
            rate = Decimal(1)
        else:
            found = c.reporting.valuer.fx(a.currency, fmt_date(day))
            rate = found.rate if found and found.rate else None
        invested = account_figures.pocket_invested(value, rate, cash)
        rows.append({"id": a.id, "currency": a.currency, "cash": cash, "invested": invested, "value": value,
                     "current": a.id == account.id})
    return rows
