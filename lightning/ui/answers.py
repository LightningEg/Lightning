"""Answers Budget gives on PC and phone alike (IV-12AQ, NF-12AR). Plain functions over services, shared by the PC
routes and the phone screens, so the phone layer never imports ``lightning.ui.routes``."""
from __future__ import annotations

from lightning.core.dates import fmt_date, parse_date, today
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import to_decimal
from lightning.planning.forecast import forecast_end
from lightning.planning.salary_day import payday_step, payday_to_plan


def budget_step(c, on=None) -> dict | None:
    """Budget's payday step (IV-12AQ) while the salary that arrived this month has no saved plan, else None."""
    day = on or today()
    salary = payday_to_plan(c.db, c.settings, day)
    step = payday_step(salary, c.funding.preview(day)) if salary else None
    return step and {**step, "enabled": c.funding.enabled}


def paying_accounts(c):
    """Accounts a bill is paid from or income is paid into: banks and wallets first, then brokerage."""
    order = {"BANK": 0, "CASH": 1, "BROKERAGE": 2}
    return sorted((a for a in c.accounts.list(active_only=True) if a.account_type.value in order),
                  key=lambda a: order[a.account_type.value])


def afford_answer(c, request, raw: str, forecast, day, *, whole_surplus: bool = False):
    """Can I afford this? (BV-7AW, r37 W7) The date always counts: a past one is refused; up to the next payday the
    answer is Safe to spend's; after it, the plan's Lowest point ahead with the purchase paid that day. Returns
    (answer, error, Plan this purchase link, validated purchase date)."""
    from lightning.planning.afford import after_payday, can_afford, plan_purchase_url
    try:
        amount = to_decimal(raw, "amount")
        afford = can_afford(amount, forecast.safe_to_spend, forecast.free_cash, forecast.next_income_date,
                            forecast.expected_by_payday, forecast.income_before_payday_items, c.base_currency,
                            whole_surplus=whole_surplus)
    except (ArithmeticError, ValueError, ValidationError):
        return None, "Type an amount above zero.", "", None
    raw_date = str(request.query_params.get("afford_date", "")).strip()
    try:
        on = parse_date(raw_date) if raw_date else day
    except (ValueError, LightningError):
        return None, "Type a date like 2026-12-10.", "", None
    if on < day:
        return None, "Pick today or a later date.", "", None
    if on > forecast_end(day):
        return None, "That date is beyond the cash forecast.", "", None
    raw_account = str(request.query_params.get("afford_account", ""))
    accounts = [a for a in paying_accounts(c) if a.currency == c.base_currency]
    account = next((a for a in accounts if raw_account.isdecimal() and a.id == int(raw_account)), None)
    if raw_account and account is None:
        return None, "Choose an available payment account.", "", None
    payer = account or (accounts[0] if accounts else None)
    if payer is not None and forecast.next_income_date and fmt_date(on) > forecast.next_income_date:
        later = after_payday(c.forecaster, amount, on, payer.id, day, forecast_end(day))
        if later is None:
            return None, "Add current exchange rates to work it out.", "", None
        afford = later
    return afford, "", plan_purchase_url(amount, fmt_date(on), account.id if account else None), on


def afford_account_answer(c, request, afford, day, on):
    """Can I afford this? on a chosen account and date: that account's day-end balance on that date, scheduled-only,
    beside the plan answer, with the assumptions and a link to record it only if the person confirms."""
    from lightning.planning.afford import account_check
    from lightning.planning.dated_cash import dated_cash_forecast
    from datetime import timedelta
    from urllib.parse import urlencode
    raw = str(request.query_params.get("afford_account", ""))
    if on is None or not raw.isdecimal():
        return None
    account = next((a for a in c.accounts.list(active_only=True) if a.id == int(raw)), None)
    if account is None or account.currency != c.base_currency:
        return None
    end = max(on, day + timedelta(days=90))  # not money
    payments, events = c.forecaster.scheduled_inputs(day, end)
    projection = dated_cash_forecast(c.reporting, payments, events, day, end)
    answer = account_check(projection.account_series, account.id, fmt_date(on), afford.amount, account.name)
    record_url = None
    if on == day:
        fields = {"kind": "out", "amount": f"{afford.amount:f}", "date": fmt_date(on), "return_to": "/plan"}
        record_url = f"/accounts/{account.id}/transaction/new?{urlencode(fields)}"
    # Day-end projections net all movements. List matching outgoing bills without
    # attributing the whole deficit to whichever payment happens to sort first.
    bills = [p for p in payments if answer.short_on and p.item.account_id == account.id and not p.item.is_income
             and max(fmt_date(day), p.due_date) == answer.short_on]
    return {"answer": answer, "account": account, "record_url": record_url, "bills": bills}


def unspent_goes(view) -> dict | None:
    """NF-12AR2 (r43 F3): what happens to this month's unused room at month end, from each planned category's
    Carryover setting: none carries, all carry, or some do. Counts, not money; the template words it."""
    own = [line for section in view.sections for line in section.lines if line.direct is not None]
    if not own:
        return None
    carrying = sum(1 for line in own if line.carryover_enabled)  # not money: a count of categories
    kind = "none" if not carrying else "all" if carrying == len(own) else "some"
    return {"kind": kind, "n": carrying, "of": len(own)}


def afford_on_budget(c, request) -> dict:
    """NF-12AR3 (r43 F4): Can I afford this? answered on Budget, today and from any account, the same answer as Cash
    planning's check (afford_answer); its date and account choices stay on Cash planning."""
    raw = str(request.query_params.get("afford", "")).strip()
    if not raw:
        return {"afford_amount": ""}
    forecast = c.forecaster.forecast()
    afford, error, plan_url, _ = afford_answer(c, request, raw, forecast, today(), whole_surplus=True)
    return {"afford_amount": raw, "afford": afford, "afford_error": error, "afford_plan_url": plan_url}
