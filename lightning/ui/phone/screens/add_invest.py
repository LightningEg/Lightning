"""Add's Invest tab (owner, 2026-12-24: "start from what you own"): what you hold, the actions that fit each, and the save.
Figures are the services'; the recording itself is ``workflows/investment_entry.py``, the same one the register uses."""
from __future__ import annotations

from decimal import Decimal

from lightning.accounts.domain import AccountType
from lightning.accounts.institutions import tile
from lightning.assets.catalog import instruments
from lightning.core.dates import fmt_date, today
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import ZERO
from lightning.investments.owned import counts_as_invested
from lightning.workflows import investment_entry

from .invest import KINDS, kind_key

ICONS = {key: icon for key, _, _, icon in KINDS}
FOUND = 8
# One action: its name and icon, what the large figure is (money, or the units themselves), the second tile, and
# whether the money's account can be chosen.
ACTIONS = {
    "buy": {"label": "Buy", "icon": "plus", "figure": "money", "tile": "units", "cash": True},
    "sell": {"label": "Sell", "icon": "sell", "figure": "money", "tile": "units", "cash": True},
    "dividend": {"label": "Dividend", "icon": "hand", "figure": "money", "tile": "tax", "cash": False},
    "interest": {"label": "Interest", "icon": "percent", "figure": "money", "tile": "into", "cash": False},
    "split": {"label": "Split", "icon": "split", "figure": "units", "tile": "before", "cash": False},
    "capital": {"label": "Capital paid back", "icon": "undo", "figure": "money", "tile": "", "cash": True},
    "move": {"label": "Move to another broker", "icon": "swap", "figure": "units", "tile": "broker", "cash": False},
    "own": {"label": "I already own it", "icon": "check", "figure": "money", "tile": "units", "cash": False},
    "fee": {"label": "Broker fee", "icon": "bill", "figure": "money", "tile": "", "cash": False},
    "cash_interest": {"label": "Interest on cash", "icon": "percent", "figure": "money", "tile": "", "cash": False},
}
RECORDED_AS = {"split": "bonus_or_split", "capital": "return_of_capital", "own": "holding", "cash_interest": "interest"}
FIELDS = ("holding", "happened", "date", "amount", "units", "tax", "fees", "cash_account_id", "broker_id", "into_id", "notes", "whom")


def _plain(value: Decimal) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _symbol(asset, class_code: str) -> str:
    """The ticker alone (owner: "the ticker is enough"): STK:COMI is COMI, FND:VOO-ARCX is VOO. What trades nowhere and has a
    code made from its name goes by that name, as every Cloud does: a person can hold several."""
    ticker, _, mic = asset.ticker.rpartition("-")
    if ticker and mic == (asset.mic or ""):
        return ticker
    return asset.name if class_code == "FUND.CLOUD" or (ticker and not asset.exchange) else asset.ticker


def _brokers(c) -> list:
    return [a for a in c.accounts.list(active_only=True) if a.account_type == AccountType.BROKERAGE and not a.parent_id]


def money_accounts(c) -> list[dict]:
    """Where the money can come from or go to, besides the broker's own cash."""
    return [{"id": a.id, "name": a.name, "currency": a.currency, "logo": tile(a.institution or a.name)["logo"]}
            for a in c.accounts.list(active_only=True) if a.account_type in (AccountType.BANK, AccountType.CASH, AccountType.CASH_AT_HAND)]


