"""Download only the records explicitly selected in a list."""

from __future__ import annotations

import csv
from io import StringIO

from fastapi import APIRouter, Request
from fastapi.responses import Response

from lightning.core.errors import NotFoundError, ValidationError
from ..web import container, render, saved_locale

router = APIRouter(prefix="/exports")


@router.get("/all")
async def all_data(request: Request):
    from lightning.workflows.data_export import export_all
    chosen = request.query_params.get("format")
    if not chosen:
        return render(request, "exports/all.html", chosen="xlsx")
    try:
        data, filename, media = export_all(container(request), chosen)
    except ValueError as exc:
        return render(request, "exports/all.html", chosen=chosen, error=str(exc), status_code=400)
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"',
                                                  "Cache-Control": "no-store"})


MAX_EXPORT = 10_000  # PC P7: was 1,000; a year of rows fits


def _selected(form, field: str) -> set[int]:
    values = form.getlist(field)
    if not values or len(values) > MAX_EXPORT or any(not str(value).isdigit() or int(value) < 1 for value in values):
        raise ValidationError("Select between 1 and 10,000 records to export.")
    return {int(value) for value in values}


def _safe_text(value) -> str:
    value = str(value or "")
    # CSV quoting does not prevent spreadsheet formulas from executing.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _csv(filename: str, headings: tuple[str, ...], rows: list[tuple]) -> Response:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headings)
    writer.writerows(rows)
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Cache-Control": "no-store"})


@router.post("/transactions")
async def transactions(request: Request):
    c = container(request)
    ids = _selected(await request.form(), "txn_ids")
    rows = []
    if any(key > 9_223_372_036_854_775_807 for key in ids):
        raise NotFoundError("Transaction not found.")
    transactions = c.transactions.get_many(sorted(ids))
    if len(transactions) != len(ids):
        raise NotFoundError("Transaction not found.")
    for txn_id in sorted(ids):
        txn = transactions[txn_id]
        for line in sorted(txn.lines, key=lambda item: item.line_no):
            account = c.accounts.get(line.account_id)
            asset = c.assets.get_asset(line.asset_id)
            rows.append((txn.id, txn.ref, txn.date, txn.type.value, txn.status.value, txn.source.value,
                         _safe_text(txn.counterparty), _safe_text(txn.description), _safe_text(txn.notes),
                         line.line_no, account.id, _safe_text(account.name), account.currency,
                         asset.id, _safe_text(asset.name), _safe_text(asset.code),
                         line.category_id or "", _safe_text(c.categories.display_name(line.category_id)) if line.category_id else "",
                         line.effect.value, str(line.quantity), str(line.unit_price), str(line.amount),
                         str(line.fx_rate), str(line.amount_base), c.base_currency,
                         _safe_text(line.memo), line.owner_id or ""))
    return _csv("lightning-transactions.csv", ("transaction_id", "reference", "date", "type", "status", "source",
                "counterparty", "description", "notes", "line_no", "account_id", "account", "account_currency",
                "asset_id", "asset", "asset_code", "category_id", "category", "effect", "quantity",
                "unit_price", "amount", "fx_rate", "amount_base", "base_currency", "line_memo", "owner_id"), rows)


@router.post("/categories")
async def categories(request: Request):
    c = container(request)
    ids = _selected(await request.form(), "category_ids")
    rows = []
    recurring = c.budgets.recurring_income_ids()
    one_offs = c.budgets.one_off_ids(with_children=False)
    for category_id in sorted(ids):
        cat = c.categories.get(category_id)
        parent = c.categories.get(cat.parent_id) if cat.parent_id else None
        rows.append((cat.id, _safe_text(cat.code), _safe_text(cat.name), cat.parent_id or "",
                     _safe_text(parent.name) if parent else "", cat.depth, cat.direction.value,
                     cat.movement.value, cat.scope.value if cat.scope else "",
                     cat.income_class.value if cat.income_class else "",
                     cat.family.value if cat.family else "", "yes" if cat.active else "no",
                     "yes" if cat.is_system else "no", "yes" if cat.default_reimbursable else "no",
                     "yes" if cat.id in recurring else "no", "yes" if cat.id in one_offs else "no"))
    return _csv("lightning-categories.csv", ("category_id", "code", "name", "parent_id", "parent",
                "level", "direction", "movement", "scope", "income_class", "family", "active",
                "system", "default_reimbursable", "recurring_income", "one_off"), rows)


