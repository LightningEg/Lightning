"""Pays back (NF-12AT): the expenses a payment pays back, chosen from one list wherever money back is entered or
found. The list, the sentence that names the choice and its total all come from `PayBacks`; nothing is added up here."""
from __future__ import annotations

from fastapi import APIRouter, Request

from lightning.core.dates import fmt_date, parse_date, today
from lightning.core.errors import LightningError, NotFoundError, ValidationError
from lightning.core.money import to_decimal

from ..i18n import translate
from ..web import container, redirect, render, settled_save

router = APIRouter(prefix="/paybacks")


def _ids(values) -> list[int]:
    return [int(value) for value in values if str(value).isdigit()][:200]


def ticked(form) -> list[int]:
    """The ticked expenses of a form in the order they were ticked (``pays_order``); one it does not name was last."""
    order = {key: place for place, key in enumerate(_ids(str(form.get("pays_order") or "").split(",")))}
    return sorted(_ids(form.getlist("pays_back")), key=lambda key: order.get(key, len(order)))


def safe_return(value) -> str:
    value = str(value or "")
    return value if value.startswith("/") and value[1:2] not in ("/", "\\") else "/reimbursements"


@router.get("/choices")
async def choices(request: Request):
    """The rows for the Add sheet's *Pays back*: asked again when the category, the date, the amount or a tick changes."""
    c, asked = container(request), request.query_params
    preview = None
    try:
        if str(asked.get("category_id", "")).isdigit():
            day = fmt_date(parse_date(asked.get("date") or fmt_date(today()), "date"))
            amount = to_decimal(asked["amount"], "amount") if asked.get("amount") else None
            preview = c.paybacks.preview(int(asked["category_id"]), day, amount, _ids(asked.getlist("pays_back")))
    except (LightningError, ValueError):
        preview = None  # a half-typed date or amount: the row waits
    return render(request, "partials/pays_back_choices.html", preview=preview)


def _page(request: Request, payment_id: int, picked=None, error: LightningError | None = None):
    c = container(request)
    txn = c.transactions.get(payment_id)
    return render(request, "paybacks.html", status_code=400 if error else 200, txn=txn,
                  preview=c.paybacks.payment_preview(payment_id, picked),
                  return_to=safe_return(request.query_params.get("return_to")), error=error.message if error else "")


@router.get("/{payment_id:int}/choices")
async def payment_choices(request: Request, payment_id: int):
    """A saved payment's rows and balance after a tick; the ticks arrive in the order they were made."""
    preview = container(request).paybacks.payment_preview(payment_id, _ids(request.query_params.getlist("pays_back")))
    return render(request, "partials/pays_back_choices.html", preview=preview)


@router.get("/{payment_id:int}")
async def payback_page(request: Request, payment_id: int):
    try:
        return _page(request, payment_id)
    except NotFoundError:
        raise
    except LightningError as exc:
        return redirect(f"/transactions/{payment_id}", exc.message)


@router.post("/{payment_id:int}/undo")
async def undo_match(request: Request, payment_id: int):
    """Undo on a refund Lightning linked by itself: it waits in Link money back again and is not linked again."""
    c = container(request)
    with settled_save(request, c):
        c.paybacks.set_links(payment_id, [])
    return redirect("/reimbursements", "Link removed.")


@router.post("/{payment_id:int}")
async def save_payback(request: Request, payment_id: int):
    c = container(request)
    form = await request.form()
    picked = ticked(form)
    try:
        if form.get("sent") != "1":
            raise ValidationError("That request was not complete.", "pays_back")
        with settled_save(request, c):
            links = c.paybacks.set_links(payment_id, picked)
    except LightningError as exc:
        return _page(request, payment_id, picked, exc)
    locale = c.settings.get("locale") or "en"
    return redirect(safe_return(form.get("return_to")), translate("Linked." if links else "Link removed.", locale))
