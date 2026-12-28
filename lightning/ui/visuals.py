"""Chart data for pages: read figures from services, then shape them with lightning.ui.charts.

No financial calculation happens here: every value is a figure a service computed.
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from lightning.core.figures import label
from lightning.core.dates import WEEK_STARTS, fmt_date, month_of, months_back, parse_date, parse_month
from lightning.core.money import ZERO, fmt, quantize, round_to_total

from lightning.planning.domain import PlanKind
from lightning.investments import journey
from lightning.reporting.spending import spending_profile

from . import charts, river


def spending_trend(c, end: date, category_code: str = "", count: int = 6) -> dict:
    """Spent per month, with the month's plan as a dashed line when one exists."""
    keys = months_back(end, count, c.reporting.first_activity_date())
    if not keys:
        return charts.trend([], [])
    if category_code:
        values = []
        depth = c.categories.get_by_code(category_code).depth
        for key in keys:
            first, last = parse_month(key)
            last = min(last, end)
            values.append(sum((g.value for g in c.reporting.spending_by_category(first, last, depth=depth)
                               if g.code == category_code), ZERO))
    else:
        rows = {r["month"]: r for r in c.reporting.monthly_flow_between(parse_month(keys[0])[0], end)}
        values = [rows.get(k, {}).get("spent", ZERO) for k in keys]
    plan, over = None, None
    if not category_code:
        # Each month is over (or not) against its own plan; the dashed line is the latest month's.
        plans = [c.budgets.month_view(k, schedule=c.schedules.view()).available if c.budgets.has_plan(k, schedule=c.schedules.view()) else None for k in keys]
        over = [p is not None and v > p for p, v in zip(plans, values)]
        plan = plans[-1] or None
    return charts.trend(keys, [{"name": "Spent", "tone": "hold", "values": values, "area": True, "over": over}],
                        plan=plan)


def _leaf(name: str) -> str:
    return name.split(" › ")[-1]


def cash_flow_columns(c, first: date, last: date, cash_flow) -> dict:
    """Money in, less money out by top-level category (Personal, Work, ...), down to net flow."""
    groups = [g for g in c.reporting.spending_by_category(first, last, depth=1, posted=True) if g.value]
    steps = [(_leaf(g.label), -g.value) for g in groups]
    rest = cash_flow.outflows - sum((g.value for g in groups), ZERO)
    if rest:  # anything the category tree does not carry, so the path still ends at net flow
        steps.append(("Other money out", -rest))
    return charts.column_waterfall(("Money in", cash_flow.inflows), steps, ("Net flow", cash_flow.net))


def money_out_groups(c, first: date, last: date) -> list[dict]:
    """Money out by top-level category, each linking to its transactions (the Cash flow list)."""
    rows = []
    for g in c.reporting.spending_by_category(first, last, depth=1, posted=True):
        category = c.categories.get_by_code(g.code)
        query = urlencode({"category_id": category.id, "date_from": fmt_date(first), "date_to": fmt_date(last)})
        rows.append({"label": _leaf(g.label), "value": g.value, "href": f"/transactions?{query}"})
    return rows


def money_in_groups(c, first: date, last: date) -> list[dict]:
    """Money in by income category, largest first, each linking to its transactions."""
    rows = []
    for g in c.reporting.money_in_by_category(first, last):
        category = c.categories.get_by_code(g.code)
        query = urlencode({"category_id": category.id, "date_from": fmt_date(first), "date_to": fmt_date(last)})
        rows.append({"label": _leaf(g.label), "value": g.value, "href": f"/transactions?{query}"})
    return rows


