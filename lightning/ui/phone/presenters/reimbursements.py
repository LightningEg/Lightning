"""Reimbursements on the phone (IV-11AM3): money back that names no expense yet, what is still
owed, then what came back."""
from lightning.core.dates import today
from lightning.reimbursements import still_owed


def _category(c, claim):
    """The bought thing's category, for its icon: only when the expense has one."""
    if not claim["expense_id"]:
        return None
    return next((line.category_id for line in c.transactions.get(claim["expense_id"]).lines if line.category_id), None)


def present(request, c, context: dict) -> dict:
    claims = [{**claim, "category_id": _category(c, claim)}
              for claim in context["claims"]]
    waiting = [claim for claim in claims if claim["outstanding"] > 0 or claim["issues"]]
    not_linked = c.paybacks.not_linked(today())
    for row in not_linked:
        row["category"] = c.categories.get(row["category_id"]).name
    return {"claims": claims, "not_linked": not_linked, "came_back": c.paybacks.came_back(), "waiting": waiting, "paid_back": [claim for claim in claims if claim not in waiting],
            "owed": still_owed(waiting)}
