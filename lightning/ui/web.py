"""FastAPI app factory. The UI only calls services/workflows — no SQL, no financial math."""

from __future__ import annotations

import contextvars
import functools
import hashlib
import json
import logging
from contextlib import contextmanager

import re
import string
import secrets
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlparse, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup, escape
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exception_handlers import http_exception_handler
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lightning import DISPLAY_VERSION
from lightning.bootstrap import Container
from lightning.core.dates import WEEK_STARTS, fmt_date, month_of, today
from lightning.ui.date_text import day_text, human_dates, moment_text, month_chip, month_name, month_short, month_text, range_text, weekday_text
from lightning.ui.inside import is_inside
from lightning.core.errors import LightningError, MissingRateError, NotFoundError, ValidationError
from lightning.core.figures import FIGURES
from lightning.core.memo import records_mark, request_cache
from lightning.core.money import ZERO, fmt, quantize, signed_pct as _signed_pct, to_decimal
from lightning.planning.position import whole_bridge_parts
from lightning.workflows import live_prices
from lightning.transactions.figures import day_nets, group_value_updates
from lightning.ui import charts, sections
from lightning.ui.themes import theme_id, theme_name
from lightning.ui.entitlements import marketplace_url, owned as owned_themes, store_themes
from lightning.ui.i18n import BROWSER_UI, _COUNTED, counted, localize_html, localized_figures, translate, translate_template
from lightning.ui.i18n_onboarding import drawn

UI_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(UI_DIR / "templates"))
templates.env.globals["week_start"] = (WEEK_STARTS + 1) % 7  # not money: JavaScript getDay() has Sunday as 0


def _minus(text: str) -> str:
    """Screens show a true minus (−5,000.00); exports keep the ASCII hyphen."""
    return "\u2212" + text[1:] if text.startswith("-") else text


# Reporting pages show money rounded to the nearest unit; stored values, entry fields and registers
# keep their decimals. A template that asks for places explicitly (an input's value) gets them.
_ROUND_MONEY: contextvars.ContextVar[bool] = contextvars.ContextVar("round_money", default=False)
REPORTING_TEMPLATES = ("dashboard/", "todo.html", "phone/todo.html", "phone/home.html", "phone/investments/targets", "phone/money.html", "phone/money_accounts.html", "phone/money_bills.html", "phone/money_report.html", "phone/add_bills.html", "phone/catch_up.html", "phone/budget_flexible.html", "phone/budget_next.html", "phone/budget_plan.html", "phone/budget_everyday", "phone/budget/", "phone/birdview/", "budget.html", "budget_flexible.html", "budget_everyday", "birdview/", "investments/index.html", "investments/holding.html", "investments/certificate.html", "financial_health.html",
                       "phone/investments/changed", "phone/investments/person.html", "phone/accounts/broker.html", "phone/count_as_cash.html", "investments/targets.html", "investments/report_detail.html",
                       "planning/plan.html", "reserves.html", "settings/index.html", "accounts/currencies.html", "zakat.html",
                       "accounts/list.html", "counterparty.html", "tag.html", "analysis/", "planning/loans.html", "planning/upcoming.html", "phone/planning/upcoming.html",
                       "investments/planner.html", "money_from_others.html", "planning/payday.html", "phone/planning/payday.html", "planning/scenarios.html", "phone/planning/scenarios.html", "planning/recurring.html")


def _money(value, signed: bool = False, places: int | None = None) -> str:
    if places is None:
        places = 0 if _ROUND_MONEY.get() else 2
    if value is None or isinstance(value, Decimal):
        return _minus(fmt(value, places, signed))
    # Re-rendered forms hand back what the user typed ("45,000.00", "−450");
    # show it as typed instead of failing the whole page.
    text = str(value).strip().replace(",", "").replace("\u2212", "-")
    try:
        return _minus(fmt(Decimal(text), places, signed))
    except InvalidOperation:
        return str(value)


def _amount_role(value, role: str, signed: bool = False) -> str:
    """Format a displayed amount by its job: totals are whole, rows have cents, fields keep what was typed."""
    if role == "field":
        # Entry values are already strings in the UI; leave them exactly as entered (including blank values).
        return str(value) if isinstance(value, str) else _money(value, signed, 2)
    if role == "total":
        return _money(value, signed, 0)
    if role == "row":
        # A whole amount shows no ".00" and piastres show when there are any, on the PC as on the phone (A06.1, IV-3BK6).
        whole = False
        if value is not None:
            try:
                number = Decimal(str(value).replace(",", "").replace("\u2212", "-"))
                whole = number == number.to_integral_value()
            except InvalidOperation:
                pass
        return _money(value, signed, 0 if whole else 2)
    raise ValueError(f"Unknown amount role: {role}")


def _rate(value) -> str:
    """A currency rate as it is quoted: two decimals (A06), four when it is under 1 (1 JPY = 0.3412 EGP), so a
    small rate never rounds to nothing. Display only; the rate itself is stored and used as entered."""
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return str(value)
    return fmt(number, 2 if abs(number) >= 1 else 4)


def _tone(value) -> str:
    if value is None:
        return ""
    return "neg" if value < ZERO else ("pos" if value > ZERO else "zero")


def _keep_dates(text) -> Markup:
    """Dates never break across lines (a narrow key note would split 2026-10-03 at a hyphen)."""
    return Markup(re.sub(r"\b(\d{4}-\d{2}(?:-\d{2})?)\b", r'<span class="nowrap">\1</span>', str(escape(text))))


def _isolate_dates(text) -> Markup:
    """Each date in its own left-to-right isolate, the words around them left to the page's direction: in Arabic the
    start date then sits on the right and the end date on the left, the way a right-to-left reader goes (BV-3BA)."""
    return Markup(re.sub(r"\b(\d{4}-\d{2}(?:-\d{2})?)\b", r'<bdi dir="ltr">\1</bdi>', str(escape(text))))


def _tr_filter(text, locale="en", values=None, **kwargs):
    # Explicit mappings carry user data (device names), which must stay literal.
    # Existing keyword-only calls retain translation of system labels.
    if values:
        merged = dict(values)
        merged.update(kwargs)
        return translate(text, locale).format(**merged)
    merged = dict(values or {})
    merged.update(kwargs)
    return translate(text, locale, **merged)


