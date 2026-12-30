"""Ordinary profiles fetch their own prices from the sources. Experimental journal profiles fetch on the home
and receive exact journaled price rows (owner, 2026-10-05; issues/6-market-data/NF-6A-price-packs.md
› How the app gets prices).

When: never daily by itself. Month-end closes matter most, because the monthly revaluation is posted from them,
so on opening a profile the app fetches only when a month-end has passed that a held investment has no price
for: open it three days after the month ends and it fetches that month-end's close. It tries at most once a
day by itself, so a source that is down never slows every start. Update prices fetches at any time: every
held investment's latest close and every month-end it lacks.

Funds: the regulator's page and EIMA's weekly files price the funds on the reviewed list (fund_prices.py); a new weekly
file is only read in the background, because EIMA asks for 30 seconds between requests. Mubasher prices the rest, and
these too when it answers (it refuses the cloud with HTTP 401 since November 2026). Mubasher names each fund by its own number (EG:FUND:4104). A held fund without one is matched by name
against the fund list the app downloads anyway (only an exact match, case, punctuation and the word "fund"
aside, and only when one fund has that name); the number is then kept. A fund whose name differs gets its
number from its Mubasher page, pasted on Edit investment.

Gold: an estimate from the world price, per gram of each purity: Yahoo's gold close in dollars an ounce
(GC=F) ÷ 31.1034768 grams × the dollar's rate in pounds (EGP=X) × karat ÷ 24. It prices the gold price
references your gold items use (18K, 21K, 24K) and gold held by the gram. Egyptian shops price above or below
the world price; a price you type (your shop's) wins for its day.

How: whole lists only, the same for everyone, so asking never says what you hold (owner, 2026-12-25). Every market's
board from TradingView (each share and ETF: the latest close and the last month-end's), every currency and gold from
Yahoo in one request, every Egyptian fund from the regulator, EIMA and Mubasher, whether or not you own any. Older
month-ends come from Yahoo's month closes for the app's whole catalogue. What still shows is that a Lightning asked,
when, and how far back. A share that is in no list, or a fund's old month-end no weekly file has, is never asked for by
name: its price is typed. Only closes that are final are kept: during trading hours the close before is. Prices are
saved with source ONLINE, so a price you type for the same day wins. What the sources cannot give is listed for Needs
you, never guessed. The shared price files (the daily collector's backup) stay one click away on Investment prices, and
typing a price always works.

The work is split so the network never holds the database: plan() reads, gather() only fetches, save() writes.
Opening a profile starts gather() on its own thread and the profile opens at once; the next page saves what it
found on the database's own thread (an encrypted profile is used from one thread only) and says so.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time as clock, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

from lightning.assets.catalog import fund_links, fund_sources, instruments
from lightning.core.dates import fmt_date, wall_now
from lightning.core.plural import counted
from lightning.fx import rate_for, save_rate
from lightning.investments.lots import lot_type
from lightning.market.http import APP_AGENT, Polite
from lightning.market.iso import RATED_CURRENCIES
from lightning.market.model import Quote, SourceError
from lightning.market.packs import PACKS
from lightning.market.sources import banque_misr, eima, fra_funds, mubasher, tradingview, yahoo
from lightning.workflows import fund_prices
from lightning.workflows.market_prices import MISSING_SETTING, _month_ends

SOURCE = "ONLINE"
TRIED_SETTING = "prices_online_tried"   # the day the app last fetched by itself
OFFLINE_ENV = "LIGHTNING_PRICES_OFFLINE"  # "1": never fetch (tests, and anyone who wants no network)
FAILS_SETTING = "prices_online_fails"    # fetches in a row that left month-ends missing because a source failed
NEAR_DAYS = 10                           # a close this close to a month-end stands for it (as revaluation reads it)
CURRENCY = {"egx": "EGP", "eg-funds": "EGP", "us": "USD", "gold": "EGP"}
# Gulf and European listings: each app fetches its own (owner 2026-11-04), from the whole board of each country it
# holds; their currency is the listing's own, so it is checked against the board's answer, not one pack currency.
ABROAD = {**{country: "gcc" for country in ("SA", "AE", "QA", "KW", "BH")},
          **{country: "europe" for country in ("GB", "DE", "FR", "NL", "BE", "PT", "ES", "IT", "CH", "SE", "DK",
                                               "FI", "IS")}}
RATE_PIVOT = "EGP"                          # Yahoo quotes currencies against the pound here
HISTORY = "history"                        # in gather()'s answer: the whole catalogue's month closes were read
HISTORY_SETTING = "prices_history_none"    # [[asset id, month-end]] that list had nothing for, so it is not asked again
OUNCE = Decimal("31.1034768")              # grams in a troy ounce


@dataclass
class Want:
    asset_id: int
    name: str
    key: str            # the instrument: EG:COMI, EG:FUND:4104, US:AAPL
    pack: str
    month_ends: list[str] = field(default_factory=list)  # held month-ends without a price
    purity: Decimal = Decimal(1)                          # gold: karat / 24
    currency: str = ""                                    # Gulf and Europe: the holding's own, checked on the board
    mic: str = ""
    ticker: str = ""                                      # an unlinked fund's own code: FND:BWA -> BWA
    listed: bool = False                                  # on the reviewed list: priced by the regulator and EIMA
    known: tuple[str, Decimal] | None = None              # a listed fund's newest price here: (day, price)


@dataclass
class RateWant:
    currency: str        # wanted in pounds: Yahoo's EGP=X over its <CCY>=X
    days: list[str] = field(default_factory=list)   # month-ends and activity days without a fresh rate


@dataclass
class Plan:
    on: str
    wants: list[Want] = field(default_factory=list)
    rates: list[RateWant] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)          # held, but no source can name it (type its price)
    other_currency: list[str] = field(default_factory=list)   # priced in another currency than the holding
    unlinked: list[Want] = field(default_factory=list)        # held funds without a Mubasher number yet
    linked: dict[int, str] = field(default_factory=dict)      # asset id -> the number its name matched
    closest: dict[int, list[str]] = field(default_factory=dict)  # asset id -> the Mubasher names nearest to its own
    disagree: list[str] = field(default_factory=list)         # funds whose sources' prices do not fit together
    weekly: dict[str, dict[str, Decimal]] = field(default_factory=dict)  # EIMA's weekly prices already read
    later: "Later | None" = None                              # the slow lists, left to fetch behind the page
    no_history: set[tuple[int, str]] = field(default_factory=set)  # (asset id, month-end) Yahoo's list had nothing for

    def month_ends_missing(self) -> int:
        return sum(len(w.month_ends) for w in self.wants + self.unlinked) + sum(len(r.days) for r in self.rates)


@dataclass
class Later:
    work: Plan
    files: list[tuple[str, str]]     # the weekly files to read: (day, address)
    session: object                  # the one that asked for the list, so its pause before the next request holds
    fast: object = None              # and the one the other sites were asked with
    history: bool = False            # month-ends before the last one are missing: ask for the whole catalogue's


@dataclass
class Report:
    saved: int = 0
    rates: int = 0                                           # exchange rates saved
    priced: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)         # sources that did not answer
    missing: list[tuple[str, str]] = field(default_factory=list)  # (investment, month-end) still without a price
    unknown: list[str] = field(default_factory=list)
    other_currency: list[str] = field(default_factory=list)
    gold: list[str] = field(default_factory=list)            # gold priced from the world price (an estimate)
    linked: list[str] = field(default_factory=list)          # funds found on Mubasher by their name
    unmatched: list[str] = field(default_factory=list)       # funds Mubasher has no such name for
    closest: dict[str, list[str]] = field(default_factory=dict)  # fund -> the Mubasher names nearest to it
    disagree: list[str] = field(default_factory=list)        # funds whose sources' prices do not fit together

    def after(self, first: "Report") -> "Report":
        """This report and the one before it, told as one: the first prices, then the slow lists behind them."""
        both = Report(first.saved + self.saved, first.rates + self.rates)
        for name in ("priced", "failed", "missing", "unknown", "other_currency", "gold", "linked", "unmatched", "disagree"):
            setattr(both, name, list(dict.fromkeys(getattr(first, name) + getattr(self, name))))
        both.closest = {**first.closest, **self.closest}
        return both

    def summary(self) -> str:
        parts = [f"Fetched {counted(self.saved, 'price', 'prices')} for {len(self.priced)} "
                 f"{'investment' if len(self.priced) == 1 else 'investments'}." if self.saved else "No new prices fetched."]
        if self.rates:
            parts.append(f"Fetched {counted(self.rates, 'exchange rate', 'exchange rates')}.")
        if self.failed:
            parts.append(f"Not reachable now: {', '.join(self.failed)}.")
        if self.missing:
            shown = ", ".join(f"{name} {day}" for name, day in self.missing[:3])
            parts.append(f"{counted(len(self.missing), 'month-end price', 'month-end prices')} still missing: "
                         f"{shown}{' and more' if len(self.missing) > 3 else ''}.")
        if self.gold:
            parts.append("Gold is an estimate from the world price and the dollar's rate; type your shop's price "
                         "to use it instead.")
        if self.linked:
            parts.append(f"Found on Mubasher by name: {', '.join(self.linked[:3])}{' and more' if len(self.linked) > 3 else ''}.")
        if self.unmatched:
            parts.append(f"No fund on Mubasher is named {', '.join(self.unmatched[:3])}"
                         f"{' and more' if len(self.unmatched) > 3 else ''}; paste its Mubasher page in Edit investment.")
            for name in self.unmatched[:3]:
                if self.closest.get(name):
                    parts.append(f"Nearest to {name}: {'; '.join(self.closest[name])}.")
        if self.unknown:
            parts.append(f"No online source for {', '.join(self.unknown[:3])}{' and more' if len(self.unknown) > 3 else ''}"
                         "; type their prices.")
        if self.disagree:
            parts.append(f"The sources disagree on {', '.join(self.disagree[:3])}"
                         f"{' and more' if len(self.disagree) > 3 else ''}; type the price.")
        if self.other_currency:
            parts.append(f"Priced in another currency, left for you: {', '.join(self.other_currency[:3])}.")
        return " ".join(parts)


    def note(self) -> dict | None:
        """The one-line message after a background fetch and the rows its details show, as i18n templates; None when
        there is nothing to tell (owner, 2026-12-23: done or not, and why only when asked)."""
        rows = []

        def row(label, value, warn=False, **values):
            rows.append({"label": label, "value": value, "warn": warn, "values": values})

        if self.saved:
            row("Investments", "{n} updated", n=len(self.priced))
        if self.rates:
            row("Exchange rates", "{n} updated", n=self.rates)
        if self.saved and self.gold:
            row("Gold", "Estimated")
        for source in self.failed:
            row(source, "No answer", True)
        for name, day in self.missing[:3]:
            row(name, "{date} missing", True, date=day)
        if len(self.missing) > 3:
            row("More prices", "{n} missing", True, n=len(self.missing) - 3)
        for name in self.disagree[:3]:
            row(name, "Check its price", True)
        for name in self.unmatched[:3]:
            row(name, "Not on Mubasher", True)
        for name in self.unknown[:3]:
            row(name, "Type its price", True)
        for name in self.other_currency[:3]:
            row(name, "Another currency", True)
        return {"ok": not any(r["warn"] for r in rows), "rows": rows} if rows else None


def enabled() -> bool:
    return os.environ.get(OFFLINE_ENV, "").strip() not in ("1", "true", "yes")


def instrument_key(asset) -> tuple[str, str] | None:
    """Which instrument and pack an investment is, when a source can name it: its saved market key, else a
    stock's country and ticker (EGX by default). Funds need their saved key (EG:FUND:<Mubasher id>)."""
    key = (asset.market_key or "").strip()
    if not key and asset.code.startswith("STK:"):
        key = f"{asset.country or 'EG'}:{asset.ticker}"
    if key.startswith("EG:FUND:"):
        return key, "eg-funds"
    if key.startswith("EG:"):
        return key, "egx"
    if key.startswith("US:"):
        return key, "us"
    pack = ABROAD.get(key.partition(":")[0])
    return (key, pack) if pack else None


