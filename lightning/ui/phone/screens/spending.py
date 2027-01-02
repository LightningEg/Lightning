"""Spending on the phone (3AN12): the lead (spent against the same days usually), the four biggest categories then
Other, then one row "More analysis" whose sheet loads the rest when it opens. The days and totals come from
``lightning.ui.spending_page``, the same start the PC page has."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from lightning.core.dates import fmt_date, month_of, parse_date, parse_month, today
from lightning.core.money import fmt
from lightning.reporting.period_compare import total as total_of
from lightning.reporting.spending import (against, average, beside, change, change_percent, months_spent, partial_months, rest_of,
                                          usual_for)
from lightning.reporting.spending_parts import split
from lightning.reporting.spending_weeks import average_day, first_day, week_start, weeks
from lightning.ui import river, spending_page, visuals


def _compare(label: str, now: Decimal, then: Decimal | None, first, last) -> dict:
    """One comparison row: the difference and its share, rose when spending rose, green when it fell; a part-month
    reads flat (same days, so far)."""
    if then is None:
        return {"label": label, "text": "nothing to compare yet", "tone": "flat"}
    diff = change(now, then)
    sign = "+" if diff > 0 else "−" if diff < 0 else ""
    # The share in brackets with its own sign: "+5 · 0%" read as a decimal point (phone audit, 2026-12-02).
    share = abs(change_percent(now, then)) if then else None
    pct = f" ({sign if round(share) else ''}{share:.0f}%)" if share is not None else ""
    return {"label": label, "text": f"{sign}{fmt(abs(diff), 0)}{pct}",
            "tone": "flat" if partial_months(first, last) else ("up" if diff > 0 else "down" if diff < 0 else "flat")}


PHONE_CATEGORIES = 4  # four biggest, then Other (guideline A16)


BILLS_SHOWN = 5
ONCE_SHOWN = 5      # five, then Other opens the rest (owner, 2026-12-24)
BIGGEST_USUAL = 3   # what could still be a one-off, in the same sheet


def box_rows(tiles: list[dict]) -> list[dict]:
    """Where it went's boxes in two rows, the two biggest over the rest: a box is as wide as its share of its row and a
    row as tall as its share of the money. The page widens a box to its longest word and the upper row keeps between half
    and 62% of the height, so a tiny category is never a sliver (owner, 2026-12-29)."""
    rows = [row for row in (tiles[:2], tiles[2:]) if row]
    whole = total_of(t["value"] for t in tiles)
    out = []
    for row in rows:
        part = total_of(t["value"] for t in row)
        out.append({"part": float(part / whole) if whole else 1.0,  # not money: a box's size
                    "tiles": [dict(t, wide=float(t["value"] / part) if part else 1.0) for t in row]})  # not money: a box's size
    if len(out) == 2:
        out[0]["part"] = min(max(out[0]["part"], 0.5), 0.62)
        out[1]["part"] = 1 - out[0]["part"]  # not money: a box's size
    return out


def limits(c, day) -> dict | None:
    """Left in limits: what is left of this month's plan, with the limits that need a look first: passed, then the
    fullest. Budget (/budget) has every one."""
    from lightning.ui.phone.screens import budget
    from lightning.workflows import everyday_budget as everyday
    plan = budget.build(c, day)
    if plan.state == "no_plan" or plan.left is None:
        return None
    every = [r for r in (*plan.attention, *plan.categories)]
    looked = [*sorted((r for r in every if r.left < 0), key=lambda r: r.left),
              *sorted((r for r in every if r.left >= 0 and r.spent > 0), key=lambda r: -r.share)]
    news = everyday.moved(c, day)
    return {"asks": [(name, share) for _, name, share in news.rises[:1]] if news else [], "left": plan.left, "rows": looked[:3], "more": len(every) - len(looked[:3]), "payday": plan.payday,  # not money: a count
            "pace": day.day / river.days_of(day) * 100}  # not money: today's place in the month


def month(request, c, boxed: bool = False) -> dict:
    """The month (V2): what came in, what was kept of it and where the rest went; what was invested, kept as cash and spent as
    one bar; day by day; who got it. Any period the page's control offers. ``boxed`` is the phone, where one month's days and
    names are already in Spending's swipe box: they are not drawn again (owner, 2026-12-28)."""
    from lightning.investments.report import income_split, investment_period
    f = spending_page.facts(c, request.query_params)
    selected, first, last, flow = f["selected"], f["first"], f["last"], f["flow"]
    analysis = visuals.expense_analysis(c, first, last)
    payees = c.reporting.spending_by_counterparty(first, last)
    added = investment_period(c.db, c.accounts, c.assets, c.reporting, fmt_date(first), fmt_date(last))["net_money"]
    parts = [{"name": r["name"], "value": r["value"], "kept": False} for r in analysis["rows"]]
    if flow.net > 0:
        parts.insert(0, {"name": "Kept", "value": flow.net, "kept": True})
    return dict(again=not (boxed and selected.key == "month"), period=selected.key, month=last.strftime("%Y-%m"), this_month=month_of(today()), date_from=fmt_date(first), date_to=fmt_date(last),
                flow=flow, split=income_split(flow, added), so_far=last >= today(),
                ways=river.flow(parts), calendar=visuals.day_calendars(c, first, last), payees=payees[:3], payee_count=len(payees), payees_rest=total_of(v for _, v in payees[3:]),
                more_query=urlencode(request.query_params), base=c.reporting.base_currency, error=f["error"], partial=bool(partial_months(first, last)))


