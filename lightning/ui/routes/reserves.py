from __future__ import annotations


from decimal import Decimal

from fastapi import APIRouter, Request, Response

from lightning.core.dates import month_of, today
from lightning.core.errors import LightningError
from lightning.core.money import ZERO, from_e6
from lightning.core.money import to_decimal
from lightning.transactions.domain import TxnFilter
from lightning.core.refs import DocType, parse_row_id
from lightning.categories.domain import Movement
from lightning.planning.emergency_context import emergency_liquidity_context
from lightning.planning.forecast import emergency_fund
from lightning.planning.domain import PlanKind
from lightning.reserves import EmergencyRefill, effective_after, would_exceed_cash

from lightning.core.figures import FIGURES
from .. import charts, keynotes, kpis, status as page_status
from ..web import container, redirect, render, ui_locale, settled_save
from ..i18n import translate

router = APIRouter(prefix="/reserves")


def _allocate(c, reserve_id: int, amount: str):
    current = c.reserves.get(reserve_id)
    value = to_decimal(amount, "allocated")
    cash = c.reporting.owned_liquid_cash(today())
    assigned = c.reserves.cash_summary(cash)["allocated"]
    next_effective = effective_after(value, current["spent"])
    if would_exceed_cash(assigned, current["effective_allocated"], next_effective, cash):
        raise LightningError("Reserves cannot be more than the cash you own.")
    return c.reserves.allocate(reserve_id, value)


def _with_plan(c, message: str) -> str:
    """A goal or the emergency fund changes what this month must leave: say what that does to the plan."""
    return " ".join(x for x in (message, c.health.plan_note()) if x)


def _context(request: Request, error: str = ""):
    c = container(request)
    reserves = c.reserves.list_active()
    emergency = next((item for item in reserves if item["kind"] == "EMERGENCY"), None)
    # Months of Average monthly income or of Average monthly spending, as Settings › Budget says.
    fund = emergency_fund(c.reserves, c.budgets, month_of(today()), c.schedules.view())
    listed = [item for item in reserves if item["kind"] != "EMERGENCY"]
    # Saving for goals, goal by goal: the same need the budget and the cash forecast count.
    needs = {row["id"]: row["amount"] for row in c.forecaster.goal_needs(month_of(today()))}
    late = {row["id"]: row for row in c.health.goal_reach()}  # goals the plan cannot reach by their date
    for item in listed:
        item["a_month"] = needs.get(item["id"])
        item["late"] = late.get(item["id"])
        item["payments"] = [dict(row) | {"amount": from_e6(row["amount_e6"])}
                            for row in c.reserves.links_for_reserve(item["id"])]
    # Completed dated rows are payment occurrences; undated project goals remain
    # a separate savings-goal workflow.
    completed = [item for item in c.reserves.list_completed() if item.get("due_date")]
    for item in completed:
        item["payments"] = [dict(row) | {"amount": from_e6(row["amount_e6"])}
                            for row in c.reserves.links_for_reserve(item["id"])]
    set_aside = emergency["effective_allocated"] if emergency else ZERO
    emergency_meter = charts.meter(set_aside, fund.target) if fund.target else None
    position = c.position.at(today())
    liquidity_context = emergency_liquidity_context(position)
    # Free cash is the last tile below, so the one note is how long the emergency fund lasts.
    notes = [n for n in (keynotes.emergency(fund),) if n]
    # NF-12AB3 (A09.1): on the PC the months covered is the page's Lead, not an alert, and it opens its working
    lead = None
    if fund.months is not None:
        of = FIGURES[fund.figure].label
        lead = kpis.card("Emergency fund covers", fund.months, kpis.compare(f"Of {of[0].lower() + of[1:]}. The aim is six."),  # not money
                         tone="in" if fund.months >= 6 else "over" if fund.months < 1 else "hold", kind="months",
                         key="emergency", working=fund.working)
    # Refill prompt (PC roadmap P5): below target with free cash to spare, one button moves what fits.
    refill = None
    if fund.target and set_aside < fund.target and position.free_cash and position.free_cash > ZERO:
        fill = EmergencyRefill(set_aside, fund.target)
        room = fill.room(position.free_cash)
        # BT-2AH: the suggestion keeps Expected by payday at or above zero; moving all of it is a separate, explicit choice.
        # IV-12AA2 (owner, 2026-11-10): the filled button offers the plan's monthly top-up, the modest amount; the
        # largest safe amount stays under "Move more". Both say what Expected by payday is afterwards.
        options = c.forecaster.refill_options(today(), room, top_up=fund.top_up)
        safe, move = options["safe"], options["first"]
        refill = {"move": move, "to": fill.to(move), "full": fill.fills(move),
                  "after": options["first_after"], "until": options["until"], "before": options["before"],
                  "is_top_up": ZERO < move < safe,
                  "safe": safe, "safe_to": fill.to(safe), "safe_after": options["safe_after"],
                  "all": room, "all_to": fill.to(room), "all_after": options["all_after"],
                  "all_is_safe": options["all_after"] >= ZERO}
    if refill is not None:
        gap = fill.gap
        # NF-3AZ7: when one move now does not fill the fund, the same refill as instalments after the upcoming needs.
        refill["schedule"] = c.forecaster.refill_schedule(today(), gap, options) if refill["safe"] < gap else []
        # Or the person's own amount, previewed with the same forecast before anything moves.
        raw = str(request.query_params.get("refill_amount", "")).replace(",", "").strip()
        refill["manual"] = None
        if raw:
            try:
                amount = Decimal(raw)
            except ArithmeticError:
                amount = ZERO
            if ZERO < amount <= position.free_cash:
                refill["manual"] = {"amount": amount, "to": fill.to(amount),
                                    "after": c.forecaster.forecast(today(), refill=amount).expected_by_payday}
            refill["manual_raw"] = raw
    bills = c.planning.items((PlanKind.BILL, PlanKind.SUBSCRIPTION))
    goals_set, goals_target, set_aside_total = c.reserves.totals(listed, set_aside)      # IV-11M6: the phone's Set aside hero
    return {"set_aside_total": set_aside_total, "goals_set": goals_set,
            "goals_pct": int(min(goals_set / goals_target, 1) * 100) if goals_target > ZERO else None,  # not money: the ring
            "reserves": listed, "bills": bills, "completed_reserves": completed, "notes": notes, "lead": lead, "emergency_meter": emergency_meter,
            "emergency_set_aside": set_aside, "emergency": emergency, "fund": fund, "refill": refill,
            "pos": position, "liquidity_context": liquidity_context, "error": error,
            "answer": page_status.reserves(fund.months, emergency is not None),
            "counterparties": c.counterparties.list_active(),
            "accounts": [account for account in c.accounts.list(active_only=True)
                         if account.account_type.value in ("CASH", "BANK", "DEPOSIT", "BROKERAGE")],
            "categories": c.categories.pickable(Movement.OUTFLOW, keep=[row["category_id"] for row in listed if row.get("category_id")]),
            "category_parent_names": {cat.id: cat.name for cat in c.categories.tree() if cat.depth == 1}}