def fund_name(text: str) -> str:
    """A fund's name for matching: case, punctuation and the words every fund name shares set aside."""
    words = re.sub(r"[^\w]+", " ", (text or "").casefold().replace("&", " and ")).split()
    # Word order does not name a fund ("Misr Bank Equity Fund" and "Equity Fund Misr Bank" are one); every other word does,
    # so a USD issue or a second issuance (a digit) never matches the pound fund.
    return " ".join(sorted(word for word in words if word not in {"fund", "funds", "the", "mutual"}))


def link_funds(work: Plan, instruments) -> list[Want]:
    """Name each unlinked fund by its reviewed Thndr-to-Mubasher link, else by the one Mubasher fund with the same
    name; the matched become wants."""
    by_name: dict[str, list[str]] = {}
    for instrument in instruments:
        by_name.setdefault(fund_name(instrument.name), []).append(instrument.key)
    matched = []
    names = {instrument.key: instrument.name for instrument in instruments}
    listed = {instrument.key: instrument for instrument in instruments}
    reviewed = fund_links()
    for want in work.unlinked + [w for w in work.wants if w.listed and not w.key]:
        linked = f"EG:FUND:{reviewed[want.ticker.upper()]}" if want.ticker.upper() in reviewed else ""
        keys = [linked] if linked in names else by_name.get(fund_name(want.name), [])
        if len(keys) == 1 and want.asset_id not in work.linked:
            if want.currency and listed[keys[0]].currency != want.currency:
                work.other_currency.append(want.name)
                continue
            want.key, work.linked[want.asset_id] = keys[0], keys[0]
            if not want.listed:
                work.wants.append(want)
                matched.append(want)
        elif not keys and not want.listed:   # no exact name: offer the nearest, for the person to choose (never linked by guess)
            near = difflib.get_close_matches(fund_name(want.name), list(by_name), n=3, cutoff=0.6)
            work.closest[want.asset_id] = [names[by_name[name][0]] for name in near]
    return matched


