"""Can I afford this? One answer from the Cash planning figures, no new formula.

Safe to spend today already holds every promise before the next income (bills, budget, goals) and counts no income
that has not arrived. A purchase that fits inside it is a yes; one that fits only once expected income arrives
(Expected by payday) says when; one that fits only inside free cash eats the plan; anything past free cash is a no.
PC roadmap P4, owner 2026-11-18.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal(0)


def _amount(value: Decimal) -> str:
    return f"{value:,.2f}".removesuffix(".00")


@dataclass(frozen=True)
class Affordability:
    amount: Decimal
    verdict: str          # "yes" | "after_income" | "plan" | "no"
    left: Decimal         # Safe to spend today after the purchase (negative when it does not fit)
    short: Decimal        # how much is missing from free cash; 0 unless verdict is "no"
    headline: str


def can_afford(amount: Decimal, safe_to_spend: Decimal, free_cash: Decimal, until: str | None,
               expected_by_payday: Decimal | None = None, incomes=(), currency: str = "EGP") -> Affordability:
    """``safe_to_spend`` is Safe to spend today. ``expected_by_payday`` and ``incomes`` (objects with ``date`` and
    ``amount``, the expected incomes before payday) let a purchase that fits only after income arrives say when."""
    if amount <= ZERO:
        raise ValueError("Type an amount above zero.")
    left = safe_to_spend - amount
    if left >= ZERO:
        return Affordability(amount, "yes", left, ZERO, f"Yes. You keep {_amount(left)} safe to spend today.")
    if expected_by_payday is not None and expected_by_payday - amount >= ZERO:
        arriving = ZERO
        for income in sorted(incomes, key=lambda i: i.date):
            arriving += income.amount
            if safe_to_spend + arriving >= amount:
                return Affordability(amount, "after_income", left, ZERO,
                                     f"Fits only after {currency} {_amount(arriving)} arrives on {income.date}.")
    when = f" until {until}" if until else ""
    if free_cash - amount >= ZERO:
        if safe_to_spend < ZERO:
            headline = (f"Your plan is already short by {currency} {_amount(-safe_to_spend)}. "
                        f"After this purchase, the total gap is {currency} {_amount(-left)}{when}.")
        else:
            headline = f"After this purchase, your plan is short by {currency} {_amount(-left)}{when}."
        return Affordability(amount, "plan", left, ZERO, headline)
    return Affordability(amount, "no", left, amount - free_cash,
                         f"No. You are {_amount(amount - free_cash)} short of free cash.")


def after_payday(forecaster, amount: Decimal, on, account_id: int, day, end) -> Affordability | None:
    """BV-7AW (r37 W7): a purchase dated after the next payday is outside Safe to spend's window, so it is answered by
    the plan's Lowest point ahead with the purchase paid that day (the same measure as Compare scenarios). None when an
    exchange rate is missing."""
    import calendar
    from .scenarios import compare_scenario
    result = compare_scenario(forecaster, day, end, purchase=str(amount), purchase_date=on.isoformat(),
                              account_id=str(account_id))
    low = result.scenario_plan_low
    if low is None:
        return None
    month = calendar.month_name[int(low[0][5:7])]
    if low[1] >= ZERO:
        return Affordability(amount, "yes", low[1], ZERO,
                             f"Yes. Your lowest point ahead would be {_amount(low[1])} in {month}.")
    return Affordability(amount, "no", low[1], -low[1], f"No. You would be {_amount(-low[1])} short in {month}.")


def plan_purchase_url(amount: Decimal, on: str, account_id: int | None) -> str:
    """BV-7AW (r37 L3): "Plan this purchase" opens the one-off item form, prefilled; nothing is saved until you save it."""
    from urllib.parse import urlencode
    values = {"kind": "BILL", "frequency": "ONCE", "name": "Purchase", "amount": f"{amount:f}", "start_date": on,
              "back": "/plan"}
    if account_id:
        values["account_id"] = str(account_id)
    return "/plan/items/new?" + urlencode(values)


@dataclass(frozen=True)
class AccountAnswer:
    """One account on one date: scheduled-only, never a guess about spending in between (NF-3AZ6)."""
    account: str
    on: str
    balance_on: Decimal | None   # day-end balance of the account on that date, from posted cash and dated schedule
    after: Decimal | None        # the same, with the purchase paid that day
    lowest_after: Decimal | None  # lowest day-end balance from that date to the end of the window, with the purchase
    short_on: str | None          # first day the account would go below zero with the purchase
    enough: bool | None
    first_shortfall: Decimal | None = None


def account_check(series, account_id: int, on: str, amount: Decimal, name: str) -> AccountAnswer:
    """``series`` is DatedCashForecast.account_series. The balance on a date is the last day-end point on or before it;
    an account with no point has nothing recorded in it, so its balance is unknown rather than zero."""
    points = [(day, dict(balances)) for day, balances in series]
    before = [balances.get(account_id) for day, balances in points if day <= on and account_id in balances]
    balance_on = before[-1] if before else None
    if balance_on is None:
        return AccountAnswer(name, on, None, None, None, None, None)
    later = [(day, balances[account_id] - amount) for day, balances in points if day >= on and account_id in balances]
    lowest = min([balance_on - amount] + [value for _, value in later])
    first = next(((day, -value) for day, value in [(on, balance_on - amount)] + later if value < ZERO), None)
    short_on, shortfall = first or (None, None)
    return AccountAnswer(name, on, balance_on, balance_on - amount, lowest, short_on, first is None, shortfall)