@router.post("/reevaluations")
async def reevaluations(request: Request):
    c = container(request)
    ids = _selected(await request.form(), "entry_ids")
    selected = c.reevaluations.history(limit=len(ids), entry_ids=ids)
    if len(selected) != len(ids):
        raise ValidationError("One or more selected value updates no longer exist. Refresh the page and select again.")
    rows = [(row["id"], row["date"], row["reason"], row["status"], row["account_id"],
             _safe_text(row["account_name"]), row["asset_id"], _safe_text(row["asset_name"]),
             row["owner_id"] or "", _safe_text(row["owner_name"]),
             *(str(row[key]) if row[key] is not None else "" for key in
               ("units_e6", "price_e6", "value_base_e6", "return_base_e6")),
             row["currency"], c.base_currency, _safe_text(row["price_source"]), "yes" if row["needs_price"] else "no",
             row["journal_transaction_id"] or "", _safe_text(row["ref"])) for row in selected]
    return _csv("lightning-reevaluations.csv", ("entry_id", "date", "reason", "status", "account_id",
                "account", "asset_id", "asset", "owner_id", "held_for", "units", "price", "value_base",
                "return_base", "currency", "base_currency", "price_source", "needs_price", "journal_transaction_id",
                "journal_reference"), rows)


@router.get("/views/{view_id:int}")
async def saved_view(request: Request, view_id: int):
    c = container(request)
    try:
        raw_scope = request.query_params.get("account_id", "").strip()
        if raw_scope and (not raw_scope.isdigit() or int(raw_scope) < 1):
            raise ValueError("Choose a valid account.")
        scope = c.accounts.get(int(raw_scope)).id if raw_scope else None
        view = c.saved_views.get(view_id, scope)
        report = c.saved_views.report(view)
    except ValueError:
        raise ValidationError("Choose a valid account.")
    rows = [(row.date, row.ref, row.type, _safe_text(row.account_label),
             _safe_text(row.counterparty or row.description), _safe_text(row.category_label),
             _safe_text(row.notes), str(row.amount), row.currency, str(row.amount_base))
            for row in report["rows"]]
    return _csv(f"lightning-view-{view_id}.csv",
                ("date", "reference", "type", "account", "counterparty", "category", "notes",
                 "amount", "currency", "amount_base"), rows)


@router.get('/import')
async def import_workbook_page(request: Request):
    return _import_page(request)


@router.get('/import/copy')
async def import_copy_page(request: Request):
    """Only the upload of a complete Lightning workbook, for a new profile; the posts are the same door as above."""
    return _import_page(request, copy=True)


def _import_page(request, **context):
    from lightning.ui.phone.start import running
    from lightning.workflows.ai_prompts import old_records_prompt
    c = container(request)
    prompt = old_records_prompt(c.categories.tree(), c.transactions.base_currency, arabic=saved_locale(request) == 'ar')
    return render(request, 'exports/import.html', old_records=prompt, setting_up=running(c), **context)


@router.get('/import/template')
async def import_workbook_template(request: Request):
    """The workbook a new, empty profile would export. It is made from an empty ledger in memory, never this profile's,
    so it downloads wherever you ask for it and holds none of your records."""
    from lightning.bootstrap import build
    from lightning.workflows.data_export import export_all
    blank = build(":memory:")
    try:
        data, _, media = export_all(blank, 'xlsx')
    finally:
        blank.db.close()
    return Response(data, media_type=media, headers={'Content-Disposition': 'attachment; filename="lightning-onboarding-template.xlsx"', 'Cache-Control': 'no-store'})


