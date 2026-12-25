from __future__ import annotations

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Request, Response

from lightning.accounts.domain import AccountType
from lightning.accounts import totals as account_totals
from lightning.core.dates import fmt_date, today
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, from_e6, to_decimal
from lightning.core.refs import DocType
from lightning.transactions.duplicates import record_answered

from ..web import container, redirect, render, settled_save

router = APIRouter()


def _int(value):
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def _references(c, account, karat=None):
    if karat not in (None, ""):
        try:
            karat = int(karat)
        except (TypeError, ValueError):
            return []
    rows = [asset for asset in c.assets.investments(active_only=True)
            if asset.exposure.value == "GOLD" and asset.currency == account.currency and asset.purity is not None
            and (karat is None or asset.purity == Decimal(karat) / Decimal(24))]  # not money: purity
    seen, unique = set(), []
    for asset in rows:
        key = (asset.purity, asset.currency, asset.unit, asset.name.casefold())
        if key not in seen:
            seen.add(key)
            unique.append(asset)
    return unique


def _valuation(source: str, price_date) -> dict:
    """Plain valuation words: the karat price, your estimate, what you paid, the last trade. The date is shown by the `day` filter."""
    text = str(source or "")
    key = ("cost" if text == "COST" else "estimate" if text == "MANUAL" else "ref" if "reference" in text
           else "trade" if text == "TRADE" else "missing")
    return {"key": key, "date": str(price_date or "")}


def _gram_row(c, position, day: str):
    """A gold bar or coin bought by the gram is a row of the item table, valued by the same dated karat price."""
    asset = c.assets.get_asset(position.asset_id)
    if asset.exposure.value != "GOLD" or asset.purity is None or asset.unit != "gram":
        return None
    karat = int((asset.purity * 24).to_integral_value())  # not money
    valuation = _valuation(position.price_source, position.price_date)
    if valuation["key"] in {"missing", "estimate"} and position.price_source:
        valuation["key"] = "ref"
    return {"name": asset.name, "karat": karat, "grams": position.quantity, "cost": position.cost_basis,
            "value": position.value, "valuation": valuation, "kind": "Bar or coin"}


def account_page(request: Request, account_id: int):
    c = container(request)
    account = c.accounts.get(account_id)
    if account.account_type != AccountType.PHYSICAL_ASSET:
        return redirect(f"/accounts/{account_id}")
    day = fmt_date(today())
    portfolio = c.investments.portfolio(day, account_id)
    by_asset = {position.asset_id: position for position in portfolio.open}
    items = []
    for item in c.physical_items.for_account(account_id):
        position = by_asset.get(item["asset_id"])
        item.update(position=position, held=position.quantity if position else ZERO,
                    gold_weight=Decimal(item["net_gold_grams_e6"]) / Decimal(1_000_000),  # not money: grams
                    value=position.value if position else ZERO,
                    fine_gold=(Decimal(item["net_gold_grams_e6"]) / Decimal(1_000_000)  # not money: grams
                               * Decimal(item["karat"]) / Decimal(24)
                               * (position.quantity if position else ZERO)),
                    valuation=_valuation(position.price_source, position.price_date) if position else None,
                    history=c.physical_items.valuations(item["asset_id"]))
        items.append(item)
    item_ids = {item["asset_id"] for item in items}
    other_holdings, gram_rows = [], []
    for position in portfolio.open:
        if position.asset_id in item_ids:
            continue
        row = _gram_row(c, position, day)
        (gram_rows if row else other_holdings).append(row or position)
    total = c.reporting.account_value(account_id, today())
    owned = c.reporting.owned_account_value(account_id, today())
    rows = c.reporting.register(account_id, "1900-01-01", "9999-12-31")
    trade_details = {row["transaction_id"]: row | {
        "workmanship_cost": from_e6(row["workmanship_cost_e6"])}
        for row in c.physical_items.trade_details_for_account(account_id)}
    return render(request, "physical_account.html", account=account, items=items, gram_rows=gram_rows,
                  other_holdings=other_holdings, total=total, owned=owned, held=account_totals.held_for_others(total, owned),
                  rows=[r for r in rows if r.type != DocType.VAL],
                  updates=sorted((r for r in rows if r.type == DocType.VAL), key=lambda r: r.date, reverse=True),
                  trade_details=trade_details, counterparties=c.counterparties.list_active(),
                  references=_references(c, account), cash_accounts=c.accounts.list(active_only=True))


