"""PC big actions (owner, 2026-10-28): one Import page for every statement (P8) and Find and replace on the
transaction list (P7). Both reuse the services the per-account pages already use; deletes stay restorable."""
from __future__ import annotations

import hashlib
import json
import re

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from lightning.core.errors import LightningError
from lightning.core.plural import counted
from lightning.transactions.domain import TxnFilter

from ..web import container, redirect, render, settled_save

router = APIRouter()

IMPORTABLE = ("BANK", "CASH", "CREDIT_CARD")
FIELDS = ("counterparty", "notes")


def guess_account(file_name: str, accounts) -> int | None:
    """The account a statement file belongs to: its last four digits in the name first, then its name."""
    text = file_name.casefold()
    digits = set(re.findall(r"\d{4}", text))
    for account in accounts:
        if account.last4 and account.last4 in digits:
            return account.id
    for account in accounts:
        words = [w for w in re.split(r"\W+", f"{account.institution} {account.name}".casefold()) if len(w) > 2]
        if words and any(w in text for w in words):
            return account.id
    return None


@router.get("/import")
async def import_page(request: Request):
    c = container(request)
    accounts = [a for a in c.accounts.list(active_only=True) if getattr(a.account_type, "value", a.account_type) in IMPORTABLE]
    waiting = c.bank_imports.waiting_all()
    return render(request, "import.html", accounts=accounts, batches=c.bank_imports.history(), waiting=waiting)


@router.post("/import/{batch_id:int}/undo")
async def undo_batch(request: Request, batch_id: int):
    c = container(request)
    ids = c.bank_imports.created_transactions(batch_id)
    if not ids:
        return redirect("/import", "Nothing from this file is left to undo.")
    try:
        with settled_save(request, container(request)):
            count = c.transactions.delete_many(ids)
    except LightningError as exc:
        return redirect("/import", exc.message)
    return redirect("/import", f"Undid the import: deleted {count} entr{'ies' if count != 1 else 'y'}. You can restore them from history.")


def _word(find: str) -> re.Pattern:
    """The text as a whole word or phrase, any case: "ali" finds "Ali" and "Ali Hassan", never "Khalil"."""
    return re.compile(rf"(?<!\w){re.escape(find)}(?!\w)", re.I)


def _plan(c, form, field, find, new):
    account = str(form.get("account_id", "")).strip()
    filters = TxnFilter(account_id=int(account) if account.isdigit() else None,
                        date_from=str(form.get("date_from", "")).strip() or None,
                        date_to=str(form.get("date_to", "")).strip() or None)
    chosen = None
    if "txn_ids" in form:
        chosen = {int(v) for v in form.getlist("txn_ids") if str(v).isdigit()}
    if "scope" in form:
        scope = {int(v) for v in str(form["scope"]).split(",") if v.isdigit()}
        chosen = scope if chosen is None else chosen & scope
    word = _word(find)
    rows = {key: text for key, text in c.transactions.editable_text(filters, field, chosen).items()
            if word.search(text)}
    stamp = hashlib.sha256(json.dumps([field, find, new, rows]).encode()).hexdigest()
    return rows, stamp


def _replace(text: str, find: str, new: str) -> str:
    return _word(find).sub(lambda _: new, text)


@router.post("/transactions/find-replace")
async def find_replace(request: Request):
    """Find text in payees or notes and replace it on every eligible match, as one bulk edit."""
    c = container(request)
    form = await request.form()
    field = str(form.get("field", "counterparty"))
    find, new = str(form.get("find", "")).strip(), str(form.get("replace", "")).strip()
    back = str(form.get("back", ""))
    destination = back if back.startswith("/") and not back.startswith("//") else "/transactions"
    if field not in FIELDS or not find:
        return redirect(destination, "Type the text to find.")
    changed = skipped = 0
    try:
        with settled_save(request, c):
            rows, stamp = _plan(c, form, field, find, new)
            if ("preview" in form or "require_preview" in form) and form.get("preview") != stamp:
                raise LightningError("The entries changed. Check them again.")
            if not rows:
                raise LightningError(f"No payee or note contains “{find}”.")
            groups: dict[str, list[int]] = {}
            word = _word(find)
            for key, old in rows.items():
                groups.setdefault(word.sub(lambda _: new, old), []).append(key)
            for value, ids in groups.items():
                if field == "counterparty" and value and not c.counterparties.resolve(value):
                    c.counterparties.create(value)   # the user typed it on purpose: a new saved payee
                done, left = c.transactions.bulk_update(ids, {field: value})
                changed, skipped = changed + len(done), skipped + len(left)  # not money: counts
    except LightningError as exc:
        return redirect(destination, exc.message)
    message = f"Replaced “{find}” on {counted(changed, 'row', 'rows')}."
    if skipped:
        message += f" {skipped} left as they were (transfers and investment rows)."  # not money: text
    return redirect(destination, message)


@router.post("/transactions/find-replace/preview")
async def find_replace_preview(request: Request):
    """What a replace would do, before it does it: how many rows change, a few old -> new examples, and how many of the
    selected rows do not contain the text (F7, r24). Writes nothing."""
    c = container(request)
    form = await request.form()
    field = str(form.get("field", "counterparty"))
    find, new = str(form.get("find", "")).strip(), str(form.get("replace", "")).strip()
    chosen = {int(v) for v in form.getlist("txn_ids") if str(v).isdigit()}
    if field not in FIELDS or not find:
        return JSONResponse({"count": 0, "selected": len(chosen), "examples": []})
    rows, stamp = _plan(c, form, field, find, new)
    seen, examples = set(), []
    for old in rows.values():
        if old not in seen and len(examples) < 3:
            seen.add(old)
            examples.append([old, _replace(old, find, new)])
    return JSONResponse({"preview": stamp, "count": len(rows), "selected": len(chosen) or len(rows), "examples": examples})
