"""The budget that sets itself (owner, 2026-12-26): what its page and its category sheet show, the same on the phone and the PC."""
from __future__ import annotations

from fastapi import Request

from lightning.core.dates import month_of, today
from lightning.workflows import everyday_budget

from .budget_exclusions import exclusion_context
from .web import container


def chosen(request: Request) -> everyday_budget.EverydayScreen:
    """The page as its address asks for it: the way, its amount, what was typed over the split, and for how long."""
    asked, c = request.query_params, container(request)
    return everyday_budget.build(c, today(), asked.get("mode", ""), asked.get("value", ""),
                                 exclusion_context(c)["estimate_exclusions"], everyday_budget.typed_amounts(asked),
                                 asked.get("edit") == "1", {"1": True, "0": False}.get(asked.get("only")))


def one_category(request: Request, category_id: int) -> dict | None:
    """One category's choice: with the rest, its own amount, or no limit. None while no budget sets itself."""
    c, month = container(request), month_of(today())
    schedule, one = c.schedules.view(), c.budgets.one
    if one.rule(month) is None:
        return None
    c.budgets._budgetable(category_id)
    own = one.everyday_of(month, category_id, schedule=schedule)
    return {"category": c.categories.get(category_id), "own": own,
            "how": "none" if category_id in c.budgets.one_off_ids() else "rest" if own is None else "own",
            "only": any(e.one_off and e.category_id == category_id for e in c.budgets.repo.entries_up_to(month)),
            "share": one.budget(month, schedule=schedule).shares.get(category_id),
            "usual": one.usual(month, schedule=schedule).get(category_id)}