templates.env.filters["whole_bridge_parts"] = whole_bridge_parts
templates.env.filters["money"] = _money
templates.env.filters["counted"] = counted
templates.env.filters["amount_role"] = _amount_role
templates.env.filters["rate"] = _rate
def _prefill(value) -> str:
    """A field's starting amount without a trailing ".00" (IV-11AJ1, A16: whole EGP); piastres stay as they are."""
    text = "" if value is None else str(value)
    return text[:-3] if re.fullmatch(r"[-\u2212]?[\d,]+\.00", text) else text


templates.env.filters["prefill"] = _prefill
templates.env.filters["whole"] = lambda value: fmt(Decimal(value), 0)  # half-up like money, never banker's
templates.env.filters["tr"] = _tr_filter
templates.env.filters["drawn"] = drawn  # the words inside the onboarding's drawing


def _status_html(status, locale="en") -> Markup:
    """The page's answer (A05) with its first figure marked, so the header can show it in the brand gradient (r60)."""
    if isinstance(status, str):
        return escape(translate(status, locale))
    text, values = status["text"], dict(status["values"])
    words = translate(text, locale, **values)
    first = next(((field, spec) for _, field, spec, _ in string.Formatter().parse(translate_template(text, locale))
                  if field and field in values), None)
    if first:
        shown = format(values[first[0]], first[1] or "")
        at = words.find(shown) if shown else -1
        if at >= 0:
            return Markup("{}<b class=\"status-fig\">{}</b>{}").format(words[:at], shown, words[at + len(shown):])  # not money: text positions
    return escape(words)


templates.env.filters["status_html"] = _status_html
from lightning.ui.adrift import scene as _adrift_scene  # noqa: E402  r62: the error pages' felucca adrift
templates.env.globals["adrift_scene"] = _adrift_scene
# A typed amount in a box (IV-12Q1): "12000", never "12000.000000"; parsing it back gives the same value.
def _kinds(notes):
    """Freshness notes of one subject by kind, in their order: [(kind, [notes])] (IV-12Q2)."""
    out: list = []
    for note in notes:
        if out and out[-1][0] == note.kind:
            out[-1][1].append(note)
        else:
            out.append((note.kind, [note]))
    return out


templates.env.filters["kinds"] = _kinds
# A note of several sentences, one per element, so each is translated on its own (IV-12Q3).
templates.env.filters["sentences"] = lambda text: [part for part in re.split(r"(?<=\.) (?=[A-Z])", text or "") if part]
templates.env.filters["typed"] = lambda value: format(Decimal(value).normalize(), "f") if value is not None else ""


def _status_text(status: dict) -> str:
    """A status sentence (lightning/ui/status.py) in the page's language, for page_header's line."""
    return _tr_filter(status["text"], ui_locale(), **status["values"])


templates.env.filters["status_text"] = _status_text


def _tagged(text) -> Markup:
    """A note with each #tag a link to every transaction that carries it."""
    from lightning.transactions.tags import split
    link = Markup('<a class="note-tag" href="/transactions?tag={}">{}</a>')
    return Markup("").join(link.format(quote(tag), piece) if tag else escape(piece)
                           for piece, tag in split(str(text or "")))


templates.env.filters["tagged"] = _tagged


def _phone_chip(text) -> str:
    """A KPI chip on a phone says its period in a few characters (guideline C06.1) and is never cut (C12):
    "until 2026-11-01" -> "2026-11-01", "2026-07 to 2026-09" -> "3 months". Text that would still be cut
    returns "", so the tile shows no chip rather than half a word."""
    import re as _re
    value = str(text or "").strip()
    if value.endswith(" so far"):
        return "So far"
    if found := _re.fullmatch(r"(?:until |to )(\d{4}-\d{2}-\d{2})", value):
        return found.group(1)
    if found := _re.fullmatch(r"(\d{4})-(\d{2})(?:-\d{2})? to (\d{4})-(\d{2})(?:-\d{2})?", value):
        months = (int(found.group(3)) - int(found.group(1))) * 12 + int(found.group(4)) - int(found.group(2)) + 1  # not money: a month count
        return f"{months} months" if months > 1 else f"{found.group(1)}-{found.group(2)}"
    return value if len(value) <= 10 and not (" " in value and len(value) > 8) else ""


templates.env.filters["phone_chip"] = _phone_chip


templates.env.filters["signed_pct"] = _signed_pct
templates.env.filters["tone"] = _tone


def _day_label(date_text, locale: str = "en") -> str:
    """A day header on a phone list (guideline C08.1): Today, Yesterday, then the day as people say it (A06.1)."""
    return day_text(date_text, locale)


def _locale(locale):
    return locale or ui_locale()


templates.env.filters["day_label"] = _day_label
# Dates read on a screen (A06.1, IV-3BK); fields, files and exports keep yyyy-mm-dd.
templates.env.filters["dict_day"] = lambda values, locale=None: {
    k: (day_text(v, _locale(locale)) if k == "date" and v else v) for k, v in values.items()}
templates.env.filters["day"] = lambda value, locale=None: day_text(value, _locale(locale))


_HERO_OPEN = re.compile(r'<(section|a|div)\b[^>]*\bclass="phone-hero\b[^"]*"[^>]*>')


def _with_landscape(html, scene):
    """IV-11AJ5 (C04.1): put the section's landscape inside the page's first hero card, if it has one."""
    found = _HERO_OPEN.search(str(html))
    if not found:
        return html
    text = str(html)
    return Markup(text[:found.end()] + str(scene) + text[found.end():])  # not money: string positions


templates.env.filters["with_landscape"] = _with_landscape
templates.env.filters["moment_at"] = lambda day, time, locale=None: moment_text(day, time, _locale(locale))
templates.env.filters["moment"] = lambda copy, locale=None, inside=False: moment_text(copy.day, copy.time, _locale(locale), inside=inside)
templates.env.filters["weekday"] = lambda value, locale=None: weekday_text(value, _locale(locale))
templates.env.filters["month"] = lambda value, locale=None: month_text(value, _locale(locale))
templates.env.filters["month_name"] = lambda value, locale=None: month_name(value, _locale(locale))
templates.env.filters["month_short"] = lambda value, locale=None: month_short(value, _locale(locale))
templates.env.filters["month_chip"] = lambda value, locale=None: month_chip(value, _locale(locale))
templates.env.filters["day_range"] = lambda start, end, locale=None: range_text(start, end, _locale(locale))


