from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Request

from lightning.core.dates import fmt_date, today
from lightning.core.errors import LightningError, ValidationError
from lightning.core.money import fmt, to_decimal
from lightning.counterparties import MAX_ALIASES_PER_COUNTERPARTY
from lightning.workflows.ai_prompts import counterparty_cleanup_prompt

from ..web import container, redirect, render, settled_save
from .register import resent_guard

router = APIRouter(prefix="/counterparties")


DIRECTORY_PAGE_SIZE = 50
SHOWN = 5   # then Other opens the rest (owner, 2026-12-24); six fit as they are


def _directory_page(c, request, parties, query=""):
    """One page of names: ``first``, the five used most (of a search, its first five), and ``parties``, the ones under
    Other. A later page of Other has no first five."""
    fold = len(parties) > SHOWN + 1  # not money: a count of rows
    if fold and not query:
        place = {name: n for n, name in enumerate(c.transactions.payees_first())}
        first = sorted(parties, key=lambda party: place.get(party["name"], len(place)))[:SHOWN]
        shown = {party["id"] for party in first}
        parties = [*first, *(party for party in parties if party["id"] not in shown)]
    try:
        page = int(request.query_params.get("page", "1"))
    except ValueError:
        page = 1
    last = max(1, (len(parties) + DIRECTORY_PAGE_SIZE - 1) // DIRECTORY_PAGE_SIZE)  # not money: page count
    page = min(max(1, page), last)
    start = (page - 1) * DIRECTORY_PAGE_SIZE  # not money: page offset
    def link(number):
        return "/counterparties?" + urlencode({"q": query, "page": number})
    here = parties[start:start + DIRECTORY_PAGE_SIZE]  # not money: page slice
    cut = 0 if page > 1 else SHOWN if fold else len(here)
    return {"first": here[:cut], "parties": here[cut:], "other": len(parties) - cut,  # not money: a count of rows
            "previous_page": link(page - 1) if page > 1 else "",  # not money: page number
            "next_page": link(page + 1) if page < last else ""}  # not money: page number


@router.get("")
async def list_counterparties(request: Request):
    c = container(request)
    query = " ".join(request.query_params.get("q", "").split())
    all_parties = c.counterparties.list_all()
    known = c.counterparties.aliases_by_counterparty()
    suggestions = c.counterparties.suggestions(query, limit=10) if query else []
    suggested_names = {name.casefold() for name, _ in suggestions}
    parties = [party for party in all_parties if not query or
               query.casefold() in party["name"].casefold() or
               any(query.casefold() in item["alias"].casefold() for item in known.get(party["id"], ())) or
               party["name"].casefold() in suggested_names]
    categories = c.categories.pickable()
    offered = c.transactions.offered_categories()
    own = [party for party in all_parties if offered.get(party["name"], {}).get("total", 1)]   # not the ready-made ones
    return render(request, "counterparties.html", **_directory_page(c, request, parties, query), categories=categories, query=query,
                  total_parties=len(all_parties), search_suggestions=suggestions,
                  category_labels={item.id: c.categories.display_name(item.id) for item in categories},
                  aliases_by_id=known,
                  alias_limit=MAX_ALIASES_PER_COUNTERPARTY, usual=offered,
                  merge_choices=[party for party in all_parties if party["active"]],
                  cleanup_prompt=counterparty_cleanup_prompt(own, known) if sum(1 for p in own if p["active"]) > 1 else "")  # not money: counts


@router.post("")
async def create_counterparty(request: Request):
    c = container(request)
    form = await request.form()
    name = str(form.get("name", "")).strip()
    raw_category_id = str(form.get("default_category_id", "")).strip()
    action = str(form.get("counterparty_action", ""))
    counterparty_id = str(form.get("counterparty_id", "")).strip()
    alias_id = str(form.get("alias_id", "")).strip()
    alias = str(form.get("alias", "")).strip()
    def show_form(*, error=None):
        parties = c.counterparties.list_all()
        categories = c.categories.pickable()
        context = dict(_directory_page(c, request, parties), total_parties=len(parties), categories=categories,
                       category_labels={item.id: c.categories.display_name(item.id) for item in categories},
                       aliases_by_id=c.counterparties.aliases_by_counterparty(), alias_limit=MAX_ALIASES_PER_COUNTERPARTY,
                       entered_name=name, entered_category_id=raw_category_id)
        if error is not None:
            return render(request, "counterparties.html", status_code=400, error=error, **context)
        resolved = c.counterparties.resolve(name)
        if resolved:
            matches = [{"id": resolved["id"], "name": resolved["name"]}]
        else:
            suggested = {candidate for candidate, _ in c.counterparties.suggestions(name)}
            matches = [{"id": row["id"], "name": row["name"]} for row in parties if row["name"] in suggested]
        return render(request, "counterparties.html", similar_counterparties=matches, exact_existing=bool(resolved),
                      review_required=True, **context)

    try:
        category_id = int(raw_category_id) if raw_category_id else None
        if category_id is not None and category_id not in {item.id for item in c.categories.pickable()}:
            raise ValidationError("Choose one of the suggested categories.")
        if not action:
            return show_form()
        with settled_save(request, container(request)):
            if action == "rename":
                selected = c.counterparties.get(int(counterparty_id))
                c.counterparties.rename(int(counterparty_id), name, category_id)
                return redirect("/counterparties", f"Updated {selected['name']}.")
            elif action.startswith("kind:"):
                selected = c.counterparties.get(int(counterparty_id))
                if not selected:
                    raise ValidationError("Choose a saved payee.")
                kind = action.split(":", 1)[1]
                c.counterparties.set_kind(int(counterparty_id), kind)
                return redirect("/counterparties", f"{selected['name']} is now marked as a {'person' if kind == 'PERSON' else 'business'}.")
            elif action == "activate":
                c.counterparties.set_active(int(counterparty_id), True)
                return redirect("/counterparties", "Payee activated.")
            elif action == "delete":
                selected = c.counterparties.get(int(counterparty_id))
                archived = c.counterparties.delete_or_archive(int(counterparty_id))
                message = (f"{selected['name']} is in transaction history, so it was archived."
                           if archived else f"Deleted {selected['name']} and its aliases.")
                return redirect("/counterparties", message)
            elif action == "add_alias":
                selected = c.counterparties.get(int(counterparty_id))
                if not selected:
                    raise ValidationError("Choose a saved payee.")
                c.counterparties.add_alias(int(counterparty_id), alias)
                return redirect("/counterparties", f"Added alias for {selected['name']}.")
            elif action == "rename_alias":
                selected = c.counterparties.get(int(counterparty_id))
                if not selected:
                    raise ValidationError("Choose a saved payee.")
                c.counterparties.rename_alias(int(counterparty_id), int(alias_id), alias)
                return redirect("/counterparties", f"Updated alias for {selected['name']}.")
            elif action == "remove_alias":
                selected = c.counterparties.get(int(counterparty_id))
                if not selected:
                    raise ValidationError("Choose a saved payee.")
                c.counterparties.remove_alias(int(counterparty_id), int(alias_id))
                return redirect("/counterparties", f"Removed alias from {selected['name']}.")
            elif action == "merge":
                if getattr(c, "is_journal", False):
                    raise ValidationError("Merging names is not available while your records are lent. Do it on the home PC.")
                result = c.counterparties.merge(int(counterparty_id), int(str(form.get("merge_into", "")).strip().removeprefix("counterparty:") or 0))
                note = f" {result['source']} is archived because something still uses it." if result["archived"] else ""
                return redirect("/counterparties", f"Merged {result['source']} into {result['target']}.{note}")
            elif action == "create":
                c.counterparties.create(name, category_id, kind=str(form.get("kind", "")).strip().upper() or None)
            elif action.startswith("existing:"):
                selected_id = int(action.split(":", 1)[1])
                selected = c.counterparties.get(selected_id)
                suggestions = {candidate for candidate, _ in c.counterparties.suggestions(name)}
                resolved = c.counterparties.resolve(name)
                if not selected or (selected["name"] not in suggestions and (not resolved or resolved["id"] != selected_id)):
                    raise ValidationError("Choose one of the displayed matches, or create a new payee.")
                c.counterparties.add_alias(selected_id, name)
                if category_id is not None:
                    c.counterparties.set_default_category(selected_id, category_id)
            else:
                return show_form()
    except (ValueError, LightningError) as exc:
        return show_form(error=str(exc) if isinstance(exc, ValueError) else exc.message)
    return redirect("/counterparties", f"Saved {name}.")


@router.get("/{counterparty_id:int}")
async def counterparty_page(request: Request, counterparty_id: int):
    """A page per counterparty (7T2): money with them by month, plans, reserves, claims, money held, aliases, rules."""
    c = container(request)
    try:
        page = c.linked.counterparty(counterparty_id)
    except LightningError as exc:
        return redirect("/counterparties", exc.message)
    return render(request, "counterparty.html", page=page, party=page["party"], **_people_money_forms(c))


def _people_money_forms(c) -> dict:
    """NF-12G6: what Lend, Paid back and Forgive offer: your bank and cash accounts, and the spending categories."""
    from lightning.accounts.domain import AccountType
    accounts = [{"id": a.id, "label": a.label} for a in c.accounts.list(active_only=True)
                if a.account_type in (AccountType.BANK, AccountType.CASH) and a.currency == c.base_currency]
    categories = [{"id": cat.id, "label": c.categories.display_name(cat.id)}
                  for cat in c.categories.pickable() if cat.movement.value == "OUTFLOW" and not cat.is_system
                  and cat.family.value != "INVESTMENT"]
    gifts = next((cat.id for cat in c.categories.pickable() if cat.code == "EXP.PERSONAL.GIFTS"), None)
    return {"lend_accounts": accounts, "forgive_categories": categories, "forgive_default": gifts,
            "today_iso": fmt_date(today())}


def _people_money_call(c, counterparty_id: int, action: str, form) -> str:
    """Post one transaction per delivery of a form, inside the route's settled save."""
    day, amount = str(form.get("day", "")), str(form.get("amount", ""))
    field = "category_id" if action == "forgive" else "account_id"
    target = str(form.get(field, ""))
    payload = {"action": action, "person": counterparty_id, "day": day, "amount": amount, field: target}
    submission = None if getattr(c, "is_journal", False) else str(form.get("submission", ""))
    if c.transactions.submitted(submission, payload) is not None:
        return "Saved."

    target_id = int(target)
    with resent_guard(c, form):
        if action == "lend":
            txn = c.people_money.lend(day, counterparty_id, target_id, amount)
            message = "Lent {amt}."
        elif action == "repay":
            txn = c.people_money.repay(day, counterparty_id, target_id, amount)
            message = "Paid back {amt}."
        else:
            txn = c.people_money.forgive(day, counterparty_id, amount, target_id)
            message = "Forgave {amt}."
    if submission:
        c.transactions.remember_submission(submission, payload, txn.id)
    return message.replace("{amt}", fmt(to_decimal(amount, "amount"), 2))


def _people_money_refused(counterparty_id: int, action: str, exc: Exception):
    back = f"/counterparties/{counterparty_id}"
    if isinstance(exc, LightningError):
        return redirect(back, exc.message)
    return redirect(back, "Choose a category." if action == "forgive" else "Choose an account or a category.")


@router.post("/{counterparty_id:int}/lend")
async def lend_to_person(request: Request, counterparty_id: int):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, c):
            message = _people_money_call(c, counterparty_id, "lend", form)
    except (ValueError, TypeError, LightningError) as exc:
        return _people_money_refused(counterparty_id, "lend", exc)
    return redirect(f"/counterparties/{counterparty_id}", message)


@router.post("/{counterparty_id:int}/repay")
async def repaid_by_person(request: Request, counterparty_id: int):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, c):
            message = _people_money_call(c, counterparty_id, "repay", form)
    except (ValueError, TypeError, LightningError) as exc:
        return _people_money_refused(counterparty_id, "repay", exc)
    return redirect(f"/counterparties/{counterparty_id}", message)


@router.post("/{counterparty_id:int}/forgive")
async def forgive_person(request: Request, counterparty_id: int):
    c = container(request)
    form = await request.form()
    try:
        with settled_save(request, c):
            message = _people_money_call(c, counterparty_id, "forgive", form)
    except (ValueError, TypeError, LightningError) as exc:
        return _people_money_refused(counterparty_id, "forgive", exc)
    return redirect(f"/counterparties/{counterparty_id}", message)
