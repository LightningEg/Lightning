"""The matcher behind one search for the whole app (the routes are in routes/search.py; the phone presents its own
results from the same matcher, 3AY11): the Search page and the Ctrl-K command bar ask the same matcher.

It finds pages, actions, a transaction by its reference, accounts, counterparties, categories,
investments and #tags, ranks them (exact name, starts with, a word starts with, contains, then a close
spelling), groups them by type so an own account is never mistaken for a counterparty, and always ends
with "Find transactions with ...". A close spelling is never tried on amounts or dates. Both sides of a
compare fold the same way first (`_fold_search_text`), so Arabic spelling variants and tashkeel, Arabic-
Indic and Persian digits, and Latin case and accents read equal; folded text is for comparing only.
Choosing a result is the user's click; the matcher changes nothing.
"""
from __future__ import annotations

import heapq
import re
from functools import lru_cache
from urllib.parse import quote, urlencode

from lightning.assets.catalog import AS_TYPED, NEAR, search_score
from lightning.core.dates import today
from lightning.core.errors import LightningError
from lightning.core.matching import NUMERIC as _LOOKS_NUMERIC, fold_search_text as _fold_search_text, folded_match_score, match_score as _score, without_article
from lightning.core.money import ascii_digits
from lightning.core.refs import parse_ref
from lightning.core.plural import counted
from lightning.transactions.tags import normalize as normal_tag

from lightning.workflows.answers import answer

from .i18n import translate
from .web import _money


