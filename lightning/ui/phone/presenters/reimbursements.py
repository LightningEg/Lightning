"""Reimbursements on the phone (IV-11AM3): what is still owed first, then what came back, each with how far it has come."""
from lightning.reimbursements import still_owed
from lightning.ui import charts


def _category(c, claim):
    """The bought thing's category, for its icon: only when the expense has one."""
    if not claim["expense_id"]:
        return None
    return next((line.category_id for line in c.transactions.get(claim["expense_id"]).lines if line.category_id), None)


def present(request, c, context: dict) -> dict:
    claims = [{**claim, "meter": charts.meter(claim["received"], claim["expected"]), "category_id": _category(c, claim)}
              for claim in context["claims"]]
    waiting = [claim for claim in claims if claim["outstanding"] > 0 or claim["issues"]]
    return {"claims": claims, "waiting": waiting, "paid_back": [claim for claim in claims if claim not in waiting],
            "owed": still_owed(waiting)}
