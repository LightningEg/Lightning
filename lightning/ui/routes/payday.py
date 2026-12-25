from fastapi import APIRouter, Request

from lightning.core.errors import LightningError
from lightning.core.dates import today
from lightning.planning.funding import payday_relations
from lightning.planning.salary_day import review_identity, salary_review, suggested_amounts
from .. import kpis, status
from ..expected import expected_by_payday
from ..web import container, redirect, render, settled_save

router = APIRouter(prefix="/payday")


@router.get("")
async def payday(request: Request):
    c = container(request)
    return _page(request, c)


def _typed(form) -> tuple[dict, dict]:
    """The amounts of the Confirm form: category and reserve id to what was typed."""
    return ({key.removeprefix("category_"): str(value) for key, value in form.items() if key.startswith("category_")},
            {key.removeprefix("reserve_"): str(value) for key, value in form.items() if key.startswith("reserve_")})


def _page(request, c, typed=None, **extra):
    """IV-12Q1: one short step. The Lead is the cash to share out; the proposal, its bar and Confirm sit beside it."""
    allocation = c.funding.preview_with(*typed) if typed else c.funding.preview()
    lead, split = kpis.payday(allocation)
    pr = allocation["proposal"]
    forecast = c.forecaster.forecast()
    bill_rows = [(p, c.planning.amount_in_base(p, p.still_owed, forecast.as_of), c.planning.old_rate(p.item, forecast.as_of)) for p in [*forecast.payments_due_now, *forecast.payments_before_income]]
    relations = payday_relations(allocation, forecast, c.position.at(forecast.as_of))
    return render(request, "planning/payday.html", enabled=c.funding.enabled, allocation=allocation, relations=relations,
                  forecast=forecast, bill_rows=bill_rows, expected=expected_by_payday(forecast), lead=lead, split=split, changed=bool(typed),
                  status=status.payday(pr["available_before"], pr["unassigned"], c.funding.enabled, pr["assigned"]), **extra)


@router.post("/enable")
async def enable(request: Request):
    c = container(request)
    form = await request.form()
    with settled_save(request, c, undo_label='Cash funding preference'):
        c.settings.set("cash_funding_enabled", "1" if form.get("enabled") == "1" else "0")
    return redirect("/payday", "Cash funding preference saved.")


@router.post("/amounts")
async def amounts(request: Request):
    """NF-12AW: the person's own amounts, shown in the list and its bar before anything is saved."""
    c = container(request)
    form = await request.form()
    try:
        return _page(request, c, typed=_typed(form))
    except LightningError as exc:
        return _page(request, c, status_code=400, error=exc.message)


@router.post("/apply")
async def apply(request: Request):
    """Share out the amounts as typed. The phone's one button also turns cash funding on, in the same save (NF-12AW)."""
    c = container(request)
    form = await request.form()
    amounts, reserves = _typed(form)
    try:
        with settled_save(request, c):
            if form.get("turn_on") == "1" and not c.funding.enabled:
                c.settings.set("cash_funding_enabled", "1")
            c.funding.apply(str(form.get("fingerprint", "")), amounts, reserves)
    except LightningError as exc:
        return _page(request, c, status_code=400, error=exc.message)
    return redirect("/payday", "Cash assigned. No money moved between accounts.")


def _back(form) -> str:
    back = str(form.get("back", "/budget"))
    return back if back in ("/budget", "/plan") else "/budget"


@router.post("/confirm")
async def confirm(request: Request):
    """IV-12AQ: Budget's one step. Confirm gives the proposal its jobs as suggested and, when cash funding is off,
    turns it on in the same save; the message says so. No money moves between accounts."""
    c = container(request)
    form = await request.form()
    turned_on = not c.funding.enabled
    amounts, reserves = suggested_amounts(c.funding.preview())
    try:
        with settled_save(request, c):
            if turned_on:
                c.settings.set("cash_funding_enabled", "1")
            c.funding.apply(str(form.get("fingerprint", "")), amounts, reserves)
    except LightningError as exc:
        return redirect(_back(form), exc.message)
    message = "This month is planned. No money moved between accounts."
    if turned_on:
        message = "This month is planned and cash funding is on. No money moved between accounts."
    return redirect(_back(form), message)


@router.post("/not-now")
async def not_now(request: Request):
    """IV-12AQ: the payday step goes until next month's salary; the salary's reminder counts as reviewed."""
    c = container(request)
    form = await request.form()
    salary = salary_review(c.db, today())
    if salary:
        from lightning.workflows.review import ReviewInbox
        with settled_save(request, c):
            ReviewInbox(c).decide(review_identity(salary), "reviewed", today())
    return redirect(_back(form), "Payday plan skipped this month. Plan it any time from Plan.")