def money_sankey(c, first: date, last: date, cash_flow, sources_shown: int = 3, targets_shown: int = 4,
                 money_added: Decimal = ZERO, xs: tuple[float, float, float] = (22.0, 49.0, 76.0)) -> dict:
    """Where money in went: income by category into money in, and money in out to spending
    categories and what you kept. When money out is larger, the gap comes from what you had.
    What you kept splits into the part you invested (blue) and the rest
    (feedback ticket 82); money added beyond what you kept came from earlier savings, so it is not shown."""
    incomes = money_in_groups(c, first, last)
    sources = [{**r, "tone": "in"} for r in incomes[:sources_shown]]
    rest_in = cash_flow.inflows - sum((r["value"] for r in sources), ZERO)
    if rest_in > 0:
        sources.append({"label": "Other income", "value": rest_in, "tone": "in"})
    if cash_flow.net < 0:
        sources.append({"label": "From what you had", "value": -cash_flow.net, "tone": "over"})
    spending, refunded = [], ZERO
    for g in c.reporting.spending_by_category(first, last, depth=2, posted=True):
        if g.value < 0:
            refunded -= g.value  # a category whose refunds outweigh its spending: money that came back
            continue
        if g.value == 0:
            continue
        category = c.categories.get_by_code(g.code)
        query = urlencode({"category_id": category.id, "date_from": fmt_date(first), "date_to": fmt_date(last)})
        spending.append({"label": _leaf(g.label), "value": g.value, "tone": "spend", "href": f"/transactions?{query}"})
    if refunded > 0:
        # Money out already takes these refunds off; show them coming back in, so both sides of the
        # chart add up to the same total (audit 2026-10-05 #12).
        sources.append({"label": "Refunds", "value": refunded, "tone": "in"})
    targets = spending[:targets_shown]
    rest_out = cash_flow.outflows + refunded - sum((t["value"] for t in targets), ZERO)
    if rest_out > 0:
        targets.append({"label": "Other", "value": rest_out, "tone": "spend"})
    invested, kept = cash_flow.invested_from_net(money_added), cash_flow.kept_as_cash(money_added)
    if invested > 0:
        targets.append({"label": "Invested", "value": invested, "tone": "hold"})
    if kept > 0:
        targets.append({"label": label("kept_as_cash"), "value": kept, "tone": "in"})
    # Shown whole: round both columns to the same whole total so the parts add up to it (largest remainder).
    for column in (sources, targets):
        for row, value in zip(column, round_to_total([r["value"] for r in column])):
            row["value"] = value
    return charts.sankey(sources, targets, "Money in", xs=xs)


def savings_rates(c, end: date, count: int = 6) -> list:
    """Consecutive recent months whose savings rates can be shown on the Overview."""
    rates = []
    for key, day in month_ends(end, count, c.reporting.first_activity_date()):
        flow = c.reporting.cash_flow(parse_month(key)[0], day)
        if flow.savings_rate is None or flow.rate_says_nothing:
            rates.clear()  # The small line has no labels to explain a gap or an undefined rate.
        else:
            rates.append(flow.savings_rate)
    return rates


def savings_rate_spark(c, end: date, count: int = 6) -> dict:
    """Savings rate for each recent month, as a sparkline."""
    return charts.sparkline(savings_rates(c, end, count))


def holdings_donut(position, include_cash: bool = False, divisor: Decimal = Decimal(1)) -> dict:
    """What you hold by asset class, deposits included, in class colours (cash, deposits, gold, equity, other).
    ``divisor`` shows it in another currency (the Investments USD lens): shares stay the same."""
    slices = []
    if include_cash and position.cash_you_own:
        slices.append({"label": "Cash you own", "value": position.cash_you_own, "tone": "cash"})
    for cls in position.classes:
        slices.append({"label": cls.name, "value": cls.value, "tone": charts.class_tone(cls.code)})
    if include_cash and position.other_you_own:
        slices.append({"label": "Other you own", "value": position.other_you_own, "tone": "other"})
    if divisor != 1:
        slices = [{**part, "value": part["value"] / divisor} for part in slices]
    if include_cash and any(part["value"] < 0 for part in slices):
        # A negative component has no angular share of the whole. Keep the signed reconciliation.
        return {"segments": [], "signed_parts": [part for part in slices if part["value"]],
                "total": position.what_you_own / divisor}
    folded = "Smaller classes" if not include_cash else "Everything else"   # a real class is named Other Investments (r30 N3, IV-3BH8)
    return charts.donut(slices, folded_label=folded)


def forecast_trend(forecast) -> dict:
    """The forecast's Ends with for each month."""
    labels = [m.month for m in forecast.months]
    values = [m.closing for m in forecast.months]
    return charts.trend(labels, [{"name": "Ends with", "tone": "hold", "values": values, "area": True}])


def month_ends(end: date, count: int, first_activity: str | None) -> list[tuple[str, date]]:
    """(yyyy-mm, month end) for up to ``count`` months ending with ``end`` (the last one is ``end``)."""
    out = []
    for key in months_back(end, count, first_activity):
        _, last = parse_month(key)
        out.append((key, min(last, end)))
    return out


