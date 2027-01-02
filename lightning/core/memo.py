"""Request-scoped memo for pure read functions.

A page often asks for the same figure many times (the Overview's position at several dates, the same
month's spending for every budget line), and moving between tabs asks for the same figures again though
nothing was recorded in between. Inside ``request_cache(db)`` a function decorated with ``@request_cached``
computes each distinct call once; outside it, nothing is cached and every call reads the database as before.

The app's requests pass ``kept=True``: the figures stay with the open connection from one request to the next,
so on a phone a tab opened again does not read the whole ledger again. Without it the memo lives for one block.

The memo can never serve a figure older than the database it was read from:
- any write on the connection (SQLite ``total_changes``) empties it;
- between requests, so does a write by another connection (``PRAGMA data_version``) and a new day;
- closing the connection (locking the profile) drops it, so no figure outlives the open profile;
- nothing is cached or served while a transaction is open, so a rolled-back write leaves nothing behind;
- nothing is cached once its connection is closed (the profile reopened during the request, as sync's take back
  does), so the page reads the reopened ledger directly.

``pure=True`` is the one exception: arithmetic whose answer depends on its arguments alone, never on a record or the day.
It stays through a write and inside a transaction, and goes when the profile closes.

Callers get a copy of a cached list, dict or tuple (``deep=True`` copies all the way down), so a caller
that edits its result cannot change what the next caller reads.
"""

from __future__ import annotations

import copy
import functools
import itertools
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import is_dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from .dates import today

KEPT_AT_MOST = 20_000   # figures kept between requests; browsing many periods starts afresh past it
WORKED_OUT_AT_MOST = 1_000   # the same for ``pure`` answers: each holds all it was asked with, and no save empties them


class _Scope:
    __slots__ = ("db", "stamp", "values", "seen", "worked_out")

    def __init__(self, db: Any):
        self.db = db
        self.stamp: tuple | None = None
        self.values: dict = {}
        self.worked_out: dict = {}  # answers that depend on nothing but what was asked (``pure``)
        self.seen: tuple | None = None

    def begin(self) -> None:
        """A new request on kept figures: empty them if another connection wrote, or the day changed."""
        if getattr(self.db, "closed", False):
            return
        conn = self.db.conn
        seen = (conn, conn.execute("PRAGMA data_version").fetchone()[0], today())
        if seen != self.seen or len(self.values) > KEPT_AT_MOST:
            self.values.clear()
            self.seen = seen
        if len(self.worked_out) > WORKED_OUT_AT_MOST:
            self.worked_out.clear()

    def usable(self) -> tuple | None:
        """The connection and its change count when the memo may be used now, else None."""
        if getattr(self.db, "closed", False):
            return None
        conn = self.db.conn
        if conn.in_transaction:
            return None
        changes = (conn, conn.total_changes)
        if changes != self.stamp:
            self.values.clear()
            self.stamp = changes
        return changes


_SCOPE: ContextVar[_Scope | None] = ContextVar("lightning_request_cache", default=None)


@contextmanager
def request_cache(db: Any, *, kept: bool = False) -> Iterator[None]:
    """Memoize decorated reads against ``db`` until the block ends, or with ``kept`` until something changes."""
    if kept:
        scope = db.figures
        if scope is None:
            scope = db.figures = _Scope(db)
        scope.begin()
    else:
        scope = _Scope(db)
    token = _SCOPE.set(scope)
    try:
        yield
    finally:
        _SCOPE.reset(token)


_OPENED = itertools.count(1)


def records_mark(db: Any) -> str:
    """The state of the records now, as "<opened>-<day>:<changes>": it moves with any write, here or by another connection,
    with a new day and when the profile is opened again. "" when the profile is closed."""
    if getattr(db, "closed", False):
        return ""
    conn = db.conn
    if db.opened_as is None or db.opened_as[0] is not conn:
        db.opened_as = (conn, next(_OPENED))
    changes = conn.total_changes + conn.execute("PRAGMA data_version").fetchone()[0]  # both only ever grow
    return f"{db.opened_as[1]}-{today()}:{changes}"


def in_request() -> bool:
    """True while decorated reads are being memoized (a request, outside any transaction)."""
    scope = _SCOPE.get()
    return scope is not None and scope.usable() is not None


def _shallow(value: Any) -> Any:
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, tuple) and type(value) is tuple:
        return tuple(_shallow(item) for item in value)
    return value


# Values that never change: a copy can share them.
_FIXED = frozenset({str, int, float, bool, type(None), bytes, Decimal, date, datetime})


def _deep(value: Any, seen: dict) -> Any:
    """``copy.deepcopy`` with a short way through the lists, dicts and records of plain values most figures are made of.
    ``seen`` is deepcopy's own memo, so what is shared inside a figure stays shared in its copy."""
    kind = type(value)
    if kind in _FIXED:
        return value
    if kind is dict or kind is list or is_dataclass(kind) and all(
            type(item) in _FIXED or isinstance(item, Enum) for item in getattr(value, "__dict__", {"": []}).values()):
        found = seen.get(id(value))
        if found is not None:
            return found
        if is_dataclass(kind):  # a record of plain values
            made = seen[id(value)] = object.__new__(kind)
            made.__dict__.update(value.__dict__)
        elif kind is dict:
            made = seen[id(value)] = {}
            for key, item in value.items():
                made[key if type(key) in _FIXED else _deep(key, seen)] = item if type(item) in _FIXED else _deep(item, seen)
        else:
            made = seen[id(value)] = []
            made.extend([item if type(item) in _FIXED else _deep(item, seen) for item in value])
        return made
    if kind is tuple:
        return tuple([item if type(item) in _FIXED else _deep(item, seen) for item in value])
    return copy.deepcopy(value, seen)


def request_cached(func: Callable | None = None, *, deep: bool = False, pure: bool = False) -> Callable:
    """Decorate a pure read (method or function) whose arguments are hashable. ``pure`` is for arithmetic alone: the
    answer comes from the arguments and nothing in the database, so a write does not empty it. It still goes with the
    open connection, as every figure does."""
    def decorate(fn: Callable) -> Callable:
        name = f"{fn.__module__}.{fn.__qualname__}"
        give = (lambda value: _deep(value, {})) if deep else _shallow

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            scope = _SCOPE.get()
            if scope is None:
                return fn(*args, **kwargs)
            try:
                key = (name, args, tuple(sorted(kwargs.items())))
                hash(key)
            except TypeError:
                return fn(*args, **kwargs)
            if pure:
                if key not in scope.worked_out:
                    scope.worked_out[key] = fn(*args, **kwargs)
                return give(scope.worked_out[key])
            stamp = scope.usable()
            if stamp is None:
                return fn(*args, **kwargs)
            if key in scope.values:
                return give(scope.values[key])
            value = fn(*args, **kwargs)
            if scope.usable() == stamp:  # nothing was written while it was computed
                scope.values[key] = value
                return give(value)
            return value

        return wrapper

    return decorate(func) if func is not None else decorate