def holdings(c) -> list[dict]:
    """What you own that is an investment, biggest first, then each broker's own cash. ``actions`` are the ones that fit;
    ``links`` are the ones that keep their own page (a certificate cashed in, more gold)."""
    day, brokers = today(), _brokers(c)
    rows, cash = [], {r["id"]: r["value"] or ZERO for r in c.reporting.owned_brokerage_cash_by_account(day)}
    for h in c.reporting.holdings(day)[0]:
        account = h.account
        if h.asset_code.startswith("CASH:"):
            continue
        kind = kind_key(h.asset_class_code)
        if not counts_as_invested(h.asset_class_code) or kind == "circle" or h.quantity <= ZERO:
            continue
        asset = c.assets.get_asset(h.asset_id)
        place = c.accounts.broker_of(account) if account.account_type == AccountType.BROKERAGE else account
        units = c.investments.holding_for_owner(account.id, asset.id, fmt_date(day), None)
        row = {"key": f"asset:{asset.id}@{place.id}", "asset_id": asset.id, "account_id": place.id, "place": place.name, "name": asset.name,
               "short": asset.name, "kind": kind, "icon": ICONS[kind], "units": units, "unit": asset.unit, "plain": _plain(units),
               "value": c.reporting.value_of(asset.id, units, day).value if h.value is not None and units != h.quantity else h.value,  # yours alone, as the units beside it
               "currency": asset.currency, "by_price": kind == "fund" and h.price is not None, "actions": [], "rare": [], "links": []}
        certificate = c.deposits.certificate_for_asset(asset.id) if kind == "cert" else None
        if certificate is not None:
            terms = certificate.terms
            row.update(actions=["interest"], into=terms.destination_account_id or "",
                       links=[{"label": "Cash it in", "icon": "sell", "href": f"/deposits/{account.id}?redeem={terms.id}#certificate-{terms.id}"},
                              {"label": "Buy another", "icon": "plus", "href": f"/deposits/{account.id}?add=1#buy-certificate"}])
        elif account.account_type == AccountType.PHYSICAL_ASSET:
            row.update(actions=["sell"], links=[{"label": "Buy more", "icon": "plus", "href": "/investments/gold/new"}])
        elif account.account_type == AccountType.BROKERAGE:
            row.update(short=_symbol(asset, h.asset_class_code), actions=["buy", "sell", "dividend", "split"],
                       rare=["capital", *(["move"] if len(brokers) > 1 else [])])
        else:
            continue
        rows.append(row)
    rows.sort(key=lambda r: (r["value"] is None, -(r["value"] or ZERO), r["short"].casefold()))
    several = {r["asset_id"] for r in rows if sum(r["asset_id"] == other["asset_id"] for other in rows) > 1}  # not money: rows
    for row in rows:
        row["where"] = row["place"] if row["asset_id"] in several else ""
    for broker in brokers:
        rows.append({"key": f"cash:{broker.id}", "asset_id": 0, "account_id": broker.id, "place": broker.name, "name": broker.name,
                     "short": broker.name, "kind": "cash", "icon": "money", "units": None, "unit": "", "plain": "", "where": "",
                     "value": cash.get(broker.id, ZERO), "currency": broker.currency, "by_price": False,
                     "actions": ["fee", "cash_interest"], "rare": [], "links": []})
    return rows


def _currencies(c) -> set:
    return {a.currency for a in c.accounts.list(active_only=True) if a.account_type == AccountType.BROKERAGE}


def find(c, query: str) -> list[dict]:
    """Stocks and funds not owned yet whose ticker or name holds what was typed, a ticker first. Only what a broker here can pay for."""
    words = " ".join((query or "").casefold().split())
    if not words or not _brokers(c):
        return []
    paid, owned = _currencies(c), {r["asset_id"] for r in holdings(c)}
    held = [a for a in c.assets.investments() if a.id in owned]
    found = []
    for item in instruments():
        ticker, name = item["ticker"].casefold(), item["name"].casefold().replace("company", "co")  # every other name says Company
        if (words not in ticker and words not in name) or item.get("currency", c.base_currency) not in paid:
            continue
        if investment_entry.catalog_asset(held, item) is not None:
            continue
        rank = 0 if ticker == words else 1 if ticker.startswith(words) else 2 if name.startswith(words) else 3
        found.append((rank, len(ticker), ticker, item))
    found.sort(key=lambda f: f[:3])
    return [{"key": f"catalog:{i['ticker']}@{(i.get('mic') or '').upper()}", "short": i["ticker"], "name": i["name"],
             "currency": i.get("currency") or c.base_currency, "kind": "stock" if i["class_code"] == "STOCK" else "fund",
             "icon": ICONS["stock" if i["class_code"] == "STOCK" else "fund"], "actions": ["buy", "own"], "rare": [], "links": [],
             "asset_id": 0, "plain": "0", "by_price": False} for *_, i in found[:FOUND]]