def _shift_month(month: str, months: int) -> str:
    """yyyy-mm moved by a number of months: the phone's period sheet names last month."""
    year, number = (int(part) for part in str(month)[:7].split("-"))
    index = year * 12 + number - 1 + months  # not money: dates
    return f"{index // 12:04d}-{index % 12 + 1:02d}"  # not money: dates


templates.env.globals["day_nets"] = day_nets
templates.env.filters["group_value_updates"] = group_value_updates
templates.env.globals["shift_month"] = _shift_month
templates.env.filters["keep_dates"] = _keep_dates
templates.env.filters["isolate_dates"] = _isolate_dates
# IV-11X: a name inside a sentence keeps its own direction (U+2068 FIRST STRONG ISOLATE ... U+2069 POP), so in
# Arabic "Fitness Time Gym 900 · in 3 days" does not move its separator.
templates.env.filters["isolate"] = lambda text: "\u2068" + str(text or "") + "\u2069"  # not money: text


def _units(value) -> str:
    """A quantity with no trailing zeros: 25 units, 1 piece, 12.5 g, 1,250 shares."""
    if value is None:
        return ""
    text = f"{Decimal(value):,.4f}".rstrip("0").rstrip(".")
    return text


templates.env.filters["units"] = _units


def _units_of(value, unit: str) -> str:
    """A quantity with its unit: 75 shares, 1 share, 12.5 gram. Only the app's own words for a share and a fund's unit
    take an "s"; a unit the person typed stays exactly as typed."""
    if value is None:
        return ""
    unit = (unit or "").strip()
    if unit in ("share", "unit") and Decimal(value) != 1:
        unit += "s"
    return f"{_units(value)} {unit}".strip()


templates.env.filters["units_of"] = _units_of


def _compact(value) -> str:
    """A short whole number for tight cells: 950, 9.7k, 12k, 1.2M (signed values keep a −).
    In Arabic the scale is a word beside the digits (A06.2): 9.7 ألف, ١٢ ألف, 1.2 مليون — a Latin "k" reads foreign."""
    if value is None:
        return "—"
    v = Decimal(value)
    arabic = ui_locale() == "ar"
    thousand, million = ("ألف", "مليون") if arabic else ("k", "M")
    sign, v = ("−" if v < 0 else ""), abs(v)
    if v >= 1_000_000:
        amount, unit = v / 1_000_000, million  # not money: scales a figure for display
    elif v >= 1000:
        amount = quantize(v / 1000, 0) if v >= 10_000 else v / 1000  # not money: scales a figure for display
        unit = thousand
    else:
        return sign + f"{quantize(v, 0):.0f}"
    text = f"{amount:.1f}".removesuffix(".0")
    return sign + text + ((" " + unit) if arabic else unit)  # not money: text


templates.env.filters["compact"] = _compact
templates.env.globals["abs"] = abs
# 2J: a one-time token per rendered add form, so a resent request returns its first save.
templates.env.globals["new_submission"] = lambda: secrets.token_hex(16)
from lightning.accounts.institutions import tile as _institution_tile  # noqa: E402
templates.env.globals["institution_tile"] = _institution_tile


# Pages reached from many places with no Back of their own; the main tabs are left out on purpose.
_REFERER_BACK_PAGES = ("/transactions", "/investments/holding", "/investments/planner", "/investments/prices",
                       "/counterparties/", "/tags/")


def _back_url(request) -> str:
    """Where a full page's Back button goes: the page it was opened from (``return_to``), only if
    it is a page of this app. Empty when there is nowhere to go back to."""
    raw = str(request.query_params.get("return_to", "") or "")
    if not raw and request.url.path.startswith("/plan/items/"):
        # A plan item's pages name where they were opened from as ``back`` (IV-11S: Pay from Home comes back Home).
        raw = str(request.query_params.get("back", "") or "")
    if not raw and request.url.path.startswith(_REFERER_BACK_PAGES):
        # The desktop window has no browser Back: detail pages opened from a chart, a row or a
        # report fall back to the in-app page that linked here (same origin only, checked below).
        raw = str(request.headers.get("referer", "") or "")
    if not raw and request.method == "POST":
        # The page a save answers with keeps the way back of the page it was sent from (IV-11AP).
        raw = parse_qs(urlsplit(str(request.headers.get("referer", "") or "")).query).get("return_to", [""])[0]
    parts = urlsplit(raw)
    if parts.netloc and parts.netloc != request.url.netloc:
        return ""
    path = parts.path or ""
    if not is_inside(path) or path == request.url.path:
        return ""
    query = "&".join(q for q in parts.query.split("&") if q and not q.startswith("popup="))
    return path + (f"?{query}" if query else "")  # not money: a link


templates.env.globals["back_url"] = _back_url


# Pages a phone always loads whole: a script of theirs listens on the whole document, or their frame is another one.
_WHOLE_PAGES = re.compile(r"/budget/everyday|/settings/themes|/accounts/\d+/import/\d+")


def _no_swap(href) -> str:
    """The mark of a link to such a page: phone-nav.js then leaves it to the browser instead of fetching it twice."""
    path = str(href or "").partition("#")[0].partition("?")[0]
    return " data-no-swap" if _WHOLE_PAGES.fullmatch(path) else ""


templates.env.globals["no_swap"] = _no_swap


def _came_from_todo(arrow, back: str, word: str):
    from lightning.ui.from_todo import back_label  # it reads this module's container
    return back_label(arrow, back, word)


templates.env.filters["came_from_todo"] = _came_from_todo

# IV-11AJ1 (C03.2, C03.4): on the phone every page below a slot's top has ‹. Tops: the slots and Plan's tabs.
_PHONE_TOPS = frozenset({"/", "/home", "/birdview/expenses", "/plan", "/plan/recurring", "/plan/loans",
                         "/plan/reserves", "/money", "/accounts", "/search"})
_PHONE_BACK = {"/reimbursements": "/activity",
               "/investments/gold/new": "/investments", "/transactions/deleted": "/activity",
               "/sms": "/money", "/todo": "/home", "/todo/cards": "/todo", "/catch-up": "/home", "/budget": "/birdview/expenses", "/budget/flexible": "/birdview/expenses",
               "/birdview/expenses/month": "/birdview/expenses"}


