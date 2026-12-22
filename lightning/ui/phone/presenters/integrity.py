"""Data checks on the phone (IV-11AM3): each check asked as the question it answers, and what an unfinished one waits for."""
from __future__ import annotations

from datetime import date

from lightning.core.dates import fmt_date, month_of, today
from lightning.ui import status

QUESTIONS = {
    "No cash account is below zero": "Is any account below zero?",
    "Profile-currency cash moves at face value": "Is all your cash counted at its face value?",
    "Budget actual equals categorized spending": "Does your budget count all your spending?",
    "Free cash matches your entries": "Is your free cash right?",
    "Month-to-date net-worth bridge": "Did your net worth change correctly?",
    "Units held match your entries": "Do your holdings match your entries?",
    "Nothing was sold that was not held": "Was anything sold that you did not own?",
    "Sales match your entries": "Do your sales match your entries?",
}


def present(request, c, context: dict) -> dict:
    checks, day = context["checks"], context["as_of"]
    unfinished = any(check.status == "INCOMPLETE" for check in checks)
    missing = [{"reason": text.rpartition(" — ")[2]} for text in c.reporting.net_worth(day).unvalued] if unfinished else []
    is_today = day == fmt_date(today())
    return {"questions": QUESTIONS, "is_today": is_today,
            "gap": status.result_gap(missing, "month", month_of(date.fromisoformat(day)) == month_of(today()))}
