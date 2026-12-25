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

How: one request for a whole board's latest closes (EGX from TradingView, every Egyptian fund from
the regulator, EIMA and Mubasher),
so asking reveals nothing about what you hold; a Gulf or European holding asks its country's whole board, which
names the country only (owner 2026-11-04: each app fetches its own, nothing is republished); a month-end close comes from the instrument's history (Yahoo
for stocks, EIMA's weekly files and Mubasher for funds). Only closes that are final are kept: during trading hours today's moving
price is skipped. Prices are saved with source ONLINE, so a price you type for the same day wins. What the
sources cannot give is listed for Needs you, never guessed. The shared price files (the daily collector's
backup) stay one click away on Investment prices, and typing a price always works.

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
from dataclasses import dataclass, field
from datetime import date, datetime, time as clock, timedelta, timezone
from decimal import Decimal

from lightning.assets.catalog import fund_links, fund_sources
from lightning.core.dates import fmt_date, wall_now
from lightning.core.plural import counted
from lightning.fx import rate_for, save_rate
from lightning.market.http import APP_AGENT, Polite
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
    currency: str        # quoted against the pound: Yahoo's <CCY>EGP=X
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
    later: "Later | None" = None                              # funds waiting for a weekly file: fetch them behind the page

    def month_ends_missing(self) -> int:
        return sum(len(w.month_ends) for w in self.wants + self.unlinked) + sum(len(r.days) for r in self.rates)


