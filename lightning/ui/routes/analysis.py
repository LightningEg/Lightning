"""PC analysis pages (owner, 2026-10-28): Compare periods (P2), Item analysis (P10), Reports (P11).

They read the same spending lines as the Spending tab (``reporting.spending_lines``), so a category or
payee here always adds up to the figure shown there. Nothing on these pages writes."""
from __future__ import annotations

import calendar
import csv
import re
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, Response

from lightning.core.dates import add_months, fmt_date, parse_date, parse_month, month_of, today
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, fmt
from lightning.core.figures import FIGURES
from lightning.reporting.period_compare import CompareTotals, biggest_changes, compare_rows, item_trend, short_trend

from .. import kpis, visuals
from ..web import container, redirect, render, settled_save

router = APIRouter()

TREND_MONTHS = 12
TOP_SHOWN = 10
PHONE_SHOWN = 5  # five, then Other opens the rest (owner, 2026-12-24)


# ---- periods ---------------------------------------------------------------------------------------------

def _month_bounds(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])


def preset_periods(kind: str, now: date | None = None) -> tuple[tuple[date, date], tuple[date, date]]:
    """This period (to date) against the same days of the one before: month, quarter or year."""
    now = now or parse_date(today())
    if kind == "quarter":
        first = date(now.year, (now.month - 1) // 3 * 3 + 1, 1)  # not money
        back = add_months(first, -3)
        span = (now - first).days  # not money
        return (first, now), (back, min(back + timedelta(days=span), first - timedelta(days=1)))  # not money
    if kind == "year":
        first = date(now.year, 1, 1)
        back = date(now.year - 1, 1, 1)  # not money
        return (first, now), (back, add_months(now, -12))
    first, _ = _month_bounds(now)
    back = add_months(first, -1)
    return (first, now), (back, min(add_months(now, -1), first - timedelta(days=1)))  # not money


def _periods(request: Request, c=None) -> tuple[str, tuple[date, date], tuple[date, date], str]:
    """The two periods to compare and the month the period control shows (IV-11AJ2). Month · Quarter · Year compare the
    chosen month's month, quarter or year to date with the same days before; the control's Custom range compares the
    range with the same number of days just before it. The four dates of older links still work."""
    qp = request.query_params
    kind = str(qp.get("preset", "") or "month")
    kind = kind if kind in ("month", "quarter", "year") else "month"
    this_month = month_of(today())
    month = str(qp.get("month", "") or this_month)
    try:
        _, month_end = parse_month(month)
    except LightningError:
        month = this_month
        _, month_end = parse_month(month)
    now = parse_date(today())
    a, b = preset_periods(kind, min(month_end, now))
    try:
        if qp.get("a_from") and qp.get("a_to") and qp.get("b_from") and qp.get("b_to"):
            a = (parse_date(qp["a_from"]), parse_date(qp["a_to"]))
            b = (parse_date(qp["b_from"]), parse_date(qp["b_to"]))
            kind = "custom"
        elif qp.get("period") == "ytd":
            kind, month = "year", this_month
            a, b = preset_periods("year", now)
        elif qp.get("period") == "custom" and qp.get("date_from") and qp.get("date_to") and c is not None:
            from lightning.ui import spending_page
            chosen = spending_page.period_of(c, qp)
            start, end = parse_date(fmt_date(chosen.start)), parse_date(fmt_date(chosen.end))
            span = (end - start).days  # not money
            a, b, kind = (start, end), (start - timedelta(days=span + 1), start - timedelta(days=1)), "custom"  # not money
    except (LightningError, ValueError):
        pass
    a = (min(a), max(a))
    b = (min(b), max(b))
    return kind, a, b, month


# ---- figures ---------------------------------------------------------------------------------------------

def _lines(c, start: date, end: date) -> list[dict]:
    return c.reporting.spending_lines(fmt_date(start), fmt_date(end))


def _payee(row) -> str:
    return (row.get("counterparty") or row.get("description") or "No payee").strip()


def compare(c, a: tuple[date, date], b: tuple[date, date], by: str = "category") -> list[dict]:
    """One row per category (top two levels) or payee: this period, the other, and the difference."""
    def key_of(row):
        if by == "payee":
            name = _payee(row)
            return name, name, None
        cat = c.categories.get(row["category_id"])
        code = ".".join(cat.code.split(".")[:3])
        top = c.categories.get_by_code(code) or cat
        return top.code, top.name, top.id  # its own name: never "L1 › L2" (A16)

    return compare_rows((which, *key_of(line), line["value"])
                        for which, (start, end) in (("a", a), ("b", b)) for line in _lines(c, start, end))


def item_lines(c, kind: str, item, start: date, end: date) -> list[dict]:
    lines = _lines(c, start, end)
    if kind == "category":
        prefix = item.code
        return [r for r in lines if (code := c.categories.get(r["category_id"]).code) == prefix
                or code.startswith(prefix + ".")]
    if kind == "account":
        return [r for r in lines if r["account_id"] == item.id]
    return [r for r in lines if _payee(r).casefold() == str(item).casefold()]


def analyse(c, kind: str, item, now: date | None = None) -> dict:
    """Trend over the last twelve months, total, monthly average, this month against last, top payments."""
    now = now or parse_date(today())
    first = add_months(now.replace(day=1), -(TREND_MONTHS - 1))  # not money
    lines = item_lines(c, kind, item, first, now)
    keys = []
    cursor = first
    while cursor <= now:
        keys.append(cursor.strftime("%Y-%m"))
        cursor = add_months(cursor, 1)
    this_key, last_key = now.strftime("%Y-%m"), add_months(now.replace(day=1), -1).strftime("%Y-%m")
    # on a payee's own page the name says nothing, so each payment says what it was for
    name = (lambda row: c.categories.get(row["category_id"]).name) if kind == "payee" else _payee
    data = item_trend(keys, lines, name, this_key, last_key, TOP_SHOWN,
                      since=(c.reporting.first_date() or "")[:7])
    top = data.pop("top")
    data.update(short_trend(data, top, PHONE_SHOWN))
    return {**data, "date_from": fmt_date(first), "date_to": fmt_date(now), "top": top}


NUMBER = re.compile(r"-?\d+(\.\d+)?")


def _csv(filename: str, headings: tuple, rows: list[tuple]) -> Response:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headings)
    for row in rows:
        # a name that starts like a formula is written as text; a number such as -200.00 stays a number
        writer.writerow(["'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                         and not NUMBER.fullmatch(v.strip()) else v for v in row])
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


# ---- pages -----------------------------------------------------------------------------------------------

@router.get("/spending/compare")
async def compare_page(request: Request):
    c = container(request)
    kind, a, b, month = _periods(request, c)
    by = "payee" if request.query_params.get("by") == "payee" else "category"
    rows = compare(c, a, b, by)
    totals = CompareTotals.of(rows)
    total_a, total_b = totals.total_a, totals.total_b
    if request.query_params.get("format") == "csv":
        return _csv(f"lightning-compare-{fmt_date(a[0])}-{fmt_date(b[0])}.csv",
                    ("item", f"{fmt_date(a[0])} to {fmt_date(a[1])}", f"{fmt_date(b[0])} to {fmt_date(b[1])}", "difference"),
                    [(r["name"], str(r["a"]), str(r["b"]), str(r["diff"])) for r in rows])
    keep = {"a_from": fmt_date(a[0]), "a_to": fmt_date(a[1]), "b_from": fmt_date(b[0]), "b_to": fmt_date(b[1]), "by": by}
    # IV-11AJ2: the period control's state, and the query the Month · Quarter · Year and By choices keep
    period = "custom" if kind == "custom" else "ytd" if request.query_params.get("period") == "ytd" else "month"
    choice = {"preset": kind if kind != "custom" else "month", "by": by, "month": month}
    diff, against = totals.diff, {"sa": fmt_date(b[0]), "sb": fmt_date(b[1])}
    # the page's answer in words, under its title (A05)
    status = (f"Money out is the same as {against['sa']} to {against['sb']}." if diff == ZERO else
              f"Money out is {fmt(abs(diff), 0)} {'lower' if diff < 0 else 'higher'} than {against['sa']} to {against['sb']}.")
    movers = sorted(rows, key=lambda r: -abs(r["diff"]))[:8]
    top = max((abs(r["diff"]) for r in movers), default=ZERO) or Decimal(1)
    moved = {"rows": [{"label": r["name"], "value": r["diff"], "width": float(abs(r["diff"]) / top * 48), "group": "money"}  # not money
                      for r in movers if r["diff"]]}
    every = request.query_params.get("all") == "1"  # the phone: five, then the rest behind one row
    shown, others, others_total = biggest_changes(rows, len(rows) if every else PHONE_SHOWN)
    lead = kpis.card("Money out", total_a.quantize(Decimal(1)),
                     kpis.compare(f"against {fmt_date(b[0])} to {fmt_date(b[1])}",
                                  ("+" if diff > 0 else "−" if diff < 0 else "") + fmt(abs(diff), 0),  # not money
                                  "bad" if diff > 0 else "good" if diff < 0 else "plain"), tone="out")
    return render(request, "analysis/compare.html", work_claims=c.reimbursements.work_period(*a), lead=lead, moved=moved, shown=shown, others=others, others_total=others_total, rows=rows, kind=kind, by=by, a=a, b=b, status=status,
                  total_a=total_a, total_b=total_b, total_diff=diff,
                  keep_qs=urlencode(keep), base=c.base_currency, fmt_date=fmt_date, month=month,
                  this_month=month_of(today()), period=period, date_from=fmt_date(a[0]), date_to=fmt_date(a[1]),
                  choice=choice, urlencode=urlencode)


def _item(c, kind: str, request: Request, item_id: int | None):
    if kind == "category":
        return c.categories.get(item_id), c.categories.display_name(item_id)
    if kind == "account":
        account = c.accounts.get(item_id)
        return account, account.name
    name = str(request.query_params.get("name", "")).strip()
    if not name:
        raise HTTPException(404)
    if name.casefold() == "no counterparty":  # keep links from before the label changed
        name = "No payee"
    return name, name


@router.get("/analysis/{kind}/{item_id:int}")
@router.get("/analysis/{kind}")
async def item_page(request: Request, kind: str, item_id: int | None = None):
    c = container(request)
    if kind not in ("category", "account", "payee") or (kind != "payee" and item_id is None):
        raise HTTPException(404)
    try:
        item, name = _item(c, kind, request, item_id)
    except LightningError:
        raise HTTPException(404)
    if item is None:
        raise HTTPException(404)
    data = analyse(c, kind, item)
    if request.query_params.get("format") == "csv":
        return _csv("lightning-item.csv", ("month", "spent"), [(t["month"], str(t["value"])) for t in data["trend"]])
    search = name if kind != "account" else ""
    edit_href = (f"/accounts/{item.id}?" if kind == "account" else "/transactions?") + urlencode(  # not money
        {k: v for k, v in (("q", search), ("date_from", data["date_from"]), ("date_to", data["date_to"])) if v})
    rule_href = "/rules/new?" + urlencode({"counterparty": name} if kind == "payee" else
                                          {"category_id": item.id} if kind == "category" else {"account_id": item.id})
    return render(request, "analysis/item.html", kind=kind, item_name=name, data=data, edit_href=edit_href,
                  rule_href=rule_href, base=c.base_currency,
                  csv_href=str(request.url.include_query_params(format="csv")))


@router.get("/reports")
async def reports_page(request: Request):
    c = container(request)
    presets = []
    first = c.reporting.first_activity_date()
    month_start = preset_periods("month")[0][0]
    for kind, label in (("month", "This month against last month"), ("quarter", "This quarter against last quarter"),
                        ("year", "This year against last year")):
        a, b = preset_periods(kind)
        if kind == "quarter" and a[0] == month_start:
            continue  # IV-12AA4: a quarter's first month is This month again, the same figure twice
        rows = compare(c, a, b)
        totals = CompareTotals.of(rows)
        total_a, total_b = totals.total_a, totals.total_b
        # IV-12AA4: nothing recorded by the end of the earlier period is not a rise from zero
        empty = first is None or str(first) > fmt_date(b[1])
        earlier = (str(b[0].year) if kind == "year" else b[0].strftime("%B %Y") if kind == "month" else "last quarter")
        presets.append({"kind": kind, "label": label, "a": a, "b": b, "total_a": total_a, "total_b": total_b,
                        "diff": totals.diff, "mover": rows[0] if rows else None, "empty": empty,
                        "earlier": earlier})
    try:
        views = c.saved_views.list(None)
    except (LightningError, TypeError, AttributeError):
        views = []
    # Each comparison is a KPI card (A08): money out now, against the period before, in whole currency.
    cards = [kpis.card(p["label"], p["total_a"].quantize(Decimal(1)),
                       kpis.compare(f"No {p['earlier']} to compare with.") if p["empty"] else
                       kpis.compare(f"against {fmt(p['total_b'], 0)} before" + (f" · biggest change {p['mover']['name']}" if p["mover"] else ""),
                                    ("+" if p["diff"] > 0 else "−" if p["diff"] < 0 else "") + fmt(abs(p["diff"]), 0),  # not money
                                    "bad" if p["diff"] > 0 else "good" if p["diff"] < 0 else "plain"),
                       tone="out", visual=kpis.meter(p["total_a"], p["total_b"]) if p["total_b"] else None,
                       href=f"/spending/compare?preset={p['kind']}") for p in presets]
    # IV-11AJ2: Age of money moved here from the calendar; on the PC it leads the row of cards.
    age = c.reporting.cash_age(today())
    age_card = kpis.card(FIGURES["age_of_money"].label, None if age.days is None else age.days.quantize(Decimal(1)),
                         kpis.compare("Unavailable until the sampled spending has known cash dates." if age.days is None else
                                      f"over your last {age.payments} payments" +
                                      (f" · {fmt(age.previous_days, 0)} days before" if age.previous_days is not None else "")),
                         tone="hold", kind="days", href="")
    return render(request, "analysis/reports.html", presets=presets, cards=[age_card, *cards], views=views,
                  base=c.base_currency, fmt_date=fmt_date, age=age)


@router.post("/spending/one-off")
async def say_one_off(request: Request):
    """One purchase is a one-off, or it is usual after all; Spending's Days follows (owner, 2026-12-29)."""
    c, form = container(request), await request.form()
    month = str(form.get("month", ""))
    back = "/birdview/expenses?" + urlencode({"period": "month", "month": month if re.fullmatch(r"\d{4}-\d{2}", month) else month_of(today())})
    try:
        with settled_save(request, c):
            c.one_offs.set_purchase(int(str(form.get("transaction_id", ""))), form.get("one_off") == "1")
    except (ValueError, LightningError) as exc:
        return redirect(back, exc.message if isinstance(exc, LightningError) else "Choose a valid transaction.")
    return redirect(back)


@router.get("/spending/calendar")
async def spending_calendar_page(request: Request):
    """The Calendar tab (IV-11AJ2): the month from the period control, a heat grid of its days, and the chosen day's
    payments. A month in the past opens on its first day with spending; this month opens on today."""
    from lightning.core.dates import WEEK_STARTS
    from lightning.ui.date_text import day_text
    from .. import status as page_status
    from ..web import saved_locale
    c = container(request)
    this_month = month_of(today())
    month = request.query_params.get('month', this_month)
    try:
        first, last = parse_month(month)
    except LightningError:
        month = this_month
        first, last = parse_month(month)
    rows = c.reporting.spending_calendar(first, last)
    by_date = {row["date"]: row for row in rows}
    empty = lambda d: {"date": str(d), "amount": ZERO, "transactions": 0}  # noqa: E731
    weeks = [[None if d.month != first.month else by_date.get(str(d), empty(d)) for d in week]
             for week in calendar.Calendar(WEEK_STARTS).monthdatescalendar(first.year, first.month)]
    tiles = [[None if d.month != first.month else {**by_date.get(str(d), empty(d)), "weekday": d.strftime("%a"), "n": d.day}
              for d in week]
             for week in calendar.Calendar(WEEK_STARTS).monthdatescalendar(first.year, first.month)]
    steps = dict(zip([row["date"] for row in rows], visuals.heat_steps([row["amount"] for row in rows])))
    now = today()
    upto = last if month != this_month else parse_date(now)
    spent = [row for row in rows if row["amount"] > ZERO and row["date"] <= str(upto)]
    biggest = max(spent, key=lambda row: row["amount"]) if spent else None
    day = request.query_params.get("day", "")
    if not (day[:7] == month and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)):
        day = str(now) if month == this_month else (spent[0]["date"] if spent else str(first))
    payments, day_total = c.reporting.day_payments(day)
    for row in payments:
        row["category"] = c.categories.get(row["category_id"]).name if row["category_id"] else ""
        row["account"] = c.accounts.get(row["account_id"]).name if row.get("account_id") else ""
    locale = saved_locale(request)
    days = (upto - first).days + 1  # not money: days in the month so far
    status = page_status.spending_calendar(len(spent), days, biggest["amount"] if biggest else ZERO,
                                           day_text(biggest["date"], locale) if biggest else "")
    return render(request, "analysis/calendar.html", month=month, this_month=this_month, period="month",
                  date_from=fmt_date(first), date_to=fmt_date(last), weeks=weeks, tiles=tiles, weekdays=[d.strftime("%a") for d in calendar.Calendar(WEEK_STARTS).monthdatescalendar(first.year, first.month)[0]], steps=steps, days=rows,
                  day=day, payments=payments, day_total=day_total, status=status,
                  today=str(now), base=c.base_currency)