def final_day(pack: str, now: datetime) -> date:
    """The latest trading day whose close is final at `now` (UTC): today once the market's prices are final,
    else the trading day before. Holidays are not known here; a holiday's close is the day before's."""
    spec = PACKS[pack]
    hour, minute = (int(part) for part in spec.final_utc.split(":"))
    now = now.astimezone(timezone.utc)
    day = now.date() if now.time() >= clock(hour, minute) else now.date() - timedelta(days=1)
    while day.weekday() not in spec.days:
        day -= timedelta(days=1)
    return day


def due_month_ends(on: date, first: date, now: datetime) -> list[str]:
    """Month-ends from `first` whose closes are final by `now`: every one before `on`, and `on` itself once
    the day's prices are final (the evening of the last day of a month)."""
    days = _month_ends(first, on)
    hour, minute = (int(part) for part in PACKS["egx"].final_utc.split(":"))
    if days and days[-1] == fmt_date(on) and now.astimezone(timezone.utc).time() < clock(hour, minute):
        days.pop()
    return days


def plan(c, on: date, now: datetime | None = None) -> Plan:
    """What to fetch: every held investment a source can name, with the month-ends it lacks a price for."""
    now = now or wall_now(timezone.utc)
    result = Plan(fmt_date(on), weekly=fund_prices.load_weekly(c.settings.get(fund_prices.WEEKLY_SETTING)))
    result.no_history = _no_history(c)
    first = c.reporting.first_activity_date()
    held: dict[int, list[str]] = {}
    held_on: dict[int, list[str]] = {}  # every due month-end it was held on, priced or not (gold items)
    if first:
        for day in due_month_ends(on, date.fromisoformat(first[:10]), now):
            for holding in c.reporting.holdings(day)[0]:
                if holding.quantity and holding.asset_id:
                    held_on.setdefault(holding.asset_id, []).append(day)
                    if not c.reevaluations.has_price(holding.asset_id, day):
                        held.setdefault(holding.asset_id, []).append(day)
    for holding in c.reporting.holdings(fmt_date(on))[0]:
        if holding.quantity and holding.asset_id:
            held.setdefault(holding.asset_id, [])
    gold: dict[int, list[str]] = {}  # gold price references and gold held by the gram -> month-ends to price
    for asset_id, month_ends in sorted(held.items()):
        asset = c.assets.get_asset(asset_id)
        if c.assets.get_class(asset.asset_class_id).code in ("DEPOSIT.CD", "FUND.CLOUD"):  # no market prices them
            continue
        if asset.code.startswith("OTH:ITEM-"):
            item = c.reporting.q.physical_item(asset_id)
            if item and item.get("reference_asset_id"):
                ref = item["reference_asset_id"]
                gold.setdefault(ref, [])
                gold[ref] += [d for d in held_on.get(asset_id, [])
                              if d not in gold[ref] and not c.reevaluations.has_price(ref, d)]
            continue
        if asset.code.startswith("GLD:") and asset.purity:
            gold.setdefault(asset_id, []).extend(d for d in month_ends if d not in gold[asset_id])
            continue
        if asset.is_cash or asset.code.startswith(("REF:", "GLD:")):
            continue
        found = instrument_key(asset)
        ticker = fund_prices.linked(asset)
        if ticker:
            result.wants.append(Want(asset.id, asset.name, found[0] if found else "", "eg-funds", month_ends,
                                     currency=asset.currency, ticker=ticker, listed=True,
                                     known=_known(c, asset.id, result.on)))
            continue
        if found is None and asset.code.startswith("FND:"):
            result.unlinked.append(Want(asset.id, asset.name, "", "eg-funds", month_ends, ticker=asset.ticker, currency=asset.currency))
            continue
        if found is None:
            if month_ends:
                result.unknown.append(asset.name)
            continue
        key, pack = found
        if pack in CURRENCY and pack != "eg-funds" and CURRENCY[pack] != asset.currency:
            result.other_currency.append(asset.name)
            continue
        result.wants.append(Want(asset.id, asset.name, key, pack, month_ends, currency=asset.currency, mic=asset.mic or ""))
    for asset_id, month_ends in sorted(gold.items()):
        asset = c.assets.get_asset(asset_id)
        if asset.purity and asset.currency == CURRENCY["gold"]:
            result.wants.append(Want(asset.id, asset.name, "XAU/USD", "gold", sorted(month_ends), asset.purity))
    foreign = {a.currency for a in c.accounts.list() if a.currency != c.base_currency}
    first_foreign = c.db.scalar("SELECT MIN(le.date) FROM ledger_entries le JOIN financial_assets a "
                                "ON a.id=le.asset_id WHERE a.currency<>?", (c.base_currency,))
    if foreign and first_foreign:  # exchange rates: each foreign currency (and the profile's) against the pound
        days = due_month_ends(on, date.fromisoformat(first_foreign[:10]), now) + [fmt_date(on)]
        for code in sorted(({c.base_currency} | foreign) - {RATE_PIVOT}):
            lacking = [d for d in days if (r := rate_for(c.db, code, RATE_PIVOT, d)) is None or r.stale]
            if lacking:
                result.rates.append(RateWant(code, sorted(set(lacking))))
    return result