@router.get("")
async def list_reserves(request: Request):
    # Reserves live under Cash planning; old links and form redirects land there.
    query = request.url.query
    return redirect("/plan/reserves" + (f"?{query}" if query else ""))


def _match_criteria(form):
    selected = set(form.getlist("match_by"))
    if not selected or selected == {"none"}:
        return (None, None, None)
    if not selected <= {"account", "counterparty", "category"}:
        raise LightningError("Choose valid matching criteria.")
    ids = []
    for kind in ("counterparty", "category", "account"):
        value = str(form.get(kind + "_id", ""))
        if kind in selected and (not value.isdigit() or int(value) <= 0):
            raise LightningError("Choose a value for every selected matching criterion.")
        ids.append(int(value) if kind in selected else None)
    return tuple(ids)


@router.post("")
async def create_reserve(request: Request):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, c):
            reserve = c.reserves.create(str(form.get("name", "")), str(form.get("target", "")),
                                        "PROJECT", str(form.get("due_date", "")) or None,
                                        str(form.get("recurrence", "NONE")),
                                        *_match_criteria(form))
            allocated = str(form.get("allocated", "")).strip()
            if allocated:
                _allocate(c, reserve["id"], allocated)
    except LightningError as exc:
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(translate(exc.message, ui_locale()), status_code=400, media_type="text/plain")
        return render(request, "reserves.html", status_code=400, **_context(request, exc.message))
    return redirect("/reserves", _with_plan(c, f"Created {reserve['name']}."))


@router.post("/emergency")
async def save_emergency_fund(request: Request):
    c = container(request)
    form = await request.form()
    try:
        salary_target = c.budgets.emergency_fund(month_of(today()), None, schedule=c.schedules.view()).target or ZERO
        amount = str(form.get("allocated", ""))
        existing = next((row for row in c.reserves.list_active() if row["kind"] == "EMERGENCY"), None)
        assigned = c.reserves.cash_summary(c.reporting.owned_liquid_cash(today()))["allocated"]
        value = to_decimal(amount, "allocated")
        old_effective = existing["effective_allocated"] if existing else ZERO
        if would_exceed_cash(assigned, old_effective, value, c.reporting.owned_liquid_cash(today())):
            raise LightningError("Reserves cannot be more than the cash you own.")
        with settled_save(request, container(request)):
            reserve = c.reserves.set_emergency_fund(amount, salary_target)
    except LightningError as exc:
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(translate(exc.message, ui_locale()), status_code=400, media_type="text/plain")
        return render(request, "reserves.html", status_code=400, **_context(request, exc.message))
    if request.headers.get("X-Requested-With") == "fetch":
        return render(request, "reserves.html", **_context(request))
    return redirect("/reserves", _with_plan(c, f"Saved Emergency Fund: {reserve['allocated']} reserved."))


