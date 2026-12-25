"""The Egyptian Investment Management Association (EIMA) publishes a PDF of every fund's NAV for each week, uploaded in
batches, often weeks late. One page lists the files; its robots.txt asks for 30 seconds between requests, so give these
functions a session that waits that long. Quotes are keyed by the row's fund name and manager, as printed."""
from __future__ import annotations

import html
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from ..model import Quote, SourceError, SourceResult

NAME = "Fund managers (EIMA)"
REPORTS = "https://eima.org.eg/?page_id=1886"
INTERVAL = 30.0
MAX_BYTES, MAX_PAGES, MAX_TEXT = 8 * 1024 * 1024, 20, 2_000_000
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
           "december")
_LINK = re.compile(r'<a[^>]+href="https?://(?:www\.)?eima\.org\.eg(/wp-content/uploads/[^"?#]+\.pdf)"[^>]*>(.*?)</a>',
                   re.S | re.I)
_LISTED = re.compile(r"([A-Za-z]+)\s+(\d{1,2})[a-z]{0,2},?\s*(\d{4})")
_TITLE = re.compile(r"^\s*(\d{1,2}-[A-Z][a-z]{2}-\d{2})\s*$", re.M)
_ROW = re.compile(r"^\d+ (?P<name>.+?) (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d\d (?P<initial>[\d.,]+) "
                  r"(?P<nav>\d[\d,]*(?:\.\d+)?) -?[\d.]+%")
_HEADING = re.compile(r"^(?:Open|Index|Exchange|Capital|Asset|Foreign)\b", re.I)


def name_key(text: str) -> str:
    """A printed name with its footnote stars, extra spaces and long dashes set aside."""
    return " ".join(text.replace("*", " ").replace("\u2013", "-").split())


def parse_reports(text: str) -> list[tuple[str, str]]:
    """The files listed, oldest first: (the day its prices are for, address)."""
    files = {}
    for path, label in _LINK.findall(text):
        found = _LISTED.search(html.unescape(re.sub(r"<[^>]+>", "", label)))
        if found and found[1].lower() in _MONTHS:
            try:
                day = date(int(found[3]), _MONTHS.index(found[1].lower()) + 1, int(found[2]))
            except ValueError:
                continue
            files[day.isoformat()] = f"https://eima.org.eg{path}"
    if not files:
        raise SourceError("EIMA's page lists no weekly files; it may have moved or changed")
    return sorted(files.items())


def parse_text(pages: list[str], day: str) -> SourceResult:
    """The pound prices of `day`. Left out: a block set apart for its other valuation date, dollar and euro funds (their
    first value carries the sign), and rows without a price or whose weekly return is a spreadsheet error."""
    result = SourceResult("eima")
    for page in pages:
        titles = {datetime.strptime(t, "%d-%b-%y").date().isoformat() for t in _TITLE.findall(page)}
        if titles != {day}:
            continue
        apart = False
        for line in page.splitlines():
            line = name_key(line)
            row = _ROW.match(line)
            if row is None:
                if "difference in valuation date" in line:
                    apart = True
                elif _HEADING.match(line):
                    apart = False
                continue
            nav = Decimal(row["nav"].replace(",", ""))
            if nav > 0 and not apart:
                result.quotes.append(Quote(row["name"], day, nav, result.source))
    if not result.quotes:
        raise SourceError("EIMA's weekly file has no prices Lightning can read; its layout may have changed")
    return result


def parse_report(data: bytes, day: str) -> SourceResult:
    from pypdf import PdfReader
    if len(data) > MAX_BYTES or not data.startswith(b"%PDF"):
        raise SourceError("EIMA answered with something other than its weekly file")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise SourceError("EIMA's weekly file is not the one Lightning knows")
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
            if sum(map(len, pages)) > MAX_TEXT:
                raise SourceError("EIMA's weekly file is not the one Lightning knows")
    except SourceError:
        raise
    except Exception as exc:  # noqa: BLE001 - pypdf raises many kinds for a damaged file; all mean "cannot be read"
        raise SourceError(f"EIMA's weekly file could not be read ({exc.__class__.__name__})") from None
    return parse_text(pages, day)


def find(result: SourceResult, name: str, manager: str) -> Quote | None:
    """The one row for this fund and manager; None when there is none, or more than one."""
    start = name_key(f"{name} {manager}")
    rows = [q for q in result.quotes if q.key == start or q.key.startswith(start + " ")]
    return rows[0] if len(rows) == 1 else None


def fetch_reports(session) -> list[tuple[str, str]]:
    return parse_reports(session.get_text(REPORTS))


def fetch(session, day: str, url: str) -> SourceResult:
    return parse_report(session.get(url), day)