def _phone_back(request) -> str:
    """Where ‹ goes on a phone page that names no way back: the tab the page belongs to, and for a section's
    own tab pages under Money, Money. Empty on a slot's top page and in the profile and setup flows."""
    path = request.url.path
    if path in _PHONE_TOPS or path.startswith(("/profiles", "/setup", "/__")):
        return ""
    if path in _PHONE_BACK:
        return _PHONE_BACK[path]
    if path.startswith("/transactions/"):
        return "/activity"
    here = sections.for_request(request)
    section, tab = here["section"], here["tab"]
    if tab is None:
        return ""
    target = urlsplit(tab.href).path
    if section and section.key == "spending" and target == path:  # V2: Compare, Calendar and Reports open from The month
        return "/birdview/expenses/month"
    if target == path:  # a section's own tab page (Investments): Money opened it
        return "" if section and section.key in ("budget", "plan") else "/money"
    return "/money" if target == "/accounts" else tab.href  # the phone's account list is Money (C03.1)


_LEAD_H1 = re.compile(r"^\s*<h1\b[^>]*>(.*?)</h1>", re.S)


def _lead_h1(html) -> str:
    """The text of the <h1> a page's heading block opens on, or "" (IV-11AJ1: the name moves to the app bar)."""
    found = _LEAD_H1.match(str(html or ""))
    return Markup(found.group(1)).striptags() if found else ""


def _settings_way(request, bar_back: str) -> dict:
    """The phone's one gear (C03.2): ``href`` opens Settings from any page and brings the person back to that page.
    ``origin`` is the page Settings was opened from, and ``own`` that page's own settings (Budget settings), which lead
    the Settings page. Pages inside Settings name only /settings as their way back, so the app remembers the origin."""
    path, state = request.url.path, request.app.state
    if path.startswith(("/profiles", "/setup", "/__")):
        return {"href": "", "origin": "", "own": None}
    inside = path == "/settings" or path.startswith("/settings/") or bar_back.startswith("/settings")
    if path == "/settings" and not request.query_params.get("section"):
        came = _back_url(request)
        if came and not came.startswith("/settings"):
            state.settings_origin = came
    if inside:
        origin = getattr(state, "settings_origin", "") or "/money"
        at = urlsplit(origin)
        tab = sections.locate(at.path, (parse_qs(at.query).get("section") or [""])[0])[1]
        own = (tab.gear, tab.gear_label) if tab and tab.gear and at.path not in ("/", "/home") else None
        return {"href": "/settings", "origin": origin, "own": own}
    # A page that a POST answered has no address to open again, so Settings returns to the page before it.
    here = path if request.method == "GET" else (bar_back or "/money")
    query = [(k, v) for k, v in request.query_params.multi_items() if k not in ("msg", "popup")] if request.method == "GET" else []
    back = _back_url(request)
    if back and not any(k in ("return_to", "back") for k, _ in query):
        query.append(("return_to", back))  # a page that knew its way back only by its referer keeps it
    target = here + ("?" + urlencode(query) if query else "")  # not money: a link
    return {"href": "/settings?" + urlencode({"return_to": target}), "origin": "", "own": None}  # not money: a link


templates.env.globals["phone_back"] = _phone_back
templates.env.globals["settings_way"] = _settings_way
templates.env.globals["section_at"] = lambda path: sections.locate(path)[0]
templates.env.filters["lead_h1"] = _lead_h1
templates.env.globals["sections_for"] = sections.for_request


def _ask_ai_for(request) -> dict | None:
    """The Ask AI window's settings for this page (owner, 2026-11-28): only on the landing page of a tab that has a
    topic of its own (workflows.ask_ai.PAGE_TOPICS), carrying the page's own dates. None hides the button."""
    from lightning.ui.ask_ai import window
    from lightning.workflows.ask_ai import PAGE_TOPICS
    tab = sections.for_request(request)["tab"]
    if tab is None or tab.key not in PAGE_TOPICS or request.url.path != tab.href:
        return None
    return window(request.query_params, today(), ui_locale(), tab.key)


templates.env.globals["ask_ai_for"] = _ask_ai_for
templates.env.globals["fig"] = FIGURES
def build_version(identity: Path = Path(__file__).resolve().parents[1] / "build_identity.txt") -> str:
    """The version Settings shows: the build's own name when the build wrote one (the phone test build
    writes `<version>-test.<commits>+<commit>`), else the source version."""
    try:
        return identity.read_text(encoding="utf-8").strip() or DISPLAY_VERSION
    except OSError:
        return DISPLAY_VERSION


templates.env.globals["chevron"] = lambda back=False: templates.env.get_template("partials/chevron.html").module.chevron(back)
templates.env.globals["app_version"] = build_version()
templates.env.globals["outside_url"] = __import__("lightning.ui.entitlements", fromlist=["outside_url"]).outside_url


def container(request: Request) -> Container:
    current = request.app.state.container
    if current is None:
        raise RuntimeError("Financial routes require an unlocked profile")
    return current


def saved_locale(request: Request) -> str:
    """The person's language, for a route that words something before (or without) drawing a page: ``ui_locale`` knows
    it only while a page is being drawn, and says English until then (BT-11AS)."""
    c = request.app.state.container
    locale = c.settings.get("locale") if c is not None else "en"
    return locale if locale in ("en", "ar") else "en"


PRIVACY_COOKIE = "lightning_privacy"


def privacy_on(request: Request) -> bool:
    """Privacy mode: the window's choice for this sitting, else what the profile remembers. The window
    runs in private mode, so its cookie ends with it; a reader session, which cannot save, keeps the cookie."""
    cookie = request.cookies.get(PRIVACY_COOKIE)
    if cookie in ("0", "1"):
        return cookie == "1"
    current = request.app.state.container
    return current is not None and current.settings.get("privacy_mode") == "1"


templates.env.globals["privacy_on"] = privacy_on


