"""Status sentences (guideline 3.33, A05): the page's answer in words, under its title.

One function per page, from figures the page's services already worked out; nothing here computes money. Each returns
{"text": an English pattern, "values": its numbers}, so the template translates it with `tr` (Arabic lives in i18n).
A sentence states a figure or a plain fact. Never praise, a slogan, or what the tab is for; with nothing to go on it
says what is missing.
"""
from __future__ import annotations

import re
from decimal import Decimal

from lightning.budgeting.domain import over_plan_by
from lightning.core.money import ZERO, fmt
from lightning.planning.health import Ratio
from lightning.reporting.spending import change as spending_change


def sentence(text: str, **values: object) -> dict:
    return {"text": text, "values": values}


def _when(period_key: str, current: bool) -> str:
    """How the sentence names the period: "this month", "in that month", "this year", ..."""
    if period_key == "month":
        return "this month" if current else "that month"
    return {"ytd": "this year", "all": "since your first record"}.get(period_key, "in these dates")


def overview(inflows: Decimal, outflows: Decimal, net: Decimal, savings_rate: Decimal | None, thin: bool,
             period_key: str, current: bool, has_accounts: bool) -> dict:
    """Where do I stand? Told through what was kept of what came in."""
    if not has_accounts:
        return sentence("Add an account to see where you stand.")
    when = _when(period_key, current)
    if inflows <= ZERO:
        if outflows > ZERO:
            return sentence("{amt} went out " + when + " and nothing came in.", amt=fmt(outflows, 0))
        return sentence("Nothing came in or went out " + when + ".")
    if thin and outflows < ZERO:
        return sentence("Refunds were more than your spending, so there is no savings rate yet.")
    if thin or net < ZERO:
        return sentence("{amt} more went out than came in " + when + ".", amt=fmt(-net, 0))
    return sentence("You kept {n}% of what came in " + when + ".", n=f"{savings_rate:.0f}")


def change(value: Decimal | None, period_key: str, current: bool) -> dict | None:
    """The Lead's comparison on Overview: how much net worth moved in the period."""
    if value is None:
        return None
    when = {"month": "this month" if current else "in that month", "ytd": "this year",
            "all": "since your first record"}.get(period_key, "in these dates")
    return {"figure": fmt(value, 0, signed=True), "tone": "good" if value >= ZERO else "bad", "text": when}


def budget(e, has_plan: bool, period_key: str, spent: Decimal, planned: Decimal) -> dict:
    """How much can I still spend? Told against the plan's pace (``e`` is the forecaster's EverydayBudget)."""
    if not has_plan:
        return sentence("Set a plan to see what is left to spend.")
    if period_key != "month" or e is None:
        if spent > planned:
            return sentence("You spent {amt} more than planned in these months.", amt=fmt(over_plan_by(spent, planned), 0))
        return sentence("You spent {amt} of the {x} planned.", amt=fmt(spent, 0), x=fmt(planned, 0))
    if e.left < ZERO:
        return sentence("You are {amt} over the plan this month." if e.current else "You went {amt} over the plan that month.",
                        amt=fmt(-e.left, 0))
    if e.current and e.day:
        gap = e.pace_gap
        if gap <= ZERO:
            return sentence("You are {amt} under your plan’s pace.", amt=fmt(-gap, 0))
        return sentence("You are {amt} over your plan’s pace.", amt=fmt(gap, 0))
    if e.current:
        return sentence("{amt} is left in the plan this month.", amt=fmt(e.left, 0))
    return sentence("You spent {amt} of the {x} planned.", amt=fmt(e.spent, 0), x=fmt(e.planned, 0))


def everyday_budget(screen) -> dict:
    """Is my budget set? ``screen`` is the page of the budget that sets itself (workflows.everyday_budget)."""
    if screen.saved:
        return sentence("Your budget renews every month.")
    if screen.mode == "USUAL" and screen.ready_on:
        return sentence("Your budget is getting ready.")
    return sentence("Your budget is ready to keep." if screen.budget else "Set your budget once.")


def everyday_left(e) -> dict:
    """How much everyday money is left? Bills are apart in a budget that sets itself."""
    if e.everyday_balance < ZERO:
        return sentence("You are {amt} over the plan this month." if e.current else "You went {amt} over the plan that month.",
                        amt=fmt(-e.everyday_balance, 0))
    if e.current and e.day:
        gap = e.pace_gap
        return (sentence("You are {amt} under your plan’s pace.", amt=fmt(-gap, 0)) if gap <= ZERO
                else sentence("You are {amt} over your plan’s pace.", amt=fmt(gap, 0)))
    return sentence("You spent {amt} of the {x} planned.", amt=fmt(e.everyday_spent, 0), x=fmt(e.everyday_plan, 0))


def cash_plan(safe: Decimal, until: str | None, has_income: bool) -> dict:
    """How much is safe to spend before payday?"""
    if safe < ZERO:
        return sentence("Promised payments are {amt} more than your free cash.", amt=fmt(-safe, 0))
    if not has_income:
        return sentence("Add your salary to see what is safe to spend.")
    if until:
        return sentence("You can spend {amt} today and stay on plan.", amt=fmt(safe, 0))
    return sentence("You can spend {amt} in the next 3 months and stay on plan.", amt=fmt(safe, 0))


