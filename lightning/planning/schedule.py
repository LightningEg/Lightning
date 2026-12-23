"""Expand a planned item's schedule into dated payments (pure functions)."""
from __future__ import annotations

import calendar
from dataclasses import replace
from datetime import date, timedelta

from lightning.core.dates import add_months

from .domain import Frequency, PlannedItem, WeekendMove

_MONTH_STEP = {Frequency.MONTHLY: 1, Frequency.QUARTERLY: 3, Frequency.YEARLY: 12}


WEEKEND = {4, 5}  # Friday and Saturday in date.weekday()

# Egypt's public holidays that fall on the same date every year, as (month, day): 7 Jan (Coptic Christmas),
# 25 Jan (Revolution/Police Day), 25 Apr (Sinai Liberation Day), 1 May (Labour Day), 30 Jun (30 June Revolution),
# 23 Jul (Revolution Day), 6 Oct (Armed Forces Day). Holidays set by the moon (Eid al-Fitr, Eid al-Adha, Islamic
# New Year, the Prophet's birthday) and Sham El-Nessim change every year and are NOT here: a dated table for
# them would need yearly upkeep and is out of scope (7I).
PUBLIC_HOLIDAYS = frozenset({(1, 7), (1, 25), (4, 25), (5, 1), (6, 30), (7, 23), (10, 6)})


def is_working_day(day: date) -> bool:
    """Not a Friday, a Saturday or one of Egypt's fixed-date public holidays."""
    return day.weekday() not in WEEKEND and (day.month, day.day) not in PUBLIC_HOLIDAYS


def on_working_day(day: date, move: WeekendMove) -> date:
    """Move a weekend or public-holiday date to the working day before or after it; other days stay."""
    if move == WeekendMove.NONE:
        return day
    step = timedelta(days=-1 if move == WeekendMove.BEFORE else 1)
    while not is_working_day(day):
        day += step
    return day


def scheduled_dates(item: PlannedItem, until: str | date) -> list[tuple[int, str, str]]:
    """(payment number, date on the calendar, due date after the weekend move) up to ``until``.

    The item's own end date and payment count apply to the calendar date; ``until`` to the due date,
    so a payment moved past a month's end falls in the next month."""
    end = until if isinstance(until, date) else date.fromisoformat(until)
    last = date.fromisoformat(item.end_date) if item.end_date else None
    start = date.fromisoformat(item.start_date)
    limit = item.payment_count
    out: list[tuple[int, str, str]] = []
    number = 0
    while True:
        if item.frequency == Frequency.ONCE:
            day = start if number == 0 else None
        elif item.frequency == Frequency.WEEKLY:
            day = start + timedelta(weeks=item.interval_count * number)
        else:
            day = add_months(start, _MONTH_STEP[item.frequency] * item.interval_count * number)
            if item.month_day:
                day = day.replace(day=min(item.month_day, calendar.monthrange(day.year, day.month)[1]))
        if day is None or (last and day > last) or (limit is not None and number >= limit):
            return out
        due = on_working_day(day, item.weekend_move)
        if due > end:
            return out
        number += 1
        out.append((number, day.isoformat(), due.isoformat()))


def payment_dates(item: PlannedItem, until: str | date) -> list[tuple[int, str]]:
    """(payment number, due date) for every payment from the first date up to ``until`` inclusive."""
    return [(number, due) for number, _, due in scheduled_dates(item, until)]


def moved_due_dates(old: PlannedItem, new: PlannedItem, dues, within: int | None = None) -> dict[str, str]:
    """Where each of ``dues`` (dates on the old schedule) falls once an item's day or weekend rule changed.

    A payment keeps its place: rent paid on 5 May is still May's when the rent moves to the 10th. A start moved by up
    to half a period moves every payment with it; a longer move keeps each payment in its own month (or, for a weekly
    item, its nearest week). Another frequency has no such places, so nothing moves.
    A start moved by more than ``within`` days inside its period is another due date, not the same one put right: no
    payment settles a bill that far off, so nothing moves then either."""
    if (old.frequency, old.interval_count) != (new.frequency, new.interval_count) or not dues:
        return {}
    first, start = date.fromisoformat(old.start_date), date.fromisoformat(new.start_date)
    if old.frequency == Frequency.ONCE:
        earlier = 0
    elif old.frequency == Frequency.WEEKLY:
        earlier = round((start - first).days / (7 * old.interval_count))
    else:
        step = _MONTH_STEP[old.frequency] * old.interval_count
        months = 0 if abs((start - first).days) <= 15 * step else (
            (start.year - first.year) * 12 + start.month - first.month)
        if months % step:
            return {}
        earlier = months // step
    if within is not None and not earlier and abs((start - first).days) > within:
        return {}
    until = date.fromisoformat(max(dues)) + timedelta(days=800)
    before = scheduled_dates(replace(old, payment_count=None, end_date=None), until)
    after = {number: due for number, _, due in scheduled_dates(replace(new, payment_count=None, end_date=None), until)}
    place = {day: number for number, day, _ in before} | {due: number for number, _, due in before}
    return {due: after[place[due] - earlier] for due in dues
            if due in place and after.get(place[due] - earlier, due) != due}


def previous_due(item: PlannedItem, due: str) -> str | None:
    """The date one period before ``due``, even before the item's first payment (None for a one-off).

    A payment dated nearer this than ``due`` belongs to the earlier period (7K)."""
    day = date.fromisoformat(due)
    if item.frequency == Frequency.ONCE:
        return None
    if item.frequency == Frequency.WEEKLY:
        return (day - timedelta(weeks=item.interval_count)).isoformat()
    return add_months(day, -_MONTH_STEP[item.frequency] * item.interval_count).isoformat()


def describe(item: PlannedItem) -> str:
    """Plain wording such as "Monthly on day 20", "Yearly on 15 Nov" or "Every 2 weeks from 2026-09-03"."""
    start = date.fromisoformat(item.start_date)
    every = item.interval_count
    if item.frequency == Frequency.ONCE:
        text = f"Once on {item.start_date}"
    elif item.frequency == Frequency.WEEKLY:
        text = ("Weekly" if every == 1 else f"Every {every} weeks") + f" from {item.start_date}"
    elif item.frequency == Frequency.MONTHLY:
        text = ("Monthly" if every == 1 else f"Every {every} months") + f" on day {item.month_day or start.day}"
    elif item.frequency == Frequency.QUARTERLY:
        text = ("Every 3 months" if every == 1 else f"Every {3 * every} months") + f" on day {item.month_day or start.day}"
    else:
        text = ("Yearly" if every == 1 else f"Every {every} years") + f" on {item.month_day or start.day} {start:%b}"
    if item.weekend_move != WeekendMove.NONE:
        text += " · " + ("Previous" if item.weekend_move == WeekendMove.BEFORE else "Next") + " working day if on a weekend or holiday"
    if item.payment_count:
        text += f" · {item.payment_count} payments"
    elif item.end_date:
        text += f" · until {item.end_date}"
    return text
