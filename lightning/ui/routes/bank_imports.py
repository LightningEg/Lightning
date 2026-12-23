from __future__ import annotations

import base64
from hashlib import sha256
import json
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from decimal import Decimal, InvalidOperation

from lightning.core.dates import today
from lightning.workflows.market_prices import fill_followed
from lightning.import_reconcile import balance_gaps
from lightning.bank_import_rows import staged_amount, staged_total
from lightning.bank_imports import OPTIONAL, REQUIRED, SEPARATE_AMOUNT_FIELDS, decode_csv
from lightning.core.errors import LightningError, ValidationError
from lightning.core.limits import (MAX_CSV_MAPPING_REQUEST_BYTES, MAX_IMPORT_REVIEW_REQUEST_BYTES,
                                   MAX_WORKSHEET_REQUEST_BYTES, MAX_STATEMENT_DOCUMENT_BYTES,
                                   MAX_STATEMENT_UPLOAD_FILES)
from lightning.core.money import ZERO, fmt
from lightning.core.plural import counted
from lightning.sync.journal.proxy import PendingOnHome
from lightning.workflows.ai_prompts import bank_category_prompt, rejected_csv_prompt

from ..web import container, redirect, render, settled_save

router = APIRouter(prefix="/accounts")

# Journal proposals have a 64 KiB signed-message ceiling and carry CSV bytes as
# base64. Keep the decoded attachment below the command protocol's 40 KiB cap.
MAX_JOURNAL_CSV_COMMAND_BYTES = 40 * 1024  # not money: bytes


def _budget_import_feedback(c, batch_id: int) -> str:
    impacts = []
    for month, category_ids in c.bank_imports.posted_spending_categories(batch_id).items():
        view = c.budgets.month_view(month, schedule=c.schedules.view())
        budget_lines = {line.category_id: line for section in view.sections for line in section.lines}
        for category_id in category_ids:
            line = budget_lines.get(category_id)
            if line:
                shown = line
                if shown.remaining is None and shown.covered:
                    parent = c.categories.get(category_id).parent_id
                    while parent:
                        ancestor = budget_lines.get(parent)
                        if ancestor and ancestor.remaining is not None:
                            shown = ancestor
                            break
                        parent = c.categories.get(parent).parent_id
                status = (f"{fmt(shown.remaining)} {c.base_currency} left" if shown.remaining is not None
                          else ("inside a group limit" if line.covered else "unplanned"))
                impacts.append(f"{line.name} ({status})")
    return f" Budget · {', '.join(impacts[:3])}." if impacts else ""

def _categories(c):
    return [{"id": cat.id, "name": cat.name,
             "group": c.categories.get(cat.parent_id).name if cat.parent_id else "Other",
             "label": c.categories.display_name(cat.id)} for cat in c.categories.pickable()]


def _quick_picks(c) -> str:
    """NF-7AB5: three categories for money out and three for money in, the person's most used first, then the
    first pickable ones of that direction, as JSON for quick mode's 1-3 buttons."""
    from lightning.categories.domain import Direction
    pickable = list(c.categories.pickable())
    names = {cat.id: c.categories.display_name(cat.id) for cat in pickable}
    common = c.transactions.common_categories(3)
    picks = {}
    for kind, direction in (("out", Direction.OUT), ("in", Direction.IN)):
        ids = [i for i in common[kind] if i in names]
        ids += [cat.id for cat in pickable if cat.direction in (direction, Direction.BOTH) and cat.id not in ids  # not money
                and cat.parent_id is not None][:3 - len(ids)]  # not money
        picks[kind] = [{"id": i, "name": names[i]} for i in ids[:3]]
    return json.dumps(picks, ensure_ascii=False)


def _ai_reference(c):
    return {"counterparties": [party["name"] for party in c.counterparties.list_active()],
            "categories": _categories(c)}


def _ai_prompt(account, reference):
    cats = "\n".join(f"- {item['label']} (id: {item['id']})" for item in reference["categories"])
    parties = "\n".join(f"- {name}" for name in reference["counterparties"])
    return f'''Prepare an account statement CSV for review and import into Lightning.
Account: {account.name}
Currency: {account.currency}

Return a standard UTF-8 CSV file with a header row, using exactly this canonical schema: Date,Amount,Counterparty,Category,Notes,Reference. Date and Amount are required; the remaining columns are optional and may be blank. Date must use YYYY-MM-DD. If the source only has separate inflow/outflow columns, the importer also accepts Date,Inflow,Outflow instead of Amount; each row must have a value in exactly one of those amount columns, with no Amount column.

Quote CSV fields when needed to preserve commas, quotes, or line breaks. Preserve the source dates and amount values in meaning; do not change currency, round, or infer missing values. Express direction as the account's perspective: money into the account is positive and money out is negative. For separate columns, place nonnegative values in Inflow or Outflow respectively. Keep optional values only when present in the source. Reference is an optional source transaction identifier. Do not add unsupported columns.

Match Category only to the exact pickable category labels below. Match Counterparty only when the source supports a confident match to one of the existing active names below; do not invent matches or create names. Leave unknown or ambiguous categories blank (and leave unknown counterparties unchanged or blank if absent). Do not use category IDs as CSV values.

Existing active counterparties:\n{parties or '- (none)'}

Pickable categories:\n{cats or '- (none)'}

Statements from Egyptian banks and wallets often use Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩) and day-first dates: write digits as 0-9 and dates as YYYY-MM-DD. If a date could be read two ways (05/06/2026), ask me which order the source uses before converting. Keep Arabic names as written. Opening and closing balances, running balances and totals are not transactions: leave them out and tell me which rows you left out. If the source holds more than one account or currency, ask me which one this file is for.

Return only the CSV, then list every row you were unsure about so I can check it in Lightning's review. Review every output row against the source before confirming the import. Do not claim the import is complete.'''


def _first_import_prompt(c, account):
    """On the first import into an account: map the bank's own category words to the person's categories."""
    if c.bank_imports.has_posted_import(account.id):
        return ""
    return bank_category_prompt(account.institution or account.name, account.currency,
                                [item["label"] for item in _categories(c)])


