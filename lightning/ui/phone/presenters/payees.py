"""The phone's Payees page: the five used most, the rest under Other (owner, 2026-12-24)."""
from __future__ import annotations

SHOWN = 5


def present(request, c, context: dict) -> dict:
    parties, total = context["parties"], context["total_parties"]
    if context.get("query"):
        cut = SHOWN if len(parties) > SHOWN + 1 else len(parties)
        return {"first": parties[:cut], "parties": parties[cut:], "other": len(parties) - cut}
    if total <= SHOWN + 1:
        return {"first": parties, "parties": [], "other": 0}
    place = {name: n for n, name in enumerate(c.transactions.payees_first())}
    first = sorted(c.counterparties.list_all(), key=lambda party: place.get(party["name"], len(place)))[:SHOWN]
    shown = {party["id"] for party in first}
    return {"first": [] if context.get("previous_page") else first, "other": total - SHOWN,
            "parties": [party for party in parties if party["id"] not in shown]}
