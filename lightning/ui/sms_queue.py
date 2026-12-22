"""From SMS as one list (phone, owner 2026-12-22): every bank message that still needs a person, oldest first, what each
one's sheet asks, and saving the answer. Shared by the phone's presenter, the sheet's address and the POST that saves it,
so the phone layer never imports the PC routes. The rules of what may be saved stay in ``bank_imports``."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlencode

from lightning.categories.domain import Movement
from lightning.core.errors import LightningError, ValidationError
from lightning.rules.import_suggestions import merchant_category
from lightning.sms_imports import KIND_NOTES, SALARY_ENDING, WALLET_PREFIX, prefill, wallet_name

USUAL = 4  # category chips before More


def enter_url(c, message: dict, back: str = "/sms") -> str:
    """Add, filled from a kept message as far as it can be read: the amount, its day and which way it went, with the
    message itself in Notes. Saving it takes the message off From SMS."""
    found = prefill(message.get("text", ""))
    party = c.counterparties.sms_payee(found["counterparty"])
    values = {"kind": found["kind"], "amount": found["amount"], "date": found["date"] or str(message.get("received", ""))[:10],
              "counterparty": party["name"] if party else found["counterparty"],
              "notes": str(message.get("text", ""))[:200], "sms_fp": str(message.get("id", "")), "return_to": back}
    return "/accounts/add-transaction?" + urlencode({k: v for k, v in values.items() if v})


SKIPPED_WHY = {"declined": "Payment declined", "offer": "Looked like an offer", "read": "Already saved",
               "unclear": "Not read as a payment"}


def skipped(c) -> list[dict]:
    """Skipped messages (NF-12AU), each with why and the one thing to do: open what it became, or add it by hand. A
    declined payment moved no money, so it offers nothing."""
    rows = []
    for item in c.sms_imports.skipped():
        shown = item | {"said": SKIPPED_WHY[item["why"]], "href": f"/t/{item['ref']}" if item["ref"] else ""}
        if item["why"] == "read" and not item["ref"]:
            shown["said"] = "Read before"
        if item["why"] in ("offer", "unclear"):
            party = c.counterparties.sms_payee(item["who"]) if item["who"] else None
            foreign = f"{item['currency']} {item['amount']}" if item["currency"] else ""
            values = {"kind": item["kind"], "amount": "" if foreign else format(item["amount"], "f"), "date": item["date"],
                      "counterparty": party["name"] if party else item["who"], "notes": foreign, "sms_fp": item["id"],
                      "return_to": "/sms"}
            shown["add"] = "/accounts/add-transaction?" + urlencode({k: v for k, v in values.items() if v})
        rows.append(shown)
    return rows


def _money(text) -> Decimal | None:
    try:
        return Decimal(str(text))
    except InvalidOperation:
        return None


def _asks(row: dict) -> str:
    """The one thing a row's sheet asks: "link" (is it an entry you already have?), "account" (where a transfer went),
    "transfer" (nothing: both sides are known), "category" (with the shops it could be, when its name is close to one you have), or "details" when only the full
    review can settle it."""
    if (row.get("_errors") or row.get("_balance_row") or row.get("_is_custody") or row.get("_rule_split")
            or row.get("_identity_ambiguous") and not row.get("_suggestions") or row.get("_reference_duplicate") or row.get("_repeat_import")):
        return "details"
    if row.get("_link_candidates"):
        return "link"
    if row.get("_needs_account"):
        return "account"
    if row.get("_transfer_target"):
        return "transfer"
    return "details" if row.get("_transfer_target_suggestion") else "category"


def _row_item(batch: dict, row: dict) -> dict:
    amount = _money(row["Amount"]) or Decimal(0)
    kind = KIND_NOTES.get(row.get("_sms_kind") or "", "")
    asks = _asks(row)
    return {"key": f"r{batch['batch_id']}-{row['_import_row_id']}", "date": row["Date"], "amount": amount, "inflow": amount > 0,
            "who": row["Counterparty"], "kind": kind or KIND_NOTES["money_in" if amount > 0 else "money_out"], "account": batch["account"],
            "asks": asks, "row": row, "batch": batch, "text": row["_message"], "foreign": row.get("_foreign") or ""}


def items(c) -> list[dict]:
    """Everything From SMS still needs a person for, oldest first: rows to file, messages whose card is not known yet,
    and messages no rule could read."""
    names = {a.id: a.name for a in c.accounts.list()}
    found = []
    for batch in c.bank_imports.waiting_all():
        if str(batch["file_name"]).startswith("SMS "):
            batch = dict(batch, account=names.get(batch["account_id"], ""))
            found.extend(_row_item(batch, row) for row in c.bank_imports.preview(batch["batch_id"])[1]
                         if row["_status"] == "REVIEW")
    for message in c.sms_imports.waiting_messages():
        found.append({"key": f"w{message['key']}", "date": message["when"][:10], "amount": message["signed"],
                      "inflow": message["inflow"], "who": "" if message["kind"] in ("salary", "withdrawal") else message.get("place", ""), "kind": KIND_NOTES[message["kind"]],
                      "account": "", "asks": "card", "ending": message["ending"], "bank": message.get("bank", ""),
                      "text": message.get("text", ""), "foreign": message.get("paid", ""), "message": message})
    for message in c.sms_imports.unread():
        loose = prefill(message.get("text", ""))
        amount = _money(loose["amount"]) if loose["amount"] else None
        inflow = loose["kind"] == "in"
        found.append({"key": f"m{message['id']}", "date": str(message.get("received", ""))[:10], "inflow": inflow,
                      "amount": None if amount is None else amount if inflow else -amount, "who": message.get("sender") or "", "kind": "Bank message",
                      "account": "", "asks": "enter", "text": message.get("text", ""), "reason": message.get("reason", ""),
                      "enter": enter_url(c, message), "foreign": "", "id": message["id"]})
    found.sort(key=lambda item: (item["date"], item["key"]))
    return [item | {"href": "/sms/item/" + quote(item["key"], safe=""), "card": _card(item)} for item in found]


def _card(item: dict) -> dict | None:
    """What an ending not known yet is called: a card's digits, the salary, or a wallet's name."""
    ending = item.get("ending")
    if not ending:
        return None
    if ending == SALARY_ENDING:
        return {"kind": "salary", "name": ""}
    if ending.startswith(WALLET_PREFIX):
        return {"kind": "wallet", "name": wallet_name(ending)}
    return {"kind": "card", "name": ending}


def find(found: list[dict], key: str) -> dict | None:
    return next((item for item in found if item["key"] == key), None)


def after(found: list[dict], item: dict) -> dict | None:
    """The next one to check once ``item`` is done: the first that came after it, else the first still waiting."""
    left = [other for other in found if other["key"] != item["key"]]
    later = [other for other in left if (other["date"], other["key"]) > (item["date"], item["key"])]
    return (later or left or [None])[0]


def _categories(c, inflow: bool) -> dict[int, str]:
    """What money that way may be filed under: spending for money out; anything for money in (a refund is spending)."""
    return {cat.id: cat.name for cat in c.categories.pickable()
            if cat.code != "EXP.SYSTEM.CUSTODY" and (inflow or cat.movement == Movement.OUTFLOW)}


def sheet(c, found: list[dict], item: dict, *, new: bool = False, form=None) -> dict:
    """What one message's sheet shows. ``new`` answers "is this an entry you already have?" with no; ``form`` keeps what
    was picked when a save was refused."""
    asks = "category" if new and item["asks"] == "link" else item["asks"]
    picked = {key: str((form or {}).get(key) or "") for key in ("account", "category", "other_category", "same_as")}
    out = {"item": item, "asks": asks, "new": new, "picked": picked, "last": len(found) <= 1, "accounts": [], "chips": [],
           "other": [], "same_as": [], "links": [], "to_account": False, "asks_category": False, "add_account": ""}
    row = item.get("row") or {}
    if asks == "link":
        out["links"] = [dict(entry, amount=abs(Decimal(str(entry["amount"])))) for entry in row["_link_candidates"]]
    elif asks == "card":
        out["accounts"] = c.sms_imports.choices()
        guess = c.sms_imports.guess(item["ending"], [item["bank"]] if item["bank"] else [])
        picked["account"] = picked["account"] or str(guess or "")
    elif asks == "account":
        out["accounts"] = [a for a in c.accounts.list(active_only=True)
                           if a.currency == "EGP" and a.id != item["batch"]["account_id"]]
        out["to_account"] = True
    # Nothing to choose from yet (a first week): the way forward is an account, and for a withdrawal a cash one (owner, 2026-12-22).
    if asks == "account" and row.get("_sms_kind") == "withdrawal":
        cash = [a for a in out["accounts"] if a.account_type.value == "CASH"]
        if not cash:
            return out | {"accounts": [], "add_account": "cash"}
        out["accounts"].sort(key=lambda a: a not in cash)
        picked["account"] = picked["account"] or (str(cash[0].id) if len(cash) == 1 else "")
    if asks in ("card", "account") and not out["accounts"]:
        return out | {"add_account": "any"}
    # A withdrawal is a move to your cash and a salary files itself: neither asks for a category before its account is known.
    kind = (item.get("message") or {}).get("kind", "")
    out["asks_category"] = asks == "category" or asks == "card" and kind not in ("withdrawal", "salary")
    if out["asks_category"]:
        names = _categories(c, item["inflow"])
        party = c.counterparties.get(row["_counterparty_id"]) if row.get("_counterparty_id") else \
            c.counterparties.sms_payee(item["who"]) if item["who"] else None
        known = [row.get("_category_id")]
        if party:
            known.extend([party["default_category_id"], *c.transactions.recent_payee_categories().get(party["name"], [])])
        known = [int(cid) for cid in known if cid and int(cid) in names]
        usual = c.transactions.usual_capture_categories("in" if item["inflow"] else "out", USUAL)
        hint = None if item["inflow"] else merchant_category(item["who"], c.categories)
        shown = list(dict.fromkeys([*known, *([hint] if hint in names else []), *usual]))[:USUAL]
        if picked["category"].isdigit() and int(picked["category"]) in names and int(picked["category"]) not in shown:
            shown.insert(0, int(picked["category"]))
        out["chips"] = [{"id": cid, "label": names[cid]} for cid in shown]
        out["other"] = [cat for cat in c.categories.pickable() if cat.id in names]
        picked["category"] = picked["category"] or (str(known[0]) if known else "")
        if not party:
            out["same_as"] = [name for name, _ in row.get("_suggestions") or []]
    return out


def _category(c, item: dict, form) -> int:
    value = str(form.get("category") or "")
    value = str(form.get("other_category") or "") if value == "more" else value
    if not value.isdigit() or int(value) not in _categories(c, item["inflow"]):
        raise ValidationError("Choose a category.", "category")
    return int(value)


def decision(c, item: dict, form) -> dict:
    """The answer a sheet sent, as ``bank_imports.confirm`` takes it. A shop not seen before is saved as a payee, so its
    next message comes with its category; other names stay as the bank wrote them."""
    row = item["row"]
    if form.get("skip"):
        return {"skip": True}
    asks = _asks(row)
    if asks == "link" and not form.get("new"):
        link = str(form.get("link") or "")
        if link not in {str(entry["id"]) for entry in row["_link_candidates"]}:
            raise ValidationError("Choose the entry this message is.", "link")
        return {"match": f"link:{link}"}
    if asks == "transfer":
        return {"match": "new"}
    if asks == "account":
        if not str(form.get("account") or "").isdigit():
            raise ValidationError("Choose the account this money went to.", "account")
        return {"match": "new", "transfer_account_id": str(form.get("account"))}
    if asks == "details":
        raise ValidationError("Check this message in its full review.", "row")
    answer = {"match": "new", "category_id": _category(c, item, form)}
    if row["_counterparty_id"]:
        party = c.counterparties.get(int(row["_counterparty_id"]))
        return answer | {"counterparty_id": party["id"], "counterparty": party["name"]}
    same = str(form.get("same_as") or "")
    if same and same in {name for name, _ in row.get("_suggestions") or []}:
        party = c.counterparties.resolve(same)
        return answer | {"counterparty_choice": f"existing:{party['id']}"}
    return answer | {"counterparty_choice": "new" if row.get("_sms_kind") == "purchase" and row["Counterparty"] else "typed"}


def staged_row(c, batch_id: int, item: dict) -> dict | None:
    """The review row a waiting message became once its card's account was said."""
    return next((other for other in items(c) if other.get("batch") and other["batch"]["batch_id"] == batch_id
                 and other["date"] == item["date"] and other["amount"] == item["amount"]
                 and other["text"] == str(item["text"])[:1000]), None)