# Where each page is, and other words someone might type for it.
PAGES = (
    ("Home", "/", "start today overview to do needs you everyday money"),
    ("Budget", "/budget", "all categories plan spending limits left in plan"),
    ("Investments", "/investments", "portfolio holdings stocks shares funds gold returns"),
    ("Spending", "/birdview/expenses", "expense analysis where did my money go"),
    ("Plan", "/plan", "cash planning safe to spend coming up payday"),
    ("Money", "/money", "net worth what i own owe accounts banks"),
    ("Count as cash", "/money/count-as-cash", "safe to spend free cash funds broker brokerage counts liquid"),
    ("Month report", "/overview", "overview net worth savings rate money in out position month year"),
    ("Forecast", "/plan/forecast", "cash planning lowest point free cash month ahead"),
    ("Recurring", "/plan/recurring", "bills subscriptions income fixed costs"),
    ("Loans", "/plan/loans", "debt installments owe"),
    ("Reserves", "/plan/reserves", "emergency fund goals savings"),
    ("Held for others", "/money-from-others", "custody family people their money"),
    ("Zakat", "/zakat", "zakat nisab zakat day gold wealth 2.5 charity"),
    ("From SMS", "/sms", "sms bank messages paste text instapay card"),
    ("All transactions", "/transactions", "register ledger history"),
    ("Accounts", "/accounts", "banks wallets manage accounts"),
    ("Categories", "/categories", "income spending one-off recurring"),
    ("Payees", "/counterparties", "counterparties shops people names"),
    ("Rules", "/rules", "rules conditions auto categorize file split"),
    ("Investment planner", "/investments/planner", "allocation targets invest"),
    ("Update prices", "/investments/prices", "valuations market prices gold price"),
    ("Investment list", "/investments/assets", "financial assets stocks funds tickers isin exchange egx edit instruments"),
    ("Price files", "/investments/prices/markets", "markets exchanges egx gulf gcc europe us stocks prices download update follow"),
    ("Settings", "/settings", "backup data version"),
    ("Budget settings", "/settings?section=budget", "average monthly income one-off emergency fund"),
    ("Target allocation", "/settings?section=targets", "asset classes targets"),
    ("Valuations", "/settings?section=valuations", "sale factors prices catalogue"),
    ("Data checks", "/checks", "integrity is my data right"),
    ("Deleted transactions", "/transactions/deleted", "voided removed restore"),
)
ACTIONS = (
    ("Add transaction", "/transactions", "new spend expense income record enter"),
    ("Add account", "/accounts/new", "new bank wallet"),
    ("Add recurring item", "/plan/items/new?kind=BILL", "new bill subscription income"),
    ("Add loan", "/plan/items/new?kind=LOAN", "new installment debt"),
    ("Add an investment to the catalogue", "/investments/assets/new", "new fund stock instrument"),
)
# What an Egyptian might type for the same places, beside their own Arabic names (r67 F1), by address.
ARABIC_PAGE_WORDS = {
    "/": "البداية النهارده ملخص",
    "/budget": "ميزانية حدود الصرف فاضل كام",
    "/investments": "محفظة أسهم صناديق دهب ذهب عائد أرباح بورصة",
    "/birdview/expenses": "مصاريف مصروفات صرفت كام فلوسي راحت فين",
    "/plan": "تخطيط المتاح للصرف القبض اللي جاي",
    "/money": "صافي ثروتي عندي كام عليا كام بنوك",
    "/money/count-as-cash": "محسوب كاش المتاح للصرف صناديق سمسرة",
    "/overview": "ملخص الشهر السنة نسبة الادخار داخل خارج",
    "/plan/forecast": "توقعات الشهر الجاي أقل رصيد كاش",
    "/plan/recurring": "فواتير اشتراكات أقساط ثابتة مرتب دخل",
    "/plan/loans": "قرض سلفة دين ديون أقساط",
    "/plan/reserves": "احتياطي طوارئ أهداف تحويش ادخار",
    "/money-from-others": "أمانة أمانات فلوس حد تاني العيلة",
    "/zakat": "زكاة نصاب",
    "/sms": "رسايل رسالة البنك انستاباي كارت",
    "/transactions": "معاملات حركات السجل عمليات",
    "/accounts": "حسابات بنوك محافظ محفظة",
    "/categories": "فئات تصنيف تصنيفات",
    "/counterparties": "أسماء محلات ناس أشخاص جهات",
    "/rules": "قواعد تصنيف تلقائي",
    "/investments/planner": "خطة الاستثمار أستثمر فين",
    "/investments/prices": "أسعار سعر الدهب الذهب",
    "/investments/assets": "أسهم صناديق أدوات",
    "/investments/prices/markets": "أسعار البورصة أسواق",
    "/settings": "إعدادات ضبط نسخة احتياطية اللغة",
    "/settings?section=budget": "متوسط الدخل",
    "/settings?section=targets": "نسب الاستثمار",
    "/settings?section=valuations": "تقييم نسبة البيع",
    "/checks": "مراجعة البيانات",
    "/transactions/deleted": "محذوف سلة ارجع معاملة",
}
ARABIC_ACTION_WORDS = {
    "/transactions": "ضيف سجل مصروف دخل جديد معاملة جديدة",
    "/accounts/new": "ضيف حساب جديد بنك محفظة",
    "/plan/items/new?kind=BILL": "ضيف فاتورة اشتراك مرتب",
    "/plan/items/new?kind=LOAN": "ضيف قرض سلفة قسط",
    "/investments/assets/new": "ضيف سهم صندوق جديد",
}
PRIVACY_WORDS = "privacy hide show amounts blur", "خصوصية خبي المبالغ اظهر المبالغ اخفي الأرقام"
_ARABIC = re.compile(r"[\u0621-\u064a]")


@lru_cache(maxsize=4096)
def _arabic(text: str) -> str:
    """The app's Arabic for an English name or list of Arabic words, folded for comparing and without "ال"."""
    return without_article(_fold_search_text(translate(text, "ar")))


def _arabic_score(needle: str, name: str, fuzzy: bool = True, kind: str = "Text", words: str = "") -> float:
    """How well a query in Arabic matches a name as the app shows it in Arabic; words are whole typed words only."""
    if not _ARABIC.search(needle):
        return 0.0
    bare = without_article(needle)
    return max(folded_match_score(bare, _arabic(name), fuzzy, kind),
               folded_match_score(bare, _arabic(words), False, kind) * 0.85)  # not money: search scores