def net_worth_trend(c, end: date, count: int = 12) -> dict:
    """Net worth at each month end (the same figures as the Overview's cards, read without today's extra parts)."""
    ends = month_ends(end, count, c.reporting.first_activity_date())
    points = [(key, c.position.net_worth_at(day)) for key, day in ends]
    owes = any(pos.what_you_owe for _, pos in points)
    # One line: the breakdown right under the chart carries What you own and What you owe.
    series = [{"name": "Net worth" if owes else "What you own", "tone": "hold", "area": True,
               "values": [None if pos.unvalued else pos.net_worth if owes else pos.what_you_own for _, pos in points]}]
    out = charts.trend([k for k, _ in points], series)
    out["missing_months"] = [month for month, pos in points if pos.unvalued]
    if not out["too_short"] and out["missing_months"]:
        charts.break_at_missing(out["series"][0])
    if not out["too_short"] and end != parse_month(month_of(end))[1]:
        last = out["series"][0]["last"]
        if last and last["label"] == month_of(end):
            last["label"] = fmt_date(end)
    # A month's rise can be an account added as already owned: say so, it is not a change (audit 2026-10-05).
    opened = c.reporting.opening_balances_by_month(ends[1][1].replace(day=1), end) if len(ends) > 1 else {}
    out["openings"] = [(key, opened[key]) for key, _ in ends[1:] if key in opened]
    return out


def account_balance_trend(c, account_id: int, end: date, count: int = 6) -> dict:
    """One account's balance at each month end, the last point today (owner, 2026-11-29: an account page shows
    where its money has been, not only the figure today). Balances come from the ledger (ReportingService)."""
    ends = month_ends(end, count, c.reporting.first_activity_date())
    out = charts.trend([key for key, _ in ends],
                       [{"name": "Balance", "tone": "hold", "area": True,
                         "values": [v.quantize(Decimal(1)) for v in c.reporting.account_balances(account_id, [d for _, d in ends])]}])  # A16: whole EGP
    if not out["too_short"] and end != parse_month(month_of(end))[1]:
        last = out["series"][0]["last"]
        if last and last["label"] == month_of(end):
            last["label"] = fmt_date(end)
    return out


def free_cash_steps(position) -> dict | None:
    """Cash you own, less cash kept apart, plus investments counted as cash, less reserves and bills due, down to
    free cash."""
    if position.free_cash is None:
        return None
    steps = [(row.name, row.amount) for row in position.free_cash_adjustments]
    return charts.waterfall(("Cash you own", position.cash_you_own),
                            steps,
                            ("Free cash", position.free_cash))


def trend_spark(t: dict) -> dict:
    """The first series of a trend as a sparkline (a stat card's background line)."""
    series = t.get("series") or []
    return charts.sparkline(series[0]["values"] if series else [])


def usual_rows(rows: list[dict], limit: int = 10) -> list[dict]:
    """Categories against their usual month, each with a mini trend."""
    return [{**r, "label": r["label"].split(" › ")[-1], "group": r["label"].split(" › ")[0],
             "spark": charts.sparkline(r["history"])} for r in rows[:limit]]


def counterparty_bars(c, first: date, last: date, limit: int = 8) -> dict:
    """Who you paid most, each linking to their transactions."""
    rows = [{"label": name, "value": value,
             "href": "/transactions?" + urlencode({"q": name, "date_from": fmt_date(first), "date_to": fmt_date(last)})}
            for name, value in c.reporting.spending_by_counterparty(first, last)]
    return charts.bars(rows, limit)


def account_bars(c, first: date, last: date) -> dict:
    """Which accounts the spending was paid from."""
    names = {a.id: a.name for a in c.accounts.list()}
    rows = [{"label": names.get(account_id, "Account"), "value": value,
             "href": f"/accounts/{account_id}?" + urlencode({"month": fmt_date(last)[:7]}) if fmt_date(first)[:7] == fmt_date(last)[:7] else f"/accounts/{account_id}"}
            for account_id, value in c.reporting.spending_by_account(first, last)]
    return charts.bars(rows, 6)


