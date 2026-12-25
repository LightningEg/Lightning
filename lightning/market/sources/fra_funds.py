"""Egypt's Financial Regulatory Authority publishes every fund's NAV on its "I Invest" site: one page for all funds and
one for gold and metals. Each is a plain table of Arabic names, no codes, so quotes are keyed by the name as printed.
Many rows are not prices: 0.000 means none was sent, and a fund can appear twice, once with a year-old price."""
from __future__ import annotations

import html
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from ..model import Quote, SourceError, SourceResult

NAME = "Fund regulator (FRA)"
PRICES = "https://iinvest.org.eg/" + quote("اسعار-الصناديق") + "/"
GOLD = "https://iinvest.org.eg/gold-data/"
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def name_key(text: str) -> str:
    return " ".join(text.split())


def parse(text: str) -> SourceResult:
    """Each fund's newest real price. The name comes first (after a serial on the main page), the price and its date last."""
    result = SourceResult("fra-funds")
    newest: dict[str, Quote] = {}
    rows = 0
    for row in _ROW.findall(text):
        cells = [name_key(html.unescape(re.sub(r"<[^>]+>", "", cell))) for cell in _CELL.findall(row)]
        if len(cells) != 4:
            continue
        rows += 1
        found = _DATE.fullmatch(cells[3])
        name = cells[1] if cells[0].isdigit() else cells[0]
        if not found or not name:
            continue
        try:
            day = date(int(found[3]), int(found[2]), int(found[1])).isoformat()
            close = Decimal(cells[2].replace(",", ""))
        except (ValueError, InvalidOperation):
            continue
        if close.is_finite() and close > 0 and (name not in newest or day > newest[name].date):
            newest[name] = Quote(name, day, close, result.source)
    if rows < 2:
        raise SourceError("The fund regulator's page has no price table; it may have moved or changed")
    result.quotes = list(newest.values())
    return result


def fetch(session) -> SourceResult:
    """Both pages as one list. The gold page prints more decimals, so it wins for a fund that is on both."""
    result = parse(session.get_text(PRICES))
    merged = {q.key: q for q in result.quotes}
    for q in parse(session.get_text(GOLD)).quotes:
        if q.key not in merged or q.date >= merged[q.key].date:
            merged[q.key] = q
    result.quotes = list(merged.values())
    return result