@router.post("/{reserve_id:int}/edit")
async def edit_reserve(request: Request, reserve_id: int):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, container(request)):
            reserve = c.reserves.update(reserve_id, str(form.get("name", "")), str(form.get("target", "")),
                                        str(form.get("due_date", "")) or None,
                                        str(form.get("recurrence", "NONE")),
                                        *_match_criteria(form))
            # NF-12AW: the phone's Change the goal is one form; the PC saves these two on their own.
            if "allocated" in form:
                _allocate(c, reserve_id, str(form["allocated"]))
            if "planned_item_id" in form:
                c.reserves.set_planned_item(reserve_id, _bill_id(form))
    except LightningError as exc:
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(translate(exc.message, ui_locale()), status_code=400, media_type="text/plain")
        return redirect("/reserves", exc.message)
    if request.headers.get("X-Requested-With") == "fetch":
        return render(request, "reserves.html", **_context(request))
    return redirect("/reserves", _with_plan(c, f"Saved {reserve['name']}."))


def _bill_id(form) -> int | None:
    value = str(form.get("planned_item_id", "")).strip()
    if len(value) > 19:
        raise LightningError("Choose an active bill or subscription.")
    return parse_row_id(value, "planned_item_id", "Choose an active bill or subscription.", blank=True)


@router.post("/{reserve_id:int}/bill")
async def reserve_bill(request: Request, reserve_id: int):
    c = container(request)
    form = await request.form()
    try:
        selected = _bill_id(form)
        with settled_save(request, c):
            c.reserves.set_planned_item(reserve_id, selected)
    except LightningError as exc:
        return redirect("/reserves", exc.message)
    return redirect("/reserves", "Bill reserve updated.")


@router.post("/{reserve_id:int}/allocate")
async def allocate_reserve(request: Request, reserve_id: int):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, container(request)):
            amount = str(form.get("allocated", ""))
            if "add" in form:  # NF-12AW: the phone asks how much to add, not for the new total
                more = to_decimal(str(form["add"]), "Amount")
                if more <= ZERO:
                    raise LightningError("Enter an amount above zero.")
                amount = str(c.reserves.get(reserve_id)["allocated"] + more)
            reserve = _allocate(c, reserve_id, amount)
    except LightningError as exc:
        if request.headers.get("X-Requested-With") == "fetch":
            return Response(translate(exc.message, ui_locale()), status_code=400, media_type="text/plain")
        return redirect("/reserves", exc.message)
    if request.headers.get("X-Requested-With") == "fetch":
        return render(request, "reserves.html", **_context(request))
    return redirect("/reserves", _with_plan(c, f"Updated cash assigned to {reserve['name']}."))


@router.post("/{reserve_id:int}/complete")
async def complete_reserve(request: Request, reserve_id: int):
    c = container(request)
    try:
        with settled_save(request, container(request)):
            reserve = c.reserves.complete(reserve_id)
    except LightningError as exc:
        return redirect("/reserves", exc.message)
    return redirect("/reserves", _with_plan(c, f"Completed {reserve['name']}; its assigned cash is free again."))


@router.post("/{reserve_id:int}/delete")
async def delete_reserve(request: Request, reserve_id: int):
    c = container(request)
    try:
        with settled_save(request, c):
            name = c.reserves.get(reserve_id)["name"]
            c.reserves.remove(reserve_id)
    except LightningError as exc:
        return redirect("/reserves", exc.message)
    return redirect("/reserves", _with_plan(c, f"Deleted {name}; its assigned cash is free again."))


@router.get("/{reserve_id:int}/payments")
async def reserve_payments(request: Request, reserve_id: int):
    c = container(request)
    reserve = c.reserves.get(reserve_id)
    payments, _ = c.transactions.find(TxnFilter(types=[DocType.OUT], limit=100))
    return render(request, "reserve_payments.html", reserve=reserve, payments=payments)


@router.post("/{reserve_id:int}/payments")
async def link_reserve_payment(request: Request, reserve_id: int):
    c = container(request)
    form = await request.form()
    try:
        txn_id = int(str(form.get("transaction_id", "")))
        with settled_save(request, container(request)):
            c.reserves.set_expense_link(reserve_id, txn_id, str(form.get("amount", "")))
    except (ValueError, LightningError) as exc:
        message = exc.message if isinstance(exc, LightningError) else "Choose a posted expense."
        return redirect(f"/reserves/{reserve_id}/payments", message)
    return redirect("/reserves", "Payment linked; funded and paid amounts have been updated.")