@router.get("/accounts/{account_id:int}/items/new")
async def new_item(request: Request, account_id: int):
    c = container(request)
    account = c.accounts.get(account_id)
    return render(request, "physical_item_form.html", account=account, item=None,
                  references=_references(c, account), values={"name": "", "kind": "Jewelry", "weight": "",
                                                              "karat": "18", "reference_asset_id": "",
                                                              "details": "", "worn": ""})


@router.post("/accounts/{account_id:int}/items/new")
async def create_item(request: Request, account_id: int):
    c = container(request)
    account = c.accounts.get(account_id)
    form = await request.form()
    values = {key: str(form.get(key, "")) for key in ("name", "kind", "weight", "karat", "reference_asset_id", "details")}
    values["worn"] = "1" if form.get("worn") == "1" else ""
    try:
        with settled_save(request, container(request)):
            c.physical_items.create(account_id, values["name"], values["kind"], values["weight"],
                                               int(values["karat"]), int(values["reference_asset_id"]), values["details"],
                                               worn=values["worn"] == "1")
    except (ValueError, LightningError) as exc:
        error = exc if isinstance(exc, LightningError) else LightningError("Choose a matching gold price reference.")
        return render(request, "physical_item_form.html", status_code=400, account=account, item=None,
                      references=_references(c, account), values=values,
                      error=error.message, error_field=error.field or "")
    return redirect(f"/accounts/{account_id}", "Item created. Record a purchase or add what you already own.")


