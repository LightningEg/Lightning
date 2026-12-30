"""Read a filled starter workbook into the open profile (NF-7AC2): a preview first, then one all-or-nothing write.

`prepare` reads nothing but the file and the profile and changes nothing: it lists what would be created, what already
exists and which rows could not be placed, each with its reason. `confirm` runs `prepare` again on the same bytes
(the profile may have changed since the preview), then creates the new accounts, the new categories and the entries in
one settled write; any failure rolls all of it back. Nothing is ever overwritten or deleted. Rows marked `Example` and
blank rows are ignored. Names are matched, never guessed: an unknown or ambiguous name is an error row, not a new record,
except for categories, which the Categories sheet creates on purpose. Money goes through the normal services.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from lightning.accounts.domain import OFFERED_TYPES, TYPE_LABELS, TYPE_SHORT, AccountType
from lightning.categories.domain import Direction, Movement
from lightning.core.codes import slug
from lightning.core.dates import entry_date, fmt_date, parse_date, today
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, check_places, to_decimal
from lightning.counterparties import normalize
from lightning.fx import MISSING_DAYS, rate_for
from lightning.transactions.domain import TxnSource
from lightning.workflows.save import settled_write
from lightning.workflows.starter_workbook import EXAMPLE, HEADERS
from lightning.workflows.workbook_import import from_excel_serial, read_workbook

GROUP_PARENT = {"personal": "EXP.PERSONAL", "work": "EXP.WORK", "investment": "EXP.INVEST"}
TRANSFER_TYPES = {AccountType.CASH, AccountType.CASH_AT_HAND, AccountType.BANK, AccountType.BROKERAGE}  # others have their own pages
NEW, EXISTS, DUPLICATE, ERROR = "new", "exists", "duplicate", "error"


@dataclass
class AccountRow:
    line: int
    name: str
    account_type: str = ""
    currency: str = ""
    balance: Decimal = ZERO
    date: str = ""
    status: str = NEW
    error: str = ""
    code: str = ""  # an existing account's code, or the new one after confirm
    raw: dict = field(default_factory=dict)  # the row as written, to give the file back with its codes


@dataclass
class CategoryRow:
    line: int
    name: str
    group: str = ""
    money: str = ""
    status: str = NEW
    error: str = ""
    code: str = ""
    parent_code: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class EntryRow:
    line: int
    date: str = ""
    account: str = ""
    category: str = ""
    counterparty: str = ""
    amount: Decimal = ZERO
    currency: str = ""
    note: str = ""
    status: str = NEW
    error: str = ""
    ref: str = ""  # an existing entry's reference (duplicate / exists), or the new one after confirm
    account_id: int | None = None
    category_key: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class TransferRow:
    """Money between two accounts of the person's own: recorded as a transfer, never income or spending."""
    line: int
    date: str = ""
    source: str = ""
    target: str = ""
    amount: Decimal = ZERO
    currency: str = ""
    note: str = ""
    status: str = NEW
    error: str = ""
    ref: str = ""
    raw: dict = field(default_factory=dict)


@dataclass
class LeftOut:
    """A sheet or column of the file that Lightning does not read."""
    sheet: str
    name: str
    error: str
    line: int = 0
    status: str = ERROR

    @property
    def raw(self) -> dict:
        return {"Name": self.name}


@dataclass
class Preview:
    accounts: list[AccountRow] = field(default_factory=list)
    categories: list[CategoryRow] = field(default_factory=list)
    entries: list[EntryRow] = field(default_factory=list)
    transfers: list[TransferRow] = field(default_factory=list)
    left_out: list[LeftOut] = field(default_factory=list)

    def count(self, rows: str, status: str) -> int:
        return sum(1 for r in getattr(self, rows) if r.status == status)

    @property
    def problems(self) -> list:
        return [*self.left_out, *(r for rows in (self.accounts, self.categories, self.entries, self.transfers) for r in rows if r.status == ERROR)]

    @property
    def nothing_to_do(self) -> bool:
        return not any(r.status == NEW for rows in (self.accounts, self.categories, self.entries, self.transfers) for r in rows)