def _rejected_prompt(account, headers, problems, failing=0):
    """A statement that did not read: its header, what failed on which line, and the schema. No values from any row."""
    return rejected_csv_prompt(account.name, account.currency, headers, problems, failing)


def _review_form_max_fields(row_count: int) -> int:
    # Allow for row choices and group metadata within the HTTP confirmation limit.
    return max(1_000, row_count * 12 + 100)  # not money: form field count


@router.get("/{account_id:int}/import")
async def import_page(request: Request, account_id: int):
    c = container(request)
    return _render_upload(request, c, account_id)


def _waiting_imports(c, account_id: int) -> list[dict]:
    return c.bank_imports.waiting(account_id)


def _split_note(c, account_id: int, filenames) -> str:
    """IT-7Z2: rows of the file that belong to another of your accounts wait in that account's own review."""
    names = {str(name)[:255] for name in filenames}
    parts = [f"{c.accounts.get(w['account_id']).name} ({w['waiting']})" for w in c.bank_imports.waiting_all()
             if w["file_name"] in names and w["account_id"] != account_id]
    return ("Rows for other accounts are waiting in their own reviews: " + ", ".join(parts) + ".") if parts else ""


def _render_upload(request, c, account_id, *, error="", status_code=200):
    from lightning.workflows.ai_prompts import pdf_to_csv_prompt
    account = c.accounts.get(account_id)
    return render(request, "bank_import_upload.html", account=account, waiting=_waiting_imports(c, account_id),
                  pdf_prompt=pdf_to_csv_prompt(account.currency), ai_prompt=_ai_prompt(account, _ai_reference(c)), category_prompt=_first_import_prompt(c, account),
                  error=error, status_code=status_code)


@router.get("/{account_id:int}/import/ai-reference.json")
async def ai_reference(request: Request, account_id: int):
    c = container(request)
    account = c.accounts.get(account_id)
    return JSONResponse({"account": account.name, "currency": account.currency, **_ai_reference(c)},
                        headers={"Content-Disposition": 'attachment; filename="lightning-import-reference.json"',
                                 "Cache-Control": "no-store"})


