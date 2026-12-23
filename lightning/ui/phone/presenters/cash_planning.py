"""The phone's Plan (templates/phone/planning/plan.html): "What leaves before payday, and am I covered?", shaped from the
page's own forecast and payments (3AY11; V2, 2026-12-23: screens/plan.py picks what is drawn)."""
from __future__ import annotations

from decimal import Decimal

from lightning.core.dates import parse_date, today
from lightning.core.figures import label
from lightning.core.money import ZERO
from lightning.planning.calendar import gameya_due
from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
from lightning.ui.phone.screens import plan


def _phone_cash(c, f, next_payments, day) -> dict:
    """Due before payday and whether it is covered. The figure is Safe to spend's own row, so the two agree: bills and
    loans, and the gam'eya instalments (IV-11T, r52 F1), late ones included (BT-12AZ)."""
    until = f.next_income_date
    from_free_cash = f.taken_off(label("bills_and_loans_before_payday"), label("bill_reserve_coverage"),
                                 label("kept_apart_bills"), GAMEYA_BEFORE_PAYDAY)
    keep = f.free_cash_after(from_free_cash)
    due_now = [p for p in next_payments if p.due_date <= day.isoformat() and not p.item.is_income]
    late = [p for p in due_now if p.days_late(day)]
    circles = gameya_due(c.planning, c.gameya, day, parse_date(until)) if until and f.taken_off(GAMEYA_BEFORE_PAYDAY) and getattr(c, "gameya", None) else []
    covered: bool = from_free_cash == ZERO or keep >= ZERO
    due: Decimal = f.due_before_payday
    return {"due": due, "due_now": due_now, "covered": covered, "keep": keep, "safe": f.safe_to_spend, "until": until or "",
            "budget_can_cover_gap": f.budget_can_cover_gap,
            "bill_count": len(due_now) + len(f.payments_before_income) + len(circles),  # not money: a count
            "late_total": c.planning.late_total(late, [e.left for e in circles if e.date < day.isoformat()], day),
            # IV-11T (r52 P4): Forecast gaps is a row only when something is old or missing.
            "inputs": len(c.freshness.for_forecast(day))}


def present(request, c, context: dict) -> dict:
    day = today()
    return {"cash": _phone_cash(c, context["forecast"], context["next_payments"], day),
            "v2": plan.build(c, day, context["forecast"], c.position.at(day), context["next_payments"]) if not context.get("empty_profile") else None}