def chosen(c, key: str) -> dict | None:
    """The holding, or the stock or fund not owned yet, that ``key`` names."""
    if key.startswith("catalog:"):
        ticker, _, mic = key[8:].partition("@")
        return next((r for r in find(c, ticker) if r["key"].casefold() == f"catalog:{ticker}@{mic}".casefold()), None)
    return next((r for r in holdings(c) if r["key"] == key), None)


def context(c, values: dict) -> dict:
    rows = holdings(c)
    key = values.get("holding", "")
    picked = next((r for r in rows if r["key"] == key), None) or (chosen(c, key) if key else None)
    cash = money_accounts(c)
    usual = c.transactions.usual_account([a["id"] for a in cash]) if cash else None
    return {"rows": rows, "picked": picked, "actions": ACTIONS, "money_accounts": cash, "usual_id": usual or "",
            "brokers": [{"id": a.id, "name": a.name, "currency": a.currency, "logo": tile(a.institution or a.name)["logo"]} for a in _brokers(c)],
            "owners": c.counterparties.list_people()}


def _whole(value: str) -> int | None:
    return int(value) if value.isdigit() else None


def save(c, values: dict):
    """Record one action on one investment; the posted transaction."""
    row = chosen(c, values["holding"])
    if row is None:
        raise ValidationError("Choose the investment first.", "holding")
    action = values["happened"]
    if action not in (*row["actions"], *row["rare"]):
        raise ValidationError("Choose what happened first.", "happened")
    if not values["amount"]:
        raise ValidationError("Enter the amount.", "amount")
    cash_id = values["cash_account_id"]
    if row["kind"] == "cert":
        into = _whole(values["into_id"])
        if into is None:
            raise ValidationError("Choose the account the interest was paid into.", "into")
        certificate = c.deposits.certificate_for_asset(row["asset_id"])
        return investment_entry.record_certificate_interest(c, certificate.terms.id, into, values["date"], values["amount"], values["notes"])
    account_id = row.get("account_id") or _whole(values["broker_id"]) or next((a.id for a in _brokers(c) if a.currency == row["currency"]), None)
    if account_id is None:
        raise ValidationError("Choose the broker first.", "broker")
    account = c.accounts.require_usable(account_id)
    if account.account_type == AccountType.PHYSICAL_ASSET:
        return investment_entry.record_item_sale(c, account.id, row["asset_id"], values["date"], values["units"] or row["plain"],
                                                 values["amount"], _whole(cash_id), values["fees"], values["notes"])
    if action in ("buy", "sell", "own") and not values["units"] and not row["by_price"]:
        raise ValidationError("Enter how many units.", "units")
    counted = ACTIONS[action]["figure"] == "units"
    entry = {key: "" for key in investment_entry.FIELDS} | {
        "date": values["date"], "trade_action": RECORDED_AS.get(action, action), "notes": values["notes"], "fees": values["fees"],
        "instrument_key": "" if row["kind"] == "cash" else row["key"].split("@")[0] if row["asset_id"] else row["key"],
        "units": values["amount"] if counted else values["units"], "total": "" if counted else values["amount"],
        "price_basis": "total", "dividend_basis": "total", "fees_included": "1", "tax_withheld": values["tax"] or "0",
        "cash_account_id": cash_id if ACTIONS[action]["cash"] else "", "to_account_id": values["broker_id"] if action == "move" else "",
        "whom": values["whom"], "is_others": bool(values["whom"])}
    return investment_entry.record(c, account, entry)


def failed(exc: Exception) -> LightningError:
    return exc if isinstance(exc, LightningError) else ValidationError("Check the amount, the units and the date.")