def _no_history(c) -> set[tuple[int, str]]:
    try:
        return {(int(asset_id), str(day)) for asset_id, day in json.loads(c.settings.get(HISTORY_SETTING) or "[]")}
    except (ValueError, TypeError):
        return set()


def _known(c, asset_id: int, day: str) -> tuple[str, Decimal] | None:
    """The newest price recorded here, typed, traded or fetched; what an opening holding cost is not one."""
    value = c.reporting.value_of(asset_id, 1, day)
    return (str(value.price_date), value.price) if value.price and value.source != "COST" else None


def per_gram(ounces: list[Quote], dollars: list[Quote]) -> list[Quote]:
    """Pure gold in pounds a gram, each day both series have: dollars an ounce ÷ grams an ounce × the dollar's
    rate on or before that day (rates are not published on every day gold trades)."""
    rates = sorted((q.date, q.close) for q in dollars)
    out = []
    for q in sorted(ounces, key=lambda q: q.date):
        prior = [(day, close) for day, close in rates if day <= q.date]
        if prior and (date.fromisoformat(q.date) - date.fromisoformat(prior[-1][0])).days <= 5:
            out.append(Quote("XAU", q.date, (q.close / OUNCE * prior[-1][1]).quantize(Decimal("0.000001")),
                             "yahoo-history"))
    return out


def _range(oldest: date, on: date) -> str:
    """The shortest Yahoo history range reaching back to `oldest` (with room for a month-end on a weekend)."""
    days = (on - oldest).days + NEAR_DAYS
    for limit, name in ((28, "1mo"), (88, "3mo"), (178, "6mo"), (360, "1y"), (725, "2y"), (1820, "5y"), (3640, "10y")):
        if days <= limit:
            return name
    return "max"


def gather(work: Plan, session=None, now: datetime | None = None, budget: float = 20.0,
           wait: bool = True) -> tuple[dict, list[str]]:
    """Fetch, touching no database: the closes found per asset id, and the sources that failed. What is asked never
    depends on what is held: every board, every currency and gold, every fund; the answers are matched here. Stops when
    `budget` runs out, but for two slow lists: a new weekly fund file (30 seconds each) and the month-ends before the
    last one (the whole catalogue, twenty at a time). With `wait` False those are left in `work.later` for start_later()."""
    now = now or wall_now(timezone.utc)
    slow = session or Polite(min_interval=eima.INTERVAL, retries=1, timeout=20.0, user_agent=APP_AGENT)
    session = session or Polite(min_interval=0.15, retries=2, timeout=10.0, user_agent=APP_AGENT)
    found: dict[int, dict[str, Decimal]] = {}
    failed: list[str] = []
    if work.later:      # the second half: what the first left for behind the page
        later, work.later = work.later, None
        if later.files:
            funds = [want for want in work.wants if want.listed]
            _gather_mubasher(work, session, found, failed)
            _gather_listed(work, funds, later.files, session, later.session, found, failed)
        if later.history:
            _gather_history(work, session, found, failed)
        return found, failed

    deadline = time.monotonic() + budget
    funds = [want for want in work.wants if want.listed]
    files: list[tuple[str, str]] = []
    read = {day for days in work.weekly.values() for day in days}
    try:                # asked with no fund held too, so that holding one does not show
        files = fund_prices.files_needed(eima.fetch_reports(slow), read, [d for w in funds for d in w.month_ends],
                                         NEAR_DAYS)[:fund_prices.FILES_PER_RUN]
    except SourceError:
        if funds:
            failed.append(eima.NAME)
    _gather_boards(work, session, now, deadline, found, failed)
    _gather_world(work, session, now, deadline, found, failed)
    lacking = _lacking(work, found)
    if not wait and (files or lacking):
        behind = [want for want in work.wants if want.listed] if files else []
        for want in lacking:    # its older month-ends come behind the page; what was found is saved now
            missing = _unfilled(want, found)
            behind.append(replace(want, month_ends=missing))
            want.month_ends = [day for day in want.month_ends if day not in missing]
        work.later = Later(Plan(work.on, wants=behind, weekly=work.weekly, no_history=work.no_history), files, slow, session,
                           bool(lacking))
        if files:
            work.wants = [want for want in work.wants if not want.listed]
            funds = []
    _gather_mubasher(work, session, found, failed)
    if wait or not files:
        _gather_listed(work, funds, files, session, slow, found, failed)
    if wait and lacking:
        _gather_history(work, session, found, failed)
    return found, failed


