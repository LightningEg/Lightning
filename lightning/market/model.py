"""What adapters return: instruments they list and the closes they report."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from lightning.market.bundle import Instrument


class SourceError(RuntimeError):
    """A source answered with something other than the data we expect: blocked, moved or changed."""


class NotFound(SourceError):
    """HTTP 404: the source answered, and has nothing under that address."""


@dataclass(frozen=True)
class Quote:
    key: str
    date: str
    close: Decimal
    source: str


@dataclass
class SourceResult:
    source: str
    instruments: list[Instrument] = field(default_factory=list)
    quotes: list[Quote] = field(default_factory=list)
    month_ends: list[Quote] = field(default_factory=list)   # the last month-end's closes, where the source gives them