@router.get("/accounts/{account_id:int}/items/{asset_id:int}/edit")
async def edit_item(request: Request, account_id: int, asset_id: int):
    c = container(request)
    account, item = c.accounts.get(account_id), c.physical_items.get(asset_id)
    if item["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "That item belongs to another account.")
    asset = c.assets.get_asset(asset_id)
    values = {"name": asset.name, "kind": item["item_kind"],
              "weight": str(Decimal(item["net_gold_grams_e6"]) / Decimal(1_000_000)),  # not money: grams
              "karat": str(item["karat"]), "reference_asset_id": str(item["reference_asset_id"]),
              "details": item["details"], "worn": "1" if item["worn"] else ""}
    return render(request, "physical_item_form.html", account=account, item=item,
                  references=_references(c, account), values=values)


@router.post("/accounts/{account_id:int}/items/{asset_id:int}/edit")
async def save_item(request: Request, account_id: int, asset_id: int):
    c = container(request)
    account, form = c.accounts.get(account_id), await request.form()
    if c.physical_items.get(asset_id)["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "That item belongs to another account.")
    values = {key: str(form.get(key, "")) for key in ("name", "kind", "weight", "karat", "reference_asset_id", "details")}
    values["worn"] = "1" if form.get("worn") == "1" else ""
    try:
        with settled_save(request, container(request)):
            c.physical_items.update(asset_id, values["name"], values["kind"], values["weight"],
                                    int(values["karat"]), int(values["reference_asset_id"]), values["details"],
                                    worn=values["worn"] == "1")
            c.reevaluations.process_due()
    except (ValueError, LightningError) as exc:
        error = exc if isinstance(exc, LightningError) else LightningError("Choose a matching gold price reference.")
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(error.message, status_code=400, media_type="text/plain")
        return render(request, "physical_item_form.html", status_code=400, account=account,
                      item=c.physical_items.get(asset_id), references=_references(c, account),
                      values=values, error=error.message, error_field=error.field or "")
    if request.headers.get("X-Requested-With") == "fetch":
        return Response("Saved", status_code=204)
    return redirect(f"/accounts/{account_id}", "Item details saved; current reference-based value reflects the new weight or karat.")


@router.post("/accounts/{account_id:int}/items/{asset_id:int}/trade")
async def trade_item(request: Request, account_id: int, asset_id: int):
    c = container(request)
    item, form = c.physical_items.get(asset_id), await request.form()
    if item["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "That item belongs to another account.")
    action = str(form.get("action", "buy"))
    date = str(form.get("date", fmt_date(today())))
    quantity = str(form.get("quantity", "1"))
    total = str(form.get("total", ""))
    fees = str(form.get("fees", "0"))
    cash_id, owner_text = _int(form.get("cash_account_id")), str(form.get("owner", "")).strip()
    notes = str(form.get("notes", ""))
    workmanship = str(form.get("workmanship", "0"))
    try:
        owner = None
        if owner_text:
            party = c.counterparties.resolve(owner_text)
            if not party or not party["active"]:
                raise LightningError("Choose an active saved payee as the item owner.", "owner")
            owner = party["id"]
        if action not in ("buy", "sell", "holding"):
            raise LightningError("Choose Add holding, Purchase, or Sale.", "action")
        if action in ("buy", "sell") and not cash_id:
            raise LightningError("Choose the cash account that paid or received the money.", "cash_account_id")
        submission = None if getattr(c, "is_journal", False) else str(form.get("submission", ""))
        payload = {key: str(form.get(key, "")) for key in
                   ("action", "date", "quantity", "total", "fees", "cash_account_id", "owner", "notes", "workmanship")}
        payload |= {"account": account_id, "asset": asset_id}
        with settled_save(request, c):
            txn = earlier = c.transactions.submitted(submission, payload)  # a resent form returns its first save (2AD)
            if earlier is not None:
                pass
            elif action == "buy":
                def bought():
                    txn = c.investments.buy_total(date, account_id, asset_id, quantity, total, cash_id, notes,
                                                  fees, True, owner)
                    if to_decimal(workmanship or "0") > to_decimal(total or "0"):
                        raise LightningError("Workmanship cannot exceed the total purchase cost.", "workmanship")
                    c.physical_items.record_trade_details(txn.id, asset_id, "BUY", workmanship, notes)
                    return txn
                txn = record_answered(c, form.get("same_payment"), bought)
            elif action == "sell":
                def sold():
                    txn = c.investments.sell_total(date, account_id, asset_id, quantity, total, cash_id, notes,
                                                   fees, True, owner)
                    c.physical_items.record_trade_details(txn.id, asset_id, "SEL", "0", notes)
                    return txn
                txn = record_answered(c, form.get("same_payment"), sold)
            else:
                txn = c.investments.add_holding(account_id, asset_id, quantity, total, date, notes, owner)
                c.physical_items.record_trade_details(txn.id, asset_id, "OPN", "0", notes)
            if earlier is None:
                c.transactions.remember_submission(submission, payload, txn.id)
    except (ValueError, InvalidOperation, LightningError) as exc:
        msg = exc.message if isinstance(exc, LightningError) else "Check the quantity, amount, and date."
        return redirect(f"/accounts/{account_id}", msg)
    return redirect(f"/accounts/{account_id}", f"Saved {txn.ref}.")


@router.post("/accounts/{account_id:int}/items/{asset_id:int}/value")
async def value_item(request: Request, account_id: int, asset_id: int):
    c = container(request)
    form = await request.form()
    try:
        if c.physical_items.get(asset_id)["account_id"] != account_id:
            raise LightningError("That item belongs to another account.")
        with settled_save(request, container(request)):
            c.physical_items.record_valuation(asset_id, str(form.get("date", fmt_date(today()))),
                                              str(form.get("value", "")), str(form.get("notes", "")))
            c.reevaluations.process_due()
    except (ValueError, InvalidOperation, LightningError) as exc:
        msg = exc.message if isinstance(exc, LightningError) else "Enter a valid value and date."
        return redirect(f"/accounts/{account_id}", msg)
    return redirect(f"/accounts/{account_id}", "Dated manual item valuation saved.")


# -- Add gold: one form, one save (r30 G2-G7) -----------------------------------------------------------------
GOLD_KINDS = ("Bar", "Coin", "Jewelry")


def _price_reference(c, karat: int):
    """The reference the karat decides: the same karat's own price, else the 24K one (priced by purity)."""
    rows = [a for a in c.assets.investments(active_only=True)
            if a.exposure.value == "GOLD" and a.purity is not None and a.currency == c.base_currency
            and a.code.startswith(("REF:", "GLD:")) and not a.code.startswith("OTH:")]
    rows.sort(key=lambda a: not a.code.startswith("REF:"))  # a price reference first, never a bar that happens to share the karat
    own = next((a for a in rows if a.purity == Decimal(karat) / Decimal(24)), None)  # not money: purity
    return own or next((a for a in rows if a.purity == Decimal(1)), None)


def _gold_form(request: Request, values: dict, error: LightningError | None = None, status: int = 200):
    c = container(request)
    cash = [a for a in c.accounts.list(active_only=True)
            if a.account_type in (AccountType.BANK, AccountType.CASH, AccountType.CASH_AT_HAND)
            and a.currency == c.base_currency]  # the gold is priced in the profile's currency
    return render(request, "investments/add_gold.html", status_code=status, today_iso=fmt_date(today()), values=values, cash_accounts=cash,
                  kinds=GOLD_KINDS, error=error.message if error else "", error_field=(error.field or "") if error else "")


@router.get("/investments/gold/new")
async def new_gold(request: Request):
    return _gold_form(request, {"kind": "Bar", "name": "", "weight": "", "karat": "24", "pieces": "1", "total": "",
                                "workmanship": "0", "date": fmt_date(today()), "paid_from": "", "notes": ""})


@router.post("/investments/gold/new")
async def create_gold(request: Request):
    c = container(request)
    form = await request.form()
    keys = ("kind", "name", "weight", "karat", "pieces", "total", "workmanship", "date", "paid_from", "notes")
    values = {key: str(form.get(key, "")).strip() for key in keys}
    if form.get("paid_how") == "owned":  # the phone asks this first; the account field stays filled behind it
        values["paid_from"] = "owned"
    try:
        karat = int(values["karat"])
        if values["kind"] not in GOLD_KINDS:
            raise LightningError("Choose bar, coin or jewellery.", "kind")
        reference = _price_reference(c, karat)
        if reference is None:
            raise LightningError("No gold price is set up yet: add one under Prices first.", "karat")
        owned = values["paid_from"] in ("", "owned")
        cash_id = None if owned else _int(values["paid_from"])
        if not owned and not cash_id:
            raise LightningError("Choose where the money came from, or I already own it.", "paid_from")
        pieces, total = values["pieces"] or "1", values["total"] or "0"
        workmanship = values["workmanship"] or "0"
        if to_decimal(workmanship) > to_decimal(total):
            raise LightningError("Workmanship cannot exceed what you paid.", "workmanship")
        submission = None if getattr(c, "is_journal", False) else str(form.get("submission", ""))
        payload = {key: values[key] for key in keys}
        with settled_save(request, c):
            if c.transactions.submitted(submission, payload) is None:
                account = next((a for a in c.accounts.list(active_only=True)
                                if a.account_type == AccountType.PHYSICAL_ASSET and a.currency == c.base_currency), None)
                if account is None:
                    account = c.account_flows.open_account("Gold", "PHYSICAL_ASSET", today().isoformat(), "0")
                item_id = c.physical_items.create(account.id, values["name"], values["kind"], values["weight"], karat,
                                                  reference.id, values["notes"])
                if owned:
                    txn = c.investments.add_holding(account.id, item_id, pieces, total, values["date"], values["notes"], None)
                    c.physical_items.record_trade_details(txn.id, item_id, "OPN", "0", values["notes"])
                else:
                    def bought():
                        txn = c.investments.buy_total(values["date"], account.id, item_id, pieces, total, cash_id,
                                                      values["notes"], "0", True, None)
                        c.physical_items.record_trade_details(txn.id, item_id, "BUY", workmanship, values["notes"])
                        return txn
                    txn = record_answered(c, form.get("same_payment"), bought)
                c.transactions.remember_submission(submission, payload, txn.id)
    except (ValueError, InvalidOperation, LightningError) as exc:
        error = exc if isinstance(exc, LightningError) else LightningError("Check the weight, amount and date.")
        return _gold_form(request, values, error=error, status=400)
    return redirect("/investments", f"Added {values['name']}.")