def _refusal(exc):
    """The message and the lines to fix. One line alone stands in the list, not in the message too."""
    lines = getattr(exc, 'shown', [])
    return {'error': 'Nothing was imported.' if len(lines) == 1 else str(exc), 'problems': lines}


def _full_preview(request, c, data):
    """The review of a complete workbook, with the token that confirms exactly these bytes."""
    import base64
    import hashlib
    import secrets
    import time
    from lightning.ui.phone.start import running
    from lightning.workflows import replace_records
    from lightning.workflows.workbook_import import prepare_import, review_summary
    pending = getattr(request.app.state, 'workbook_import_tokens', {})
    pending = {key: value for key, value in pending.items() if value[1] > time.monotonic()}
    request.app.state.workbook_import_tokens = pending
    replacing = replace_records.can_replace(c) and not replace_records.unused(c)
    if replacing and getattr(request.state, 'secure_profiles', False) and not getattr(request.state, 'goes_back', False):
        raise ValueError('Load this file on the device your records live on.')
    tables = prepare_import(c, data, replacing=replacing)
    review = None
    if replacing:
        from lightning.bootstrap import build
        blank = build(':memory:')
        try:
            review = replace_records.compare(c, tables, blank)
        finally:
            blank.db.close()
    if len(pending) >= 8:
        pending.pop(next(iter(pending)))
    token = secrets.token_urlsafe(32)
    pending[token] = (hashlib.sha256(data).hexdigest(), time.monotonic() + 900, id(c.db),  # not money: seconds
                      review.stamp if review else None)
    return render(request, 'exports/import.html', preview=review_summary(tables), review=review, setting_up=running(c),
                  token=token, payload=base64.b64encode(data).decode('ascii'))


@router.post('/import')
async def preview_workbook_import(request: Request):
    import base64
    import hashlib
    import time
    from lightning.ui.phone.start import brought_file
    from lightning.workflows.workbook_import import MAX_UPLOAD, confirm_import, workbook_kind
    c = container(request)
    try:
        form = await request.form(max_part_size=MAX_UPLOAD * 2)  # not money: bytes
        action = form.get('action', 'preview')
        pending = getattr(request.app.state, 'workbook_import_tokens', {})
        pending = {key: value for key, value in pending.items() if value[1] > time.monotonic()}
        request.app.state.workbook_import_tokens = pending
        if action == 'confirm':
            try:
                data = base64.b64decode(str(form.get('payload', '')), validate=True)
            except ValueError:
                raise ValueError('The preview expired. Upload the workbook again.') from None
            token = str(form.get('token', ''))
            saved = pending.pop(token, None)
            if not saved or saved[0] != hashlib.sha256(data).hexdigest() or saved[2] != id(c.db):
                raise ValueError('The preview expired or the file changed. Upload the workbook again.')
            if saved[3] is not None:
                from lightning.workflows.replace_records import replace
                count, kept = replace(c, data, saved[3])
                return render(request, 'exports/import.html', imported=count, kept=kept.name, go_on=brought_file(c))
            count = confirm_import(c, data)
            return render(request, 'exports/import.html', imported=count, go_on=brought_file(c))
        upload = form.get('workbook')
        if upload is None or not hasattr(upload, 'read'):
            raise ValueError('Choose an Excel .xlsx workbook.')
        data = await upload.read(MAX_UPLOAD + 1)  # not money: bytes
        if workbook_kind(data) == 'starter':  # one door: the short workbook goes to its own review
            return _starter_preview(request, c, data)
        return _full_preview(request, c, data)
    except ValueError as exc:
        return _import_page(request, **_refusal(exc), status_code=400)