def holding_journey(c, account_id: int, asset_id: int, end: date, months: int = 24) -> dict:
    """One holding's month-end history as charts; the figures come from `investments.journey`."""
    j = journey.holding_history(c.reporting, c.investments, account_id, asset_id, end, months)
    if not j["labels"]:
        return {"labels": [], "trades": []}
    labels, price, value, cost = j["labels"], j["price"], j["value"], j["cost"]
    currency = c.assets.get_asset(asset_id).currency
    foreign = currency != c.base_currency
    return {
        "currency": currency if foreign else None,
        "average_native": j["average_native"] if foreign else None,
        "labels": labels, "first": j["first"], "months_held": j["months_held"],
        "price": charts.trend(labels, [{"name": "Price", "tone": "hold", "values": price, "plan_applies": False}],
                              plan=j["average_native"] if foreign else j["average"]),
        "value_cost": charts.trend(labels, [{"name": "Value", "tone": "hold", "values": value, "area": True},
                                            {"name": "Cost", "tone": "other", "values": cost}]),
        "worth_paid": river.trend(value, cost) if None not in value and None not in cost else None,
        "start": labels[0],
        "drawdown": charts.trend(labels, [{"name": "Below its high", "tone": "spend", "area": True,
                                           "values": j["drawdown"]}]),
        "returns": charts.diverging([{"label": k, "value": v} for k, v in j["returns"]]),
        "best": j["best"], "worst": j["worst"], "typical": j["typical"], "max_drawdown": j["max_drawdown"],
        "up": j["up"], "down": j["down"], "flat": j["flat"], "spark": charts.sparkline(value[-6:]), "trades": j["trades"],
    }


WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _ranked(values: list[Decimal]) -> list[Decimal]:
    """The sizes to rank against: every non-zero size, smallest first."""
    return sorted(abs(v) for v in values if v)


