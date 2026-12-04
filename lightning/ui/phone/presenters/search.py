"""The phone's Search (templates/phone/search.html, guideline C03.2): money first, then names, then pages; live as you
type, so the page asks for the results alone as the words change (3AN6). Same matcher as the PC (3AY11)."""
from __future__ import annotations

from collections import Counter

from lightning.ui.search_index import page_results


def _groups(context: dict) -> dict:
    pages, money = [], []
    counts = Counter()
    for row in context["results"]:
        kind = row["kind"]
        # A typed Add action precedes the ranked groups. The empty launcher shows its full list.
        if context["query"] and row.get("match_reason") != "entry":
            counts[kind] += 1  # not money: results per group
            if counts[kind] > 5:
                continue
        if kind in ("Page", "Action"):
            pages.append(row)
        elif kind in ("Person", "Counterparty", "Category", "Account", "Reserve", "Tag", "Investment"):
            money.append(row)
    return {"pages": pages, "money": money}


def phone_results(c, query: str, privacy: bool = False) -> dict:
    found = page_results(c, query, privacy)
    return {**found, **_groups(found), "suggest": _suggestions(c, found)}


def _suggestions(c, context: dict) -> list[str]:
    """IV-11Z (r57 F4): before anything is typed, the four payees paid most often, one tap from their answer."""
    return [] if context["query"] else [row["name"] for row in c.transactions.recent_expenses(4)]


def present(request, c, context: dict) -> dict:
    groups = {**_groups(context), "suggest": _suggestions(c, context)}
    return {**groups, "__template__": "search_results.html"} if request.query_params.get("fragment") else groups
