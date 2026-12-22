"""Needs you on the phone (IV-11AM2): each waiting item as a row a person reads at a glance: an icon, the name itself, its
figure and date, and one verb. Accounts that wait for the same exchange rate are one row, since one rate settles them all.
The items, their order and their count are the shared inbox's; nothing is worked out again here."""
from __future__ import annotations

import re

from lightning.workflows.review import group_of

_RATE = re.compile(r"^(.*) — No ([A-Z]{3})/[A-Z]{3} rate within ")
_KIND_ICONS = {"BILL": "bill", "SUBSCRIPTION": "repeat", "LOAN": "loan"}
_GROUP_ICONS = {"checks": "check", "payments": "calendar", "activity": "message", "budget": "pie", "cash": "cash",
                "prices": "price"}


def _row(item: dict) -> dict:
    show = item.get("show")
    row = {"item": item, "ids": [item["review_id"]] if item.get("review_id") else [], "names": [], "title": item["label"],
           "values": {}, "show": show, "verb": item.get("action") or "Review"}
    if show:
        return {**row, "title": show["name"], "icon": _KIND_ICONS.get(show["kind"], "bill"), "tone": "bad",
                "verb": "Paid" if item.get("action") == "Mark paid" else row["verb"]}
    return {**row, "icon": _GROUP_ICONS.get(group_of(item), "question"),
            "tone": "bad" if item.get("late_days") else "info" if item.get("priority", 2) <= 1 else "plain"}


def rows(items: list[dict]) -> list[dict]:
    out, by_rate = [], {}
    for item in items:
        found = _RATE.match(item["detail"]) if item["label"] == "Missing valuation" else None
        if found is None:
            out.append(_row(item))
            continue
        name, currency = found.group(1), found.group(2)
        key = (currency, item.get("review_state"), item.get("snoozed_until"))
        if key not in by_rate:
            by_rate[key] = {**_row(item), "icon": "cash", "tone": "plain", "verb": "Add", "values": {"currency": currency},
                            "title": "Add the dollar rate" if currency == "USD" else "Add the {currency} rate"}
            out.append(by_rate[key])
        elif item.get("review_id"):
            by_rate[key]["ids"].append(item["review_id"])
        if name not in by_rate[key]["names"]:
            by_rate[key]["names"].append(name)
    return out


def present(request, c, context: dict) -> dict:
    sections = context.get("sections") or [{"key": "", "label": "", "items": context["items"]}]
    return {"rows_by_section": [{"key": s["key"], "label": s["label"], "rows": rows(s["items"])} for s in sections]}