@dataclass
class Answered:
    """What became of a sheet that was sent: the address to open next, or the message still asked about and why."""
    href: str = ""
    msg: str = ""
    error: str = ""
    item: dict | None = None


def answer(c, key: str, form, saving) -> Answered:
    """Save one message from its sheet. A card not known yet is remembered first, then its message is filed with what was
    picked in the same tap. ``saving`` opens one write workflow of the request."""
    end = "/sms/checked"
    found = items(c)
    item = find(found, key)
    if item is None:
        return Answered(found[0]["href"] if found else end, "This message is no longer waiting.")
    following = after(found, item)
    try:
        if item["asks"] == "enter":  # Enter it opens Add; the only answer here is Not a payment
            if not form.get("skip"):
                return Answered(item["href"])
            with saving():
                c.sms_imports.dismiss(item["id"])
            return Answered(following["href"] if following else end)
        if item["asks"] == "card":
            if not str(form.get("account") or "").isdigit():
                raise ValidationError("Choose the account for this card.", "account")
            with saving():
                batch = c.sms_imports.assign(item["ending"], int(str(form.get("account"))))
            staged = staged_row(c, batch, item) if batch is not None else None
            if staged is None:  # one side of a transfer whose other side is still to come: kept with the unread ones
                found = items(c)
                following = after(found, item)
                return Answered(following["href"] if following else end)
            item, following = staged, after(items(c), staged)
            if not form.get("skip") and item["asks"] not in ("category", "transfer"):
                return Answered(item["href"], "Card saved. One more thing to check.")
        with saving():
            result = c.bank_imports.confirm(item["batch"]["batch_id"],
                                            {item["row"]["_import_row_id"]: decision(c, item, form)})
        if result["errors"]:
            raise ValidationError(next(iter(result["errors"].values())), "row")
    except LightningError as exc:
        return Answered(error=exc.message, item=item)
    return Answered(following["href"] if following else end)
