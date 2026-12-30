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

from .workbook_import import NOT_NEW, _after_load, _load, _schema, _unused, prepare_import

SHOWN_UNCHANGED = 4   # accounts whose balance stays: listed up to this many, then counted in one row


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


@dataclass(frozen=True)
class Review:
    lines: list[Line]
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
    changed, same = [x for x in lines if x.changed], [x for x in lines if not x.changed]
    listed = same if len(same) <= SHOWN_UNCHANGED else []
    columns, rows = tables["transactions"]
    refs = {row[columns.index("ref")] for row in rows}
    mine = [row["ref"] for row in c.db.all("SELECT ref FROM transactions")]
    # Bank messages and statement rows still waiting for a yes are not transactions yet, and would go too.
    columns, waiting = tables["bank_import_rows"]
    held = {row[columns.index("raw_json")] for row in waiting}
    lost = sum(row["raw_json"] not in held for row in c.db.all("SELECT raw_json FROM bank_import_rows WHERE status='REVIEW'"))
    return Review(changed + listed, len(same) - len(listed), len(mine), len(rows),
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
    language, hidden = (c.settings.get(key) for key in ("locale", "privacy_mode"))
    undo, c.db.undo = c.db.undo, None   # the copy is the way back; one step of Undo cannot hold a whole ledger
    try:
        with c.db.transaction():
            _load(c.db.conn, tables, _schema(c))
            c.sms_imports.follow_accounts(codes)
            for key, value in (("locale", language), ("privacy_mode", hidden)):   # how this person reads it, not a record
                if value is not None:
                    c.settings.set(key, value)
            _after_load(c, tables)
    finally:
        c.db.undo = undo
    if undo is not None:
        undo.clear()
    c.refresh_profile_currency()
    return len(tables["transactions"][1]), kept