@router.get("/{account_id:int}/import/ai-template.csv")
async def ai_template(request: Request, account_id: int):
    container(request).accounts.get(account_id)
    return PlainTextResponse("Date,Amount,Counterparty,Category,Notes,Reference\r\n",
                             media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="lightning-import-template.csv"'})


def _lightning_columns(headers: list[str]) -> bool:
    """The file uses Lightning's own column names, so its columns need no matching."""
    return "Date" in headers and "Amount" in headers and set(headers) <= {*REQUIRED, *OPTIONAL}


@router.post("/{account_id:int}/import")
async def upload(request: Request, account_id: int):
    c = container(request)
    form = await request.form(max_files=MAX_STATEMENT_UPLOAD_FILES)
    upload_files = [item for item in form.getlist("file") if getattr(item, "filename", "")]
    if not upload_files:
        return _render_upload(request, c, account_id, error="Choose at least one statement file.", status_code=400)
    files, total = [], 0
    for item in upload_files:
        data = await item.read(MAX_STATEMENT_DOCUMENT_BYTES + 1)  # not money: bytes
        total += len(data)  # not money: bytes
        if total > MAX_STATEMENT_DOCUMENT_BYTES:
            return _render_upload(request, c, account_id, error="Statement uploads must total 8 MB or less. Upload fewer files or a shorter period.", status_code=400)
        files.append({"filename": item.filename, "data": data})
    return _prepare_upload(request, c, account_id, files, encoding=str(form.get("encoding", "auto")))


def _raw_bundle(files):
    return [{"filename": item["filename"], "payload": base64.b64encode(item["data"]).decode("ascii")} for item in files]


def _read_sheet_bundle(raw):
    """The continuation is client supplied; validate shape and aggregate bytes before workbook parsing."""
    try:
        if len(str(raw)) > MAX_WORKSHEET_REQUEST_BYTES:
            raise ValueError
        bundle = json.loads(str(raw))
        if not isinstance(bundle, list) or not 1 <= len(bundle) <= MAX_STATEMENT_UPLOAD_FILES:
            raise ValueError
        total, files = 0, []
        for item in bundle:
            if not isinstance(item, dict) or not isinstance(item.get("filename"), str) or not isinstance(item.get("payload"), str):
                raise ValueError
            if not item["filename"] or len(item["filename"]) > 255 or len(item["payload"]) > MAX_WORKSHEET_REQUEST_BYTES:
                raise ValueError
            data = base64.b64decode(item["payload"], validate=True)
            total += len(data)  # not money: bytes
            if total > MAX_STATEMENT_DOCUMENT_BYTES:
                raise ValueError
            files.append({"filename": item["filename"], "data": data})
        return files
    except (ValueError, TypeError):
        raise ValidationError("These statement files could not be read. Upload them again.", "file") from None


@router.post("/{account_id:int}/import/sheets")
async def choose_sheets(request: Request, account_id: int):
    c = container(request)
    form = await request.form(max_files=0, max_fields=100, max_part_size=MAX_WORKSHEET_REQUEST_BYTES)
    try:
        files = _read_sheet_bundle(form.get("bundle", ""))
        sheets = {i: str(form.get(f"sheet_{i}", "")) for i in range(len(files)) if f"sheet_{i}" in form}
        return _prepare_upload(request, c, account_id, files, encoding=str(form.get("encoding", "auto")), sheets=sheets)
    except LightningError as exc:
        return _render_upload(request, c, account_id, error=exc.message, status_code=400)


def _prepare_upload(request, c, account_id, files, *, encoding="auto", sheets=None):
    from lightning.statement_files import read_statement, WorksheetSelectionRequired
    sheets = sheets or {}
    try:
        normalized, choices = [], []
        for index, item in enumerate(files):
            try:
                chosen = sheets.get(index)
                data = read_statement(item["filename"], item["data"], c.accounts.get(account_id).currency,
                                      sheet_name=chosen, encoding=encoding)
            except WorksheetSelectionRequired as exc:
                choices.append({"index": index, "filename": item["filename"], "sheets": exc.sheets})
                continue
            filename = item["filename"] + (f" [{chosen}]" if chosen else "")  # not money: text
            normalized.append((filename, data))
        if choices:
            return render(request, "bank_import_sheets.html", account=c.accounts.get(account_id),
                          bundle=_raw_bundle(files), choices=choices, encoding=encoding, sheets=sheets)
        prepared = []
        needs_mapping = None
        for filename, data in normalized:
            if getattr(c, "is_journal", False) and len(data) > MAX_JOURNAL_CSV_COMMAND_BYTES:
                return _render_upload(request, c, account_id,
                                      error="This file is too large to synchronize; split it into smaller files.",
                                      status_code=400)
            headers, sample_rows = decode_csv(data)
            mapping = c.bank_imports.suggested_mapping(account_id, headers, sample_rows)
            saved_mapping = c.bank_imports.saved_mapping(account_id, headers)
            if not saved_mapping and _lightning_columns(headers):
                saved_mapping = {"amount_model": "SINGLE"} | {key: key for key in headers}
            if not saved_mapping:
                needs_mapping = needs_mapping or (headers, mapping)
                if headers != needs_mapping[0]:
                    return _render_upload(request, c, account_id,
                                          error="Group files with the same columns together, or match each file separately.",
                                          status_code=400)
                saved_mapping = None
            prepared.append((filename, data, saved_mapping, mapping, headers))
        if needs_mapping:
            if any(item[4] != needs_mapping[0] for item in prepared):
                return _render_upload(request, c, account_id,
                                      error="Group files with the same columns together, or match each file separately.",
                                      status_code=400)
            bundle = [{"filename": name, "payload": base64.b64encode(data).decode("ascii")}
                      for name, data, _, _, _ in prepared]
            total_bytes = sum(len(item["payload"]) for item in bundle)  # not money: bytes
            if total_bytes > MAX_CSV_MAPPING_REQUEST_BYTES:
                return _render_upload(request, c, account_id,
                                      error="These files are too large to map together. Choose fewer files, or match them one at a time.",
                                      status_code=413)
            headers, mapping = needs_mapping
            first = bundle[0]
            return render(request, "bank_import_map.html", account=c.accounts.get(account_id), headers=headers,
                          payload=first["payload"], filename=first["filename"], bundle=bundle,
                          required=REQUIRED, optional=OPTIONAL, amount_fields=SEPARATE_AMOUNT_FIELDS,
                          suggested_amount_model=mapping.get("amount_model", "SINGLE"), mapping=mapping,
                          invert_amount=mapping.get("amount_sign") == "invert")
        batches = []
        waiting = None
        for filename, data, saved_mapping, _, _ in prepared:
            mapping = saved_mapping
            try:
                with settled_save(request, container(request)):
                    batch_id, repeated = c.bank_imports.stage(account_id, filename, data, mapping,
                                                               invert_amount=mapping.get("amount_sign") == "invert")
            except PendingOnHome as pending:
                waiting = pending
                continue
            batches.append((batch_id, repeated))
        if waiting is not None:
            raise waiting
        batch_id, repeated = batches[0]
        message = ("Imported files are ready for review." if len(batches) > 1 else "")
        if repeated and len(batches) == 1:
            message = "This exact file was already imported."
        message = f"{message} {_split_note(c, account_id, [item[0] for item in prepared])}".strip()
        return redirect(f"/accounts/{account_id}/import/{batch_id}", message)
    except LightningError as exc:
        return _render_upload(request, c, account_id, error=exc.message, status_code=400)


@router.post("/{account_id:int}/import/map")
async def map_columns(request: Request, account_id: int):
    c = container(request)
    form = await request.form(max_files=0, max_fields=2_000,
                              max_part_size=MAX_CSV_MAPPING_REQUEST_BYTES)
    headers = []
    data = b""
    mapping = {}
    bundle = []
    filename = str(form.get("filename", "statement.csv"))
    try:
        data = base64.b64decode(str(form.get("payload", "")), validate=True)
        headers, _ = decode_csv(data)
        amount_model = str(form.get("amount_model", "SINGLE"))
        mapping = {"amount_model": amount_model}
        selected_amount_fields = REQUIRED if amount_model == "SINGLE" else ("Date", *SEPARATE_AMOUNT_FIELDS)
        mapping.update({key: str(form.get(f"map_{key}", "")) for key in (*selected_amount_fields, *OPTIONAL)})
        mapping = {key: value for key, value in mapping.items() if value}
        bundle = json.loads(str(form.get("bundle") or "[]"))
        if not bundle:
            bundle = [{"filename": filename, "payload": str(form.get("payload", ""))}]
        batches = []
        waiting = None
        for item in bundle:
            file_data = base64.b64decode(item["payload"], validate=True)
            file_headers, _ = decode_csv(file_data)
            if file_headers != headers:
                raise ValidationError("All selected files must use the same columns.", "mapping")
            try:
                with settled_save(request, container(request)):
                    batch_id, repeated = c.bank_imports.stage(account_id, str(item["filename"]), file_data, mapping,
                                                               invert_amount=form.get("amount_sign") == "invert")
            except PendingOnHome as pending:
                waiting = pending
                continue
            batches.append((batch_id, repeated))
        if waiting is not None:
            raise waiting
    except (ValueError, LightningError) as exc:
        if isinstance(exc, ValidationError) and exc.field == "mapping":
            return render(request, "bank_import_map.html", account=c.accounts.get(account_id), headers=headers,
                          payload=base64.b64encode(data).decode("ascii"), filename=filename,
                          bundle=bundle,
                          required=REQUIRED, optional=OPTIONAL, amount_fields=SEPARATE_AMOUNT_FIELDS,
                          suggested_amount_model=mapping.get("amount_model", "SINGLE"), mapping=mapping,
                          invert_amount=form.get("amount_sign") == "invert", error=exc.message, status_code=400,
                          reject_prompt=_rejected_prompt(c.accounts.get(account_id), headers, [("1", exc.message)]))
        msg = exc.message if isinstance(exc, LightningError) else "The uploaded statement could not be read. Upload it again."
        return _render_upload(request, c, account_id, error=msg, status_code=400)
    batch_id, repeated = batches[0]
    message = "Files are ready for review." if len(batches) > 1 else "This exact file was already imported." if repeated else ""
    message = f"{message} {_split_note(c, account_id, [item['filename'] for item in bundle])}".strip()
    return redirect(f"/accounts/{account_id}/import/{batch_id}", message)


def _amount(row) -> Decimal:
    return staged_amount(row)


def _row_status(row: dict) -> str:
    """The row's own state, worst first: to fix, needs you, possible duplicate, ready."""
    if row.get("_row_error") or row.get("_errors"):
        return "err"
    if row.get("_possible_duplicate"):
        return "dup"
    return "ready" if row.get("_ready") else "needs"


_STATUS_ORDER = {"err": 0, "needs": 1, "dup": 2, "ready": 3}


def _row_ui(row: dict, form=None) -> dict:
    """What each well of a row shows: the user's own choices after a failed post, else the suggestions."""
    rid = row["_import_row_id"]
    if form is not None and f"counterparty_{rid}" in form:
        own = lambda name, default="": str(form.get(f"{name}_{rid}", default))
        return {"cp": own("counterparty"), "cp_pick": own("counterparty_pick"), "cat": own("category"),
                "whom": own("whom"), "whom_pick": own("whom_pick"),
                "suggestion": own("suggestion"),
                "remember": form.get(f"remember_{rid}") == "on", "skip": form.get(f"skip_{rid}") == "on",
                "match": own("match"), "fee": own("fee"), "conversion_amount": own("conversion_amount")}
    cp_pick = (f"account:{row['_transfer_account_id']}" if row.get("_transfer_account_id")
               else f"counterparty:{row['_counterparty_id']}" if row.get("_counterparty_id") else "")
    if row.get("_identity_ambiguous"):
        cp_pick = ""
    custody = row.get("_is_custody") and row.get("_whom") and row.get("_counterparty_id")
    return {"cp": row.get("Counterparty") or "", "cp_pick": cp_pick,
            "cat": str(row.get("_category_id") or "") if not row.get("_transfer_account_id") else "",
            "whom": row["_whom"] if custody else "",
            "whom_pick": f"counterparty:{row['_counterparty_id']}" if custody else "",
            "remember": bool(row.get("_remember_category")), "skip": bool(row.get("_skip") or row.get("_balance_row")),
            "match": str(row.get("_match") or row.get("_default_match") or ""), "fee": "", "conversion_amount": ""}


def _suggestions_json(row: dict, account_ids: dict[str, int], party_ids: dict[str, int]) -> str:
    """The row's suggested counterparty spellings and transfer account, shown first in its picker."""
    picks = []
    target = row.get("_transfer_target_suggestion")
    if target and target in account_ids and not row.get("_transfer_account_id"):
        picks.append({"v": target, "p": f"account:{account_ids[target]}"})
    for name, _score in row.get("_suggestions") or []:
        if name in party_ids:
            picks.append({"v": name, "p": f"counterparty:{party_ids[name]}"})
    return json.dumps(picks, ensure_ascii=False) if picks else ""


_QUESTION_NAMES = {"err": "To fix", "dup": "Possible duplicate", "account": "Which account?"}


def _question_key(row: dict) -> str:
    """NF-7AB3: rows are grouped by the question they ask, so one answer settles the group: what to fix, a possible
    duplicate, which account an internal row moved to, a category for one of the file's own names; the rest by name."""
    state = _row_status(row)
    if row.get("_status") == "REVIEW" and state in ("err", "dup"):
        return state + ":"
    if row.get("_status") == "REVIEW" and row.get("_needs_account"):
        return "account:"
    if row.get("_status") == "REVIEW" and row.get("_file_label") and not row.get("_category_id"):
        return "label:" + row["_file_label"]
    if row.get("_category_suggestion"):
        return f"suggestion:{row['_category_suggestion']['id']}"
    name = " ".join(str(row.get("Counterparty") or "").casefold().split())
    return "name:" + (name or f"__line_{row['_line']}")


def _review_groups(rows: list[dict], sort: str = "") -> list[dict]:
    """Rows grouped by imported name (a header with its total and state, the rows under it). Every row keeps its
    own counterparty, category, held-for, notes and amount; a group is only a place to fold and to tick."""
    by_key: dict[str, list[dict]] = {}
    for row in rows:
        by_key.setdefault(_question_key(row), []).append(row)
    groups = []
    for index, (key, members) in enumerate(by_key.items()):
        for row in members:
            row["_state"] = _row_status(row)
        status = min((r["_state"] for r in members), key=_STATUS_ORDER.get)
        kind, _, label = key.partition(":")
        groups.append({
            "i": index, "key": key, "rows": members, "count": len(members), "status": status, "kind": kind,
            "label": label if kind == "label" else "",
            "name": (members[0]["_category_suggestion"]["category"] if kind == "suggestion"
                     else _QUESTION_NAMES.get(kind) or members[0].get("Counterparty") or "No payee"),
            "total": staged_total(members),
            "errors": sum(1 for r in members if r["_state"] == "err"),  # not money: counts
            "duplicates": sum(1 for r in members if r["_state"] == "dup"),  # not money: counts
        })
    if sort == "amount":  # NF-7AB4 "Biggest first": the rows that matter most are answered first
        for group in groups:
            group["rows"].sort(key=lambda r: -abs(_amount(r)))
        return sorted(groups, key=lambda g: -max(abs(_amount(r)) for r in g["rows"]))
    return sorted(groups, key=lambda g: (_STATUS_ORDER[g["status"]], int(g["rows"][0]["_line"])))


def _prepare_visible_rows(c, groups, form=None):
    if not groups:
        return
    accounts = {}
    for account in c.accounts.list(active_only=True):
        accounts[account.name] = None if account.name in accounts else account.id
    accounts = {name: account_id for name, account_id in accounts.items() if account_id is not None}
    parties = {p["name"]: p["id"] for p in c.counterparties.list_active()}
    for group in groups:
        for row in group["rows"]:
            row["_ui"] = _row_ui(row, form)
            row["_suggest"] = _suggestions_json(row, accounts, parties)
            if row.get("_category_suggestion"):
                row["_suggestion_token"] = _suggestion_token(row)


def _suggestion_token(row: dict) -> str:
    """Bind a choice to its displayed category and evidence for this staged row."""
    if token := row.get("_suggestion_token"):
        return token
    suggestion = row["_category_suggestion"]
    evidence = (row["_import_row_id"], suggestion["id"], suggestion["reason"], row["Counterparty"],
                row["Date"], row["Amount"], row["Notes"])
    return sha256(json.dumps(evidence).encode()).hexdigest()


def _suggestion_groups(rows: list[dict]) -> list[dict]:
    groups = {}
    for row in rows:
        if suggestion := row.get("_category_suggestion"):
            group = groups.setdefault(suggestion["id"], {"category": suggestion["category"], "rows": []})
            group["rows"].append(row)
    for group in groups.values():
        group["token"] = sha256("".join(_suggestion_token(row) for row in group["rows"]).encode()).hexdigest()
    return list(groups.values())


REVIEW_PAGE_ROWS = 60  # IT-7AA8: rows drawn at first; "Show more rows" fetches the next ones into the same form


def _review_pieces(groups: list[dict]) -> list[dict]:
    """The name groups cut into pieces of at most REVIEW_PAGE_ROWS rows, so one name with thousands of rows is
    paged too. A later piece of a name is a continuation: same checkbox group, its own element id."""
    pieces = []
    for group in groups:
        for start in range(0, len(group["rows"]), REVIEW_PAGE_ROWS):
            pieces.append(group | {"rows": group["rows"][start:start + REVIEW_PAGE_ROWS], "cont": start > 0})  # not money: paging
    return pieces


def _take_page(pieces: list[dict], start: int) -> list[dict]:
    """Pieces from ``start`` until about REVIEW_PAGE_ROWS rows are in."""
    page, rows = [], 0
    for piece in pieces[start:]:
        if page and rows + len(piece["rows"]) > REVIEW_PAGE_ROWS:  # not money: paging
            break
        page.append(piece)
        rows += len(piece["rows"])  # not money: paging
    return page


def _question_cards(rows: list[dict], summary: dict) -> list[dict]:
    """NF-7AB1: the file's few questions, one per state of the rows still waiting, worst first; skipped is a count."""
    waiting = [r for r in rows if r.get("_status") == "REVIEW"]
    counts = {state: sum(1 for r in waiting if _row_status(r) == state) for state in _STATUS_ORDER}  # not money
    cards = [{"state": state, "n": counts[state]} for state in ("err", "needs", "dup", "ready") if counts[state]]
    if summary.get("skipped"):
        cards.append({"state": "skipped", "n": summary["skipped"]})
    return cards


def _render_review(request, c, account_id: int, batch, rows, *, summary, form=None, msg="", error="", status_code=200,
                   paged=False, view="rows"):
    account = c.accounts.get(account_id)
    if batch["status"] == "POSTED":
        return render(request, "bank_import_preview.html", account=account, batch=batch, rows=rows,
                      summary=summary, balance_gaps=balance_gaps(rows), msg=msg, error=error,
                      undo_count=len(c.bank_imports.created_transactions(batch["id"])), status_code=status_code)
    if view == "summary":
        # Summary first (NF-7AB1): no rows are drawn; each question card fetches its own rows when opened.
        paged, form = True, None
        rows_for_groups = []
    else:
        view, rows_for_groups = "rows", rows
    groups = _review_groups(rows_for_groups)
    # Rows not drawn post with their suggested choices, as an untouched row does today; names that need the person
    # come first, so a long file's first page is the part that asks something.
    pieces = _review_pieces(groups) if paged else groups
    shown = _take_page(pieces, 0) if paged else groups
    _prepare_visible_rows(c, shown, form)
    counts = {"all": len(groups)} | {key: sum(1 for g in groups if g["status"] == key) for key in _STATUS_ORDER}  # not money: counts
    accounts_here = [a for a in c.accounts.list(active_only=True) if a.id != account_id and (a.currency == account.currency or a.account_type.value in ("BANK", "CASH", "BROKERAGE"))]
    failing = [r for r in rows if _row_status(r) == "err"]
    reject_prompt = ""
    if failing and batch["status"] != "POSTED":
        reject_prompt = _rejected_prompt(
            account, c.bank_imports.source_header(batch["id"]),
            [(str(r["_line"]), str(r.get("_row_error") or " ".join(r.get("_errors") or []))) for r in failing], len(failing))
    return render(request, "bank_import_preview.html", account=account, batch=batch, rows=rows,
                  suggestion_groups=_suggestion_groups(rows),
                  selected_suggestions=form.getlist("suggested_group") if form else [],
                  groups=shown, balance_gaps=balance_gaps(rows), shown_groups=len(shown),
                  more_rows=sum(len(p['rows']) for p in pieces[len(shown):]) if paged else 0, counts=counts, categories=_categories(c),  # not money: counts
                  counterparties=c.counterparties.list_active(), owners=c.counterparties.list_people(), account_choices=accounts_here,
                  summary=summary, msg=msg, error=error, reject_prompt=reject_prompt, status_code=status_code,
                  view=view, cards=_question_cards(rows, summary) if view == "summary" else [],
                  quick_picks=_quick_picks(c) if view == "summary" else "",
                  done=sum(c.bank_imports.summary(batch["id"]).values()))  # not money


@router.post("/{account_id:int}/import/counterparty")
async def create_counterparty_now(request: Request, account_id: int):
    """"+ New counterparty" on the review page saves the name at once, so every other row's list offers it and the
    rows that carry the same statement name take it, instead of waiting for "Post ready rows". A name that already
    matches a saved counterparty is used, never doubled. In "Held for" the name is a person."""
    c = container(request)
    form = await request.form()
    name = " ".join(str(form.get("name", "")).split())
    try:
        if not name:
            raise ValidationError("Enter a payee name.", "counterparty")
        with settled_save(request, container(request)):
            if str(form.get("kind", "")).upper() == "PERSON":
                party_id = c.counterparties.ensure_person(name)
            else:
                found = c.counterparties.resolve(name)
                party_id = int(found["id"]) if found else c.counterparties.create(name)
        party = c.counterparties.get(party_id)
        if not party["active"]:
            raise ValidationError(f"{party['name']} is archived. Turn it on in Payees first.", "counterparty")
    except LightningError as exc:
        return JSONResponse({"error": exc.message}, status_code=400)
    return JSONResponse({"id": party_id, "name": party["name"], "pick": f"counterparty:{party_id}"})


@router.get("/{account_id:int}/import/{batch_id:int}")
async def preview(request: Request, account_id: int, batch_id: int):
    c = container(request)
    batch, rows = c.bank_imports.review_page(batch_id)
    if batch["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "Import batch not found for this account.")
    # A bank-SMS batch is a handful of messages: it keeps its rows. A file opens on its questions; "See every row"
    # (?rows=all) keeps the full row page one link away (owner, 7AB7).
    every_row = request.query_params.get("rows") == "all" or str(batch["file_name"]).startswith("SMS ")
    return _render_review(request, c, account_id, batch, rows, summary=c.bank_imports.summary(batch_id), paged=True,
                          view="rows" if every_row else "summary")


@router.get("/{account_id:int}/import/{batch_id:int}/groups")
async def more_groups(request: Request, account_id: int, batch_id: int, start: int = 0, state: str = "",
                      sort: str = ""):
    """The next names of a long review, as HTML to append to the form (IT-7AA8). With ``state`` (NF-7AB1) only the
    waiting rows in that state: what one question card shows when it is opened."""
    c = container(request)
    batch, rows = c.bank_imports.review_page(batch_id)
    if batch["account_id"] != account_id or batch["status"] == "POSTED":
        return PlainTextResponse("", status_code=404)
    if state:
        if state not in _STATUS_ORDER:
            return PlainTextResponse("", status_code=404)
        rows = [r for r in rows if r.get("_status") == "REVIEW" and _row_status(r) == state]
    pieces = _review_pieces(_review_groups(rows, sort=sort))
    start = max(0, start)
    page = _take_page(pieces, start)
    _prepare_visible_rows(c, page)
    account = c.accounts.get(account_id)
    categories = _categories(c)
    response = render(request, "partials/bank_import_groups.html", account=account, batch=batch, groups=page,
                      gp=state,
                      sms=batch["file_name"].startswith("SMS "), categories=categories,
                      cat_groups=c.categories.select_groups([cat["id"] for cat in categories]))
    response.headers["X-Next-Start"] = str(start + len(page))  # not money: paging
    response.headers["X-Remaining"] = str(sum(len(p["rows"]) for p in pieces[start + len(page):]))  # not money: counts
    return response


@router.post("/{account_id:int}/import/{batch_id:int}/discard")
async def discard(request: Request, account_id: int, batch_id: int):
    c = container(request)
    batch = c.bank_imports.get_batch(batch_id)
    if batch["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "Import batch not found for this account.")
    try:
        with settled_save(request, container(request)):
            count = c.bank_imports.discard(batch_id)
    except LightningError as exc:
        return redirect(f"/accounts/{account_id}/import/{batch_id}", exc.message)
    if str(batch["file_name"]).startswith("SMS "):  # messages read from bank SMS go back to From SMS (IV-3AU)
        return redirect("/sms", "Discarded: nothing from these messages was posted.")
    return redirect(f"/accounts/{account_id}",
                    f"Import discarded: {counted(count, 'row', 'rows')} from {batch['file_name']} were not posted.")


def _decision(form, row) -> dict:
    """One row's decision, from that row's own wells: counterparty (text, and what it was picked as), category,
    held for (text and pick), notes, amount, skip, the duplicate choice, and remember. Older posts that send
    counterparty_choice_<row>, owner_choice_<row> or transfer_account_id_<row> keep working."""
    row_id = row["_import_row_id"]
    own = lambda name, default="": str(form.get(f"{name}_{row_id}", default))
    category_choice = own("category")
    typed = own("counterparty", row["Counterparty"])
    decision = {"category_id": category_choice if category_choice and category_choice != "__uncategorized__" else None,
                "force_uncategorized": category_choice == "__uncategorized__",
                "skip": form.get(f"skip_{row_id}") == "on",
                "match": own("match"),
                "date": form.get(f"date_{row_id}", row["Date"]),
                "counterparty": typed,
                "alias_text": row["Counterparty"],
                "amount": form.get(f"amount_{row_id}", row["Amount"]),
                "notes": form.get(f"notes_{row_id}", row["Notes"]),
                "whom": own("whom"),
                "owner_choice": own("owner_choice"),
                "counterparty_choice": own("counterparty_choice"),
                "remember_category": (form.get(f"remember_{row_id}") or form.get(f"remember_category_{row_id}")) == "on",
                "transfer_account_id": own("transfer_account_id"),
                "fee": own("fee"), "conversion_amount": own("conversion_amount")}
    pick = own("counterparty_pick")
    if pick.startswith("account:"):          # one of your accounts: a transfer to or from it
        decision["transfer_account_id"] = pick.split(":", 1)[1]
        decision["counterparty_choice"] = "unlinked"
    elif pick.startswith("counterparty:"):   # a saved counterparty
        decision["counterparty_choice"] = "existing:" + pick.split(":", 1)[1]
    elif pick.startswith("new:"):            # made on posting, once for the batch, with the statement's text as alias
        decision["counterparty_choice"] = "new"
        decision["new_counterparty"] = pick[4:]
    elif not decision["counterparty_choice"]:  # typed and not picked: kept as written, unlinked
        decision["counterparty_choice"] = "typed"
    selected = decision["counterparty_choice"]
    if selected.startswith("existing:"):
        picked = selected.split(":", 1)[1]
        decision["counterparty_id"] = int(picked) if picked.isascii() and picked.isdigit() else None  # posting refuses the row
    elif selected == "new" and "new_counterparty" not in decision:
        decision["new_counterparty"] = typed
    whom_pick = own("whom_pick")
    if whom_pick == "self" or decision["whom"].strip().casefold() in {"you", "self"}:
        decision["owner_choice"], decision["whom"] = "self", ""
    elif whom_pick.startswith("counterparty:"):
        decision["owner_choice"] = "existing:" + whom_pick.split(":", 1)[1]
    elif whom_pick.startswith("new:"):
        decision["owner_choice"] = "new:" + whom_pick[4:]
    return decision


def _keep_typed(form, rows) -> None:
    """After a failed post, show each row with what the user typed."""
    for row in rows:
        if row.get("_category_suggestion"):
            row["_suggestion_token"] = _suggestion_token(row)
        decision = _decision(form, row)
        row["Date"], row["Amount"], row["Notes"] = str(decision["date"]), str(decision["amount"]), str(decision["notes"])
        row["Counterparty"] = str(row["Counterparty"])
        row["_skip"] = decision["skip"]
        row["_match"] = decision["match"]


def _ready_decision(form, row, decision, account_names) -> bool:
    """Only submit resolved review rows; the service also supports explicit fallback imports."""
    if row["_status"] != "REVIEW":
        return False
    match = decision["match"]
    if decision["skip"] or match == "skip" or match.startswith("link:"):
        return True
    if row.get("_possible_duplicate") and match != "new":
        return False
    if row.get("_identity_ambiguous") and not decision.get("transfer_account_id") and not (
            decision.get("counterparty_id") or decision.get("counterparty_choice", "").startswith("existing:")
            or decision.get("counterparty_choice") == "new"):
        return False
    category_key = f"category_{row['_import_row_id']}"
    if decision["category_id"] or decision["force_uncategorized"]:
        return True
    if category_key not in form and row.get("_category_id"):
        return True
    if decision["transfer_account_id"] or decision["counterparty"].strip().casefold() in account_names:
        return True
    owner = str(decision["owner_choice"])
    whom = str(decision["whom"]).strip().casefold()
    held_for = owner.startswith(("existing:", "new:")) or (not owner and whom and whom not in
                                                             {"you", "self", "me", "my money", "my own money"})
    return bool(held_for and _amount({"Amount": decision["amount"]}) > ZERO)


def _small_under(form) -> Decimal | None:
    """The amount typed beside "the rest to Uncategorized", when that button was pressed."""
    if form.get("small_action") != "uncategorized":
        return None
    try:
        value = Decimal(str(form.get("small_under", "")).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return value if value > ZERO else None


def _unchanged_suggestion_context(row: dict, decision: dict) -> bool:
    return (not (decision["transfer_account_id"] or decision["whom"] or decision["owner_choice"])
            and decision.get("counterparty_id") in (None, row.get("_counterparty_id"))
            and decision["counterparty"].strip().casefold() == row["Counterparty"].strip().casefold()
            and (decision["date"], decision["amount"], decision["notes"]) == (row["Date"], row["Amount"], row["Notes"]))


@router.post("/{account_id:int}/import/{batch_id:int}/confirm")
async def confirm(request: Request, account_id: int, batch_id: int):
    c = container(request)
    # Starlette defaults to 1,000 form fields. The review has several editable
    # controls per imported row, so size the parser budget to this staged batch.
    form = await request.form(max_fields=_review_form_max_fields(c.bank_imports.row_count(batch_id)),
                              max_part_size=MAX_IMPORT_REVIEW_REQUEST_BYTES)
    batch, rows = c.bank_imports.preview(batch_id)
    if batch["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "Import batch not found for this account.")
    account_names = {a.name.casefold() for a in c.accounts.list(active_only=True) if a.id != account_id}
    decisions = {}
    label_choice = {}
    for text in form.getlist("labelcat"):  # a category picked for one of the file's own names (rows not drawn take it too)
        try:
            label, value = json.loads(str(text))
            label_choice[str(label)] = str(value)
        except (ValueError, TypeError):
            continue
    small_under = _small_under(form)
    selected = set(form.getlist("suggested_group"))
    suggestion_groups = {group["token"]: group["rows"] for group in _suggestion_groups(rows)} if selected else {}
    suggested_rows = {row["_import_row_id"] for token in selected.intersection(suggestion_groups)
                      for row in suggestion_groups[token]}
    stale_suggestion = bool(selected.difference(suggestion_groups))
    for row in rows:
        decision = _decision(form, row)
        row_id = row["_import_row_id"]
        choice = form.get(f"suggestion_{row_id}", "")
        if choice == "leave":
            continue
        suggestion = row.get("_category_suggestion")
        if choice and (not suggestion or choice != _suggestion_token(row)):
            stale_suggestion = True
            continue
        if (suggestion and (choice or row_id in suggested_rows) and not decision["category_id"]
                and not decision["force_uncategorized"]):
            if _unchanged_suggestion_context(row, decision):
                decision["category_id"] = suggestion["id"]
            elif choice:
                stale_suggestion = True
                continue
        label_pick = label_choice.get(row.get("_file_label") or "")
        if label_pick and f"category_{row['_import_row_id']}" not in form:
            decision["category_id"] = None if label_pick == "__uncategorized__" else label_pick
            decision["force_uncategorized"] = label_pick == "__uncategorized__"
        ready = _ready_decision(form, row, decision, account_names)
        if (not ready and small_under is not None and row["_status"] == "REVIEW" and _row_status(row) == "needs"
                and not row.get("_needs_account") and not row.get("_identity_ambiguous")
                and abs(_amount({"Amount": decision["amount"]})) < small_under):
            # Owner, 7AB7: every row still unanswered under the typed amount goes to Uncategorized in one press.
            decision["category_id"], decision["force_uncategorized"] = None, True
            ready = True
        if ready:
            decisions[row["_import_row_id"]] = decision
    if stale_suggestion:
        _keep_typed(form, rows)
        return _render_review(request, c, account_id, batch, rows, summary=c.bank_imports.summary(batch_id),
                              form=form, error="Category suggestions changed. Review them again before posting.",
                              status_code=409)
    if not decisions and any(row["_status"] == "REVIEW" for row in rows):
        # IV-11AP: nothing is answered yet, so nothing is saved: say so instead of "0 posted" with an Undo.
        _keep_typed(form, rows)
        return _render_review(request, c, account_id, batch, rows, summary=c.bank_imports.summary(batch_id),
                              form=form, error="No row is ready yet. Answer one first.", status_code=400)
    try:
        count = _save_ready(request, c, batch_id, decisions)
    except LightningError as exc:
        batch, rows = c.bank_imports.preview(batch_id)
        _keep_typed(form, rows)
        return _render_review(request, c, account_id, batch, rows, summary=c.bank_imports.summary(batch_id),
                              form=form, error=exc.message, status_code=400)
    if count.get("errors") and not count["saved"]:
        batch, review_rows = c.bank_imports.preview(batch_id)
        _keep_typed(form, review_rows)
        for row in review_rows:
            row["_row_error"] = count["errors"].get(int(row["_import_row_id"]))
        problems = len(count["errors"])
        msg = (f"Nothing was imported yet: {counted(problems, 'row', 'rows')} need{'' if problems != 1 else 's'} "
               "attention. Fix them below; your other choices are kept.")
        return _render_review(request, c, account_id, batch, review_rows, summary=c.bank_imports.summary(batch_id),
                              form=form, msg=msg)
    return _posted_result(request, c, account_id, batch_id, count, form, view=str(form.get("view", "rows")))


def _save_ready(request, c, batch_id: int, decisions: dict) -> dict:
    """Save every row that can be saved. A row with a question of its own (a payee like a saved one) waits with its
    reason instead of holding the others back (owner, 2026-12-23): the service saves all or nothing, so it is asked
    again without the rows it refused."""
    waiting = {int(row_id): decision | {"keeps_typed_balance": True} for row_id, decision in decisions.items()}
    errors: dict[int, str] = {}
    while True:
        with settled_save(request, c):
            count = c.bank_imports.confirm(batch_id, waiting)
        refused = {int(row_id): why for row_id, why in count["errors"].items()}
        errors |= refused
        if not refused:
            return count | {"errors": errors, "saved": True}
        waiting = {row_id: decision for row_id, decision in waiting.items() if row_id not in errors}
        if not waiting:
            return count | {"errors": errors, "saved": False}


def _posted_result(request, c, account_id: int, batch_id: int, count: dict, form, *, view="rows"):
    """The page after a post: what posted, the follow-ups it triggered, and the rows (or questions) still waiting."""
    feedback = _budget_import_feedback(c, batch_id)
    if count.get("posted") and c.accounts.get(account_id).account_type.value == "BROKERAGE":
        # A brokerage statement brings holdings: give each the month-end prices it needs from the price files.
        try:
            report = fill_followed(c, today())
        except LightningError:
            report = None
        if report is not None and (report.added or report.missing):
            feedback += f" {report.summary()}"  # not money: text
    if count.get("ambiguous_reserves"):
        feedback += f" {counted(count['ambiguous_reserves'], 'row', 'rows')} could match multiple reserves; choose beside each transaction in its account list."  # not money: text
    batch, result_rows = c.bank_imports.review_rows(batch_id)
    remaining = sum(row["_status"] == "REVIEW" for row in result_rows)  # not money: counts
    if remaining:
        _keep_typed(form, result_rows)
    if count.get("errors"):
        view = "rows"  # where a row shows what it is waiting for
        for row in result_rows:
            row["_row_error"] = count["errors"].get(int(row["_import_row_id"]))
    settled = c.planning.settled_bill_names({row["_transaction_id"] for row in result_rows
                                           if row.get("_transaction_id")})
    if settled:
        feedback += " Settled bills: " + ", ".join(settled) + "."  # not money: text
    return _render_review(request, c, account_id, batch, result_rows, summary=count, form=form if remaining else None,
                          paged=view == "summary", view=view,
                          msg=f"Import {'updated' if remaining else 'complete'}: {count['posted']} posted, "  # not money: text
                              + (f"{count['linked']} linked to entries you already had, " if count.get("linked") else "")
                              + f"{count['skipped']} skipped, {count['duplicates']} duplicates."
                              + (" Some rows still need review." if remaining else "") + feedback)


@router.post("/{account_id:int}/import/{batch_id:int}/post-ready")
async def post_ready(request: Request, account_id: int, batch_id: int):
    """NF-7AB1: the summary's "Post them": every waiting row Lightning already placed posts with its suggestions,
    as an untouched row does from the full page; the rest stay waiting, and the questions come back."""
    c = container(request)
    batch, rows = c.bank_imports.preview(batch_id)
    if batch["account_id"] != account_id:
        return redirect(f"/accounts/{account_id}", "Import batch not found for this account.")
    account_names = {a.name.casefold() for a in c.accounts.list(active_only=True) if a.id != account_id}
    decisions = {}
    for row in rows:
        if row.get("_status") != "REVIEW" or _row_status(row) != "ready":
            continue
        decision = _decision({}, row)
        if _ready_decision({}, row, decision, account_names):
            decisions[row["_import_row_id"]] = decision
    try:
        count = _save_ready(request, c, batch_id, decisions)
    except LightningError as exc:
        return redirect(f"/accounts/{account_id}/import/{batch_id}", exc.message)
    if count.get("errors") and not count["saved"]:
        batch, review_rows = c.bank_imports.preview(batch_id)
        for row in review_rows:
            row["_row_error"] = count["errors"].get(int(row["_import_row_id"]))
        problems = len(count["errors"])
        return _render_review(request, c, account_id, batch, review_rows, summary=c.bank_imports.summary(batch_id),
                              msg=f"Nothing was imported yet: {counted(problems, 'row', 'rows')} "
                                  f"need{'' if problems != 1 else 's'} attention. Fix them below.")
    return _posted_result(request, c, account_id, batch_id, count, {}, view="summary")