def _fail(failed: list[str], name: str) -> None:
    if name not in failed:
        failed.append(name)


def _keep(work: Plan, want: Want, quotes, now: datetime, found: dict) -> None:
    """Only closes that are final: a fund's price is published once, already final, on its own date; gold trades round
    the clock, so yesterday's close is its last final one."""
    on = date.fromisoformat(work.on)
    final = on if want.pack == "eg-funds" else (
        min(now.astimezone(timezone.utc).date() - timedelta(days=1), on) if want.pack == "gold"
        else min(final_day(want.pack, now), on))
    for quote in quotes:
        if date.fromisoformat(quote.date) <= final:
            found.setdefault(want.asset_id, {})[quote.date] = quote.close


def _standing(quotes, days) -> list[Quote]:
    """The last close on or before each day (within NEAR_DAYS): what stands for a month-end."""
    ordered, picked = sorted(quotes, key=lambda q: q.date), []
    for day in sorted(set(days)):
        before = [q for q in ordered if q.date <= day]
        if before and (date.fromisoformat(day) - date.fromisoformat(before[-1].date)).days <= NEAR_DAYS:
            picked.append(before[-1])
    return picked


def _gather_boards(work: Plan, session, now: datetime, deadline: float, found: dict, failed: list[str]) -> None:
    """Every market's whole board, in one fixed order: the latest final close and the last month-end's, for every share
    and ETF on it. Half a megabyte for all of them (2026-12-25)."""
    refused = 0
    for pack, boards in tradingview.BOARDS.items():
        final = fmt_date(final_day(pack, now))
        for board in boards:
            wants = [w for w in work.wants if w.pack == pack and w.key.partition(":")[0] == board.country]
            if refused >= 2 or time.monotonic() > deadline:     # the site is down: don't knock on every door
                if wants:
                    _fail(failed, "TradingView")
                continue
            try:
                answer = tradingview.fetch_whole(session, board, final, PACKS[pack].days)
            except SourceError:
                refused += 1
                if wants:
                    _fail(failed, "TradingView")
                continue
            if not wants:
                continue
            listed: dict[str, tuple] = {}
            for instrument, quote in zip(answer.instruments, answer.quotes):
                listed.setdefault(instrument.key, (instrument, quote))
                listed[f"{instrument.key}@{instrument.mic}"] = (instrument, quote)
            ends = {quote.key: quote for quote in answer.month_ends}   # by key and venue
            for want in wants:
                instrument, quote = listed.get(f"{want.key}@{want.mic}") or listed.get(want.key) or (None, None)
                if instrument is None:
                    continue
                if instrument.currency != want.currency:  # a mismatched quote is left for you, never converted
                    if want.name not in work.other_currency:
                        work.other_currency.append(want.name)
                    continue
                month_end = [q for q in (ends.get(f"{instrument.key}@{instrument.mic}"),) if q]
                _keep(work, want, _standing(month_end, want.month_ends) + [quote], now, found)


def _gather_world(work: Plan, session, now: datetime, deadline: float, found: dict, failed: list[str]) -> None:
    """Gold and every currency Lightning knows, against the dollar, in one request; a pound rate is the dollar's price in
    pounds over the currency's own. Only how far back it reaches follows the profile."""
    golds, on = [want for want in work.wants if want.pack == "gold"], date.fromisoformat(work.on)
    needed = bool(golds or work.rates)
    days = [d for want in golds for d in want.month_ends] + [d for rate in work.rates for d in rate.days]
    symbols = {"XAU/USD": "GC=F", "USD/EGP": "EGP=X",
               **{f"{code}/USD": f"{code}=X" for code in sorted(RATED_CURRENCIES - {"USD"})}}
    try:
        if time.monotonic() > deadline:
            raise SourceError("out of time")
        series = yahoo.fetch_many(session, symbols, _range(date.fromisoformat(min(days, default=work.on)), on), "1d")
    except SourceError:
        series = {}
    dollars = series.get("USD/EGP", [])
    if needed and not dollars:
        _fail(failed, "Yahoo Finance")
    grams = per_gram(series.get("XAU/USD", []), dollars)
    for want in golds:
        quotes = [Quote(want.key, q.date, (q.close * want.purity).quantize(Decimal("0.000001")), q.source) for q in grams]
        final = fmt_date(min(now.astimezone(timezone.utc).date() - timedelta(days=1), on))
        quotes = [q for q in quotes if q.date <= final]
        _keep(work, want, _standing(quotes, want.month_ends) + quotes[-1:], now, found)
    final = fmt_date(min(now.astimezone(timezone.utc).date() - timedelta(days=1), on))  # currencies trade round the clock
    for rate in work.rates:
        quotes = dollars if rate.currency == "USD" else in_pounds(series.get(f"{rate.currency}/USD", []), dollars)
        quotes = [q for q in quotes if q.date <= final]
        if dollars and not quotes:
            _fail(failed, "Yahoo Finance")
        chosen = {q.date: q.close for q in _standing(quotes, rate.days) + quotes[-1:]}
        found.setdefault(f"fx:{rate.currency}", {}).update(chosen)


def in_pounds(per_dollar: list[Quote], dollars: list[Quote]) -> list[Quote]:
    """A currency's price in pounds, each day both series have: pounds a dollar over units of it a dollar."""
    pounds = {q.date: q.close for q in dollars}
    return [Quote(q.key, q.date, (pounds[q.date] / q.close).quantize(Decimal("0.000001")), q.source)
            for q in per_dollar if q.date in pounds]