# ---------------------------------------------------------------- the starter workbook (NF-7AC4)
_STARTER_SHOWN = 30


def _starter_state(request):
    import time
    state = getattr(request.app.state, 'starter_tokens', {})
    state = {k: v for k, v in state.items() if v['expires'] > time.monotonic()}
    request.app.state.starter_tokens = state
    return state


@router.get('/starter')
async def starter_page(request: Request):
    return render(request, 'exports/starter.html')


@router.get('/starter/template')
async def starter_template(request: Request):
    from lightning.workflows.starter_workbook import starter_workbook
    return Response(starter_workbook(container(request)),
                    media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="lightning-starter-workbook.xlsx"', 'Cache-Control': 'no-store'})


@router.get('/starter/result/{token}')
async def starter_result(request: Request, token: str):
    saved = _starter_state(request).get(token)
    if not saved or 'result' not in saved or saved['db'] != id(container(request).db):
        raise NotFoundError('This download expired. Import the workbook again to get a new one.')
    return Response(saved['result'], media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="lightning-starter-workbook-with-codes.xlsx"', 'Cache-Control': 'no-store'})


def _starter_preview(request, c, data):
    """The review of a starter workbook, with the token that confirms exactly these bytes."""
    import base64
    import hashlib
    import secrets
    import time
    from lightning.workflows import starter_import
    state = _starter_state(request)
    preview = starter_import.prepare(c, data)
    if len(state) >= 8:
        state.pop(next(iter(state)))
    token = secrets.token_urlsafe(32)
    state[token] = {'sha': hashlib.sha256(data).hexdigest(), 'expires': time.monotonic() + 900, 'db': id(c.db)}  # not money: seconds
    return render(request, 'exports/starter.html', preview=preview, token=token, shown=_STARTER_SHOWN,
                  payload=base64.b64encode(data).decode('ascii'))


@router.post('/starter')
async def preview_starter_import(request: Request):
    import base64
    import hashlib
    import secrets
    import time
    from lightning.core.errors import LightningError
    from lightning.ui.phone.start import brought_file
    from lightning.workflows import starter_import
    from lightning.workflows.starter_result import result_for
    from lightning.workflows.workbook_import import MAX_UPLOAD, workbook_kind
    c = container(request)
    try:
        form = await request.form(max_part_size=MAX_UPLOAD * 2)  # not money: bytes
        state = _starter_state(request)
        if form.get('action') == 'confirm':
            try:
                data = base64.b64decode(str(form.get('payload', '')), validate=True)
            except ValueError:
                raise ValueError('The preview expired. Upload the workbook again.') from None
            saved = state.pop(str(form.get('token', '')), None)
            if not saved or saved['sha'] != hashlib.sha256(data).hexdigest() or saved['db'] != id(c.db):
                raise ValueError('The preview expired or the file changed. Upload the workbook again.')
            result = starter_import.confirm(c, data)  # the same bytes, read again: the profile may have changed
            token = secrets.token_urlsafe(32)
            state[token] = {'result': result_for(c, result), 'expires': time.monotonic() + 900, 'db': id(c.db)}  # not money: seconds
            return render(request, 'exports/starter.html', done=result, token=token, shown=_STARTER_SHOWN, go_on=brought_file(c))
        upload = form.get('workbook')
        if upload is None or not hasattr(upload, 'read'):
            raise ValueError('Choose an Excel .xlsx workbook.')
        data = await upload.read(MAX_UPLOAD + 1)  # not money: bytes
        if workbook_kind(data) == 'full':  # one door: the complete workbook goes to its own review
            return _full_preview(request, c, data)
        return _starter_preview(request, c, data)
    except (ValueError, LightningError) as exc:
        if getattr(exc, 'shown', None):  # a complete workbook uploaded here: its list of what to fix has one place
            return _import_page(request, copy=True, **_refusal(exc), status_code=400)
        return render(request, 'exports/starter.html', error=str(exc), status_code=400)