GROUPS = ("Transaction", "Page", "Action", "Account", "Person", "Counterparty", "Category", "Reserve", "Investment", "Tag", "Search")


_AMOUNT = re.compile(r"^[+\-\u2212]?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?$|^[+\-\u2212]?\d+(?:\.\d{1,2})?$")


def entry(c, query: str) -> dict | None:
    """Ctrl-K as "do anything" (3G7): "120 uber", "uber 120" or "+5,000 salary" offers to add that transaction. One
    amount and at least one word; a word that names a category picks it, a known name is spelled as saved, and a
    leading + (or an income category) makes it money in. The entry sheet opens filled in; nothing is saved here."""
    words = ascii_digits(query).split()
    amounts = [w for w in words if _AMOUNT.match(w)]
    if len(amounts) != 1 or len(words) < 2:
        return None
    raw = amounts[0]
    rest = " ".join(w for w in words if w is not raw).strip()
    amount = raw.lstrip("+-\u2212").replace(",", "")
    if not rest or not amount.replace(".", "").isdigit() or float(amount) <= 0:
        return None
    needle = _fold_search_text(rest)
    arabic = without_article(needle) if _ARABIC.search(needle) else ""  # «مواصلات 120» is the category «المواصلات»
    category = next((cat for cat in c.categories.tree() if cat.active and not cat.is_root and not cat.is_system
                     and (_fold_search_text(cat.name) == needle or arabic and _arabic(cat.name) == arabic)), None)
    party = next((p["name"] for p in c.counterparties.list_active() if _fold_search_text(p["name"]) == needle), None)
    income = raw.startswith("+") or bool(category and category.movement.name == "INFLOW")
    fields = {"kind": "in" if income else "out", "amount": amount}
    if category is not None:
        fields["category_id"] = str(category.id)
    else:
        fields["counterparty"] = party or rest
    name = category.name if category is not None else fields["counterparty"]
    return {"label": f"Add {fmt_amount(amount)} {'in' if income else 'out'} · {name}",
            "href": "/accounts/add-transaction?" + urlencode(fields), "kind": "Action", "popup": True,
            "context": "A new transaction, filled in for you to check", "entity_id": "entry", "rank": 1.0,
            "match_reason": "entry"}


def fmt_amount(amount: str) -> str:
    return _money(amount, places=2).removesuffix(".00")