def _gather_mubasher(work: Plan, session, found: dict, failed: list[str]) -> None:
    """Every Egyptian fund's latest price, one request; it also names the funds that have no number here yet."""
    wants = [want for want in work.wants if want.pack == "eg-funds"]
    try:
        listing = mubasher.fetch(session)
    except SourceError:
        if wants or work.unlinked:
            _fail(failed, "Mubasher")
        return
    navs = {q.key: q for q in listing.quotes}
    currencies = {i.key: i.currency for i in listing.instruments}
    for want in wants + link_funds(work, listing.instruments):
        if want.key in currencies and want.currency and currencies[want.key] != want.currency:
            work.other_currency.append(want.name)
        elif want.key in navs and navs[want.key].date <= work.on:
            found.setdefault(want.asset_id, {})[navs[want.key].date] = navs[want.key].close


def _unfilled(want: Want, found: dict) -> list[str]:
    days = found.get(want.asset_id, {})
    return [end for end in want.month_ends if not any(
        0 <= (date.fromisoformat(end) - date.fromisoformat(day)).days <= NEAR_DAYS for day in days)]


def _lacking(work: Plan, found: dict) -> list[Want]:
    """The shares still without a month-end's price that Yahoo has not already said it lacks."""
    return [want for want in work.wants if want.pack in tradingview.BOARDS and want.name not in work.other_currency
            and any((want.asset_id, day) not in work.no_history for day in _unfilled(want, found))]


@lru_cache(maxsize=1)
def catalogue_symbols() -> tuple[tuple[str, str], ...]:
    """Yahoo's symbol and our key for every share and ETF in the app's own list, in one fixed order."""
    country = {mic: "US" for mic in PACKS["us"].venues}
    country |= {mic: board.country for boards in tradingview.BOARDS.values() for board in boards
                for mic in board.venues.values() if mic}
    found: dict[str, str] = {}
    for row in instruments():
        if row["mic"] in country:
            key = f"{country[row['mic']]}:{row['ticker'].removesuffix('-' + row['mic'])}"
            symbol = yahoo.symbol_for(key, row["mic"])
            if symbol:
                found.setdefault(symbol, key)
    return tuple(sorted(found.items()))


def _gather_history(work: Plan, session, found: dict, failed: list[str], budget: float = 120.0) -> None:
    """Month-ends before the last one: the month closes of the app's whole catalogue, in the same order for everyone.
    A share outside the catalogue is never asked for by itself; its older month-ends are typed."""
    wants: dict[str, list[Want]] = {}
    for want in work.wants:
        if want.pack in tradingview.BOARDS:
            wants.setdefault(yahoo.symbol_for(want.key, want.mic) or "", []).append(want)
    oldest = min((day for group in wants.values() for want in group for day in want.month_ends), default=work.on)
    since, deadline = _range(date.fromisoformat(oldest), date.fromisoformat(work.on)), time.monotonic() + budget
    symbols = catalogue_symbols()
    for start in range(0, len(symbols), yahoo.BATCH):
        batch = symbols[start:start + yahoo.BATCH]
        try:
            if time.monotonic() > deadline:
                raise SourceError("out of time")
            answer = yahoo.fetch_many(session, {key: symbol for symbol, key in batch}, since, "1mo")
        except SourceError:
            _fail(failed, "Yahoo Finance")
            return
        for symbol, key in batch:
            for want in wants.get(symbol, []):
                closes = []
                for quote in answer.get(key, []):   # a month's row is dated its first day and holds its last close
                    after = (date.fromisoformat(quote.date).replace(day=1) + timedelta(days=31)).replace(day=1)
                    day = fmt_date(tradingview.last_trading_day(after, PACKS[want.pack].days))
                    if day <= work.on:
                        closes.append(Quote(key, day, quote.close, quote.source))
                for quote in _standing(closes, _unfilled(want, found)):
                    found.setdefault(want.asset_id, {})[quote.date] = quote.close
    found[HISTORY] = {}     # the whole list was asked: what is still missing is not there


def _gather_listed(work: Plan, funds: list[Want], files, session, slow, found: dict, failed: list[str]) -> None:
    """The regulator's page and the weekly files, for the funds on the reviewed list (fund_prices.choose)."""
    regulator: dict[str, tuple[str, Decimal]] = {}
    try:
        regulator = fund_prices.regulator_prices(session)
    except SourceError:
        if funds:
            failed.append(fra_funds.NAME)
    weekly = {ticker: dict(days) for ticker, days in work.weekly.items()}
    for day, url in files:
        try:
            for ticker, close in fund_prices.read_file(slow, day, url).items():
                weekly.setdefault(ticker, {})[day] = close
                found.setdefault(fund_prices.FOUND + ticker, {})[day] = close
        except SourceError:
            if funds:
                failed.append(eima.NAME)
            break
    served = not work.unlinked
    for want in funds:
        today = regulator.get(want.ticker)
        if eima.NAME in failed and want.known is None and not weekly.get(want.ticker) and fund_sources()[want.ticker].eima:
            today = None    # its unit cannot be checked against anything yet: wait for the weekly file
        picks, held_back = fund_prices.choose(today, weekly.get(want.ticker, {}), want.known,
                                              want.month_ends, work.on, NEAR_DAYS)
        if held_back and want.asset_id not in found:
            work.disagree.append(want.name)
        closes = found.setdefault(want.asset_id, {}) if picks else found.get(want.asset_id, {})
        closes.update(picks)
        served = served and not held_back and bool(closes or want.known) and all(
            any(0 <= (date.fromisoformat(end) - date.fromisoformat(day)).days <= NEAR_DAYS for day in closes)
            for end in want.month_ends)
    if served and "Mubasher" in failed:     # nothing it was needed for
        failed.remove("Mubasher")


