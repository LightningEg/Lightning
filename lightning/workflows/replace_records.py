"""Load a complete Lightning workbook over the records of a profile in use (owner decision 2026-12-30: "Do both").

The review compares each account's balance here with its balance in the file, and counts what the file does not hold.
Confirming keeps a verified copy first, then replaces every record in one transaction. The profile itself stays: its
password, theme, reminders, SMS links and paired devices are settings that the workbook never carries.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from lightning.accounts.totals import roll_up_pockets
from lightning.core.dates import today
from lightning.core.money import ZERO

from .workbook_import import NOT_NEW, _after_load, _load, _schema, _unused, how_read, prepare_import

SHOWN = 5   # accounts on the review before the rest fold away (owner: no list longer than 4 or 5)


@dataclass(frozen=True)
class Line:
    """One account on the review. ``was`` and ``now`` are None when it cannot be valued; ``here`` and ``coming`` say
    whether it exists in the profile and in the file."""
    name: str
    here: bool
    coming: bool
    was: Decimal | None = None
    now: Decimal | None = None

    @property
    def changed(self) -> bool:
        return (self.here, self.was) != (self.coming, self.now)

    @property
    def moved(self) -> Decimal:
        """How far the balance moves; one that cannot be compared comes first."""
        if (self.here and self.was is None) or (self.coming and self.now is None):
            return Decimal("Infinity")
        return abs((self.now or ZERO) - (self.was or ZERO))


@dataclass(frozen=True)
class Review:
    lines: list[Line]    # the first four or five, the biggest change first
    more: list[Line]     # the other changed accounts
    unchanged: int       # accounts left out of ``lines`` because their balance stays
    records_here: int
    records_coming: int
    missing: int         # records here that the file does not hold: they go
    stamp: tuple         # what the profile held when it was compared


def unused(c) -> bool:
    """Whether a complete workbook can simply fill this profile."""
    try:
        _unused(c)
    except ValueError:
        return False
    return True


def can_replace(c) -> bool:
    """Only where a copy can be kept first: a profile on this device's disk, open for writing."""
    return not c.db.read_only and not getattr(c, "is_journal", False) and c.db.path != ":memory:"


def _balances(c) -> dict[str, tuple[str, Decimal | None]]:
    """{account code: (name, value today)} as the Accounts page lists them: active, one row a broker, and no value
    where a foreign balance has no exchange rate."""
    rows = []
    for account in c.accounts.list():
        value = c.reporting.account_value(account.id, today())
        if account.currency != c.base_currency and account.account_type.value in ("CASH", "BANK", "BROKERAGE"):
            cash = c.reporting.account_balance(account.id, today())
            if c.reporting.valuer.value(c.assets.cash_asset(account.currency), cash, today()).value is None:
                value = None
        rows.append((account, value, value, 0))
    return {account.code: (account.name, value) for account, value, _owned, _count in roll_up_pockets(rows) if account.active}


def _stamp(c) -> tuple:
    return (*c.db.one("SELECT COUNT(*), MAX(id), MAX(updated_at) FROM transactions"),
            *c.db.one("SELECT COUNT(*), MAX(id) FROM bank_import_rows"))


def compare(c, tables, blank) -> Review:
    """``blank`` is an empty ledger in memory: the file is loaded there, so both sides are valued by the same code."""
    with blank.db.transaction():
        _load(blank.db.conn, tables, _schema(blank))
    blank.refresh_profile_currency()
    here, coming = _balances(c), _balances(blank)
    lines = []
    for code in dict.fromkeys((*here, *coming)):
        name = (coming.get(code) or here.get(code))[0]
        lines.append(Line(name, code in here, code in coming, here.get(code, ("", None))[1], coming.get(code, ("", None))[1]))
    changed, same = sorted((x for x in lines if x.changed), key=lambda x: x.moved, reverse=True), [x for x in lines if not x.changed]
    listed = same if len(lines) <= SHOWN else []
    first = SHOWN if len(changed) <= SHOWN else SHOWN - 1  # not money: rows
    columns, rows = tables["transactions"]
    refs = {row[columns.index("ref")] for row in rows}
    mine = [row["ref"] for row in c.db.all("SELECT ref FROM transactions")]
    # Bank messages and statement rows still waiting for a yes are not transactions yet, and would go too.
    columns, waiting = tables["bank_import_rows"]
    held = {row[columns.index("raw_json")] for row in waiting}
    lost = sum(row["raw_json"] not in held for row in c.db.all("SELECT raw_json FROM bank_import_rows WHERE status='REVIEW'"))
    return Review(changed[:first] + listed, changed[first:], len(same) - len(listed), len(mine), len(rows),
                  sum(ref not in refs for ref in mine) + lost, _stamp(c))


def replace(c, data: bytes, stamp: tuple) -> tuple[int, Path]:
    """Keep a copy, then put the file's records in place of the profile's: (how many came in, the copy)."""
    if not can_replace(c):
        raise ValueError(NOT_NEW)
    tables = prepare_import(c, data, replacing=True)
    if _stamp(c) != stamp:
        raise ValueError("Your records changed after this review. Upload the file again.")
    kept = c.keep_before_replacing()
    if kept is None:
        raise ValueError("Lightning could not save a copy first, so nothing was changed.")
    codes = {row["id"]: row["code"] for row in c.db.all("SELECT id, code FROM accounts")}
    reading = how_read(c)
    undo, c.db.undo = c.db.undo, None   # the copy is the way back; one step of Undo cannot hold a whole ledger
    try:
        with c.db.transaction():
            _load(c.db.conn, tables, _schema(c))
            c.sms_imports.follow_accounts(codes)
            _after_load(c, tables, reading)
    finally:
        c.db.undo = undo
    if undo is not None:
        undo.clear()
    c.refresh_profile_currency()
    return len(tables["transactions"][1]), kept