def matches(c, query: str, privacy: bool = False, per_group: int = 6, payments: int = 5,
            *, payment_rows=None) -> list[dict]:
    """Ranked results grouped by type: {label, href, kind, context}; an action may carry "action"."""
    query = " ".join(str(query or "").split())
    needle = _fold_search_text(query)
    fuzzy = not _LOOKS_NUMERIC.fullmatch(needle)  # never a close spelling for amounts or dates
    privacy_action = {"label": "Show amounts" if privacy else "Hide amounts", "href": "#", "kind": "Action",
                      "context": "Privacy mode for this profile", "action": "privacy"}
    pages = [p for p in PAGES if p[1] != "/zakat" or c.zakat.enabled()]
    if not needle:  # an empty command bar is a launcher: the main pages and the everyday actions
        return ([{"label": label, "href": href, "kind": "Page", "context": ""} for label, href, _ in pages[:10]]  # not money: list glue
                + [{"label": label, "href": href, "kind": "Action", "context": ""} for label, href, _ in ACTIONS[:3]]
                + [privacy_action])
    found: list[tuple[float, dict]] = []

    def add(score: float, label: str, href: str, kind: str, context: str = "", **more) -> None:
        if score > 0:
            found.append((score, {"label": label, "href": href, "kind": kind, "context": context, "entity_id": href, "rank": score, "match_reason": ("exact" if score == 1 else "prefix" if score >= 0.9 else "contains" if score >= 0.8 else "typo"), **more}))

    try:
        txn = c.transactions.get_by_ref(query) if parse_ref(query.upper()) else None
        add(1.0, txn.ref, f"/transactions/{txn.id}", "Transaction", f"{txn.date} · {txn.counterparty or txn.description}")
    except LightningError:
        pass
    # A page's near spelling counts only when no page has the word itself: "loan" is Loans, never Plan.
    near = fuzzy and not any(_score(needle, f"{label} {words}", False)
                             or _arabic_score(needle, label, False, words=ARABIC_PAGE_WORDS[href])
                             for label, href, words in pages)
    for label, href, words in pages:
        add(max(_score(needle, label, near), _score(needle, words, False) * 0.85,  # not money: search scores
                _arabic_score(needle, label, near, words=ARABIC_PAGE_WORDS[href])), label, href, "Page")  # not money: search scores
    for label, href, words in ACTIONS:
        add(max(_score(needle, label, fuzzy), _score(needle, words, False) * 0.85,  # not money: search scores
                _arabic_score(needle, label, fuzzy, words=ARABIC_ACTION_WORDS[href])), label, href, "Action")  # not money: search scores
    add(max(_score(needle, privacy_action["label"], fuzzy), _score(needle, PRIVACY_WORDS[0], False) * 0.85,  # not money: search scores
            _arabic_score(needle, privacy_action["label"], fuzzy, words=PRIVACY_WORDS[1])),
        privacy_action["label"], "#", "Action", privacy_action["context"], action="privacy")
    for account in c.accounts.list(active_only=True):
        score = max(_score(needle, account.label, fuzzy, "Account"), _score(needle, account.code, False))
        add(score, account.label, f"/accounts/{account.id}", "Account", account.account_type.label
            if hasattr(account.account_type, "label") else account.account_type.value.replace("_", " ").capitalize())
        if account.account_type.value in ("BANK", "CASH", "BROKERAGE"):
            for verb, path in (("Import CSV", "import"), ("Adjust balance", "reconcile")):
                said = _arabic_score(needle, verb, False) * 0.85  # not money: search score
                add(max(said, _score(needle, f"{verb} {account.label}", fuzzy), _score(needle, verb, False) * 0.85 if score  # not money: search scores
                        or len(needle) > 2 else 0), f"{verb} · {account.label}", f"/accounts/{account.id}/{path}", "Action")
    aliases = c.counterparties.aliases_by_counterparty()
    people = {p["id"] for p in c.counterparties.list_people()}
    # Rank the names first. Only the winners need a URL and result metadata.
    parties = {"Person": [], "Counterparty": []}
    for party in c.counterparties.list_active():
        kind = "Person" if party["id"] in people else "Counterparty"
        canonical = _score(needle, party["name"], fuzzy, kind)
        alias = max((_score(needle, row["alias"], fuzzy, kind) * 0.98  # not money: alias search score
                     for row in aliases.get(party["id"], ())), default=0)
        score = max(canonical, alias)
        if score:
            parties[kind].append((score, party, canonical, alias))
    for kind, candidates in parties.items():
        best = heapq.nsmallest(per_group, candidates, key=lambda item: (-item[0], item[1]["name"].casefold()))
        for score, party, canonical, alias in best:
            reason = "confirmed alias" if alias > canonical else "exact" if canonical == 1 else "prefix" if canonical >= 0.9 else "contains" if canonical >= 0.8 else "typo"
            add(score, party["name"], "/transactions?" + urlencode({"q": party["name"]}), kind,
                "Its transactions", entity_id=party["id"], match_reason=reason)
    for reserve in c.reserves.list_active():
        add(_score(needle, reserve["name"], fuzzy, "Reserve"), reserve["name"],
            f"/plan/reserves#reserve-{reserve['id']}", "Reserve")
    categories = c.categories.tree()
    category_names = {category.id: category.name for category in categories}
    for category in categories:
        if category.active and not category.is_root:
            add(max(_score(needle, category.name, fuzzy, "Category"), _arabic_score(needle, category.name, fuzzy, "Category")), category.name, f"/transactions?category_id={category.id}",
                "Category", category_names.get(category.parent_id, ""))
    held = None
    for asset in c.assets.list_assets():
        score = 0 if asset.is_cash else max(search_score(needle, asset.name, asset.short_name, asset.mic or "", level=NEAR if fuzzy else AS_TYPED),
                                            _score(needle, asset.code or "", False))
        if score:
            if held is None:  # what is held opens its own page, at the account that holds most of it
                held = {p.asset_id: p.account_id for p in sorted(c.investments.portfolio(include_returns=False).open, key=lambda p: p.quantity)}
            add(score, asset.name, f"/investments/holding/{asset.id}?account={held[asset.id]}" if asset.id in held else "/investments",
                "Investment", asset.code or "", entity_id=asset.id)
    tag_needle = normal_tag(needle) if needle.startswith("#") or len(needle) > 1 else ""
    for tag, count in (c.transactions.tags() if tag_needle else []):
        add(_score(tag_needle, tag, False) or (0.7 if needle == "#" else 0), f"#{tag}", f"/transactions?tag={quote(tag)}", "Tag",
            f"{counted(count, 'transaction', 'transactions')}")
    results: list[dict] = [e for e in (entry(c, query),) if e]  # a typed entry comes first (3G7)
    paid: list[dict] = []
    if payments and len(needle) >= 2 and not needle.startswith("#"):  # the first matching payments, newest first, above the other groups (IV-12W)
        if payment_rows is None:
            ids, _ = c.transactions.newest_search_ids(ascii_digits(query), payments * 2)  # not money: candidate count
            payment_rows = c.reporting.rows_for_transactions(ids)
        shown: set[int] = set()
        for row in payment_rows:
            if row.type == "VAL" or row.txn_id in shown or len(shown) >= payments:
                continue
            shown.add(row.txn_id)
            paid.append({"label": row.counterparty or row.description or row.type_label, "href": f"/transactions/{row.txn_id}",
                         "kind": "Transaction", "context": f"{row.date} · {fmt_amount(str(abs(row.amount)))} · {row.account_label}",
                         "entity_id": row.ref, "rank": 0.5, "match_reason": "payment"})
    for group in GROUPS:
        ranked = sorted((pair for pair in found if pair[1]["kind"] == group), key=lambda p: (-p[0], p[1]["label"].casefold()))
        results += [row for _, row in ranked[:per_group]]  # not money: list glue
        if group == "Transaction":  # an exact reference first, then the payments that match the words
            results += [row for row in paid if row["href"] not in {r["href"] for r in results}]  # not money
    results.append({"label": f"Find transactions with “{query}”", "href": "/transactions?" + urlencode({"q": query}),
                    "kind": "Search", "context": "Search every account's register", "entity_id": "history", "rank": 0, "match_reason": "literal history query"})
    return results


def page_results(c, query: str, privacy: bool) -> dict:
    """Share the ranked results, payment preview and full match count across layouts."""
    query = " ".join(str(query or "").split())
    payment_limit = 8
    preview_limit = 5
    ids, total = [], 0
    if query:
        ids, total = c.transactions.newest_search_ids(ascii_digits(query), max(payment_limit, 2 * preview_limit))  # not money: candidate count
    rows = c.reporting.rows_for_transactions(ids)
    visible_ids = set(ids[:payment_limit])
    return {"query": query, "answer": answer(c, query, today(), lambda name: translate(name, "ar")) if query else None,
            "payments": [row for row in rows if row.txn_id in visible_ids and row.type != "VAL"],
            "payments_total": total, "see_all": "/transactions?" + urlencode({"q": query}),
            "results": matches(c, query, privacy=privacy, payments=preview_limit, payment_rows=rows)}