def render(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    c = container(request)
    context.setdefault("msg", request.query_params.get("msg", ""))
    # Month-end prices fetched in the background since the profile opened. Their note is said once, so a page fetched ahead
    # of its tap (phone-nav.js), which may never be seen, leaves it for the next one.
    note = None if request.headers.get("x-lightning-ahead") else live_prices.apply_finished(c)
    context["price_note"] = note or context.get("price_note")
    context.setdefault("error", "")
    context.setdefault("error_field", "")
    # A sheet opened by its own address (not in a popup) gets the page frame: a title and a way back.
    context.setdefault("in_popup", request.headers.get("x-lightning-popup") == "1")
    # The phone frame has no sidebar (backend roadmap B2): skip its account totals there.
    if getattr(request.state, "phone", False):
        total = owned_total = Decimal(0)
        groups = []
    else:
        total, owned_total, groups = c.reporting.sidebar(today())
    token = _ROUND_MONEY.set(name.startswith(REPORTING_TEMPLATES))
    try:
        return _render(request, name, status_code, c, total, owned_total, groups, context)
    finally:
        _ROUND_MONEY.reset(token)


_HTTP_MESSAGES = {400: "That request was not complete.",
                  403: "This form came from outside Lightning, so it was not sent.",
                  405: "That page cannot do this."}

_BARE_ERROR_PAGE = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<title>Something went wrong</title><body style='font:16px system-ui;margin:12vh auto;max-width:28rem;"
                    "padding:0 24px;color:#0D2233;background:#F5F8F7'><h1>Something went wrong</h1>"
                    "<p>Lightning could not open this page. Your records are safe.</p><p><a href='/'>Back to Home</a></p>")

_PHONE: contextvars.ContextVar[bool] = contextvars.ContextVar("lightning_phone", default=False)


def phone_mode() -> bool:
    """Whether this page renders for the phone app (guideline Part C); for macros, which have no request."""
    return _PHONE.get()


def evening_sky() -> bool:
    """Whether Home and the login screens stand at sunset: while they say "Good evening" (owner's pick, 2026-12-25)."""
    from lightning.core.dates import now
    from lightning.ui.phone.screens.home import greeting_at
    return greeting_at(now().hour) == "Good evening"


templates.env.globals["evening_sky"] = evening_sky
templates.env.globals["phone_mode"] = phone_mode
templates.env.globals["store_themes"] = store_themes
templates.env.globals["trend_end_labels"] = charts.end_labels


@pass_context
def zakat_on(context) -> bool:
    """Zakat shows only once turned on in Settings."""
    request = context.get("request")
    current = getattr(getattr(getattr(request, "app", None), "state", None), "container", None)
    return bool(current is not None and current.zakat.enabled())


templates.env.globals["zakat_on"] = zakat_on


def _category_code(context, category_id) -> str:
    request = context.get("request")
    current = getattr(getattr(getattr(request, "app", None), "state", None), "container", None)
    if current is None or not category_id:
        return ""
    try:
        return current.categories.get(int(category_id)).code
    except Exception:  # noqa: BLE001 - a deleted category: the row keeps its arrow
        return ""


@pass_context
def category_mark(context, category_id) -> str:
    """The row's category mark (IV-11D6, C08.2): a built-in category's line icon, "" for one a person made."""
    from .category_marks import mark
    return mark(_category_code(context, category_id))


@pass_context
def category_tone(context, category_id) -> str:
    """The colour of a category's icon in a list with no amount (IV-11AM2): good, bad or info."""
    from .category_marks import tone
    return tone(_category_code(context, category_id))


templates.env.globals["category_tone"] = category_tone
templates.env.globals["category_mark"] = category_mark

_LOCALE: contextvars.ContextVar[str] = contextvars.ContextVar("lightning_locale", default="en")


def ui_locale() -> str:
    """The page's language, for macros imported without the page's context (en or ar)."""
    return _LOCALE.get()


templates.env.globals["ui_locale"] = ui_locale

from . import status as _page_status  # noqa: E402  the status sentences (A05), for pages that state a count

templates.env.globals["page_status"] = _page_status


def _render(request, name, status_code, c, total, owned_total, groups, context) -> HTMLResponse:
    phone = bool(getattr(request.state, "phone", False))
    if phone or getattr(request.state, "v2", False):  # the phone layer picks its own template and adds what it shows (3AY11); this module knows no phone page; the PC's main pages are the same ones (ui/pc.py)
        from lightning.ui.phone.presenters import present
        name, context = present(request, c, name, context)
    marker = _PHONE.set(phone)
    try:
        return _render_page(request, name, status_code, c, total, owned_total, groups, context)
    finally:
        _PHONE.reset(marker)


def _render_page(request, name, status_code, c, total, owned_total, groups, context) -> HTMLResponse:
    locale = c.settings.get("locale") if c is not None else "en"
    locale = locale if locale in ("en", "ar") else "en"
    language = _LOCALE.set(locale)
    try:
        response = _template_response(request, name, status_code, c, locale, total, owned_total, groups, context)
    finally:
        _LOCALE.reset(language)
    if c is not None and getattr(request.state, "phone", False) and (mark := records_mark(c.db)):
        response.headers["X-Lightning-Records"] = mark  # the phone drops the pages it keeps when this moves (phone-nav.js)
    return response


# Serve the window scripts in one request, including on the phone. Each feature
# declares its setup function, then app.js binds the controls in their original order.
WINDOW_SCRIPTS = ("money-format.js", "target-save.js", "register-replace.js", "popup.js", "command-bar.js", "app.js")
_WINDOW_JS = b"\n;\n".join((UI_DIR / "static" / name).read_bytes() for name in WINDOW_SCRIPTS)  # not money: static file paths


@functools.lru_cache(maxsize=None)
def _asset_hash(name: str) -> str:
    if name == "app.js":
        return hashlib.sha256(_WINDOW_JS).hexdigest()[:12]
    return hashlib.sha256((UI_DIR / "static" / name).read_bytes()).hexdigest()[:12]  # not money: a path


def static_url(name: str) -> str:
    """A bundled static file's URL with its content hash, like the phone bundle: a changed file gets a new URL by
    itself, so nobody bumps ?v= by hand and a cached old stylesheet never meets new theme code (BT-8U5)."""
    if ".." in name or name.startswith("/"):
        raise ValueError(f"Not a bundled static file: {name}")
    return f"/static/{name}?v={_asset_hash(name)}"


templates.env.globals["static_url"] = static_url
templates.env.globals["theme_name"] = theme_name


