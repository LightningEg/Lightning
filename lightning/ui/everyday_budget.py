"""The budget that sets itself (owner, 2026-12-26): what its page and its category sheet show, the same on the phone and the PC."""
from __future__ import annotations

from fastapi import Request

from lightning.core.dates import month_of, today
from lightning.workflows import category_limits, everyday_budget

from .budget_exclusions import exclusion_context
from .web import container


def chosen(request: Request) -> everyday_budget.EverydayScreen:
    """The page as its address asks for it: the way, its amount, what was typed over the split, and for how long."""
    asked, c = request.query_params, container(request)
    return everyday_budget.build(c, today(), asked.get("mode", ""), asked.get("value", ""),
                                 exclusion_context(c)["estimate_exclusions"], everyday_budget.typed_amounts(asked),
                                 asked.get("edit") == "1", {"1": True, "0": False}.get(asked.get("only")))


def one_category(request: Request, category_id: int) -> dict | None:
    """One category's limit and the ways to set it. None while no budget sets itself."""
    c, day = container(request), today()
    month, one = month_of(day), c.budgets.one
    if one.rule(month) is None:
        return None
    schedule = c.schedules.view()
    c.budgets._budgetable(category_id)
    row = next((row for some in everyday_budget.limits(c, month, day) for row in some if row.category_id == category_id), None)
    return {"category": c.categories.get(category_id), "limit": category_limits.read(c, month, category_id, schedule=schedule),
            "outside": category_id in c.budgets.one_off_ids(), "row": row, "month": month,
            "usual": one.usual(month, schedule=schedule).get(category_id)}


def suggestions(request: Request, month: str) -> tuple[category_limits.CategoryLimit, ...]:
    """The categories worth a limit, for this month's Budget only."""
    c = container(request)
    return category_limits.suggested(c, month, schedule=c.schedules.view()) if month == month_of(today()) else ()
