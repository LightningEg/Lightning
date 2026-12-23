"""Local evidence for a statement category. A suggestion never supplies a posting default."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from decimal import Decimal

from lightning.categories.domain import Movement
from lightning.rules import engine


# Bank spellings are whole descriptors. Short brands such as WE need an identifying context.
MERCHANTS = (
    ("Talabat", "DINING", ("talabat egypt", "طلبات")),
    ("Uber", "TRANSPORT", ("uber trip", "uber bv", "أوبر", "اوبر")),
    ("Careem", "TRANSPORT", ("careem ride", "كريم رايد", "كريم للنقل")),
    ("Vodafone", "UTILITIES", ("vodafone egypt", "فودافون", "فودافون مصر")),
    ("Orange Egypt", "UTILITIES", ("orange telecom", "اورنج مصر", "أورنج مصر")),
    ("WE Telecom", "UTILITIES", ("we internet", "telecom egypt", "المصرية للاتصالات", "وي انترنت")),
    ("Fawry", "UTILITIES", ("fawry bill payment", "فوري", "فورى")),
    ("Carrefour", "FOOD", ("carrefour egypt", "كارفور")),
    ("Spinneys", "FOOD", ("spinneys egypt", "سبينيس")),
    ("Seoudi", "FOOD", ("seoudi market", "سعودي", "سعودى ماركت")),
    ("Shell Egypt", "TRANSPORT", ("shell station", "محطة شل")),
    ("TotalEnergies", "TRANSPORT", ("total energies", "محطة توتال")),
    ("Mobil Egypt", "TRANSPORT", ("mobil station", "محطة موبيل")),
)
# Names no other shop starts with: a branch or city after them ("CARREFOUR MAADI") is still that shop. The words after
# them that mean another service (a wallet, food delivery) are left for the person to say.
_BRANCHED = ("talabat", "uber", "careem", "vodafone", "carrefour", "spinneys", "seoudi", "طلبات", "كارفور")
_ANOTHER = {"cash", "pay", "wallet", "eats", "food", "quik", "كاش"}
# Shops people name aloud (NF-7BD): the ones above under their short names, and others whose bank wording is not known.
# A name that is also an everyday word ("orange", "total", "we", "noon") is left out of speech.
_SPOKEN = {
    "Talabat": ("طلبات",), "Uber": ("أوبر",), "Careem": ("kareem", "كريم"), "Vodafone": ("فودافون",), "Fawry": ("فوري",),
    "Carrefour": ("كارفور",), "Spinneys": ("سبينيس",), "Seoudi": ("سعودي",), "Shell Egypt": ("shell", "شل"),
    "Mobil Egypt": ("mobil", "موبيل"),
}
_ALSO_SPOKEN = (
    ("Breadfast", "FOOD", ("بريدفاست",)), ("Kazyon", "FOOD", ("كازيون",)), ("Hyper One", "FOOD", ("هايبر وان",)),
    ("Awlad Ragab", "FOOD", ("أولاد رجب",)), ("Gourmet Egypt", "FOOD", ("gourmet", "جورميه")),
    ("Kheir Zaman", "FOOD", ("خير زمان",)), ("Metro Markets", "FOOD", ("metro market", "مترو ماركت")),
    ("McDonald's", "DINING", ("mcdonalds", "ماكدونالدز", "ماك")), ("KFC", "DINING", ("كنتاكي",)),
    ("Starbucks", "DINING", ("ستاربكس",)), ("Pizza Hut", "DINING", ("بيتزا هت",)),
    ("Amazon Egypt", "SHOPPING", ("amazon", "أمازون")), ("Jumia", "SHOPPING", ("جوميا",)), ("IKEA", "SHOPPING", ("إيكيا",)),
    ("Zara", "SHOPPING", ("زارا",)), ("Netflix", "ENTERTAINMENT", ("نتفليكس",)), ("Spotify", "ENTERTAINMENT", ("سبوتيفاي",)),
)
KEYWORDS = {"pharmacy": "HEALTH", "صيدلية": "HEALTH"}
_UNSAFE = re.compile(r"\b(?:otp|pin|code|password|transfer|instapay|p2p|تحويل|رمز|كود|حوالة)\b|one time")


def descriptor(name):
    text = unicodedata.normalize("NFKC", str(name or "")).casefold()
    return " ".join(re.findall(r"[^\W_]+", text))


_MERCHANT = {descriptor(alias): (name, code) for name, code, aliases in MERCHANTS for alias in (name, *aliases)}


def identity(name):
    key = descriptor(name)
    key = re.sub(r"^(?:pos purchase|card purchase|pos) ", "", key)
    merchant = _MERCHANT.get(key)
    first, *rest = key.split() or [""]
    if not merchant and first in _BRANCHED and not _ANOTHER & set(rest):
        merchant = _MERCHANT[first]
    return (descriptor(merchant[0]) if merchant else key), merchant


def merchant_category(name, categories) -> int | None:
    """The category a known shop usually means, to offer first: never a default to save under."""
    merchant = identity(name)[1]
    code = merchant and f"EXP.PERSONAL.{merchant[1]}"
    return next((c.id for c in categories.pickable() if c.active and c.code == code), None) if code else None


def spoken_shops(categories) -> list[dict]:
    """Known shops for dictation, each with the category it usually means here ("" when that one is switched off)."""
    ids = {c.code: c.id for c in categories.pickable() if c.active}
    known = [(name, code, _SPOKEN[name]) for name, code, _ in MERCHANTS if name in _SPOKEN]
    return [{"label": name, "aliases": list(aliases), "defaultCategory": str(ids.get(f"EXP.PERSONAL.{code}", ""))}
            for name, code, aliases in (*known, *_ALSO_SPOKEN)]


def _eligible(row: dict) -> bool:
    return (row["_status"] == "REVIEW" and not row["_category_id"] and not row["Category"] and bool(row["Counterparty"])
            and not any(row.get(key) for key in ("_errors", "_possible_duplicate", "_balance_row", "_voided_earlier",
                                                 "_transfer_target_suggestion", "_identity_ambiguous", "_internal",
                                                 "_is_custody", "_category_ambiguous", "_file_split"))
            and not _UNSAFE.search(descriptor(row["Counterparty"])) and not _UNSAFE.search(descriptor(row["Notes"])))


def suggest_categories(rows, categories, rules, account):
    """Annotate eligible review rows. Keep conflicting history undecided and ignore inactive categories."""
    available = {c.id: c for c in categories.pickable() if c.active and not c.is_system}
    by_code = {c.code: c for c in available.values()}
    history = defaultdict(set)
    for entry in rules.repo.single_category_history():
        key, _ = identity(entry["canonical"] or entry["counterparty"])
        history[key, entry["type"]].add(entry["category_id"])
    active_rules = rules.repo.rules()
    for row in rows:
        if not _eligible(row):
            continue
        name = row["Counterparty"]
        key, merchant = identity(name)
        if not key:
            continue
        out = Decimal(row["Amount"]) < 0
        match = engine.run(active_rules, {"counterparty": [name, key], "notes": row["Notes"],
                           "amount": row["Amount"], "account_id": account.id, "account_code": account.code})
        previous = history.get((key, "OUT" if out else "IN"), set())
        if match.category_id:
            cid, reason = match.category_id, "Matches your rule"
        elif len(previous) == 1:
            cid, reason = next(iter(previous)), "From your past filing"
        elif previous or not out:
            continue
        else:
            word = next((w for w in key.split() if w in KEYWORDS), None)
            code = merchant[1] if merchant else KEYWORDS.get(word)
            category = by_code.get(f"EXP.PERSONAL.{code}")
            cid = category.id if category else None
            reason = "Known merchant" if merchant else "The word pharmacy" if word == "pharmacy" else "The word صيدلية"
        category = available.get(cid)
        if category and (not out or category.movement == Movement.OUTFLOW):
            row["_category_suggestion"] = {"id": cid, "category": category.name, "reason": reason}
