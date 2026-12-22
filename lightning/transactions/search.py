"""Read-only transaction search, tags and capture suggestions.

The facade supplies its existing policy constants on each call. No posting,
revision, submission or save ownership belongs to this module.
"""
from datetime import timedelta

from lightning.categories.domain import Movement
from lightning.core.memo import request_cached
from lightning.core.dates import fmt_date, parse_date, today

from .domain import TxnFilter
from .tags import normalize as normal_tag, tags_in


@request_cached
def _tag_index(repo) -> dict[str, list[int]]:
    """Index posted notes once when a page needs both tag counts and matching transactions."""
    index = {}
    for row in repo.db.all("SELECT id, notes FROM transactions WHERE status='POSTED' AND instr(notes, '#') > 0"):
        for tag in tags_in(row["notes"]):
            index.setdefault(tag, []).append(row["id"])
    return index


def tag_transaction_ids(repo, tag: str) -> set[int]:
    """Posted transactions whose notes carry the tag (#eid matches #Eid, never #eid2026)."""
    tag = normal_tag(tag)
    return set(_tag_index(repo).get(tag, ())) if tag else set()


def tags(repo) -> list[tuple[str, int]]:
    """Every tag in use, with how many posted transactions carry it, most used first."""
    counts = ((tag, len(ids)) for tag, ids in _tag_index(repo).items())
    return sorted(counts, key=lambda item: (-item[1], item[0]))


def search_ids(repo, text: str, *, category_labels: dict[int, str] | None = None) -> set[int]:
    """Transaction ids matching a search (posted ones)."""
    clause, params = repo._where(TxnFilter(search=text, category_labels=category_labels))
    return {int(row["id"]) for row in repo.db.all(f"SELECT t.id FROM transactions t WHERE {clause}", tuple(params))}


def usual_categories(repo, *, window: int, minimum: int, days: int) -> dict[str, dict]:
    """The category each counterparty is usually filed under, when it has one: picked in at least
    3 of its last 5 transactions in the 180 days before its newest, or in all of them while it has
    2 to 4. {name: {category_id, count, total}}."""
    tally: dict[str, dict[int, list]] = {}
    totals: dict[str, set] = {}
    newest: dict = {}
    for row in repo.recent_categories(window):
        name = row["counterparty"]
        day = parse_date(row["date"])
        newest.setdefault(name, day)  # rows come newest first
        if (newest[name] - day).days > days:
            continue
        seen = tally.setdefault(name, {})
        totals.setdefault(name, set()).add(row["id"])
        entry = seen.setdefault(row["category_id"], [0, (row["date"], row["id"])])
        entry[0] += 1
        entry[1] = max(entry[1], (row["date"], row["id"]))
    usual = {}
    for name, seen in tally.items():
        category_id, (count, _) = max(seen.items(), key=lambda kv: (kv[1][0], kv[1][1]))
        total = len(totals[name])
        # A split can give several categories the same majority. Never choose by database row order.
        if sum(1 for votes, _ in seen.values() if votes == count) > 1:
            continue
        if count >= minimum or (2 <= total < window and count == total):
            usual[name] = {"category_id": category_id, "count": count, "total": total}
    return usual


def usual_accounts(repo, *, window: int, minimum: int, days: int) -> dict[str, int]:
    """The account each counterparty is usually paid from or into: the same habit rule as `usual_categories` (3 of its
    last 5, or all of them while it has 2 to 4, within 180 days of its newest). {name: account_id}."""
    tally: dict[str, dict[int, int]] = {}
    totals: dict[str, int] = {}
    newest: dict = {}
    for row in repo.recent_accounts(window):
        name = row["counterparty"]
        day = parse_date(row["date"])
        newest.setdefault(name, day)  # rows come newest first
        if (newest[name] - day).days > days:
            continue
        seen = tally.setdefault(name, {})
        seen[int(row["account_id"])] = seen.get(int(row["account_id"]), 0) + 1
        totals[name] = totals.get(name, 0) + 1
    usual = {}
    for name, seen in tally.items():
        account_id, count = max(seen.items(), key=lambda kv: kv[1])
        total = totals[name]
        if count >= minimum or (2 <= total < window and count == total):
            usual[name] = account_id
    return usual


def usual_capture_categories(repo, categories, kind: str, limit: int, *, days: int, hour: int | None = None) -> list[int]:
    """The categories the Add sheet offers first as chips (3AN3): what this person files money of that kind
    under most often in the last 180 days, then the other categories, everyday personal ones first, until there are
    ``limit``. kind is "out" or "in"; transfers have no category. ``hour`` (local, 0-23) puts what was typed by hand in
    the same part of the day first. Ids only; the page names them."""
    if kind not in ("out", "in"):
        return []
    movement = Movement.OUTFLOW if kind == "out" else Movement.INFLOW
    allowed = [c for c in categories.pickable()
               if c.movement == movement and not c.is_system and c.code != "EXP.SYSTEM.CUSTODY"
               and c.code not in ("EXP.UNACCOUNTED", "INC.UNACCOUNTED")]
    by_id = {c.id: c for c in allowed}
    since = fmt_date(today() - timedelta(days=days))
    band = None if hour is None else ((5, 10) if 5 <= hour <= 10 else (11, 16) if 11 <= hour <= 16 else (17, 22) if 17 <= hour <= 22 else None)
    used = [int(row["category_id"]) for row in repo.category_use(movement.value, since, band)]
    chosen = [category_id for category_id in used if category_id in by_id][:limit]
    # A thin history: a new profile is offered food and transport before investment fees or taxes.
    for category in sorted(allowed, key=lambda c: (not c.code.startswith("EXP.PERSONAL."), c.id)):
        if len(chosen) >= limit:
            break
        if category.id not in chosen and not category.is_root:
            chosen.append(category.id)
    return chosen


def usual_account(repo, candidates: list[int]) -> int | None:
    """The account Add opens on when none was used last (3AN3): the one that took most of this person's own
    entries in the last 90 days among ``candidates``, else the first of them."""
    if not candidates:
        return None
    since = fmt_date(today() - timedelta(days=90))
    for row in repo.account_use(since):
        if int(row["account_id"]) in candidates:
            return int(row["account_id"])
    return candidates[0]