def _type_lookup() -> dict[str, str]:
    found = {}
    for kind in OFFERED_TYPES:
        for text in (kind.value, TYPE_SHORT[kind], TYPE_LABELS[kind]):
            found[text.casefold()] = kind.value
    found["cash"] = AccountType.CASH_AT_HAND.value
    found["cash wallet"] = AccountType.CASH.value
    return found


# A person's or an AI's file may leave these out: each has a plain meaning when it is blank.
OPTIONAL = {"Row", "Currency", "Code", "Reference", "Note", "Counterparty"}
OWN_SHEETS = {"read me", "lists", "codes", "not imported", *(name.casefold() for name in HEADERS)}  # the last three: Lightning's


def _sheet(sheets: dict, name: str) -> list[tuple[int, dict]]:
    """The data rows of a sheet as (line number, {heading: text}), examples and blank rows left out. A sheet that is
    missing or empty has no rows."""
    key = next((k for k in sheets if k.strip().casefold() == name.casefold()), None)
    rows = sheets[key] if key is not None else []
    if not rows:
        return []
    headings = [str(h or "").strip().casefold() for h in rows[0]]
    missing = [h for h in HEADERS[name] if h not in OPTIONAL and h.casefold() not in headings]
    if missing:
        raise ValueError(f"The {name} sheet has no {missing[0]} column. Add it and upload the file again.")
    out = []
    for offset, values in enumerate(rows[1:], start=2):
        cells = {headings[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(values) if i < len(headings)}
        if cells.get(HEADERS[name][0].casefold(), "").casefold() == EXAMPLE.casefold():
            continue
        if any(v for k, v in cells.items() if k != HEADERS[name][0].casefold()):
            out.append((offset, {h: cells.get(h.casefold(), "") for h in HEADERS[name]}))
    return out


def _left_out(sheets: dict) -> list[LeftOut]:
    """Sheets and columns with something in them that nothing here reads: said, never dropped in silence."""
    out = []
    for sheet, rows in sheets.items():
        name = next((n for n in HEADERS if n.casefold() == sheet.strip().casefold()), None)
        if name is None:
            if rows and sheet.strip().casefold() not in OWN_SHEETS:
                out.append(LeftOut(sheet, sheet, "Lightning does not read this sheet, so nothing in it is added."))
            continue
        known = {h.casefold() for h in HEADERS[name]}
        for i, heading in enumerate(rows[0] if rows else []):
            text = str(heading or "").strip()
            filled = any(len(r) > i and r[i] not in (None, "") for r in rows[1:] if str(r[0] or "").strip().casefold() != EXAMPLE.casefold())
            if text and text.casefold() not in known and filled:
                out.append(LeftOut(name, f"{name} › {text}", "Lightning does not read this column, so nothing in it is added."))
    return out


def prepare(c, data: bytes) -> Preview:
    """The preview. Raises ValueError for a file that is not a starter workbook at all."""
    if getattr(c, "is_journal", False):
        raise ValueError("This profile edits on several devices; the starter workbook cannot be imported into it yet.")
    sheets = read_workbook(data)
    preview = Preview(left_out=_left_out(sheets))
    registered = {row["code"] for row in c.currencies.list()}
    types = _type_lookup()
    existing = {a.name.casefold(): a for a in c.accounts.list()} | {a.code.casefold(): a for a in c.accounts.list()}

    seen: set[str] = set()
    sheet_accounts: dict[str, AccountRow] = {}
    for line, row in _sheet(sheets, "Accounts"):
        item = AccountRow(line, row["Name"], raw=row)
        preview.accounts.append(item)
        try:
            if not item.name:
                raise ValueError("Write the account’s name.")
            if item.name.casefold() in seen:
                raise ValueError("This name is listed twice.")
            seen.add(item.name.casefold())
            if item.name.casefold() in existing:
                item.status, item.code = EXISTS, existing[item.name.casefold()].code
                sheet_accounts[item.name.casefold()] = item
                continue
            item.account_type = types.get(row["Type"].casefold(), "")
            if not item.account_type:
                raise ValueError("Pick the account type from the list.")
            item.currency = (row["Currency"] or c.transactions.base_currency).upper()
            if item.currency not in registered:
                raise ValueError("This currency is not registered. Add it in Settings first.")
            item.balance = to_decimal(row["Opening balance"] or "0", "opening balance")
            check_places(item.balance, c.assets.cash_asset(item.currency).quantity_decimals, "opening balance")
            if item.balance < ZERO:
                raise ValueError("An opening balance cannot be negative.")
            if item.balance != ZERO and item.account_type in ("DEPOSIT", "GAMEYA"):
                raise ValueError("This kind of account starts empty. Record what it holds as entries.")
            day = parse_date(from_excel_serial(row["Opening date"], True), "opening date")
            if day > today():
                raise ValueError("The opening date cannot be in the future.")
            item.date = fmt_date(day)
            if item.balance != ZERO:
                _check_rate(c, item.currency, item.date)
            sheet_accounts[item.name.casefold()] = item
        except (ValueError, LightningError) as error:
            item.status, item.error = ERROR, str(error)
            if item.name:
                sheet_accounts.setdefault(item.name.casefold(), item)  # its entries wait for it, not "unknown account"

    by_name, by_code, parents = {}, {}, {}
    for cat in c.categories.tree():
        parents[cat.code] = cat
        if cat.depth >= 2:
            by_name.setdefault(cat.name.casefold(), []).append(cat)
            by_name.setdefault(f"{cat.code.split('.')[1].casefold()} / {cat.name.casefold()}", []).append(cat)
            by_code[cat.code.casefold()] = cat
    new_categories: dict[str, CategoryRow] = {}
    for line, row in _sheet(sheets, "Categories"):
        item = CategoryRow(line, row["Name"], row["Group"], row["Money"], raw=row)
        preview.categories.append(item)
        try:
            parent_code = GROUP_PARENT.get(row["Group"].casefold())
            if parent_code is None:
                raise ValueError("Pick the group from the list: Personal, Work or Investment.")
            if row["Money"].casefold() not in ("spending", "income"):
                raise ValueError("Pick Spending or Income.")
            if not item.name:
                raise ValueError("Write the category’s name.")
            item.parent_code = parent_code
            key = f"{row['Group'].casefold()} / {item.name.casefold()}"
            if key in new_categories:
                raise ValueError("This category is listed twice.")
            under = [x for x in c.categories.tree() if x.depth >= 2 and x.code.startswith(parent_code + ".")
                     and x.name.casefold() == item.name.casefold()]
            if under:
                item.status, item.code = EXISTS, under[0].code
            new_categories[key] = item
        except (ValueError, LightningError) as error:
            item.status, item.error = ERROR, str(error)

    taken: dict[tuple, list[str]] = {}
    entry_rows = _sheet(sheets, "Entries")
    # The ledger keeps the saved payee's name ("Amazon" is stored as "Amazon Egypt"), so repeats are looked for under it.
    payees = c.counterparties.resolve_many(tuple(dict.fromkeys(row["Counterparty"] for _, row in entry_rows)))
    for line, row in entry_rows:
        item = EntryRow(line, account=row["Account"], category=row["Category"], counterparty=row["Counterparty"],
                        currency=row["Currency"].upper(), note=row["Note"], raw=row)
        preview.entries.append(item)
        if not normalize(item.counterparty):
            item.counterparty = ""  # "-" or "--" in the cell means no payee
        try:
            if row["Reference"]:
                item.status, item.ref = EXISTS, _known_reference(c, row["Reference"])
                continue
            item.date = _day(row["Date"])
            item.amount = to_decimal(row["Amount"], "amount")
            if item.amount == ZERO:
                raise ValueError("The amount cannot be zero.")
            current, currency, _ = _account(item.account, sheet_accounts, existing)
            if item.currency and item.currency != currency:
                raise ValueError("This entry’s currency is not the account’s. Entries in another currency are not imported here.")
            item.currency = currency
            check_places(item.amount, c.assets.cash_asset(currency).quantity_decimals, "amount")
            _check_rate(c, currency, item.date)
            item.category_key, movement = _resolve_category(item.category, by_name, by_code, new_categories, parents)
            if movement == Movement.INFLOW and item.amount < ZERO and not _both(item.category_key, by_code):
                raise ValueError("This is an income category, but the amount is money out.")
            if current is not None:
                item.account_id = current.id
                saved = payees.get(item.counterparty)
                key = (item.date, current.id, _e6(item.amount), (saved["name"] if saved else item.counterparty).casefold())
                if key not in taken:
                    taken[key] = [r["ref"] for r in _rows(c, key)]
                if taken[key]:
                    item.status = DUPLICATE
                    item.ref = taken[key].pop(0)  # each existing entry answers one row
        except (ValueError, LightningError) as error:
            item.status, item.error = ERROR, str(error)

    _prepare_transfers(c, _sheet(sheets, "Transfers"), preview, sheet_accounts, existing)
    return preview


def _prepare_transfers(c, rows, preview: Preview, sheet_accounts, existing) -> None:
    taken: dict[tuple, list[str]] = {}
    for line, row in rows:
        item = TransferRow(line, source=row["From"], target=row["To"], note=row["Note"], raw=row)
        preview.transfers.append(item)
        try:
            if row["Reference"]:
                item.status, item.ref = EXISTS, _known_reference(c, row["Reference"])
                continue
            item.date = _day(row["Date"])
            item.amount = to_decimal(row["Amount"], "amount")
            if item.amount <= ZERO:
                raise ValueError("Write a transfer’s amount as a positive number: From is where the money left.")
            source, item.currency, source_type = _account(item.source, sheet_accounts, existing)
            target, target_currency, target_type = _account(item.target, sheet_accounts, existing)
            if item.source.casefold() == item.target.casefold() or (source and target and source.id == target.id):
                raise ValueError("A transfer needs two different accounts.")
            if not {source_type, target_type} <= TRANSFER_TYPES:
                raise ValueError("Transfers here are between bank, cash and brokerage accounts only.")
            if item.currency != target_currency:
                raise ValueError("Both accounts of a transfer must use the same currency.")
            check_places(item.amount, c.assets.cash_asset(item.currency).quantity_decimals, "amount")
            _check_rate(c, item.currency, item.date)
            if source and target:
                key = (item.date, source.id, target.id, _e6(item.amount))
                if key not in taken:
                    taken[key] = [r["ref"] for r in _transfer_rows(c, key)]
                if taken[key]:
                    item.status = DUPLICATE
                    item.ref = taken[key].pop(0)  # each existing transfer answers one row
        except (ValueError, LightningError) as error:
            item.status, item.error = ERROR, str(error)


def _day(text) -> str:
    """A row's day, refused here when recording it would refuse it later and stop the whole file."""
    day = entry_date(from_excel_serial(text, True), "date")
    if day > today():
        raise ValueError(f"{fmt_date(day)} is in the future. Record transactions on or after the day they happen.")
    return fmt_date(day)


def _known_reference(c, reference: str) -> str:
    found = c.db.scalar("SELECT ref FROM transactions WHERE lower(ref) = lower(?)", (reference,))
    if not found:
        raise ValueError("This reference is not in this profile. Leave it empty for a new entry.")
    return found


def _account(name: str, sheet_accounts, existing):
    """(the profile's account or None when the file makes it, its currency, its type) for a name or code in a row."""
    row, current = sheet_accounts.get(name.casefold()), existing.get(name.casefold())
    if row is not None and row.status == ERROR:
        raise ValueError("Its account row has a problem; fix that row first.")
    if row is not None and row.status == NEW:
        return None, row.currency, AccountType(row.account_type)
    if current is None:
        raise ValueError("The account is not on the Accounts sheet or in Lightning.")
    return current, current.currency, current.account_type


def _check_rate(c, currency: str, day: str) -> None:
    """Money in another currency needs a rate near its day; said on its row, so it never stops the whole file."""
    base = c.transactions.base_currency
    if currency != base and not rate_for(c.db, currency, base, day):
        raise ValueError(f"No {currency}/{base} exchange rate within {MISSING_DAYS} days before {day}. "
                         "Add a dated rate before recording this amount.")


def _free_segment(c, parent_code: str, name: str) -> str:
    """A new category's code under its parent: from its name, a plain one for a name with no Latin letters ("قهوة"),
    and numbered when another category already has it ("Food" beside "Food & groceries", whose code is FOOD)."""
    stem = slug(name, max_len=24, sep="_") or "CATEGORY"
    segment, number = stem, 2
    while c.categories.repo.code_exists(f"{parent_code}.{segment}"):
        segment, number = f"{stem}_{number}", number + 1
    return segment


def _both(category_key: str, by_code) -> bool:
    cat = by_code.get(category_key.casefold())
    return cat is not None and cat.direction == Direction.BOTH


def _resolve_category(text, by_name, by_code, new_categories, parents):
    """(a key: an existing category's code or "new:<group> / <name>", its movement)."""
    key = text.casefold()
    if not key:
        raise ValueError("Write the category.")
    if key in by_code:
        found = [by_code[key]]
    else:
        found = by_name.get(key, [])
    if len(found) > 1:
        raise ValueError("The category name is in more than one group. Write it as Group / Name.")
    if found:
        if found[0].is_system or found[0].code.startswith("EXP.SYSTEM"):
            raise ValueError("System categories cannot be used here; pick another.")
        return found[0].code, found[0].movement
    for new_key, item in new_categories.items():
        if item.status == NEW and key in (item.name.casefold(), new_key):
            return f"new:{new_key}", Movement.INFLOW if item.money.casefold() == "income" else Movement.OUTFLOW
    raise ValueError("The category is not on the Categories sheet or in Lightning.")


def _e6(amount: Decimal) -> int:
    return int(amount * 1_000_000)


def _rows(c, key):
    date, account_id, amount_e6, counterparty = key
    return c.db.all(
        "SELECT t.ref FROM transactions t JOIN ledger_entries l ON l.transaction_id = t.id "
        "WHERE t.date = ? AND l.account_id = ? AND l.amount_e6 = ? AND lower(t.counterparty) = ? "
        "AND t.status = 'POSTED' AND t.type IN ('IN', 'OUT') ORDER BY t.id", (date, account_id, amount_e6, counterparty))


def _transfer_rows(c, key):
    return c.db.all(
        "SELECT t.ref FROM transactions t JOIN ledger_entries a ON a.transaction_id = t.id "
        "JOIN ledger_entries b ON b.transaction_id = t.id WHERE t.date = ? AND a.account_id = ? AND b.account_id = ? "
        "AND a.amount_e6 = -? AND b.amount_e6 = -a.amount_e6 AND t.status = 'POSTED' AND t.type = 'TRF' ORDER BY t.id", key)


@dataclass
class Result:
    accounts: list[AccountRow]
    categories: list[CategoryRow]
    entries: list[EntryRow]
    transfers: list[TransferRow]
    skipped: list


def confirm(c, data: bytes) -> Result:
    """Create what the preview showed as new, all or nothing. Rows with problems are returned as `skipped`."""
    preview = prepare(c, data)
    made_categories: dict[str, str] = {}
    with settled_write(c):
        for item in preview.accounts:
            if item.status == NEW:
                account = c.account_flows.open_account(item.name, item.account_type, item.date, item.balance,
                                                       currency=item.currency)
                item.code = account.code
        for item in preview.categories:
            if item.status == NEW:
                parent = c.categories.get_by_code(item.parent_code)
                cat = c.categories.create(parent.id, item.name, _free_segment(c, item.parent_code, item.name))
                c.categories.set_direction(cat.id, Direction.IN if item.money.casefold() == "income" else Direction.OUT)
                item.code = cat.code
                made_categories[f"new:{item.group.casefold()} / {item.name.casefold()}"] = cat.code
        accounts = {a.code.casefold(): a for a in c.accounts.list()} | {a.name.casefold(): a for a in c.accounts.list()}
        for item in preview.entries:
            if item.status != NEW:
                continue
            # The person confirmed these names in the review: a new payee is kept as written, also beside a similar one.
            if item.counterparty and not c.counterparties.resolve(item.counterparty):
                c.counterparties.create(item.counterparty)
            category = c.categories.get_by_code(made_categories.get(item.category_key, item.category_key))
            account = accounts[item.account.casefold()]
            post = c.transactions.record_inflow if item.amount > ZERO else c.transactions.record_outflow
            txn = post(item.date, account.id, abs(item.amount), category.id, counterparty=item.counterparty,
                       notes=item.note, source=TxnSource.IMPORT)
            item.ref = txn.ref
        for item in preview.transfers:
            if item.status == NEW:
                item.ref = c.transactions.record_transfer(
                    item.date, accounts[item.source.casefold()].id, accounts[item.target.casefold()].id, item.amount,
                    notes=item.note, source=TxnSource.IMPORT).ref
    return Result(preview.accounts, preview.categories, preview.entries, preview.transfers, preview.problems)
