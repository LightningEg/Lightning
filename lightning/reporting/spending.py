"""How a period's spending compares with your usual months (the figures behind Expense analysis).

Every number here is a registry figure (Per month, Usual month, Usual range); `lightning.ui.visuals`
only draws them.
"""
from __future__ import annotations

import calendar
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from lightning.core.dates import fmt_date, months_back, parse_month
from lightning.core.money import ZERO


def comparison_windows(first: date, last: date, month: str) -> list[tuple[date, date]]:
    """Project each selected month's day range onto a historical month.

    A running month compares days 1–D. For a multi-month period, the benchmark is
    the average of its complete months and its final partial month, not N full months.
    A completed month always maps to a completed month (including February).
    """
    target_first, target_last = parse_month(month)
    windows = []
    cursor = first.replace(day=1)
    while cursor <= last:
        end = date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1])
        a, b = max(first, cursor), min(last, end)
        start_day = min(a.day, target_last.day)
        end_day = target_last.day if b == end else min(b.day, target_last.day)
        windows.append((target_first.replace(day=start_day), target_first.replace(day=end_day)))
        cursor = end + timedelta(days=1)
    return windows


def partial_months(first: date, last: date) -> bool:
    return first.day != 1 or last.day != calendar.monthrange(last.year, last.month)[1]


# IT-12AE4: spending's comparisons, worked out here so the Spending screens only phrase them.
def change(now: Decimal, then: Decimal) -> Decimal:
    """Spending now less spending then (above zero when it rose)."""
    return now - then


def change_percent(now: Decimal, then: Decimal) -> Decimal:
    """How far spending moved, as a percentage of what it was then (the caller checks ``then`` is not zero)."""
    return abs(now - then) / then * 100


def share_of(part: Decimal, total: Decimal) -> Decimal:
    """One part of spending as a percentage of the total (the caller checks there is a total)."""
    return part / total * 100


def usual_for(usual: Decimal, months: int) -> Decimal:
    """A usual month's spending over ``months`` months."""
    return usual * months


def rest_of(rows: list[dict]) -> tuple[Decimal, Decimal]:
    """The rows past the named ones as one Other row: their spending and their share added up."""
    return sum((r["value"] for r in rows), ZERO), sum((r["share"] for r in rows), ZERO)


def beside(now: list[tuple], then: dict | None) -> list[dict]:
    """Every category or payee of a period, biggest first: ``now`` holds (key, name, value), ``then`` each key's value in
    the period before (None with nothing recorded then, so nothing is compared). ``bar`` is its length against the biggest."""
    top = max((value for _, _, value in now), default=ZERO)
    rows = [{"key": key, "name": name, "value": value, "diff": None if then is None else value - then.get(key, ZERO),
             "bar": max(value, ZERO) / top * 100 if top > ZERO else ZERO} for key, name, value in now if value]
    return sorted(rows, key=lambda r: (-r["value"], r["name"].casefold()))


def months_of(reporting, ids: set[int], month: str, count: int = 6) -> dict | None:
    """One category (``ids``: it and what is under it) over the ``count`` months up to ``month``, and its Usual month: the
    average of the last six before it. Months before the first record are left out. None with no earlier month, or nothing spent."""
    first, last = parse_month(month)
    earlier = months_back(first - timedelta(days=1), 6, reporting.first_activity_date())
    if not earlier:
        return None
    totals = dict.fromkeys([*earlier, month], ZERO)
    for line in reporting.spending_lines(parse_month(earlier[0])[0], last):
        if line["category_id"] in ids:
            totals[line["date"][:7]] += line["value"]
    return _by_month(totals, earlier, count)


def months_spent(reporting, month: str, code_filter: str = "", count: int = 6) -> dict | None:
    """Everything spent (or one category's, by its code) over the ``count`` months up to ``month``, as ``months_of`` gives
    one category's: each month is that month's Spent, so a bar equals the page of its month."""
    first, last = parse_month(month)
    earlier = months_back(first - timedelta(days=1), 6, reporting.first_activity_date())
    if not earlier:
        return None
    totals = dict.fromkeys([*earlier, month], ZERO)
    for key, flow in reporting.flows_by_date(parse_month(earlier[0])[0], last, "month", code_filter).items():
        if key in totals:
            totals[key] += flow["spending" if code_filter else "spent"]
    return _by_month(totals, earlier, count)