@dataclass
class Later:
    work: Plan
    files: list[tuple[str, str]]     # the weekly files to read: (day, address)
    session: object                  # the one that asked for the list, so its pause before the next request holds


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
        if c.assets.get_class(asset.asset_class_id).code == "DEPOSIT.CD":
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
    """Fetch, touching no database: the closes found per asset id, and the sources that failed. Latest closes
    come from whole boards; history only for investments missing a month-end. Stops when `budget` runs out, but for a
    new weekly fund file, 30 seconds each: with `wait` False its funds are left in `work.later` for start_later()."""
    now = now or wall_now(timezone.utc)
    slow = session or Polite(min_interval=eima.INTERVAL, retries=1, timeout=20.0, user_agent=APP_AGENT)
    session = session or Polite(min_interval=0.3, retries=2, timeout=10.0, user_agent=APP_AGENT)
    deadline = time.monotonic() + budget
    found: dict[int, dict[str, Decimal]] = {}
    failed: list[str] = []
    files: list[tuple[str, str]] = []
    funds = [want for want in work.wants if want.listed]
    if work.later:
        files, slow, work.later = work.later.files, work.later.session, None
    elif funds:
        read = {day for days in work.weekly.values() for day in days}
        try:
            files = fund_prices.files_needed(eima.fetch_reports(slow), read, [d for w in funds for d in w.month_ends],
                                             NEAR_DAYS)[:fund_prices.FILES_PER_RUN]
        except SourceError:
            failed.append(eima.NAME)
        if files and not wait:
            work.later = Later(Plan(work.on, wants=funds, weekly=work.weekly), files, slow)
            work.wants = [want for want in work.wants if not want.listed]
            files, funds = [], []
    on = date.fromisoformat(work.on)

    def last_final(want: Want) -> date:  # a fund's NAV is published once, already final, on its own date
        if want.pack == "gold":  # gold trades round the clock: yesterday's close is the last final one
            return min(now.astimezone(timezone.utc).date() - timedelta(days=1), on)
        return on if want.pack == "eg-funds" else min(final_day(want.pack, now), on)

    def pick(want: Want, quotes, latest_known: bool) -> None:
        """The last close on or before each missing month-end (within NEAR_DAYS), and the latest if none yet."""
        picked: list[Quote] = []
        ordered = sorted((q for q in quotes if date.fromisoformat(q.date) <= last_final(want)), key=lambda q: q.date)
        for day in sorted(set(want.month_ends)):
            before = [q for q in ordered if q.date <= day]
            if before and (date.fromisoformat(day) - date.fromisoformat(before[-1].date)).days <= NEAR_DAYS:
                picked.append(before[-1])
        if ordered and not latest_known:
            picked.append(ordered[-1])
        keep(want, picked)

    def keep(want: Want, quotes) -> None:
        for quote in quotes:
            if date.fromisoformat(quote.date) <= last_final(want):
                found.setdefault(want.asset_id, {})[quote.date] = quote.close

    by_pack: dict[str, list[Want]] = {}
    for want in work.wants:
        by_pack.setdefault(want.pack, []).append(want)
    if by_pack.get("egx"):  # the whole EGX board, one request: only final closes (not during trading)
        final, utc_today = final_day("egx", now), now.astimezone(timezone.utc).date()
        if final == utc_today or utc_today.weekday() not in PACKS["egx"].days:
            try:
                board = tradingview.fetch(session, "egx", fmt_date(final))
                closes = {q.key: q for q in board.quotes}
                for want in by_pack["egx"]:
                    if want.key in closes:
                        keep(want, [closes[want.key]])
            except SourceError:
                failed.append("TradingView")
    for pack in ("gcc", "europe"):  # the whole board of each country held, after its market closes
        wants = by_pack.get(pack) or []
        final, utc_today = final_day(pack, now), now.astimezone(timezone.utc).date()
        if not wants or (final != utc_today and utc_today.weekday() in PACKS[pack].days):
            continue
        try:
            board = tradingview.fetch(session, pack, fmt_date(final), {w.key.partition(":")[0] for w in wants})
        except SourceError:
            if "TradingView" not in failed:
                failed.append("TradingView")
            continue
        listed = {}
        for instrument, quote in zip(board.instruments, board.quotes):
            listed.setdefault(instrument.key, (instrument, quote))
            listed[f"{instrument.key}@{instrument.mic}"] = (instrument, quote)
        for want in wants:
            instrument, quote = listed.get(f"{want.key}@{want.mic}") or listed.get(want.key) or (None, None)
            if instrument is None:
                continue
            if instrument.currency != want.currency:  # a mismatched quote is left for you, never converted
                if want.name not in work.other_currency:
                    work.other_currency.append(want.name)
                continue
            keep(want, [quote])
    if by_pack.get("eg-funds") or work.unlinked:  # every Egyptian fund's latest NAV, one request
        try:
            listing = mubasher.fetch(session)
            navs = {q.key: q for q in listing.quotes}
            by_pack.setdefault("eg-funds", []).extend(link_funds(work, listing.instruments))
            currencies = {i.key: i.currency for i in listing.instruments}
            for want in by_pack["eg-funds"]:
                if want.key in currencies and want.currency and currencies[want.key] != want.currency:
                    work.other_currency.append(want.name)
                    continue
                if want.key in navs:
                    keep(want, [navs[want.key]])
        except SourceError:
            failed.append("Mubasher")
    golds = by_pack.get("gold", [])
    if golds and time.monotonic() <= deadline:  # two series price every purity: gold in dollars, the dollar in pounds
        oldest = min([date.fromisoformat(d) for want in golds for d in want.month_ends] or [on])
        try:
            grams = per_gram(yahoo.fetch_history(session, "XAU/USD", _range(oldest, on)),
                             yahoo.fetch_history(session, "USD/EGP", _range(oldest, on)))
        except SourceError:
            failed.append("Yahoo Finance")
        else:
            for want in golds:
                pick(want, [Quote(want.key, q.date, (q.close * want.purity).quantize(Decimal("0.000001")), q.source)
                            for q in grams], False)
    for rate in work.rates:  # exchange rates: the closes that stand for each day lacking one, and the latest
        if time.monotonic() > deadline:
            break
        try:
            quotes = yahoo.fetch_history(session, f"{rate.currency}/{RATE_PIVOT}", _range(date.fromisoformat(min(rate.days)), on))
        except SourceError:
            if "Yahoo Finance" not in failed:
                failed.append("Yahoo Finance")
            continue
        final = min(now.astimezone(timezone.utc).date() - timedelta(days=1), on)  # a currency trades round the clock
        ordered = sorted((q for q in quotes if date.fromisoformat(q.date) <= final), key=lambda q: q.date)
        chosen: dict[str, Decimal] = {}
        for day in rate.days:
            before = [q for q in ordered if q.date <= day]
            if before and (date.fromisoformat(day) - date.fromisoformat(before[-1].date)).days <= NEAR_DAYS:
                chosen[before[-1].date] = before[-1].close
        if ordered:
            chosen[ordered[-1].date] = ordered[-1].close
        found.setdefault(f"fx:{rate.currency}", {}).update(chosen)
    for want in work.wants:  # history: month-ends still missing, and a latest close the board did not give
        latest_known = bool(found.get(want.asset_id))
        if want.pack == "gold" or not want.key or (not want.month_ends and latest_known) or time.monotonic() > deadline:
            continue
        if want.name in work.other_currency:  # its board quoted another currency: its history would too
            continue
        oldest = date.fromisoformat(min(want.month_ends)) if want.month_ends else on
        try:
            if want.pack == "eg-funds":
                quotes = mubasher.fetch_history(session, want.key, want.key.rsplit(":", 1)[1])
            else:
                quotes = yahoo.fetch_history(session, want.key, _range(oldest, on), mic=want.mic)
        except SourceError:
            name = "Mubasher" if want.pack == "eg-funds" else "Yahoo Finance"
            if name not in failed:
                failed.append(name)
            continue
        pick(want, quotes, latest_known)
    if funds:
        _gather_listed(work, funds, files, session, slow, found, failed)
    return found, failed