def parts_of(c, first, last, part: str) -> dict | None:
    """Everyday money and bills apart (owner, 2026-12-28): which one is open, both figures and what each is read from.
    None when all of the period's spending is one kind, as nothing is hidden then."""
    parts = split(c.reporting, c.schedules.view().bill_payments())
    sums = {name: part.total(first, last) for name, part in parts.items()}
    if min(sums.values()) <= 0:
        return None
    shown = "bills" if part == "bills" else "everyday"
    return {"shown": shown, "everyday": sums["everyday"], "bills": sums["bills"], "of": parts[shown], "paid": parts["bills"]}


def every(request, c, by: str) -> dict:
    """Every category, or every payee, of the period: what "Other" and "22 more names" stand for, each one a tap from its
    own page (owner, 2026-12-24). Against the period before, over the same days. ``part`` in the address keeps the list to
    the everyday money or the bills it was opened from."""
    f = spending_page.facts(c, request.query_params)
    selected, first, last = f["selected"], f["first"], f["last"]
    before = (f["prior_from"], f["prior_to"]) if f["prior"] else None
    start = c.reporting.first_activity_date()
    if before and (start is None or start > fmt_date(before[1])):
        before = None   # nothing was recorded then: not a rise from zero
    part = request.query_params.get("part")
    parts = parts_of(c, first, last, part) if part else None
    source = parts["of"] if parts else c.reporting
    if by == "payee":
        listed = lambda a, b: [(name, name, value) for name, value in source.spending_by_counterparty(a, b)]  # noqa: E731
    else:
        listed = lambda a, b: [(g.code, g.label.split(" › ")[-1], g.value) for g in source.spending_by_category(a, b, depth=2)]  # noqa: E731
    rows = beside(listed(first, last), {key: value for key, _, value in listed(*before)} if before else None)
    one_month = selected.key == "month"
    month, dates = last.strftime("%Y-%m"), urlencode({"date_from": fmt_date(first), "date_to": fmt_date(last)})
    for r in rows:
        if by == "payee":
            r["href"], r["category_id"] = "/analysis/payee?" + urlencode({"name": r["key"]}), None
        else:
            r["category_id"] = c.categories.get_by_code(r["key"]).id
            r["href"] = f"/budget/category/{r['category_id']}/sheet?month={month}" if one_month else f"/transactions?category_id={r['category_id']}&{dates}"
    return dict(by=by, rows=rows, part=parts["shown"] if parts else "", spent=parts[parts["shown"]] if parts else f["flow"].spent, period=selected.key, month=month, this_month=month_of(today()),
                date_from=fmt_date(first), date_to=fmt_date(last), base=c.reporting.base_currency, error=f["error"],
                before=fmt_date(before[0])[:7] if before and one_month else "", compared=bool(before),
                same_days=before[1].day if before and one_month and partial_months(first, last) else 0)


