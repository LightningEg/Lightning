"""Answers Budget gives on PC and phone alike (IV-12AQ, NF-12AR). Plain functions over services, shared by the PC
routes and the phone screens, so the phone layer never imports ``lightning.ui.routes``."""
from __future__ import annotations

from lightning.core.dates import today
from lightning.planning.salary_day import payday_step, payday_to_plan


def budget_step(c, on=None) -> dict | None:
    """Budget's payday step (IV-12AQ) while the salary that arrived this month has no saved plan, else None."""
    day = on or today()
    salary = payday_to_plan(c.db, c.settings, day)
    step = payday_step(salary, c.funding.preview(day)) if salary else None
    return step and {**step, "enabled": c.funding.enabled}