# The browser half of the Arabic table, served once as a cached script instead of inside every Arabic page (3AC).
_ARABIC_UI_JS = (f"window.LIGHTNING_UI={json.dumps(BROWSER_UI, ensure_ascii=False, sort_keys=True)};"
                 f"window.LIGHTNING_COUNTED={json.dumps(_COUNTED, ensure_ascii=False, sort_keys=True)};").encode("utf-8")
ARABIC_UI_SRC = "/static/ui-ar.js?v=" + hashlib.sha256(_ARABIC_UI_JS).hexdigest()[:12]


# The phone's stylesheets as one cached file (phone roadmap M8): one request instead of six, in this order, which is
# the cascade the shells rely on (style, then phone, then the theme layers). fonts.css stays apart (relative urls).
PHONE_CSS = ("phone-base{rtl}.css", "phone{rtl}.css", "themes.generated.css", "theme-surfaces.css",
             "theme-materials.css", "visual-flow.css", "river.css", "phone-add.css", "christmas.css")


def _phone_bundle(rtl: str) -> bytes:
    parts = [f"/* {name.format(rtl=rtl)} */\n" + (UI_DIR / "static" / name.format(rtl=rtl)).read_text(encoding="utf-8")  # not money: text
             for name in PHONE_CSS]
    return "\n".join(parts).encode("utf-8")


_PHONE_CSS = {"": _phone_bundle(""), ".rtl": _phone_bundle(".rtl")}
PHONE_CSS_SRC = {k: f"/static/phone-bundle{k}.css?v=" + hashlib.sha256(v).hexdigest()[:12] for k, v in _PHONE_CSS.items()}


def _template_response(request, name, status_code, c, locale, total, owned_total, groups, context):
    owned = owned_themes()  # licences are verified once per page: the head, the theme and Settings share it (BT-8U5)
    response = templates.TemplateResponse(
        request,
        name,
        {
            "base": c.base_currency,
            "app_theme": theme_id(c.settings.get("appearance_theme"), owned),
            "store_themes": functools.partial(store_themes, owned),
            "marketplace": marketplace_url(locale),
            "owned_themes": " ".join(sorted(owned)),
            "follow_night": {"1": "1", "night": "night"}.get(c.settings.get("appearance_follow_night"), "0"),
            "locale": locale,
            "fig": localized_figures(locale),
            "arabic_ui_src": ARABIC_UI_SRC if locale == "ar" else "",
            "phone_css_src": PHONE_CSS_SRC[".rtl" if locale == "ar" else ""],
            "today": fmt_date(today()),
            "this_month": month_of(today()),
            "path": request.url.path,
            "pc_pages": bool(getattr(request.app.state, "pc_pages", False)),
            "sidebar_total": total,
            "sidebar_owned_total": owned_total,
            "sidebar_groups": groups,
            "csrf": getattr(request.state, "csrf", ""),
            "session_epoch": getattr(request.state, "session_epoch", ""),
            "session_token": getattr(request.state, "session_token", ""),
            "category_groups": c.categories.select_groups,
            "prices_running": live_prices.running(c),
            "action_history": c.undo.available() if c.undo else {},
            "checked_history": c.reconciliation.checked_through(context["account"].id)
                if getattr(context.get("account"), "id", None) else None,
            **context,
        },
        status_code=status_code,
    )
    page = response.body.decode("utf-8")
    if locale == "ar":
        page = localize_html(page)
    response.body = human_dates(page, locale).encode("utf-8")  # dates as people say them (A06.1, IV-3BK)
    response.headers["content-length"] = str(len(response.body))
    return response


def redirect(url: str, msg: str = "") -> RedirectResponse:
    # Only ever to a page of this app: a path, never another site (a "//host" or "/\\host" is not a path).
    parts = urlparse(url)
    if parts.scheme or parts.netloc or not is_inside(url):
        url = "/"
    if _LINKED.get():
        msg = _LINKED.get()
        _LINKED.set("")
    if msg:
        path, fragment_mark, fragment = url.partition("#")
        path += ("&" if "?" in path else "?") + "msg=" + quote(msg)  # not money: a link
        url = path + (fragment_mark + fragment if fragment_mark else "")  # not money: a link
    return RedirectResponse(url, status_code=303)


# Pages whose header has the period control, and what they remember of it.
PERIOD_PAGES = {"/", "/overview", "/budget", "/birdview/expenses", "/birdview/expenses/detail", "/investments", "/investments/holdings", "/investments/changed"}
PERIOD_KEYS = ("period", "month", "date_from", "date_to")
PERIOD_COOKIE = "lightning_period"


NOT_USER_ACTIONS = frozenset({"history", "demo", "sample", "exports"})
ACTION_LABELS = {"accounts": "Account changes", "transactions": "Transaction changes", "plan": "Payment plan changes",
                 "reserves": "Reserve changes", "budget": "Budget changes", "imports": "Statement import",
                 "bank-imports": "Statement import", "sms": "SMS review", "rules": "Rule changes",
                 "money-from-others": "Money held for others"}


_LINKED: contextvars.ContextVar[str] = contextvars.ContextVar("lightning_linked_refund", default="")


def _linked_words(c, payments: list[int]) -> str:
    """What the message after a save says when Lightning linked a refund by itself (NF-12BF); its Undo takes back that link."""
    locale = c.settings.get("locale") or "en"
    if len(payments) > 1:
        return translate("Linked {n} refunds", locale, n=len(payments))
    links = c.paybacks.linked(payments[0])
    if len(links) > 1:
        return translate("Linked to {n} purchases", locale, n=len(links))
    bought = links[0]["counterparty"] or links[0]["description"]
    name = bought or translate(c.categories.get(c.refunds.payment(payments[0])[1]).name, locale)
    return translate("Linked to {name}, {date}", locale, name=name, date=day_text(links[0]["date"], locale))


@contextmanager
def settled_save(request, c, **transaction_options):
    """A synchronous write workflow; no request awaits while the database transaction is open."""
    from lightning.workflows.save import settled_write
    with settled_write(c, **transaction_options) as linked:
        yield
    if linked:
        _LINKED.set(_linked_words(c, linked))


