"""The phone's Add sheet (templates/phone/transactions/form_popup.html): the accounts its From chip can change to, the
bills due, and the usual names and categories its lists open on. Only a new entry has them; editing shows the fields alone (3AY11)."""
from __future__ import annotations

from lightning.core.dates import today
from lightning.accounts.institutions import READY_FIRST
from lightning.rules.import_suggestions import spoken_shops
from lightning.ui.category_marks import mark

USUAL_NAMES = 8


def _entry_accounts(c) -> list:
    """The accounts a hand-entered transaction can go to: every active one that holds money, not a thing you own."""
    return [a for a in c.accounts.list(active_only=True) if a.account_type.value not in ("PHYSICAL_ASSET", "OTHER_ASSET")]


def _plain(amount) -> str:
    """An amount as typed into the field: 95, not 95.00 (the figure is the service's; this only trims the zeros)."""
    text = f"{amount:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _capture_context(c, account) -> dict:
    """What the phone's Add sheet shows besides the fields (3AN3): the accounts its From chip can change to, and the
    usual categories for money out and money in, most used first (computed from this person's history in
    TransactionService.usual_capture_categories; never in the template)."""
    def named(group):
        names = [c.categories.get(category_id).name for category_id in group]
        return [{"id": category_id, "label": c.categories.get(category_id).name if names.count(name) == 1
                 else c.categories.display_name(category_id)} for category_id, name in zip(group, names)]
    from lightning.core.dates import _local_now
    from lightning.planning import bill_state
    hour = _local_now().hour
    # From lists accounts money is paid from (cash and bank), plus the one this sheet is already for.
    spend = [a for a in _entry_accounts(c) if a.account_type.value in ("CASH", "BANK") or a.id == account.id]
    spend_ids = {a.id for a in spend}
    lately = [{"name": p["name"], "kind": p["kind"]} for days in (30, 180) for p in c.transactions.usual_payees(USUAL_NAMES, days)]
    lately += [name for kind in ("out", "in") for ready in READY_FIRST if (name := {"name": ready, "kind": kind}) not in lately]  # not money: a list of names
    return {"entry_accounts": [{"id": a.id, "name": a.name, "institution": a.institution, "kind": a.account_type.value} for a in spend],
            # What the Payee tile's list opens on: the names used most lately, each for the direction it was used in,
            # then the common ready-made ones
            "usual_names": lately,
            "category_marks": {cat.id: marked for cat in c.categories.pickable() if (marked := mark(cat.code))},
            # IV-11U Log again: the two payees paid most often, with what the last payment was (a tap fills it in)
            "log_again": [p | {"amount_text": _plain(p["amount"])} for p in c.transactions.recent_expenses(8)
                          if p["account_id"] in spend_ids][:2],
            # IV-11U: payees whose last expense was split or claimed open those fields again
            "payee_extras": c.transactions.expense_extras(),
            "usual_accounts": {name: a_id for name, a_id in c.transactions.usual_accounts().items() if a_id in spend_ids},
            "bills_due": len(bill_state.unpaid_bills(c.planning, today(), bill_state.SOON_DAYS)),
            "chips_out": named(c.transactions.usual_capture_categories("out", 5, hour=hour)),
            "chips_in": named(c.transactions.usual_capture_categories("in", 5, hour=hour))}


def present(request, c, context: dict) -> dict:
    if context.get("txn_id") is not None:
        return {}
    account = context["account"]
    data = _capture_context(c, account)
    values = context["values"]
    if account.currency == "EGP" and not (context.get("split_categories") or values.get("repeat") or values.get("sms_fp")):
        data["voice_today"] = today().isoformat()
        data["voice_aliases"] = {key: [row["alias"] for row in rows]
                                for key, rows in c.counterparties.aliases_by_counterparty().items()}
        data["voice_shops"] = spoken_shops(c.categories)
        data["voice_history"] = c.transactions.recent_payee_categories()
    return data