def accounts(count: int, held: Decimal) -> dict:
    """Where is my money?"""
    if not count:
        return sentence("Add an account to see where your money is.")
    if held > ZERO:
        return sentence("{n} accounts. {amt} of it is held for others.", n=count, amt=fmt(held, 0))
    return sentence("{n} accounts, and all of it is yours.", n=count)


def health(within: int, judged: int, outside: list[str]) -> dict:
    """How do my figures compare with my limits?"""
    if not judged:
        return sentence("Add your income and spending to compare them with your limits.")
    if within == judged:
        return sentence("All {n} figures are within your limits.", n=judged)
    if len(outside) == 1 and within == judged - 1:  # not money
        return sentence("One thing needs you: {name}. Everything else is within your limits.", name=outside[0])
    return sentence("{n} of {m} figures are within your limits.", n=within, m=judged)


def investments(result: Decimal | None, has_holdings: bool, period_key: str, current: bool,
                missing: list[dict] = ()) -> dict:
    """What do I hold, and how is it doing? ``missing`` is the investment report's own list of what has no value."""
    if not has_holdings:
        return sentence("Record a holding to see how your investments are doing.")
    when = _when(period_key, current)
    if result is None:
        rate = bool(missing) and all(_NO_RATE.match(item["reason"]) for item in missing)
        what = "An exchange rate" if rate else "A price"
        return sentence(f"{what} is missing, so the result {when} is unavailable.")
    if result == ZERO:
        return sentence("Your holdings' value did not move " + when + ".")
    if result > ZERO:
        return sentence("Your holdings grew {amt} " + when + ".", amt=fmt(result, 0))
    return sentence("Your holdings lost {amt} " + when + ".", amt=fmt(-result, 0))


_NO_RATE = re.compile(r"^No ([A-Z]{3})/[A-Z]{3} rate")


def missing_rate(reason: str) -> str:
    """The currency whose rate a valuation's reason says is missing, "" when it is something else."""
    found = _NO_RATE.match(reason)
    return found.group(1) if found else ""


def result_gap(missing: list[dict], period_key: str, current: bool) -> dict | None:
    """What to add before a result can be worked out, as one link and the words after it (IV-11AL2): the exchange rate
    when only that is missing, else the missing prices. ``missing`` is the investment report's own list."""
    if not missing:
        return None
    rates = [_NO_RATE.match(item["reason"]) for item in missing]
    codes = {found.group(1) for found in rates if found}
    if all(rates) and len(codes) == 1:
        code = codes.pop()
        action = "Add the dollar rate" if code == "USD" else "Add the {currency} rate"
        out = {"action": action, "values": {"currency": code}, "href": "/settings?section=currencies&tab=rates"}
    else:
        out = {"action": "Add the missing rates" if all(rates) else "Add the missing prices", "values": {},
               "href": "/settings?section=currencies&tab=rates" if all(rates) else "/investments/prices"}
    return {**out, "text": "to see this month’s result" if period_key == "month" and current else "to see the result"}


def spending(total: Decimal, prior: Decimal | None, prior_label: str, period_key: str, current: bool) -> dict:
    """Where did my money go? Told as money out against the period before (3S4)."""
    when = _when(period_key, current)
    if not total:
        return sentence("No money went out " + when + ".")
    if prior:
        gap = spending_change(total, prior)
        if abs(gap) >= 1:
            return sentence("You spent {amt} " + when + ", {gap} " + ("more" if gap > 0 else "less") + " than {label}.",  # not money
                            amt=fmt(total, 0), gap=fmt(abs(gap), 0), label=prior_label)
    return sentence("You spent {amt} " + when + ".", amt=fmt(total, 0))


def spending_calendar(days_spent: int, days: int, biggest: Decimal, on: str) -> dict:
    """On how many days did I spend, and which day was the biggest? (IV-11AJ2, the Calendar tab)"""
    if not days_spent:
        return sentence("No spending in this month.")
    return sentence("You spent on {n} of {d} days. The biggest day was {amt} on {on}.", n=days_spent, d=days,
                    amt=fmt(biggest, 0), on=on)


def report_detail(summary: dict) -> dict:
    """IV-11AJ4: a report detail leads with its total and the dates it covers ("+124,450 between 1 Oct and 14 Dec")."""
    if not summary["count"]:
        return sentence("Nothing in this period.")
    if summary["total"] is None:
        return sentence("{n} transactions between {first} and {last}.", n=summary["count"], first=summary["first"],
                        last=summary["last"])
    return sentence("{amt} between {first} and {last}.", amt=fmt(summary["total"], 0, signed=True),
                    first=summary["first"], last=summary["last"])


def count(n: int, one: str, many: str, none: str) -> dict:
    """A page that lists things states how many (A05: a plain fact, never what the tab is for)."""
    if not n:
        return sentence(none)
    return sentence(one) if n == 1 else sentence(many, n=n)