def _by_month(totals: dict[str, Decimal], earlier: list[str], count: int) -> dict | None:
    """The last ``count`` months with their height against the highest, and the Usual month over ``earlier``."""
    if not any(value > ZERO for value in totals.values()):
        return None
    shown = list(totals.items())[-count:]
    peak = max(value for _, value in shown)
    return {"usual": average([totals[key] for key in earlier]),
            "rows": [{"month": key, "value": value, "height": max(value, ZERO) / peak * 100 if peak > ZERO else ZERO}
                     for key, value in shown]}


def average(values: list[Decimal]) -> Decimal | None:
    """The average of some amounts; None without any."""
    return sum(values, ZERO) / len(values) if values else None


def _median(values: list[Decimal]) -> Decimal | None:
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _against_history(past: list[Decimal], per_month: Decimal) -> dict:
    """Usual month (the average of the last six comparable month windows) and Usual range (lowest, middle and
    highest of the history), and where this period's Per month sits against them."""
    recent = past[-6:]
    usual = sum(recent, ZERO) / len(recent) if recent else None
    low, high = (min(past), max(past)) if past else (None, None)
    return {"usual": usual, "past": past, "low": low, "high": high, "median": _median(past),
            "above": high is not None and per_month > high, "below": low is not None and per_month < low,
            # More than 10% over the usual month counts as over it.
            "over_usual": bool(usual) and per_month > usual * Decimal("1.1"),
            "change_vs_usual": (per_month - usual) / usual * 100 if usual else None}


def spending_profile(reporting, first: date, last: date, code_filter: str = "", history: int = 12,
                     floor_share: Decimal = Decimal(1), top: int = 4) -> dict:
    """Money out by category (second level) for the period, the biggest ``top`` categories that are at
    least ``floor_share`` % of it, one "Other" row for the rest, and each row against the ``history``
    comparable month windows before the period. Per month is the period's money out per calendar month it covers,
    so a year to date compares like with like."""
    def by_cat(start, end) -> dict[str, tuple[str, Decimal]]:
        return spent_in(reporting.spending_by_category(start, end, depth=2))

    def spent_in(groups) -> dict[str, tuple[str, Decimal]]:
        rows = {}
        for g in groups:
            if g.value > 0 and (not code_filter or g.code.startswith(code_filter)):
                rows[g.code] = (g.label.split(" › ")[-1], g.value)
        return rows

    now = by_cat(first, last)
    spent = sum((v for _, v in now.values()), ZERO)
    # A category whose refunds outweigh its spending (August's purchase returned in October) takes
    # money off: it is its own row, so the rows add up to Money out and every share is of Money out.
    refunds = [{"code": g.code, "name": g.label.split(" › ")[-1], "value": g.value}
               for g in reporting.spending_by_category(first, last, depth=2)
               if g.value < 0 and (not code_filter or g.code.startswith(code_filter))]
    money_out = spent + sum((r["value"] for r in refunds), ZERO)
    total = money_out if money_out > 0 else spent
    months_in = max(1, (last.year - first.year) * 12 + last.month - first.month + 1)
    ranked = sorted(now.items(), key=lambda kv: -kv[1][1])
    big = [(code, name, value) for code, (name, value) in ranked[:top]
           if total and value / total * 100 >= floor_share]
    small = spent - sum((v for _, _, v in big), ZERO)
    # Whole months before the period, oldest first, never before the first record.
    # An entry with a mistyped year (1026) must not stop the page: months before 1900 are no history to compare with.
    keys = [key for key in months_back(first.replace(day=1) - timedelta(days=1), history, reporting.first_activity_date())
            if key >= "1900-01"]
    def historical_categories(key):
        samples = [(by_cat(a, b), weight) for (a, b), weight in Counter(comparison_windows(first, last, key)).items()]
        codes = {code for sample, _ in samples for code in sample}
        return {code: (next(sample[code][0] for sample, _ in samples if code in sample),
                       sum((sample.get(code, ("", ZERO))[1] * weight for sample, weight in samples), ZERO) / months_in)
                for code in codes}
    hist = [historical_categories(k) for k in keys]
    rows = []
    for code, name, value in big:
        per_month = value / months_in
        rows.append({"code": code, "name": name, "value": value, "per_month": per_month, "share": value / total * 100,
                     **_against_history([h.get(code, ("", ZERO))[1] for h in hist], per_month)})
    big_codes = {code for code, _, _ in big}
    if small > 0:  # everything past the biggest categories is one "Other" row, with its own history
        per_month = small / months_in
        rows.append({"code": "", "name": "Other", "others": True, "value": small, "per_month": per_month,
                     "share": small / total * 100,
                     **_against_history([sum((v for code, (_, v) in h.items() if code not in big_codes), ZERO)
                                         for h in hist], per_month)})
    # Every month of the period itself, clipped to the period (a period of three months gives three).
    period_keys = months_back(last, months_in, fmt_date(first))
    each_month = reporting.spending_by_category_by_month(first, last)
    period_months = {k: spent_in(each_month.get(k, ())) for k in period_keys}
    for r in rows:
        r["period_values"] = [sum((v for code, (_, v) in period_months[k].items() if code not in big_codes), ZERO)
                              if r.get("others") else period_months[k].get(r["code"], ("", ZERO))[1]
                              for k in period_keys]
    # The usual month is each month's Money out, refunds included, so it compares like with like with
    # this period's Money out (audit 2026-10-05 #12: a category refunded in full was left out).
    def money_out(start, end) -> Decimal:
        return sum((g.value for g in reporting.spending_by_category(start, end, depth=2)
                    if not code_filter or g.code.startswith(code_filter)), ZERO)
    recent_all = [sum((money_out(a, b) * weight for (a, b), weight in Counter(comparison_windows(first, last, k)).items()), ZERO) / months_in
                  for k in keys[-6:]]
    for r in refunds:
        r["share"] = r["value"] / total * 100 if total else ZERO
    return {"rows": rows, "refunds": refunds, "total": total, "small": small, "months_in": months_in, "history_keys": keys,
            "period_keys": period_keys, "per_month": total / months_in, "partial": partial_months(first, last),
            "usual_total": sum((r["usual"] or ZERO for r in rows), ZERO),
            "usual_out": sum(recent_all, ZERO) / len(recent_all) if recent_all else None}


