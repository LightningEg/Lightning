"""Add's Invest tab (owner, 2026-12-24: "start from what you own"): what you hold, the actions that fit each, and the save.
Figures are the services'; the recording itself is ``workflows/investment_entry.py``, the same one the register uses."""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlencode

from lightning.accounts.domain import AccountType
from lightning.accounts.institutions import tile
from lightning.assets.catalog import AS_TYPED, NEAR, WORDS, arabic_names, instruments, ranked, search_score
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


KIND_WORDS = {"cash": "cash كاش فلوس", "cert": "certificate شهادة شهادات", "gold": "gold دهب ذهب", "silver": "silver فضة",
              "stock": "stock share سهم", "fund": "fund صندوق"}


CLOUD_WORDS = "cloud clouds كلاود سحابة"  # Thndr's savings pots, whatever each one is named (Mohamed, 2026-12-30: "thndr cloud")


def _words(kind: str, place: str, asset=None, cloud: bool = False) -> str:
    """What else a person may type for a row, besides its name: its kind and its Arabic name, its ticker and where it is held."""
    ticker = asset.ticker.rpartition("-")[0] if asset and asset.mic and asset.ticker.endswith(f"-{asset.mic}") else asset.ticker if asset else ""
    arabic = arabic_names().get(ticker, "") if asset and (asset.mic or "XCAI") == "XCAI" else ""
    place = f"{place} ثاندر ثندر" if place.casefold().startswith("thndr") else place
    return " ".join(w for w in (KIND_WORDS.get(kind, ""), CLOUD_WORDS if cloud else "", ticker, arabic, place) if w)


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
               "currency": asset.currency, "by_price": kind == "fund" and h.price is not None, "actions": [], "rare": [], "links": [],
               "mic": asset.mic or "", "words": _words("gold" if h.asset_class_code == "FUND.GOLD" else kind, place.name, asset, h.asset_class_code == "FUND.CLOUD")}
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
                     "mic": "", "words": _words("cash", broker.name), "actions": ["fee", "cash_interest"], "rare": [], "links": []})
    return rows


def _currencies(c) -> set:
    return {a.currency for a in c.accounts.list(active_only=True) if a.account_type == AccountType.BROKERAGE}


def _catalogue(c, held: list) -> list[dict]:
    """The stocks and funds not owned yet that a broker here can pay for."""
    if not _brokers(c):
        return []
    paid = _currencies(c)
    return [i for i in instruments() if i.get("currency", c.base_currency) in paid and investment_entry.catalog_asset(held, i) is None]


def _offer(c, item: dict) -> dict:
    kind = "stock" if item["class_code"] == "STOCK" else "fund"
    return {"key": f"catalog:{item['ticker']}@{(item.get('mic') or '').upper()}", "short": item["ticker"], "name": item["name"],
            "currency": item.get("currency") or c.base_currency, "kind": kind, "icon": ICONS[kind], "actions": ["buy", "own"], "rare": [],
            "links": [], "asset_id": 0, "plain": "0", "by_price": False}


def _cloud(query: str) -> bool:
    return any(search_score(word, "", extra=CLOUD_WORDS) for word in query.split() if len(word) > 3)


def _new(query: str) -> dict:
    """Adding what was typed as an investment of your own: the form that makes one, its name and type filled in."""
    cloud = _cloud(query)
    return {"name": query, "href": "/investments/assets/new?" + urlencode({"name": query, "then": "buy"} | ({"class": "FUND.CLOUD"} if cloud else {}))}


def find(c, query: str) -> dict:
    """What was typed, looked for by ticker, by name in English or Arabic, by its words in any order, or misspelt: ``owned``, the keys
    of what you hold, ``found``, the stocks and funds not owned yet, a ticker first, and ``new``, how to add it when neither has it."""
    if not (query or "").strip():
        return {"owned": [], "found": [], "new": None}
    rows = holdings(c)
    ids = {r["asset_id"] for r in rows}
    offers = _catalogue(c, [a for a in c.assets.investments() if a.id in ids])
    ways = (lambda r, level: search_score(query, r["name"], r["short"], r["mic"], r["words"], level),
            lambda i, level: search_score(query, i["name"], i["ticker"], i.get("mic") or "", level=level))
    owned, found = (ranked(part, way, (AS_TYPED, WORDS)) for part, way in zip((rows, offers), ways))
    if not owned and not found:  # nothing has these words: a near spelling
        owned, found = (ranked(part, way, (NEAR,)) for part, way in zip((rows, offers), ways))
    elif all(len(word) > 2 for word in query.split()):  # whole words: also what has them apart, as "thndr cloud" is a Cloud at THNDR
        owned += [r for r in rows if r not in owned and ways[0](r, WORDS) > 0]  # not money: rows
    return {"owned": [r["key"] for r in owned], "found": [_offer(c, i) for i in found[:FOUND]],
            "new": None if owned or (found and not _cloud(query)) else _new(query.strip())}


def chosen(c, key: str) -> dict | None:
    """The holding, or the stock or fund not owned yet, that ``key`` names."""
    if key.startswith("catalog:"):
        ticker, _, mic = key[8:].partition("@")
        ids = {h.asset_id for h in c.reporting.holdings(today())[0]}
        return next((_offer(c, i) for i in _catalogue(c, [a for a in c.assets.investments() if a.id in ids])
                     if i["ticker"].casefold() == ticker.casefold() and (i.get("mic") or "").casefold() == mic.casefold()), None)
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