def days_card(c, first, last, code_filter: str, source, calendar: dict) -> dict:
    """Days four ways (owner, 2026-12-29): the usual spending or all of it, by day or by week. All four are drawn at once
    and phone-charts.js shows one. A one-off is marked on its day in both, and one row opens this month's list."""
    paid = c.schedules.view().bill_payments()
    since = c.reporting.first_activity_date()
    since = parse_date(since) if since else None
    reads_from, reads_to = first_day(first), min(week_start(last) + timedelta(days=6), today())  # not money: dates
    until = max(last, reads_to)
    usual = c.one_offs.usual(source, reads_from, until, paid)
    shown, week = weeks(source.flows_by_date(reads_from, reads_to, "day", code_filter),
                        usual.flows_by_date(reads_from, reads_to, "day", code_filter), first, last, today(), since)
    begins = max(first, since) if since else first
    counted = {(line["transaction_id"], line["category_id"]) for line in source.spending_lines(first, last)
               if not code_filter or c.categories.get(line["category_id"]).code.startswith(code_filter)}
    once = [p for p in c.one_offs.purchases(reads_from, until, paid) if p.one_off and (p.transaction_id, p.category_id) in counted]
    of_usual = visuals.day_calendars(c, first, last, code_filter, reporting=usual)
    marked = {p.date for p in once}
    for cal in (calendar, of_usual):
        for day in (d for m in cal["months"] for w in m["weeks"] for d in w if d):
            day["once"] = day["date"] in marked
    return {"calendar": calendar, "usual": of_usual, "weeks": shown, "usual_week": week,
            "usual_day": average_day(usual.flows_by_date(first, last, "day", code_filter), begins, last),
            "most_week": max(shown, key=lambda w: w.spent),
            "top": {"usual": max(week or 0, *(w.usual for w in shown)), "all": max(week or 0, *(w.spent for w in shown))},
            "once": total_of(p.amount for p in once), "once_href": f"/spending/one-offs?month={last:%Y-%m}"}


def one_offs(c, month: str) -> dict:
    """This month's one-offs and its biggest usual purchases, each one tap from the other list."""
    first, last = parse_month(month)
    every = c.one_offs.purchases(first, min(last, today()), c.schedules.view().bill_payments())
    rows = {True: [], False: []}
    for p in every:
        rows[p.one_off].append({"transaction_id": p.transaction_id, "name": p.name, "date": p.date, "amount": p.amount,
                                "category": c.categories.get(p.category_id).name})
    once = rows[True]
    return {"month": month, "once": once[:ONCE_SHOWN], "once_rest": once[ONCE_SHOWN:], "usual": rows[False][:BIGGEST_USUAL],
            "total": total_of(p["amount"] for p in once)}


