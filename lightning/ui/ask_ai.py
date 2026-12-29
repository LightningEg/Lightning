"""The Ask AI window's choices: what it opens on for a page, and the dates a chosen "When?" stands for.
The file itself is built by lightning.workflows.ask_ai; the window is partials/ask_ai.html."""
from __future__ import annotations

import re
from datetime import date, timedelta

from lightning.core.dates import month_of
from lightning.ui.date_text import month_short
from lightning.ui.periods import Period, parse_period
from lightning.workflows.ask_ai import PAGE_TOPICS
from lightning.workflows.ask_ai_words import PASTE_LINE

# (topic, its name in English and Arabic, its icon in partials/rows.html); Other opens the three below it.
TILES = (("spending", ("Spending", "المصاريف"), "bill"), ("investments", ("Investments", "الاستثمار"), "invest"),
         ("accounts", ("Accounts", "الحسابات"), "bank"), ("everything", ("Everything", "كل شيء"), "layers"),
         ("other", ("Other", "حاجة تانية"), "dots"))
OTHERS = (("budget", ("Budget", "الميزانية")), ("payday", ("Until payday", "لحد القبض")), ("own", ("My question", "سؤالي أنا")))
ALL, OTHER_DATES = ("All", "الكل"), ("Other", "تاني")


def _year(today: date) -> int:
    """This year, and in January the year that has just ended."""
    return today.year if today.month > 1 else today.year - 1  # not money: a year


def window(query, today: date, locale: str, tab: str | None = None) -> dict:
    """What the window shows, set to the tab's own topic and the dates the page's address carries (else the year)."""
    now = month_of(today)
    before, year = month_of(today.replace(day=1) - timedelta(days=1)), str(_year(today))  # not money: dates
    period, month = str(query.get("period", "") or ""), str(query.get("month", "") or "")
    start, end = (str(query.get(key, "") or "")[:7] for key in ("date_from", "date_to"))
    when = "all" if period == "all" else "other" if period == "custom" and start and end else year
    if month and period in ("", "month"):
        when = month if month in (now, before) else "other"
        start = end = month
    if when != "other":
        start, end = f"{year}-01", now
    topic = PAGE_TOPICS.get(tab or "", "everything")
    other = topic if topic in dict(OTHERS) else ""
    lang = int(locale == "ar")
    return {"tiles": [(key, name[lang], icon) for key, name, icon in TILES], "others": [(key, name[lang]) for key, name in OTHERS],
            "topic": "other" if other else topic, "other": other or OTHERS[0][0],
            "whens": ((now, month_short(now, locale)), (before, month_short(before, locale)), (year, year), ("all", ALL[lang]),
                      ("other", OTHER_DATES[lang])),
            "when": when, "date_from": start, "date_to": end, "line": PASTE_LINE["ar" if lang else "en"]}


def topic_of(form) -> str:
    topic = str(form.get("topic", "everything"))
    return str(form.get("other", OTHERS[0][0])) if topic == "other" else topic


def period_of(form, today: date, first_activity: str | None) -> Period:
    """The dates of the chosen "When?"; a payday question is always about this month."""
    when = str(form.get("when", "") or _year(today))
    if topic_of(form) == "payday":
        when = month_of(today)
    if when == "all":
        asked = {"period": "all"}
    elif re.fullmatch(r"\d{4}-\d{2}", when):
        asked = {"period": "month", "month": when}
    elif re.fullmatch(r"\d{4}", when):
        asked = {"period": "custom", "date_from": f"{when}-01", "date_to": f"{when}-12"}
    else:
        asked = {"period": "custom", "date_from": form.get("date_from", ""), "date_to": form.get("date_to", "")}
    return parse_period(asked, today, first_activity)