def against(reporting, first: date, last: date, usual: bool = False, code_filter: str = "", top: int = 3) -> dict | None:
    """A month's spending so far, day by day, against last month or the average of the last six (V2, 2026-12-23).

    ``now`` and ``then`` are running totals by day of the month: now up to ``last``, then over its whole month. The
    difference compares the same days (``comparison_windows``), and ``changes`` are the categories that moved it most;
    ``rest`` is what the others moved. None with no earlier month to compare with."""
    keys = [k for k in months_back(first.replace(day=1) - timedelta(days=1), 6 if usual else 1,
                                   reporting.first_activity_date()) if k >= "1900-01"]
    if not keys:
        return None
    days = calendar.monthrange(first.year, first.month)[1]

    def running(start: date, end: date, count: int) -> list[Decimal]:
        by_day, total, out = reporting.flows_by_date(start, end, "day", code_filter), ZERO, []
        for number in range(1, count + 1):
            on = [number] if number < count else range(number, 32)  # a longer month's last days join the last point
            for d in on:
                total += by_day.get(f"{start:%Y-%m}-{d:02d}", {}).get("spending", ZERO)
            out.append(total)
        return out

    def by_category(start: date, end: date) -> dict[str, tuple[str, Decimal]]:
        return {g.code: (g.label.split(" › ")[-1], g.value) for g in reporting.spending_by_category(start, end, depth=2)
                if not code_filter or g.code.startswith(code_filter)}

    past = [running(*parse_month(k), days) for k in keys]
    then = [sum(values, ZERO) / len(keys) for values in zip(*past)]
    current = running(first, last, last.day)
    windows = [comparison_windows(first, last, k)[0] for k in keys]
    before = [by_category(a, b) for a, b in windows]
    here = by_category(first, last)
    rows = []
    for code in {c for sample in (here, *before) for c in sample}:
        name = next(s[code][0] for s in (here, *before) if code in s)
        now_value = here.get(code, ("", ZERO))[1]
        was = sum((s.get(code, ("", ZERO))[1] for s in before), ZERO) / len(keys)
        if now_value != was:
            rows.append({"code": code, "name": name, "now": now_value, "then": was, "diff": change(now_value, was)})
    rows.sort(key=lambda r: (-abs(r["diff"]), r["name"].casefold()))
    then_total = sum((v for sample in before for _, v in sample.values()), ZERO) / len(keys)
    now_total = sum((v for _, v in here.values()), ZERO)
    return {"now": current, "then": then, "months": len(keys), "month": keys[-1], "partial": partial_months(first, last),
            "now_total": now_total, "then_total": then_total, "diff": change(now_total, then_total),
            "changes": rows[:top], "others": len(rows) - len(rows[:top]),
            "rest": sum((r["diff"] for r in rows[top:]), ZERO)}