def swipe_box(c, first, last, code_filter: str, versus: bool, source) -> dict | None:
    """The charts that share Where it went's sheet on the phone (guideline C07.4, owner 2026-12-24): against last month,
    day by day, who got it and month by month, each only when it has something to say. A category's own page has no Who:
    a payee's figure there would be all they got, not the category's part of it. ``source`` is the spending they read: everyday money, or all of it."""
    calendar = visuals.day_calendars(c, first, last, code_filter, reporting=source)
    payees = [] if code_filter else source.spending_by_counterparty(first, last)
    months = months_spent(source, last.strftime("%Y-%m"), code_filter)
    cards = [("where-heading", "Where", "p"), *([("against-heading", "Pace", "p")] if versus else []),
             *([("days-heading", "Days", "p")] if calendar["spend_days"] else []), *([("who-heading", "Who", "p")] if payees else []),
             *([("months-heading", "Months", "p")] if months else [])]
    if len(cards) < 2:
        return None
    return {"cards": cards, "calendar": calendar,
            "days": days_card(c, first, last, code_filter, source, calendar) if calendar["spend_days"] else None, "payees": payees[:PHONE_CATEGORIES], "payee_count": len(payees),
            "payees_rest": total_of(v for _, v in payees[PHONE_CATEGORIES:]), "months": months}


def _bills(paid: list[tuple]) -> dict:
    """The five biggest bills, then how many are left and what they add up to."""
    return {"rows": paid[:BILLS_SHOWN], "count": len(paid), "rest": total_of(value for _, value in paid[BILLS_SHOWN:])}