def _splits(c, asset_id: int) -> list[tuple[str, Decimal]]:
    """Each bonus or split recorded for an investment: its day, and how many units one became."""
    held, ratios = Decimal(0), []
    for row in c.db.all("SELECT le.date, le.quantity_e6, t.type, t.description FROM ledger_entries le "
                        "JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' "
                        "WHERE le.asset_id=? AND le.quantity_e6<>0 ORDER BY le.date, le.id", (asset_id,)):
        change = Decimal(row["quantity_e6"])
        if lot_type(row["type"], row["description"] or "") == "SPL" and held > 0 and held + change > 0:
            ratios.append((row["date"], (held + change) / held))
        held += change
    return ratios


def _as_traded(close: Decimal, day: str, splits: list[tuple[str, Decimal]], known: tuple[str, Decimal] | None,
               recent: bool = False) -> Decimal | None:
    """A month-end's price in the units held that day. The sources lower old closes for later splits, some of them
    late, so a split recorded here is undone unless the price already fits the one known before it. None when it is
    half that price or less, or twice it, with nothing recorded to say why: the person is asked, never a guess. Today's price (`recent`) is taken as it is."""
    near = known if known and (date.fromisoformat(day) - date.fromisoformat(known[0])).days <= 180 else None
    ratio = Decimal(1)
    for split_day, units in splits:
        if split_day > day:
            ratio *= units
    choices = [close * ratio, close] if ratio != 1 else [close]
    if near is None:
        return choices[0]
    best = min(choices, key=lambda price: max(price, near[1]) / min(price, near[1]))
    return best if recent or max(best, near[1]) / min(best, near[1]) < Decimal("1.9") else None


def save(c, work: Plan, found: dict, failed: list[str]) -> Report:
    """Write what was fetched (a typed price on the same day still wins), post the month-end revaluations
    it allows, and remember what is still missing for Needs you."""
    report = Report(failed=list(failed), unknown=list(work.unknown), other_currency=list(work.other_currency),
                    disagree=list(work.disagree))
    on = date.fromisoformat(work.on)
    for asset_id, key in work.linked.items():
        c.assets.link_market(asset_id, key)
    for want in work.unlinked:
        if want.asset_id in work.linked:
            report.linked.append(want.name)
        elif "Mubasher" not in failed and want.name not in work.other_currency:
            report.unmatched.append(want.name)
            if work.closest.get(want.asset_id):
                report.closest[want.name] = work.closest[want.asset_id]
    for want in work.wants:
        closes = found.get(want.asset_id, {})
        newest = max(closes, default="")
        known = _known(c, want.asset_id, work.on) if want.pack == "eg-funds" and closes else None
        listed = want.pack in tradingview.BOARDS
        splits = _splits(c, want.asset_id) if listed and closes else []
        saved = report.saved
        for day, close in sorted(closes.items()):
            if (on - date.fromisoformat(day)).days > NEAR_DAYS and not any(
                    0 <= (date.fromisoformat(m) - date.fromisoformat(day)).days <= NEAR_DAYS for m in want.month_ends) and not (
                    want.pack == "eg-funds" and day == newest and (known is None or known[0] < day)):
                continue  # an old close that stands for no month-end we need (a fund's may be the newest there is)
            if listed:
                recent = (on - date.fromisoformat(day)).days <= NEAR_DAYS
                close = _as_traded(Decimal(close), day, splits, _known(c, want.asset_id, day), recent)
                if close is None:
                    continue
            c.assets.set_price(want.asset_id, day, Decimal(close).quantize(Decimal("0.000001")), source=SOURCE)
            report.saved += 1
        if report.saved > saved:
            report.priced.append(want.name)
            if want.pack == "gold":
                report.gold.append(want.name)
    for rate in work.rates:
        for day, close in sorted(found.get(f"fx:{rate.currency}", {}).items()):
            save_rate(c.db, day, rate.currency, RATE_PIVOT, Decimal(close), SOURCE)
            report.rates += 1
    weekly = {key[len(fund_prices.FOUND):]: days for key, days in found.items()
              if isinstance(key, str) and key.startswith(fund_prices.FOUND)}
    if weekly:
        read = fund_prices.load_weekly(c.settings.get(fund_prices.WEEKLY_SETTING))
        for ticker, days in weekly.items():
            read.setdefault(ticker, {}).update(days)
        c.settings.set(fund_prices.WEEKLY_SETTING, fund_prices.dump_weekly(read))
    c.reevaluations.process_due()
    missing_ids = []
    for want in work.wants:
        for day in want.month_ends:
            if not c.reevaluations.has_price(want.asset_id, day):
                report.missing.append((want.name, day))
                missing_ids.append([want.asset_id, day])
    if HISTORY in found:
        asked = {w.asset_id for w in work.wants if w.pack in tradingview.BOARDS}
        nothing = {(asset_id, day) for asset_id, day in missing_ids if asset_id in asked}
        c.settings.set(HISTORY_SETTING, json.dumps(sorted(_no_history(c) | nothing)[-400:]))
    try:
        earlier = json.loads(c.settings.get(MISSING_SETTING) or "[]")
    except ValueError:
        earlier = []
    planned = {w.asset_id for w in work.wants}
    kept = [pair for pair in earlier if isinstance(pair, list) and len(pair) == 2 and pair[0] not in planned]
    c.settings.set(MISSING_SETTING, json.dumps((kept + missing_ids)[:200]))
    if report.missing and report.failed:
        c.settings.set(FAILS_SETTING, str(failures(c) + 1))
    elif not report.missing:
        c.settings.set(FAILS_SETTING, "0")
    return report


def failures(c) -> int:
    """Fetches in a row that a failing source left incomplete: after two, Lightning offers the shared files."""
    try:
        return int(c.settings.get(FAILS_SETTING) or 0)
    except ValueError:
        return 0


def fetch_now(c, on: date, session=None, now: datetime | None = None) -> Report:
    """Update prices: every held investment's latest close and every month-end it lacks, now."""
    work = plan(c, on, now)
    found, failed = gather(work, session, now) if work.wants or work.unlinked or work.rates else ({}, [])
    return save(c, work, found, failed)