class RequestCache:
    """A repeated figure is computed once, across requests too (``lightning.core.memo``); a write empties it."""

    def __init__(self, app, state):
        self.app, self.state = app, state

    async def __call__(self, scope, receive, send):
        current = getattr(self.state, "container", None) if scope["type"] == "http" else None
        if current is None or scope.get("path", "").startswith("/static/"):
            return await self.app(scope, receive, send)
        with request_cache(current.db, kept=True):
            root = scope.get("path", "").strip("/").split("/")[0]
            # Every write is one undoable action (2H), except Undo/Redo themselves, the demo and sample loaders
            # (they fill an empty profile) and exports (they only read).
            if (scope.get("method") not in ("GET", "HEAD") and root not in NOT_USER_ACTIONS
                    and scope.get("path") != "/settings/privacy"):
                from lightning.undo import user_action
                with user_action(ACTION_LABELS.get(root, "Saved changes")):
                    # Each write workflow commits required settlement itself. Read-only
                    # POSTs and error redirects must not start unrelated financial work.
                    await self.app(scope, receive, send)
            else:
                await self.app(scope, receive, send)


def _back_path(request: Request) -> str:
    """The page the person came from when it is a page of this app, else Home."""
    parts = urlsplit(request.headers.get("referer", ""))
    if parts.netloc.lower() != request.headers.get("host", "").lower() or not is_inside(parts.path):
        return "/"
    return parts.path + (f"?{parts.query}" if parts.query else "")  # not money


def _came_from(request: Request) -> str:
    """r62: an error page's Go back: the page that led here, never the page that went wrong; Home otherwise."""
    back = _back_path(request)
    return "/" if back.split("?")[0] == request.url.path else back


templates.env.globals["came_from"] = _came_from