def build(request, c, boxed: bool = False) -> dict:
    """Spending on the phone (3AN12): the lead (spent against the same days usually), the four biggest categories then
    Other as rows, then one row "More analysis" whose sheet loads the heat map, the money-flow diagrams, the small
    multiples and the month grid when it opens. A month with nothing spent yet offers last month (3AN9). ``boxed`` is the
    phone: a month's charts share one swipe box; the PC has room for them as sheets. Bills are kept apart, so rent does not
    hide everything else (owner, 2026-12-28): the charts read everyday money; one tap lists the bills on the phone, and the
    PC shows them as a sheet beside the charts."""
    f = spending_page.facts(c, request.query_params)
    selected, first, last, total, prior_total = f["selected"], f["first"], f["last"], f["spending_total"], f["prior_spending"]
    prior_label, category_filter, category_code = f["prior_label"], f["category_filter"], f["category_code"]
    part = request.query_params.get("part", "") if boxed else "everyday"  # the PC shows both at once
    if not category_filter:  # one read of the year before, which the page then compares month by month
        year_before = date(max(first.year - 1, 1), first.month, 1)  # not money: dates
        c.reporting.spending_lines(year_before, max(last, parse_month(month_of(last))[1]))
    parts = parts_of(c, first, last, part) if not category_filter else None
    source = parts["of"] if parts else c.reporting
    analysis = visuals.expense_analysis(c, first, last, category_code, reporting=source)
    months, usual = analysis["months_in"], analysis.get("usual_out")
    partial = partial_months(first, last)
    compare = [_compare("Against the same days in earlier months" if partial else
                        f"Against your usual {'month' if months == 1 else 'months'}",
                        total, usual_for(usual, months) if usual is not None else None, first, last),
               _compare(f"Against {prior_label}" if prior_label else "Against the period before", total, prior_total,
                        first, last)]
    if parts or compare[0]["text"] == compare[1]["text"]:  # IV-11R (r50 F8): the usual month is last month; say it once, by name; a part's usual is not the total's
        compare = compare[1:]
    query = (f"category_id={category_filter}&" if category_filter else "") + f"date_from={fmt_date(first)}&date_to={fmt_date(last)}"
    named = [r for r in analysis["rows"] if not r.get("others")]
    rest = named[PHONE_CATEGORIES:] + [r for r in analysis["rows"] if r.get("others")]  # not money: rows
    rest_value, rest_share = rest_of(rest)
    other = ({"name": "Other", "value": rest_value, "share": rest_share,
              "href": f"/transactions?{query}" if category_filter else "/birdview/expenses/categories?" + urlencode(
                  ({k: v for k, v in request.query_params.items() if v and k in ("period", "month", "date_from", "date_to")}
                   or {"period": "month", "month": last.strftime("%Y-%m")}) | ({"part": "everyday"} if parts else {}))} if rest else None)
    earlier = None
    if total == 0 and selected.key == "month" and not category_filter:
        start = (first - timedelta(days=1)).replace(day=1)  # not money
        spent = c.reporting.cash_flow(start, first - timedelta(days=1)).spent  # not money: the dates
        if spent > 0:
            earlier = {"month": month_of(start), "value": spent,
                       "href": f"/birdview/expenses?period=month&month={month_of(start)}"}
    this = month_of(today())
    one_month = selected.key == "month"
    usual = request.query_params.get("against") == "usual"
    versus = against(source, first, last, usual, category_code, top=2 if boxed else 3) if one_month and total else None
    said = against(c.reporting, first, last, usual) if parts and versus else versus  # the line under Spent is about all of it
    lines = river.series({"now": versus["now"], "then": versus["then"]}) if versus else None
    # What a finger on the line reads: each day so far, spent by then and what the other month had spent by then.
    reads = [{"x": x, "y": y, "date": f"{last:%Y-%m}-{day:02d}", "now": now, "then": then} for day, ((x, y), now, then)
             in enumerate(zip(lines["now"]["points"], versus["now"], versus["then"]), 1)] if lines and lines["now"] else []
    tiles = [{"name": r["name"], "value": r["value"], "share": r["share"], "href": r["href"],
              "category_id": c.categories.get_by_code(r["code"]).id} for r in named[:PHONE_CATEGORIES]]
    if other:
        tiles.append(dict(other, category_id=None))
    for r in versus["changes"] if versus else ():
        r["category_id"] = c.categories.get_by_code(r["code"]).id
    rows = named[:PHONE_CATEGORIES]
    current = one_month and last.strftime("%Y-%m") == this and not category_filter
    left = limits(c, today()) if current else None
    from lightning.workflows.everyday_budget import ready_card
    return dict(limits=left, ready=ready_card(c, today()) if current and left is None else None,
                  boxes=box_rows(tiles), versus=versus, said=said, usual=usual, halves=parts,
                  bills=_bills(parts["paid"].spending_by_counterparty(first, last)) if parts and (not boxed or parts["shown"] == "bills") else None,
                  lines=lines, reads=reads,
                  box=swipe_box(c, first, last, category_code, bool(versus and lines), source) if boxed and one_month and tiles else None,
                  period=selected.key, month=last.strftime("%Y-%m"),
                  this_month=this, date_from=fmt_date(first), date_to=fmt_date(last),
                  custom_from=request.query_params.get("date_from", ""), custom_to=request.query_params.get("date_to", ""),
                  category_filter=category_filter, category_name=f["category_name"], error=f["error"], base=c.reporting.base_currency,
                  total=total, partial=bool(partial), compare=compare, rows=rows, other=other, earlier=earlier,
                  more_query=urlencode(request.query_params), lead_href=f"/transactions?{query}")


def more(request, c) -> dict:
    """The "More analysis" sheet: what the first page leaves out, drawn when the sheet opens (3AN12)."""
    selected = spending_page.period_of(c, request.query_params)
    first, last = selected.start, selected.end
    category_filter = str(request.query_params.get("category_id", ""))
    category_code = c.categories.get(int(category_filter)).code if category_filter.isdigit() else ""
    analysis = visuals.expense_analysis(c, first, last, category_code)
    largest = c.reporting.largest_payments(first, last, 3)
    for row in largest:
        row["category"] = c.categories.get(row["category_id"]).name if row["category_id"] else ""
    payments = [r["value"] for r in c.reporting.largest_payments(first, last, 10 ** 6)] if not category_code else []
    flows = visuals.cash_flow_charts(c, first, last, selected.key == "month", today()) if not category_filter else {}
    return dict(**flows, analysis=analysis, largest=largest,
                  average=average(payments), payment_count=len(payments),
                  calendar=visuals.day_calendars(c, first, last, category_code), date_from=fmt_date(first),
                  date_to=fmt_date(last), base=c.reporting.base_currency, category_filter=category_filter)