def _step(value: Decimal, ranked: list[Decimal]) -> int:
    """1–4 by rank among ``ranked``, in four equal groups; the largest is always 4 (darker is more)."""
    if not value or not ranked:
        return 0
    if len(ranked) == 1:
        return 4
    rank = bisect_right(ranked, abs(value)) - 1
    return min(4, 1 + rank * 4 // (len(ranked) - 1))


def heat_steps(amounts: list[Decimal]) -> list[int]:
    """Rose steps 0–4 for a list of amounts, darker is more (A03 Rose steps; owner, 2026-11-29: the spending
    calendar reads at a glance)."""
    ranked = _ranked(amounts)
    return [_step(amount, ranked) for amount in amounts]


def day_calendars(c, first: date, last: date, code_filter: str = "", months: int = 12, reporting=None) -> dict:
    """Calendar heatmaps for the period, one small month per calendar month (the last ``months`` of a
    longer period): money out per day in rose steps, and net cash flow per day, green kept and rose
    short. Steps are by rank among the period's own days, so a rent day doesn't wash out the rest.
    ``reporting`` is a part of the spending to draw instead of all of it."""
    reporting = reporting or c.reporting
    first_record = reporting.first_activity_date()
    first = max(first, parse_date(first_record)) if first_record else first  # nothing to show before it
    flows = reporting.flows_by_date(first, last, "day", code_filter)
    month_starts = []
    cursor = last.replace(day=1)
    while cursor >= first.replace(day=1) and len(month_starts) < months:
        month_starts.append(cursor)
        cursor = (cursor - timedelta(days=1)).replace(day=1)
    month_starts.reverse()
    shown_from = max(first, month_starts[0]) if month_starts else first
    spend = {k: v["spending"] for k, v in flows.items() if k >= fmt_date(shown_from)}
    net = {k: v["net"] for k, v in flows.items() if k >= fmt_date(shown_from)}
    spend_rank, net_rank = _ranked(list(spend.values())), _ranked(list(net.values()))
    order = [(WEEK_STARTS + i) % 7 for i in range(7)]

    def grid(start: date) -> list[list[dict | None]]:
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        weeks, week = [], [None] * order.index(start.weekday())
        day = start
        while day <= end:
            key = fmt_date(day)
            inside = first <= day <= last
            s, n = spend.get(key, ZERO), net.get(key, ZERO)
            week.append({"day": day.day, "date": key, "inside": inside, "spend": s, "net": n,
                         "spend_step": _step(s, spend_rank) if s > 0 else 0,
                         "net_step": _step(n, net_rank), "net_tone": "in" if n > 0 else "out" if n < 0 else "zero"})
            if len(week) == 7:
                weeks.append(week); week = []
            day += timedelta(days=1)
        if week:
            weeks.append(week + [None] * (7 - len(week)))
        return weeks

    cal = [{"key": m.strftime("%Y-%m"), "name": f"{MONTH_NAMES[m.month - 1]} {m.year}", "weeks": grid(m)}
           for m in month_starts]
    spend_days = [(k, v) for k, v in spend.items() if v > 0]
    busiest = max(spend_days, key=lambda kv: kv[1]) if spend_days else None
    days_in = (last - shown_from).days + 1
    monthly_flows = reporting.flows_by_date(first, last, "month", code_filter)
    monthly = [{"key": key, "spend": values["spending"], "net": values["net"]}
               for key, values in sorted(monthly_flows.items())]
    return {"months": cal, "weekdays": [WEEKDAYS[i] for i in order], "single": len(cal) == 1,
            "long_period": days_in > 92, "monthly": monthly,
            "busiest": busiest, "spend_days": len(spend_days), "days": days_in,
            "quiet_days": days_in - len(spend_days),
            "kept_days": sum(1 for v in net.values() if v > 0), "short_days": sum(1 for v in net.values() if v < 0),
            "cut_note": len(month_starts) == months and first.replace(day=1) < month_starts[0]}


def month_calendar(c, last: date, years: int = 5) -> dict:
    """Calendar heatmap by month for the Overview: one row per year (the last ``years``), twelve
    months across; money out in rose steps and net cash flow in green and rose, four steps over all the
    months shown, by rank. A fixed horizon: every month since the first record, up to the month of ``last``."""
    first_record = c.reporting.first_activity_date()
    if not first_record:
        return {"years": []}
    start = max(parse_date(first_record).replace(day=1), date(last.year - years + 1, 1, 1))
    flows = c.reporting.flows_by_date(start, last, "month")
    spend_rank = _ranked([v["outflows"] for v in flows.values() if v["outflows"] > 0])
    net_rank = _ranked([v["net"] for v in flows.values()])
    rows = []
    for year in range(start.year, last.year + 1):
        cells = []
        for m in range(1, 13):
            key = f"{year}-{m:02d}"
            known = start.strftime("%Y-%m") <= key <= last.strftime("%Y-%m")
            f = flows.get(key, {"outflows": ZERO, "net": ZERO, "inflows": ZERO})
            cells.append({"key": key, "month": MONTH_NAMES[m - 1], "known": known, "spend": f["outflows"],
                          "net": f["net"], "inflows": f["inflows"],
                          "spend_step": _step(f["outflows"], spend_rank) if known and f["outflows"] > 0 else 0,
                          "net_step": _step(f["net"], net_rank) if known else 0,
                          "net_tone": "in" if f["net"] > 0 else "out" if f["net"] < 0 else "zero"})
        rows.append({"year": year, "cells": cells})
    known = [cell for r in rows for cell in r["cells"] if cell["known"]]
    best = max(known, key=lambda x: x["net"]) if known else None
    biggest = max(known, key=lambda x: x["spend"]) if known else None
    return {"years": rows, "months": MONTH_NAMES, "best": best, "biggest": biggest,
            "kept": sum(1 for x in known if x["net"] > 0), "short": sum(1 for x in known if x["net"] < 0),
            "count": len(known), "from": start.strftime("%Y-%m")}


def _range_marks(low, high, median, now) -> dict | None:
    """Positions on a usual-range bar that is the same size on every row: the pill runs from the
    lowest month (8%) to the highest (92%); the middle month and now sit where they fall, and a month
    outside the range sits in the margin at that end."""
    if low is None:
        return None
    span = high - low

    def at(v):
        if not span:
            return 50.0
        return float(max(Decimal(2), min(Decimal(98), 8 + (v - low) / span * 84)))
    return {"low": 8.0 if span else 50.0, "high": 92.0 if span else 50.0, "median": at(median), "now": at(now)}


def expense_analysis(c, first: date, last: date, code_filter: str = "", history: int = 12,
                     floor_share: Decimal = Decimal(1), top: int = 4, reporting=None) -> dict:
    """Expense analysis in five questions, big items only: the figures come from
    `reporting.spending.spending_profile`; this only shapes them into charts. ``reporting`` is a part of the
    spending (``reporting.spending_parts``) to draw instead of all of it."""
    profile = spending_profile(reporting or c.reporting, first, last, code_filter, history, floor_share, top)
    rows, keys, months_in = profile["rows"], profile["history_keys"], profile["months_in"]
    one_month = fmt_date(first)[:7] == fmt_date(last)[:7]
    for r in rows:
        r["range"] = _range_marks(r["low"], r["high"], r["median"], r["per_month"])
        cid = None if r.get("others") else c.categories.get_by_code(r["code"]).id
        r["href"] = (f"/transactions?date_from={fmt_date(first)}&date_to={fmt_date(last)}" if cid is None else
                     f"/budget/category/{cid}/sheet?month={fmt_date(first)[:7]}" if one_month else  # the one sheet (3G6)
                     f"/transactions?category_id={cid}&date_from={fmt_date(first)}&date_to={fmt_date(last)}")
    tiles = charts.treemap([{"label": r["name"], "value": r["value"], "share": r["share"], "href": r["href"],
                             "small": r.get("others", False)} for r in rows])
    # Clustered columns: usual month (neutral) beside now (its meaning colour), one scale, from zero.
    col_max = max([r["per_month"] for r in rows] + [r["usual"] or ZERO for r in rows] + [ZERO]) or Decimal(1)
    clusters = [{"name": r["name"], "now": r["per_month"], "usual": r["usual"],
                 "over": r["over_usual"] and not profile["partial"], "change": r["change_vs_usual"],
                 "now_h": float(r["per_month"] / col_max * 100), "usual_h": float((r["usual"] or ZERO) / col_max * 100)}
                for r in rows[:5]]
    # Small multiples: the same twelve months plus now, one scale for every panel.
    panels = rows[:4]
    lines = charts.shared_lines([r["past"] + [r["per_month"]] for r in panels])
    multiples = [{"name": r["name"], "now": r["per_month"], "line": line, "points": len(r["past"]) + 1}
                 for r, line in zip(panels, lines)]
    # Heatmap: category by month, each cell against that row's own average (four rose steps). The
    # history months, then every month of the period itself (a period of three months shows three).
    period_keys = profile["period_keys"]
    past_cols = keys[-max(1, 12 - len(period_keys)):] if keys else []
    heat_keys = past_cols + period_keys
    now_from = len(past_cols)
    heat = []
    for r in rows:
        values = (r["past"][-len(past_cols):] if past_cols else []) + r["period_values"]
        known = [v for v in values if v > 0]
        avg = sum(known, ZERO) / len(known) if known else ZERO
        cells = []
        for v in values:
            ratio = v / avg if avg else ZERO
            step = 0 if v <= 0 else 1 if ratio < Decimal("0.75") else 2 if ratio < Decimal("1.1") else 3 if ratio < Decimal("1.5") else 4
            cells.append({"value": v, "step": step})
        heat.append({"name": r["name"], "cells": cells})
    # Net cash flow by month, the same months: money in, money out and what was left.
    flow_rows = {"Money in": [], "Money out": [], "Net flow": []}
    # The months before the period whole, the period's own clipped to it: two reads however long the period is.
    flows = c.reporting.monthly_flow_between(parse_month(past_cols[0])[0], parse_month(past_cols[-1])[1]) if past_cols else []
    flows = {f["month"]: f for f in flows + c.reporting.monthly_flow_between(first, last)}
    for k in heat_keys:
        f = flows[k]
        flow_rows["Money in"].append(f["inflows"]); flow_rows["Money out"].append(f["outflows"]); flow_rows["Net flow"].append(f["net"])

    def steps(values, tone):
        known = [v for v in values if v > 0]
        avg = sum(known, ZERO) / len(known) if known else ZERO
        out = []
        for v in values:
            ratio = v / avg if avg else ZERO
            step = 0 if v <= 0 else 1 if ratio < Decimal("0.75") else 2 if ratio < Decimal("1.1") else 3 if ratio < Decimal("1.5") else 4
            out.append({"value": v, "step": step, "tone": tone})
        return out

    top_net = max((abs(v) for v in flow_rows["Net flow"]), default=ZERO) or Decimal(1)
    net_cells = [{"value": v, "tone": "in" if v > 0 else "out" if v < 0 else "zero",
                  "step": 0 if not v else min(4, 1 + int(abs(v) / top_net * 4 - Decimal("0.0001")))} for v in flow_rows["Net flow"]]
    flow_heat = [{"name": "Money in", "cells": steps(flow_rows["Money in"], "in")},
                 {"name": "Money out", "cells": steps(flow_rows["Money out"], "out")},
                 {"name": "Net flow", "cells": net_cells, "net": True}]
    return {"rows": rows, "refunds": profile["refunds"], "total": profile["total"], "small": profile["small"], "months_in": months_in,
            "usual_months": min(6, len(keys)),  # X-6 (3H2): the label names the months the usual month really uses
            "tiles": tiles, "clusters": clusters, "multiples": multiples, "heat": heat, "heat_keys": heat_keys,
            "heat_now": now_from, "flow_heat": flow_heat, "history_months": len(keys),
            "usual_total": profile["usual_total"], "usual_out": profile["usual_out"], "per_month": profile["per_month"],
            "has_history": len(keys) >= 1, "has_range": len(keys) >= 3, "partial": profile["partial"]}


def _safe_display_parts(parts, total):
    """Whole-unit labels that retain Free cash and add exactly to the displayed result."""
    if not parts or sum((value for _, value in parts), ZERO) != total:
        raise ValueError("Safe to spend parts must sum to the exact total")
    free = quantize(parts[0][1], 0)
    deductions = round_to_total([value for _, value in parts[1:]], quantize(total, 0) - free)
    return [(parts[0][0], free), *[(name, value) for (name, _), value in zip(parts[1:], deductions)]]


def cash_plan(c, forecast, day: date) -> dict:
    """Cash planning in four questions: the gist (stat cards), how safe to spend is worked out, where
    cash is heading (actual month ends, then the forecast) and what is promised."""
    f = forecast
    parts = dict(f.safe_to_spend_parts)
    steps = [(name, value) for name, value in f.safe_to_spend_parts[1:]]
    build = charts.waterfall((f.safe_to_spend_parts[0][0], f.free_cash), steps, (label("safe_to_spend"), f.safe_to_spend))
    display_parts = _safe_display_parts(f.safe_to_spend_parts, f.safe_to_spend)
    for row, (_, amount) in zip(build["rows"], display_parts):
        row["display_value"] = amount
    # Next 30 days on one date axis from today: money in above the line, bills below.
    end = day + timedelta(days=30)
    upcoming = [p for p in c.planning.all_payments(end, day) if p.status.value in ("DUE", "UPCOMING")]
    # One row of labels on each side (feedback ticket 94: three stacked rows were hard to read). A payment that
    # would touch the previous label on its side joins it: "Landlord +2" with their total, so payments already
    # due pile into one mark at Today. Each label is 92px; 22% of the axis is about 115px at 1,366px.
    marks, last = [], {True: None, False: None}
    for p in sorted(upcoming, key=lambda p: (p.due_date, -p.amount)):
        offset = max(0, (parse_date(p.due_date) - day).days)
        x = 3 + 94 * min(offset, 30) / 30
        late = p.status.value == "DUE"
        mark = last[p.item.is_income]
        if mark is not None and x - mark["x"] < 22:
            mark["count"] += 1
            mark["amount"] += p.amount
            mark["late"] = mark["late"] or late
            mark["title"] += f"\n{p.item.name} · {p.due_date} · {fmt(p.amount, 0)}"
            continue
        mark = {"name": p.item.name, "amount": p.amount, "income": p.item.is_income, "due": p.due_date,
                "x": x, "row": 0, "late": late, "count": 1, "title": f"{p.item.name} · {p.due_date} · {fmt(p.amount, 0)}"}
        last[p.item.is_income] = mark
        marks.append(mark)
    before_income = f.payments_before_income   # the same payments Safe to spend takes off
    gameya_before = _gameya_before(c, f, day)  # IV-11AJ3: and the gam'eya instalments, so Due before payday is one sum
    # Where cash is heading: free cash at the last five month ends, then the forecast's month ends.
    past_keys = months_back(day.replace(day=1) - timedelta(days=1), 5, c.reporting.first_activity_date())
    past = []
    for key in past_keys:
        pos = c.position.at(parse_month(key)[1])
        past.append(pos.free_cash)
    future_keys = [m.month for m in f.months]
    labels = past_keys + future_keys
    actual = past + [None] * len(future_keys)
    ahead = ([None] * (len(past_keys) - 1) + [past[-1]] if past_keys else []) + [m.closing for m in f.months]
    over = [False] * len(past_keys) + [m.closing < 0 for m in f.months]
    series = []
    if past_keys:
        series.append({"name": "Free cash", "tone": "hold", "values": actual, "area": True})
    series.append({"name": "Forecast", "tone": "hold", "values": ahead, "dashed": True, "over": over})
    heading = charts.trend(labels, series)
    # In and out for each month ahead: money in up, what goes out down, one scale.
    # This month is only what is left of it: what already came in is in Free cash, not here.
    rows = [{"month": m.month, "rest": m.month == day.strftime("%Y-%m"), "income": m.income, "deposit_cash": m.deposit_cash, "circle_in": m.circle_in, "circle_out": m.circle_out, "in": m.money_in,
             "commitments": m.commitments, "reserved_bills": m.reserved_bills, "kept_apart_bills": m.kept_apart_bills, "budget_spending": m.budget_spending, "goal_saving": m.goal_saving,
             "emergency_saving": m.emergency_saving, "target_saving": m.target_saving,
             "out": m.money_out, "net": m.net, "estimated": m.income_estimated}
            for m in f.months]
    top = max([r["in"] for r in rows] + [r["out"] for r in rows] + [ZERO]) or Decimal(1)
    for r in rows:
        r["in_h"], r["out_h"] = float(r["in"] / top * 100), float(r["out"] / top * 100)
    # What is promised: each loan's money still to pay, largest first, four then Other.
    loans = []
    for item in c.planning.items((PlanKind.LOAN,)):
        progress = c.planning.loan_progress(item, day)
        if progress["still_to_pay"] > 0:
            loans.append({"label": item.name, "value": c.planning.amount_in_base(item, progress["still_to_pay"], day),
                          "note": f"ends {progress['last_date']}" if progress["last_date"] else ""})
    loans.sort(key=lambda r: -r["value"])
    if len(loans) > 4:
        rest = loans[4:]
        loans = loans[:4] + [{"label": "Other", "value": sum((r["value"] for r in rest), ZERO), "note": f"{len(rest)} loans"}]
    return {"build": build, "safe_display_parts": display_parts, "marks": marks, "upcoming": upcoming, "before_income": before_income, "gameya_before": gameya_before,
            "before_total": f.due_before_payday, "heading": heading, "flows": rows,
            "loan_bars": charts.bars(loans, 6), "loan_rows": loans, "forecast_spark": charts.sparkline([m.closing for m in f.months]),
            "parts": parts, "past_free": [(key, value) for key, value in zip(past_keys, past)]}


def _gameya_before(c, f, day: date) -> list:
    """The gam'eya instalments Safe to spend takes off before payday, as Plan's rows list them (IV-11T, IV-11AJ3)."""
    from lightning.planning.calendar import gameya_due
    from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
    if not f.next_income_date or not f.taken_off(GAMEYA_BEFORE_PAYDAY) or getattr(c, "gameya", None) is None:
        return []
    return gameya_due(c.planning, c.gameya, day, parse_date(f.next_income_date))


PAIR_XS = (24.0, 45.0, 64.0)  # two Sankeys side by side: target names get a third of each (style.css .is-pair)


def cash_flow_charts(c, first: date, last: date, month_period: bool, today_: date) -> dict:
    """Spending's Cash flow section (moved from the Overview, owner 2026-10-21): where the period's money in went,
    beside the last six months' when the period is a month (ticket 78), and net cash flow by month (tickets 79, 86)."""
    from lightning.investments.report import investment_period
    flow = c.reporting.cash_flow(first, last)
    added = investment_period(c.db, c.accounts, c.assets, c.reporting, fmt_date(first), fmt_date(last))["net_money"]
    six, six_from = None, None
    if month_period:
        keys = months_back(last, 6, c.reporting.first_activity_date())
        if len(keys) > 1:
            six_from = parse_month(keys[0])[0]
            six_added = investment_period(c.db, c.accounts, c.assets, c.reporting, fmt_date(six_from), fmt_date(last))["net_money"]
            six = money_sankey(c, six_from, last, c.reporting.cash_flow(six_from, last), money_added=six_added, xs=PAIR_XS)
    return {"money_sankey": money_sankey(c, first, last, flow, money_added=added, xs=PAIR_XS if six else (22.0, 49.0, 76.0)),
            "money_sankey_six": six, "six_from": six_from.strftime("%Y-%m") if six_from else "",
            "month_calendar": month_calendar(c, today_)}