def create_app(c: Container | None = None) -> FastAPI:
    from .routes import accounts, activity, bank_imports, birdview, budget, categories, counterparties, dashboard, deposits, exports, financial_health, gameya, history, integrity, investments, merge, payday, paybacks, physical_items, planning, reimbursements, reserves, rules, search, settings, sms, todo, transactions, zakat, analysis, workbench

    app = FastAPI(title="Lightning", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.container = c
    from .from_todo import install as back_to_todo
    back_to_todo(app)   # innermost: it only changes where a finished job lands
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])

    @app.middleware("http")
    async def same_origin_posts(request: Request, call_next):
        if request.method == "POST":
            host = request.headers.get("host", "").lower()
            for header in ("origin", "referer"):
                value = request.headers.get(header)
                if value and urlsplit(value).netloc.lower() != host:
                    return render(request, "error.html", status_code=403, message="This form came from outside Lightning, so it was not sent.")
        return await call_next(request)

    @app.middleware("http")
    async def remembered_language(request: Request, call_next):
        """r62: the runtime's refusal page (form expired, timed out...) runs before the app; this small cookie tells it
        which language the person reads, so it can speak it. It holds only "en" or "ar"."""
        response = await call_next(request)
        if request.method == "GET" and response.status_code == 200 and response.headers.get("content-type", "").startswith("text/html"):  # not money
            box = getattr(request.app.state, "container", None) or c
            if box is None:
                return response
            lang = "ar" if box.settings.get("locale") == "ar" else "en"
            if request.cookies.get("lightning_lang") != lang:
                response.set_cookie("lightning_lang", lang, httponly=True, samesite="strict")
        return response

    @app.middleware("http")
    async def remembered_period(request: Request, call_next):
        """The period picked in a page header carries over to every page that has one."""
        if request.method != "GET" or request.url.path not in PERIOD_PAGES or request.headers.get("x-lightning-popup"):
            return await call_next(request)
        if request.url.path in ("/", "/budget") and getattr(request.app.state, "phone_screens", False):
            return await call_next(request)  # the phone's Home is always today and its Budget steps months itself (3AY6, 3AY9)
        if request.url.path == "/" and getattr(request.app.state, "pc_pages", False):
            return await call_next(request)  # V2: Home is today on the PC too; /overview reads a period
        picked = {k: v for k, v in request.query_params.items() if k in PERIOD_KEYS}
        if not picked:
            saved = dict(parse_qsl(request.cookies.get(PERIOD_COOKIE, "")))
            seen_in = saved.pop("seen_in", "")
            now = month_of(today())
            if saved.get("period", "month") == "month" and saved.get("month") == seen_in and seen_in != now:
                saved["month"] = now   # "this month" moves on with the calendar; a month picked from the past stays
            if saved:  # same page, with the remembered period added to whatever else was asked for
                return RedirectResponse(f"{request.url.path}?{urlencode({**dict(request.query_params), **saved})}", status_code=303)
            return await call_next(request)
        response = await call_next(request)
        if response.status_code == 200 and picked.get("month", "") <= month_of(today()):
            # only a period that worked is remembered; a month not started yet (Budget's read-only next month, NF-12AL4) is not
            response.set_cookie(PERIOD_COOKIE, urlencode({**picked, "seen_in": month_of(today())}),
                                httponly=True, samesite="strict")
        return response

    # BV-12AG · Save in place. A page's form posts in the background (app.js, X-Lightning-Stay) and the page refreshes
    # in place when the answer is a redirect. When the answer is a page itself (an error shown on the form, an import
    # step), the browser must show exactly that page: it is kept here for ten minutes and the post is sent to it, so the
    # browser opens it as an ordinary page. Each answer is for the session that posted it; nothing is written to disk.
    shown: dict[str, tuple[float, int, bytes, str]] = {}

    @app.middleware("http")
    async def stay_shown_page(request: Request, call_next):
        response = await call_next(request)
        if (request.method != "POST" or not request.headers.get("x-lightning-stay") or 300 <= response.status_code < 400  # not money
                or not response.headers.get("content-type", "").startswith("text/html")):  # not money
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        now = time.monotonic()
        for key in [k for k, (at, *_rest) in shown.items() if now - at > 600] + list(shown)[:-15]:  # not money
            shown.pop(key, None)
        token = secrets.token_urlsafe(16)
        shown[token] = (now, response.status_code, body, request.url.path + (f"?{request.url.query}" if request.url.query else ""))  # not money
        return RedirectResponse(f"/__shown/{token}", status_code=303)  # not money

    @app.get("/__shown/{token}", include_in_schema=False)  # not money
    async def stay_shown(request: Request, token: str):
        entry = shown.get(token)
        if entry is None or time.monotonic() - entry[0] > 600:  # not money
            return RedirectResponse("/", status_code=303)  # not money
        _at, status, body, path = entry
        # The page is the answer to a post to `path`: the address says so, as it would after an ordinary post, so a
        # form on it without its own action posts back to the same place.
        nonce = getattr(request.state, "csp_nonce", "") or ""
        address = json.dumps(path).replace("<", "\\u003c")
        note = f'<script nonce="{escape(nonce)}">history.replaceState(history.state, "", {address});</script>'.encode("utf-8")  # not money
        head = body.find(b"<head>")
        if head >= 0:
            body = body[:head + 6] + note + body[head + 6:]  # not money
        return HTMLResponse(body, status_code=status)

    @app.get("/__health", include_in_schema=False)
    async def health():
        return PlainTextResponse("lightning-ok")

    @app.get("/amount-sum", include_in_schema=False)
    async def amount_sum(text: str = ""):
        """A sum typed in an amount field (120+35*2), worked out so the field shows 190 before saving."""
        try:
            value = to_decimal(text)
        except ValidationError as error:
            return JSONResponse({"error": error.message})
        return JSONResponse({"value": format(value.normalize(), "f")})

    @app.api_route("/static/app.js", methods=["GET", "HEAD"], include_in_schema=False)
    async def window_script():
        return Response(_WINDOW_JS, media_type="text/javascript; charset=utf-8")

    @app.get("/static/ui-ar.js", include_in_schema=False)
    async def arabic_ui_script():
        return Response(_ARABIC_UI_JS, media_type="text/javascript; charset=utf-8")

    @app.get("/static/phone-bundle.css", include_in_schema=False)
    async def phone_css():
        return Response(_PHONE_CSS[""], media_type="text/css; charset=utf-8")

    @app.get("/static/phone-bundle.rtl.css", include_in_schema=False)
    async def phone_css_rtl():
        return Response(_PHONE_CSS[".rtl"], media_type="text/css; charset=utf-8")

    app.mount("/static", StaticFiles(directory=str(UI_DIR / "static")), name="static")
    for module in (dashboard, financial_health, accounts, deposits, gameya, bank_imports, birdview, transactions, budget, investments, physical_items, planning, payday, reimbursements, paybacks, reserves, history, activity, merge, todo, integrity, counterparties, categories, rules, settings, search, exports, sms, zakat, analysis, workbench):
        app.include_router(module.router)
    from fastapi import APIRouter
    from lightning.ui.phone import invest_entry
    entry = APIRouter()  # the phone's own buy and sell form, in the PC's frame (Mohamed, 2026-12-31)
    invest_entry.add_to(entry, render, "/")
    app.include_router(entry)

    @app.exception_handler(LightningError)  # every expected refusal, a plain LightningError or a ConflictError too
    async def invalid_request(request: Request, exc: LightningError):
        if request.url.path.endswith(".json"):
            return JSONResponse({"error": exc.message}, status_code=422)
        # A missing rate stops Home too, so Back would only lead to this page again: the way out is the rate's own form.
        missing_rate = isinstance(exc, MissingRateError)
        return render(request, "validation_error.html", status_code=422, message=exc.message, missing_rate=missing_rate,
                      back_path="/settings?section=currencies&tab=rates" if missing_rate else _back_path(request))

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError):
        return render(request, "not_found.html", status_code=404, message=exc.message)

    @app.exception_handler(OverflowError)
    async def too_large_a_number(request: Request, exc: OverflowError):
        """A record number past SQLite's integers names no record: nothing was read or saved with it."""
        if "SQLite" not in str(exc):
            raise exc
        if request.url.path.endswith(".json"):
            return JSONResponse({"error": _HTTP_MESSAGES[400]}, status_code=400)
        return render(request, "error.html", status_code=400, message=_HTTP_MESSAGES[400])

    @app.exception_handler(StarletteHTTPException)
    async def http_problem(request: Request, exc: StarletteHTTPException):
        """An unknown address gets the Not found page; every other HTTP error gets the branded page too."""
        if request.url.path.startswith("/static/"):
            return await http_exception_handler(request, exc)
        if exc.status_code == 404:
            return render(request, "not_found.html", status_code=404, message="That page does not exist.")
        message = _HTTP_MESSAGES.get(exc.status_code, "That request could not be completed.")
        return render(request, "error.html", status_code=exc.status_code, message=message)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        """Any other failure: one calm page with a way forward, never the server's plain error text."""
        logging.getLogger("lightning").exception("Unhandled error on %s", request.url.path)
        try:
            return render(request, "error.html", status_code=500)
        except Exception:
            return HTMLResponse(_BARE_ERROR_PAGE, status_code=500)

    from lightning.sync.journal.proxy import PendingOnHome

    @app.exception_handler(PendingOnHome)
    async def saved_pending(request: Request, exc: PendingOnHome):
        """On a synchronized profile a saved change waits for the home: back to the page, saying so."""
        back = urlsplit(request.headers.get("referer", "")).path
        if not is_inside(back):
            back = "/"
        if request.url.path.endswith(".json"):
            return JSONResponse({"pending": exc.message}, status_code=202)
        return RedirectResponse(f"{back}?{urlencode({'msg': exc.message})}", status_code=303)

    async def not_covered(request: Request, exc: Exception):
        """A write the journal does not cover reaches the connection guard: say so instead of failing."""
        from lightning.sync.journal.proxy import JournalServices
        if not isinstance(request.app.state.container, JournalServices) or "not authorized" not in str(exc):
            raise exc
        message = "This is not available on a synchronized profile yet."
        if request.url.path.endswith(".json"):
            return JSONResponse({"error": message}, status_code=409)
        back = urlsplit(request.headers.get("referer", "")).path
        if not is_inside(back):
            back = "/"
        return RedirectResponse(f"{back}?{urlencode({'msg': message})}", status_code=303)

    import sqlite3
    for error in {sqlite3.DatabaseError, getattr(getattr(getattr(c, "db", None), "driver", None), "DatabaseError", sqlite3.DatabaseError)}:
        app.add_exception_handler(error, not_covered)

    app.add_middleware(RequestCache, state=app.state)  # outermost, so every page and middleware shares it
    return app


