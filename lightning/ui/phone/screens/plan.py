"""Plan (V2, owner's mockup 2026-12-23): what is due before payday, the next month of payments on one river, the cash they
leave behind day by day, and what is set aside. Every figure is a service's; this picks and places them."""
from __future__ import annotations

from datetime import date, timedelta

from lightning.core.dates import fmt_date, month_of, parse_date
from lightning.planning.dated_cash import cash_ahead
from lightning.planning.health import EMERGENCY_FUND_MONTHS
from lightning.planning.forecast import emergency_fund
from lightning.ui import river
from lightning.ui.phone.screens import ahead

SHOWN = 3


def _reserves(c, day: date) -> dict:
    """Set aside: the emergency fund in months of spending, then the goals, the ones with a date first."""
    rows = c.reserves.list_active()
    fund = next((r for r in rows if r["kind"] == "EMERGENCY"), None)
    goals = sorted((r for r in rows if r["kind"] != "EMERGENCY"), key=lambda r: (r["due_date"] or "9999", r["name"].casefold()))
    held = c.reserves.totals(goals, fund["effective_allocated"] if fund else 0)[2]
    months = emergency_fund(c.reserves, c.budgets, month_of(day), c.schedules.view()).months if fund else None
    return {"total": held, "fund": fund, "months": months, "target_months": EMERGENCY_FUND_MONTHS,
            "goals": goals[:2 if fund else SHOWN], "more": max(len(goals) - (2 if fund else SHOWN), 0)}  # not money: a count


def build(c, day: date, forecast, position, payments=()) -> dict:
    coming = ahead.build(c, day)
    until = day + timedelta(days=ahead.DAYS)  # not money
    payday = forecast.next_income_date or ""
    dots = river.bubbles([{"date": max(r.date, fmt_date(day)), "amount": r.amount, "row": r} for r in coming.rows], day, until)
    span = (until - day).days  # not money
    def at(text: str) -> float:
        return (parse_date(text) - day).days / span * 100  # not money: a day's place
    flag = at(payday) if payday and fmt_date(day) < payday <= fmt_date(until) else None
    cash = cash_ahead(forecast.dated, c.reporting.balances_total([position.free_cash, position.reserves]), fmt_date(until)) if forecast.dated else ()
    line = river.balance(cash, day, [p.due_date for p in forecast.upcoming if p.item.is_income]) if cash else None
    first = next(iter(coming.rows), None)
    pay_in = next((p for p in sorted(payments, key=lambda p: p.due_date) if p.item.is_income and p.due_date <= fmt_date(until)), None)
    income = {"name": pay_in.item.name, "date": pay_in.due_date, "late": pay_in.days_late(day), "days": max((parse_date(pay_in.due_date) - day).days, 0),  # not money
              "amount": c.planning.amount_in_base(pay_in, pay_in.still_owed, day), "href": f"/plan/items/{pay_in.item.id}/pay?due={pay_in.due_date}&back=%2Fplan"} if pay_in else None
    return {"ahead": coming, "dots": dots, "rows": coming.rows[:SHOWN], "more": coming.rows[SHOWN:],
            "more_total": c.reporting.balances_total([r.amount for r in coming.rows[SHOWN:]]),
            "flag": flag, "payday": payday, "cash": line, "aside": _reserves(c, day), "next": first, "income": income,
            "until": fmt_date(until), "low_repeats": bool(line and line["low"] == cash[0][1])}
