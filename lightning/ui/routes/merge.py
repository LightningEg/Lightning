"""Explicit, preview-first merge for duplicate posted cash transactions."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from lightning.core.errors import LightningError
from lightning.transactions.duplicates import payment_like
from ..date_text import day_text
from ..i18n import currency_label
from ..search_index import fmt_amount
from ..web import container, redirect, render, settled_save

router = APIRouter()


@router.get("/transactions/merge-selected")
async def selected_merge(request: Request):
    ids = list(dict.fromkeys(request.query_params.getlist("txn_ids")))
    if len(ids) != 2 or any(not value.isdigit() or len(value) > 19 or not 1 <= int(value) <= 2**63 - 1 for value in ids):  # not money: an id range
        return redirect("/transactions?select=1", "Select two transactions in the register, then choose Merge selected.")
    return redirect(f"/transactions/merge?keep={ids[0]}&drop={ids[1]}")


@router.get("/transactions/same-payment")
async def same_payment(request: Request):
    """The payment an investment form is about to record again, for its question on Save; {} when there is none."""
    c, asked = container(request), request.query_params
    account_id = asked.get("account", "")
    if not account_id.isdigit() or len(account_id) > 18 or asked.get("owner", "").strip():  # not money: an id
        return JSONResponse({})
    try:
        payment = payment_like(c, asked.get("way", ""), int(account_id), asked.get("amount", ""), asked.get("date", ""))
    except (LightningError, ArithmeticError, ValueError):
        return JSONResponse({})  # the form's own save says what is wrong with it
    if payment is None:
        return JSONResponse({})
    account, locale = c.accounts.get(int(account_id)), c.settings.get("locale")
    summary = c.transactions.summarize(payment)
    return JSONResponse({"id": payment.id, "name": payment.counterparty or payment.description,
                         "amount": f"{fmt_amount(abs(summary.amount))} {currency_label(account.currency, locale)}",
                         "day": day_text(payment.date, locale), "account": account.name})


@router.get("/transactions/merge")
async def merge_preview(request: Request):
    keep_id = request.query_params.get("keep", "")
    drop_id = request.query_params.get("drop", "")
    if any(not value.isdigit() or len(value) > 19 for value in (keep_id, drop_id)):
        return render(request, "transactions/merge.html", keep_id=keep_id if keep_id.isdigit() else "",
                      drop_id="", preview=None, error="Select both transaction entries to compare.")
    c = container(request)
    try:
        preview = c.transactions.merge_preview(int(keep_id), int(drop_id))
    except LightningError as exc:
        return render(request, "transactions/merge.html", keep_id=keep_id, drop_id=drop_id, preview=None, error=str(exc))
    context = _context(c, preview)
    return render(request, "transactions/merge.html", keep_id=keep_id, drop_id=drop_id, preview=preview, error="", **context)


@router.post("/transactions/merge")
async def confirm_merge(request: Request):
    form = await request.form()
    keep_id, drop_id = str(form.get("keep_id", "")), str(form.get("drop_id", ""))
    if any(not value.isdigit() or len(value) > 19 for value in (keep_id, drop_id)):
        return render(request, "transactions/merge.html", keep_id="", drop_id="", preview=None,
                      error="Select both transaction entries to compare.", status_code=400)
    c = container(request)
    try:
        with settled_save(request, container(request)):
            merged = c.transactions.merge(int(keep_id), int(drop_id), str(form.get("fingerprint", "")))
    except LightningError as exc:
        try:
            preview = c.transactions.merge_preview(int(keep_id), int(drop_id))
        except LightningError:
            preview = None
        return render(request, "transactions/merge.html", keep_id=keep_id, drop_id=drop_id,
                      preview=preview, error=str(exc), **(_context(c, preview) if preview else {}), status_code=400)
    back = str(form.get("return_to", ""))
    if back:  # a review card's Delete the copy goes back to the queue (3AY8)
        from lightning.ui.row_sheet import return_to
        return redirect(return_to(back), "Copy deleted.")
    return redirect(f"/transactions/{merged.id}", f"Merged duplicate into {merged.ref}.")


def _context(c, preview):
    if preview is None:
        return {}
    def account_names(txn):
        names = []
        for line in txn.lines:
            name = c.accounts.get(line.account_id).name
            if name not in names:
                names.append(name)
        return names
    return {"keep_accounts": account_names(preview.keep), "drop_accounts": account_names(preview.drop),
            "keep_summary": c.transactions.summarize(preview.keep),
            "drop_summary": c.transactions.summarize(preview.drop)}
