"""A broker's own page (owner, 2026-12-31: "it breaks down what it holds"): what it is worth, each holding on its own row, the cash
in it never mixed into Other, then the latest trades. The register stays one tap away. Figures are the services'."""
from __future__ import annotations

from lightning.accounts.domain import AccountType
from lightning.core.dates import fmt_date, today
from lightning.core.money import ZERO
from lightning.core.refs import DocType
from lightning.investments import owned, views
from lightning.ui.entry import pocket_cash

from .invest import FUND_ICONS, KINDS, kind_key, shares

SHOWN = 5   # holdings, then Other opens the rest (owner, 2026-12-24)
LATEST = 3
CASH = ("Cash", "#2F6FE0", "money")
QUIET = {"msg", "return_to", "back"}   # what an address may carry and still ask for the page itself
DONE = {DocType.BUY: "Bought", DocType.SEL: "Sold"}


def _latest(c, ids: list[int], short: dict) -> list[dict]:
    rows = [r for i in ids for r in c.reporting.register_page(i, "1900-01-01", "9999-12-31", 1, 50)[0] if r.type != DocType.VAL]
    rows.sort(key=lambda r: (r.date, r.txn_id), reverse=True)
    return [{"row": r, "name": short.get(r.counterparty or r.description, ""), "done": DONE.get(r.type, ""), "popup": r.type in (DocType.IN, DocType.OUT, DocType.TRF)} for r in rows[:LATEST]]


def _places(c, account_id: int) -> tuple:
    account = c.accounts.broker_of(c.accounts.get(account_id))
    return account, [account.id, *(p.id for p in c.accounts.pockets(account.id))]


def leads(c, account_id: int, asked) -> bool:
    """Whether this page answers, not the register: a broker, no search or period, and a value that can be known."""
    if c.accounts.get(account_id).account_type != AccountType.BROKERAGE or set(asked).difference(QUIET):
        return False
    return all(c.reporting.cash_when_unvalued(i, today()) is None for i in _places(c, account_id)[1])


def build(c, account_id: int) -> dict:
    day, (account, ids) = today(), _places(c, account_id)
    held = owned.yours_held(c.reporting, c.money_from_others, [c.investments.portfolio(fmt_date(day), i) for i in ids], fmt_date(day))
    look = {key: (name, colour, icon) for key, name, colour, icon in KINDS}
    for r in held:
        asset = c.assets.get_asset(r["h"].asset_id)
        code = c.assets.get_class(asset.asset_class_id).code
        r["kind"], r["colour"], icon = look[kind_key(code)]
        r.update(name=asset.short_name, icon=FUND_ICONS.get(code, icon), href=f"/investments/holding/{asset.id}?account={r['h'].account_id}")
    total = c.reporting.balances_total
    cash = total([r["value"] or ZERO for r in c.reporting.owned_brokerage_cash_by_account(day) if r["id"] in ids])
    kinds: dict[tuple, list] = {}
    for r in held:
        kinds.setdefault((r["kind"], r["colour"]), []).append(r["value"] or ZERO)
    parts = [{"name": name, "colour": colour, "value": total(values)} for (name, colour), values in kinds.items()]
    parts = sorted((p for p in parts if p["value"] > ZERO), key=lambda p: -p["value"])
    if cash > ZERO:
        parts.append({"name": CASH[0], "colour": CASH[1], "value": cash})
    said = views.whole_shares([r["value"] or ZERO for r in held] + [cash])  # not money: a list
    for r, n in zip(held, said):
        r["said"] = n
    worth = total([c.reporting.owned_account_value(i, day) for i in ids])
    cut = len(held) if len(held) <= SHOWN else SHOWN  # not money: a count
    return {"account": account, "worth": worth, "gained": total([r["gain"] or ZERO for r in held]), "cash": cash, "cash_share": said[-1], "cash_look": CASH,
            "parts": shares(parts, total([p["value"] for p in parts])), "rows": held[:cut], "more": held[cut:], "more_total": total([r["value"] or ZERO for r in held[cut:]]),
            "count": len(held), "others": total([c.reporting.custody_value_by_account(day).get(i, ZERO) for i in ids]),
            "pockets": pocket_cash(c, account), "latest": _latest(c, ids, {r["h"].asset_name: r["name"] for r in held}),
            "waiting": [w for w in c.bank_imports.waiting_all() if w["account_id"] in ids and not str(w["file_name"]).startswith("SMS ")],
            "spendable": account.counts_as_spendable(c.base_currency), "cost_method": account.cost_method}
