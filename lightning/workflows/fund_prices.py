"""Egyptian funds from two sources (owner, 2026-12-24: "Both sources, always show the date"): the regulator's
page, which has today's price for some funds and no history, and EIMA's weekly files, which have nearly every fund but
arrive weeks late. The newest price wins and keeps its own date; on the same day the regulator's wins.

The two print some funds in different units (one hundred times apart: a fund split its units, or a source did not
follow), and a wrong unit would value a holding at a hundredth. So a price is kept only if it fits the newest price
known before it, from the other source or the holding's own; if not, the person is asked for it. Once they type one,
or buy, that is the price the next must fit.

Both are read whole, so asking reveals nothing about what you hold. No database here: live_prices plans and saves.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from lightning.assets.catalog import fund_sources
from lightning.market.model import SourceError
from lightning.market.sources import eima, fra_funds

WEEKLY_SETTING = "fund_weekly_prices"   # {ticker: {day: price}} from the weekly files already read
KEEP_FILES = 14                         # a year of month-ends, and the newest
FILES_PER_RUN = 2                       # EIMA asks for 30 seconds between requests
FOUND = "fund:"                         # how a file's prices travel in gather()'s answer: fund:AZS


def linked(asset) -> str:
    """The fund's ticker when the reviewed list names it at a source; both price these funds in pounds only."""
    ticker = asset.ticker.upper() if asset.code.startswith("FND:") and asset.ticker else ""
    return ticker if ticker in fund_sources() and asset.currency == "EGP" else ""


def _days(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def fits(day: str, close: Decimal, other_day: str, other: Decimal) -> bool:
    """Whether two prices can be the same fund in the same unit: within 5% and 1% more a day apart, at most half as
    much again; three times when they are over half a year apart. Wide on purpose: it catches units, not markets."""
    days = _days(day, other_day)
    limit = Decimal(3) if days > 180 else min(Decimal("1.05") + Decimal(days) / 100, Decimal("1.5"))
    return max(close, other) <= min(close, other) * limit


def choose(regulator: tuple[str, Decimal] | None, weekly: dict[str, Decimal], known: tuple[str, Decimal] | None,
           month_ends: list[str], on: str, near: int) -> tuple[dict[str, Decimal], bool]:
    """The prices to keep (the newest, and one for each month-end) and whether one was held back for the person."""
    points = [(day, close, "eima") for day, close in weekly.items() if day <= on]
    if regulator and regulator[0] <= on:
        points.append((*regulator, "fra"))      # sorts after EIMA's on the same day, so it wins
    points.sort(key=lambda p: (p[0], p[2]))
    if not points:
        return {}, False
    wanted = [] if known and known[0] >= points[-1][0] else [points[-1]]
    for end in month_ends:
        before = [p for p in points if p[0] <= end and _days(p[0], end) <= near]
        if before and before[-1] not in wanted:
            wanted.append(before[-1])
    picks, held_back = {}, False
    for point in wanted:
        earlier = [(p[0], p[1]) for p in points if p != point and p[0] <= point[0]]
        checks = [known] if known and known[0] > point[0] else []
        if known and known[0] <= point[0] and (not earlier or known[0] >= earlier[-1][0]):
            checks.append(known)
        elif earlier:
            checks.append(earlier[-1])
        if all(fits(point[0], point[1], *check) for check in checks):
            picks[point[0]] = point[1]
        else:
            held_back = True
    return picks, held_back


def files_needed(files: list[tuple[str, str]], read: set[str], month_ends: list[str], near: int) -> list[tuple[str, str]]:
    """The weekly files worth reading: the newest, then the one standing for each month-end, latest first."""
    needed = files[-1:]
    for end in sorted(set(month_ends), reverse=True):
        before = [f for f in files if f[0] <= end and _days(f[0], end) <= near]
        if before and before[-1] not in needed:
            needed.append(before[-1])
    return [f for f in needed if f[0] not in read]


def read_file(session, day: str, url: str) -> dict[str, Decimal]:
    """One weekly file: every linked fund's price, held or not, so a fund bought later needs no second download."""
    report = eima.fetch(session, day, url)
    prices = {}
    for ticker, source in fund_sources().items():
        quote = eima.find(report, source.eima, source.manager) if source.eima else None
        if quote:
            prices[ticker] = quote.close
    if not prices:
        raise SourceError("EIMA's weekly file names none of the funds Lightning knows")
    return prices


def regulator_prices(session) -> dict[str, tuple[str, Decimal]]:
    names = {q.key: q for q in fra_funds.fetch(session).quotes}
    found = {ticker: names.get(fra_funds.name_key(source.regulator)) for ticker, source in fund_sources().items()}
    return {ticker: (quote.date, quote.close) for ticker, quote in found.items() if quote}


def load_weekly(text: str | None) -> dict[str, dict[str, Decimal]]:
    try:
        return {ticker: {day: Decimal(close) for day, close in days.items()}
                for ticker, days in json.loads(text or "{}").items()}
    except (ValueError, AttributeError, TypeError, InvalidOperation):
        return {}       # unreadable: the files are simply read again


def dump_weekly(weekly: dict[str, dict[str, Decimal]]) -> str:
    kept = sorted({day for days in weekly.values() for day in days})[-KEEP_FILES:]
    return json.dumps({ticker: {day: format(close, "f") for day, close in sorted(days.items()) if day in kept}
                       for ticker, days in sorted(weekly.items())})