def fetch_if_due(c, on: date, session=None, now: datetime | None = None) -> Report | None:
    """On opening a profile: fetch only when a held investment lacks a passed month-end's price, at most once
    a day. None when nothing was due (no request is made), offline, or the profile is a read-only copy."""
    if c.db.read_only or not enabled() or c.settings.get(TRIED_SETTING) == fmt_date(on):
        return None
    work = plan(c, on, now)
    if not work.month_ends_missing():
        return None
    c.settings.set(TRIED_SETTING, fmt_date(on))
    found, failed = gather(work, session, now, budget=12.0)
    return save(c, work, found, failed)


# ------------------------------------------------------------------ in the background, on opening a profile
@dataclass
class _Job:
    container: object
    work: Plan
    done: threading.Event = field(default_factory=threading.Event)
    found: dict = field(default_factory=dict)
    failed: list = field(default_factory=list)
    first: Report | None = None      # what the profile's first fetch saved, when this is the slow half


_job: _Job | None = None  # one open profile per app, so at most one fetch in flight


def start_if_due(c, on: date, session=None, now: datetime | None = None) -> bool:
    """fetch_if_due without the wait: the sources are asked on another thread while the profile opens;
    apply_finished() saves the answer on the next page. False when nothing was due (no request is made)."""
    # Journal profiles use JournalAutomation: its worker returns only data, and
    # the owning loop publishes every save through the home confirmation path.
    if c.db.has_table("journal_meta"):
        return False
    if c.db.read_only or not enabled() or c.settings.get(TRIED_SETTING) == fmt_date(on):
        return False
    work = plan(c, on, now)
    if not work.month_ends_missing():
        return False
    c.settings.set(TRIED_SETTING, fmt_date(on))
    _start(c, work, session, now)
    return True


def start_later(c, work: Plan, first: Report | None = None) -> bool:
    """After the first prices are saved: fetch the slow lists it left, on the background thread. False when none."""
    if work.later is None or running(c):
        return False
    waiting, work.later = work.later, None
    waiting.work.later = waiting
    _start(c, waiting.work, waiting.fast, None, first)
    return True


def _start(c, work: Plan, session, now, first: Report | None = None) -> None:
    global _job
    job = _Job(c, work, first=first)

    def run() -> None:
        try:
            job.found, job.failed = gather(work, session, now, budget=30.0, wait=False)
        except Exception:  # noqa: BLE001 - an unexpected answer leaves prices as they were
            job.failed = ["the price sources"]
        finally:
            job.done.set()

    _job = job
    threading.Thread(target=run, name="online-prices", daemon=True).start()


def running(c) -> bool:
    """Whether a background fetch for this profile is still asking the sources (pages show it in a corner)."""
    job = _job
    return job is not None and job.container is c and not job.done.is_set()


def apply_finished(c) -> dict | None:
    """Save a finished background fetch for this profile, on the caller's (the database's) thread, and say
    what it did (`Report.note`), once. None while it runs, or when there is nothing to tell."""
    global _job
    job = _job
    if job is None:
        return None
    # A caller for a newly opened profile proves the old container has been
    # closed. Drop its completed result without touching either connection.
    if job.container is not c:
        _job = None
        return None
    db = getattr(c, "db", None)
    if db is None:
        _job = None
        return None
    if db.has_table("journal_meta"):
        _job = None
        return None
    if not job.done.is_set():
        return None
    _job = None
    if job.container is not c or c.db.read_only:
        return None  # the profile it was for is closed, or reopened read-only
    report = save(c, job.work, job.found, job.failed)
    if job.first:
        report = report.after(job.first)
    if start_later(c, job.work, report):    # what came first is saved; it is told with the slow half, once
        return None
    return report.note()


# ------------------------------------------------------------------ Settings › Price files › Test price sources
def _first_batch(session) -> dict:
    found = yahoo.fetch_many(session, {key: symbol for symbol, key in catalogue_symbols()[:yahoo.BATCH]}, "1y", "1mo")
    if not found:
        raise SourceError("Yahoo has none of the list's history")
    return found


def probe(session=None) -> list[tuple[str, bool, str]]:
    """Ask each source once, as Update prices would, and say what came back: (source, works, what)."""
    session = session or Polite(min_interval=0.3, retries=1, timeout=10.0, user_agent=APP_AGENT)
    day = fmt_date(final_day("egx", wall_now(timezone.utc)))
    def count(n: int, one: str, many: str) -> str:
        return f"{n} {one if n == 1 else many}"
    checks = (
        ("TradingView", lambda: count(len(tradingview.fetch_whole(session, tradingview.BOARDS["egx"][0], day, PACKS["egx"].days).quotes), "Egyptian stock", "Egyptian stocks")),
        ("Yahoo Finance", lambda: count(len(_first_batch(session)), "investment's history", "investments' history")),
        (fra_funds.NAME, lambda: count(len(fra_funds.fetch(session).quotes), "Egyptian fund", "Egyptian funds")),
        (eima.NAME, lambda: count(len(eima.fetch_reports(session)), "weekly file", "weekly files")),
        ("Mubasher", lambda: count(len(mubasher.fetch(session).quotes), "Egyptian fund", "Egyptian funds")),
        ("Banque Misr", lambda: count(len(banque_misr.fetch(session, fmt_date(wall_now().date())).quotes),
                                                "exchange rate", "exchange rates")),
    )
    results = []
    for name, check in checks:
        try:
            results.append((name, True, check()))
        except SourceError as exc:
            results.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001 - an unexpected answer is a failing source, said plainly
            results.append((name, False, f"answered something Lightning cannot read ({exc.__class__.__name__})"))
    return results


def probe_summary(results) -> str:
    return " · ".join(f"{name}: {'works, ' + what if works else 'not working (' + what + ')'}"
                      for name, works, what in results)