def recurring(monthly_out: Decimal, income: Decimal | None) -> dict:
    """What do my bills take? Told against income when income is known (IV-12Y4)."""
    if monthly_out <= ZERO:
        return sentence("No bills or subscriptions yet.")
    percent = Ratio("fixed_costs_to_income", monthly_out, income).percent
    if percent is not None:
        return sentence("Your bills take {amt} a month, {n}% of your income.", amt=fmt(monthly_out, 0), n=f"{percent:.0f}")
    return sentence("Your bills take {amt} a month.", amt=fmt(monthly_out, 0))


def upcoming(left: Decimal, month: str, days: int) -> dict:
    """What do I still have to pay this month, and on which days? (NF-7AR)"""
    if left <= ZERO:
        return sentence("Nothing left to pay in {when}.", when=month)
    if days == 1:
        return sentence("{amt} left to pay in {when}, on 1 day.", amt=fmt(left, 0), when=month)
    return sentence("{amt} left to pay in {when}, on {n} days.", amt=fmt(left, 0), when=month, n=days)


def loans(still_to_pay: Decimal, n: int) -> dict:
    """How much do I still owe on loans? (IV-12Y4)"""
    if not n:
        return sentence("No loans to pay.")
    if n == 1:
        return sentence("{amt} left to pay on 1 loan.", amt=fmt(still_to_pay, 0))
    return sentence("{amt} left to pay on {n} loans.", amt=fmt(still_to_pay, 0), n=n)


def reserves(months: Decimal | None, has_fund: bool) -> dict:
    """How long would my emergency fund last? (IV-12Y4)"""
    if not has_fund:
        return sentence("Set up an emergency fund to see how long it lasts.")
    if months is None:
        return sentence("Record a month of income or spending to measure your emergency fund.")
    return sentence("Your emergency fund covers {n} months.", n=f"{months:.1f}")


def held_for_others(held: Decimal, people: int) -> dict:
    """How much of my money is someone else's? (IV-12Y4)"""
    if held <= ZERO:
        return sentence("You hold no money for others.")
    if people == 1:
        return sentence("You hold {amt} for 1 person.", amt=fmt(held, 0))
    return sentence("You hold {amt} for {n} people.", amt=fmt(held, 0), n=people)


def currencies(n: int, value: Decimal, unrealized: Decimal, complete: bool) -> dict:
    """What is my foreign money worth? (IV-12Y4: one plain sentence, not the page's definitions)"""
    if not n:
        return sentence("No accounts use another currency yet.")
    if not complete:
        return sentence("A rate is missing, so your foreign money cannot be valued.")
    if unrealized > ZERO:
        return sentence("Your foreign money is worth {amt}, {gain} more than it cost.", amt=fmt(value, 0), gain=fmt(unrealized, 0))
    if unrealized < ZERO:
        return sentence("Your foreign money is worth {amt}, {gain} less than it cost.", amt=fmt(value, 0), gain=fmt(-unrealized, 0))
    return sentence("Your foreign money is worth {amt}.", amt=fmt(value, 0))


def payday(available: Decimal | None, unassigned: Decimal | None, enabled: bool, assigned: Decimal | None = None) -> dict:
    """How do I share out the cash I already have? (IV-12Q1)"""
    if available is None:
        return sentence("Add current exchange rates to share out your cash.")
    if not enabled:
        return sentence("Turn on cash funding to share out {amt}.", amt=fmt(available, 0))
    if unassigned is not None and unassigned < ZERO:
        return sentence("This plan needs {amt} more than the cash you have.", amt=fmt(-unassigned, 0))
    return sentence("Confirm to give {amt} a job; {left} stays unassigned.", amt=fmt(assigned or ZERO, 0),
                    left=fmt(unassigned or ZERO, 0))


def forecast_inputs(subjects: int) -> dict:
    """Can I trust the forecast's inputs? (IV-12Q2) Counted by account or currency, as the rows are."""
    if not subjects:
        return sentence("Nothing behind the forecast is old or missing.")
    if subjects == 1:
        return sentence("One account or currency behind the forecast needs a look.")
    return sentence("{n} accounts or currencies behind the forecast need a look.", n=subjects)


def scenario(changed: bool, plan_low: Decimal | None, diff: Decimal | None,
             low: Decimal | None = None, month: str = "") -> dict:
    """What would this change do to my lowest point ahead? (IV-12Q2) ``low`` and ``month`` are the lowest point with
    the change and the month it falls in: below zero, the headline says how short you would be (BV-7AW)."""
    if plan_low is None:
        return sentence("Add your recurring payments to see what a change would do.")
    if not changed or diff is None:
        return sentence("Your lowest point ahead is {amt}. Pick a change to compare.", amt=fmt(plan_low, 0))
    if low is not None and low < ZERO and month:
        return sentence("You would be {amt} short in {when}.", amt=fmt(-low, 0), when=month)
    if diff < ZERO:
        return sentence("This change lowers your lowest point ahead by {amt}.", amt=fmt(-diff, 0))
    if diff > ZERO:
        return sentence("This change raises your lowest point ahead by {amt}.", amt=fmt(diff, 0))
    return sentence("This change leaves your lowest point ahead where it is.")