def _gather_listed(work: Plan, funds: list[Want], files, session, slow, found: dict, failed: list[str]) -> None:
    """The regulator's page and the weekly files, for the funds on the reviewed list (fund_prices.choose)."""
    regulator: dict[str, tuple[str, Decimal]] = {}
    try:
        regulator = fund_prices.regulator_prices(session)
    except SourceError:
        failed.append(fra_funds.NAME)
    weekly = {ticker: dict(days) for ticker, days in work.weekly.items()}
    for day, url in files:
        try:
            for ticker, close in fund_prices.read_file(slow, day, url).items():
                weekly.setdefault(ticker, {})[day] = close
                found.setdefault(fund_prices.FOUND + ticker, {})[day] = close
        except SourceError:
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
        for day, close in sorted(closes.items()):
            if (on - date.fromisoformat(day)).days > NEAR_DAYS and not any(
                    0 <= (date.fromisoformat(m) - date.fromisoformat(day)).days <= NEAR_DAYS for m in want.month_ends) and not (
                    want.pack == "eg-funds" and day == newest and (known is None or known[0] < day)):
                continue  # an old close that stands for no month-end we need (a fund's may be the newest there is)
            c.assets.set_price(want.asset_id, day, Decimal(close).quantize(Decimal("0.000001")), source=SOURCE)
            report.saved += 1
        if closes:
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


def start_later(c, work: Plan) -> bool:
    """After Update prices: read the weekly fund file its funds wait for on the same background thread. False when none."""
    if work.later is None or running(c):
        return False
    waiting, work.later = work.later, None
    waiting.work.later = waiting
    _start(c, waiting.work, None, None)
    return True


def _start(c, work: Plan, session, now) -> None:
    global _job
    job = _Job(c, work)

    def run() -> None:
        try:
            job.found, job.failed = gather(work, session, now, budget=30.0)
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
    return report.note()


# ------------------------------------------------------------------ Settings › Price files › Test price sources
def probe(session=None) -> list[tuple[str, bool, str]]:
    """Ask each source once, as Update prices would, and say what came back: (source, works, what)."""
    session = session or Polite(min_interval=0.3, retries=1, timeout=10.0, user_agent=APP_AGENT)
    day = fmt_date(final_day("egx", wall_now(timezone.utc)))
    def count(n: int, one: str, many: str) -> str:
        return f"{n} {one if n == 1 else many}"
    checks = (
        ("TradingView", lambda: count(len(tradingview.fetch(session, "egx", day).quotes), "Egyptian stock", "Egyptian stocks")),
        ("Yahoo Finance", lambda: count(len(yahoo.fetch_history(session, "EG:COMI", "1mo")), "day", "days")
         + " of CIB's history"),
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
