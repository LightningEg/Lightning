"""The phone's Cash planning (templates/phone/planning/plan.html): "What leaves before payday, and am I covered?",
shaped from the page's own forecast and payments (3AY11)."""
from __future__ import annotations

from decimal import Decimal

from lightning.core.dates import month_of, parse_date, today
from lightning.core.figures import label
from lightning.core.money import ZERO, fmt
from lightning.planning.calendar import gameya_due
from lightning.planning.domain import KIND_LABELS
from lightning.planning.funding import GAMEYA_BEFORE_PAYDAY
from lightning.planning.forecast import emergency_fund
from lightning.ui import status as page_status


PHONE_ROWS_SHOWN = 8


def _phone_cash(c, f, next_payments, late, position, day) -> dict:
    """What the phone's Cash planning adds to the PC's figures (phone overhaul 2026-10-22, "What leaves before payday,
    and am I covered?"): the Due before payday hero with its coverage sentences, the dated list that ends with payday,
    and the Free cash and Reserves tiles. Figures are the ones Safe to spend already uses, so the hero is the working's
    Due before payday row; sentences go to the template as pattern and values (status.sentence)."""
    sentence = page_status.sentence
    until = f.next_income_date
    # IV-11T (r52 F1): the gam'eya instalments Safe to spend takes off are due before payday too, so they are in the
    # hero's figure and the list, and "you keep" adds up.
    gameya_part = f.taken_off(GAMEYA_BEFORE_PAYDAY)
    due = f.due_before_payday
    to_come = f.still_to_come_before_payday   # what Free cash has not paid for yet: the coverage sentences are about it
    from_free_cash = f.taken_off(label("bills_and_loans_before_payday"), label("bill_reserve_coverage"),
                                 label("kept_apart_bills"), GAMEYA_BEFORE_PAYDAY)
    keep = f.free_cash_after(from_free_cash)
    covered = from_free_cash == ZERO or keep >= ZERO
    as_of = day.isoformat()

    def base(p) -> Decimal:
        return c.planning.amount_in_base(p, p.still_owed, day)

    def when(date_text: str) -> dict:
        days = (parse_date(date_text) - day).days  # not money
        return sentence("today") if days <= 0 else sentence("tomorrow") if days == 1 else sentence("in {n} days", n=days)

    def row(p, *, payday=False) -> dict:
        late_days = p.days_late(day)
        return {"name": p.item.name, "kind": "Payday" if payday else KIND_LABELS[p.item.kind],
                "income": p.item.is_income, "date": p.due_date, "when": when(p.due_date), "late": late_days,
                "late_text": sentence("Late · 1 day" if late_days == 1 else "Late · {n} days", n=late_days) if late_days else None,
                "amount": base(p), "estimated": False, "popup": True,
                "href": f"/plan/items/{p.item.id}/pay?due={p.due_date}&back=%2Fplan"}

    # Late and due-today payments first (their money is already out of Free cash), then what is not due yet before
    # payday, then payday itself, so the gap between them is plain.
    now = [row(p) for p in next_payments if p.due_date <= as_of]
    due_now = [r for r in now if not r["income"]]
    payday_ids = c.planning.payday_item_ids()
    payday_payment = next((p for p in f.upcoming if not f.next_income_estimated and p.due_date == until
                           and p.item.id in payday_ids), None)
    ahead_payments = sorted([*f.payments_before_income,
                             *(p for p in f.upcoming if p.item.is_income and until and p.due_date < until)],
                            key=lambda p: (p.due_date, p.item.name.casefold()))
    ahead = [row(p) for p in ahead_payments]
    circles = gameya_due(c.planning, c.gameya, day, parse_date(until)) if until and gameya_part and getattr(c, "gameya", None) else []
    for e in circles:
        late_days = max((day - parse_date(e.date)).days, 0)  # not money
        entry = {"name": e.name, "kind": "Gam'eya", "income": False, "date": e.date, "when": when(e.date), "late": late_days,
                 "late_text": sentence("Late · 1 day" if late_days == 1 else "Late · {n} days", n=late_days) if late_days else None,
                 "amount": e.left, "estimated": False, "popup": False, "href": f"/gameya/{e.circle_id}?return_to=%2Fplan"}
        (now if e.date <= as_of else ahead).append(entry)
    ahead.sort(key=lambda r: (r["date"], r["name"].casefold()))
    now.sort(key=lambda r: (r["date"], r["name"].casefold()))
    due_now = [r for r in now if not r["income"]]
    payday = None
    if payday_payment:
        payday = row(payday_payment, payday=True)
    elif until and f.average_income:
        payday = {"name": "Payday", "kind": "Payday", "income": True, "date": until, "when": when(until), "late": 0,
                  "late_text": None, "amount": f.average_income, "estimated": True, "popup": False, "href": "/plan/recurring"}
    shown = {(p.item.id, p.due_date) for p in ahead_payments} | (
        {(payday_payment.item.id, payday_payment.due_date)} if payday_payment else set())
    rest = [row(p) for p in next_payments if p.due_date > as_of and (p.item.id, p.due_date) not in shown]

    # The hero's sentences: how many, whether free cash covers them, whether any are late. `repeat` marks the ones
    # Before payday's header and the hero's "Covered." already say (owner, 2026-12-02: only what is new there).
    count = len(f.payments_before_income) + len(circles)  # not money: a count
    if due_now and not count:
        lines = []  # The list already shows what needs paying today.
    elif until:
        lines = [sentence("Nothing is due before {date}.", date=until) if not count else
                 dict(sentence("1 payment until {date}." if count == 1 else "{n} payments until {date}.", n=count, date=until), repeat=True)]
    else:
        lines = [sentence("Nothing is due in the next 3 months.") if not count else
                 dict(sentence("1 payment in the next 3 months." if count == 1 else "{n} payments in the next 3 months.", n=count), repeat=True)]
    # Nothing before payday but bills just after it (Audit 10, F15): name the next one, so "0" does not read as
    # nothing to pay.
    following = min((p for p in next_payments if p.due_date > as_of and not p.item.is_income
                     and (p.item.id, p.due_date) not in shown), key=lambda p: p.due_date, default=None)
    if not count and following is not None:
        lines.append(sentence("Next: {name}, {amt} on {date}.", name=following.item.name,
                              amt=fmt(base(following), 0), date=following.due_date))
    if to_come > ZERO:
        if not covered:
            lines.append(sentence("Free cash is {amt} short of what is due.", amt=fmt(-keep, 0)))
        elif from_free_cash < to_come:
            lines.append(sentence("Covered by free cash and money set aside for bills."))
        else:
            lines.append(dict(sentence("All covered by free cash."), repeat=True))
    if late:
        lines.append(sentence("1 payment is already late." if len(late) == 1 else "{n} payments are already late.", n=len(late)))

    # Two tiles after the list: Free cash against what is left of it after the bills, and Reserves with the
    # emergency fund in months (the figure Reserves already shows).
    fund = emergency_fund(c.reserves, c.budgets, month_of(day), c.schedules.view())
    reserves = position.reserves
    after = fmt(keep, 0).replace("-", "−")
    free_sub = f"After bills: {after}" if to_come > ZERO else ""
    reserve_sub = (f"Emergency fund {fund.months:.1f} months" if fund.months is not None
                   else "Set aside, not spendable" if reserves else "Nothing set aside yet")
    tiles = [{"key": "free", "surface": "hold", "label": label("free_cash"), "value": f.free_cash, "kind": "money",
              "sub": free_sub, "href": "/"},
             {"key": "reserves", "surface": "hold", "label": label("reserves"), "value": reserves, "kind": "money",
              "empty": "—", "sub": reserve_sub, "href": "/plan/reserves"}]
    # IV-11M6 (mockup v2.0): the hero's verdict, what is kept after the bills, and a timeline from today to payday
    # with a dot for each bill before it (positions are shares of those days).
    span = max((parse_date(until) - day).days, 1) if until else 0  # not money: days to payday
    bills = [r for r in [*now, *ahead] if not r["income"]]
    timeline = [{"at": float(min(max((parse_date(r["date"]) - day).days, 0), span) / span * 100), "late": bool(r["late"])}  # not money
                for r in bills] if span else []
    return {"due": due, "to_come": to_come, "due_now": due_now, "lines": lines, "now": now, "ahead": ahead, "payday": payday, "rest": rest[:PHONE_ROWS_SHOWN],
            "rest_more": max(len(rest) - PHONE_ROWS_SHOWN, 0), "tiles": tiles,  # not money
            # IT-7BB: "you keep" names Safe to spend, the figure Home and the hero above lead with, not Free cash.
            "budget_can_cover_gap": f.budget_can_cover_gap,
            "covered": covered, "keep": keep, "safe": f.safe_to_spend, "until": until or "",
            "timeline": timeline, "bill_count": len(bills),
            # IV-11T (r52 P4): Forecast gaps is a row on the Ahead card only when something is old or missing.
            "inputs": len(c.freshness.for_forecast(day))}


def present(request, c, context: dict) -> dict:
    day = today()
    payments = context["next_payments"]
    late = [p for p in payments if p.days_late(day) and not p.item.is_income]
    position = c.position.at(day)
    from lightning.ui.phone.screens import plan
    return {"cash": _phone_cash(c, context["forecast"], payments, late, position, day),
            "v2": plan.build(c, day, context["forecast"], position) if context.get("has_accounts") else None}
