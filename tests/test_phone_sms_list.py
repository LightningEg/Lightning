"""From SMS on the phone is one list (owner, 2026-12-22): a tap opens one message, "Save, next" files it and opens the
next, and everything else is behind ⋯."""
import re
from datetime import datetime, timedelta

import pytest
from test_phone_capture import _phone, month  # noqa: F401
from test_sms_autosave import NBE_UBER

from lightning.ui import sms_queue
from tests.payees import own_payee

WITHDRAWAL = ("تم سحب مبلغ  EGP 5000.00  من بطاقة الخصم المباشر المنتهية بـ **7351 من CIB KZ IRAN ZAMALEK "
              "في 04/10/26 19:28 ، الرصيد المتاح EGP 12904.50")
SENDER, TEXT, WHEN = NBE_UBER


def _read(c, shop, amount, ending="2093"):
    text = TEXT.replace("Uber", shop).replace("147.87", amount).replace("2093", ending)
    return c.sms_imports.read([(SENDER, text, WHEN)])


def _token(page):
    return re.search(r'name="__session" value="([^"]*)"', page).group(1)


def _rows(page):
    return re.findall(r'<a class="phone-txn-line" href="(/sms/item/[^"]+)" data-popup-open>.*?<b>(.*?)</b><small>(.*?)</small>', page, re.S)


@pytest.fixture
def inbox(month):  # noqa: F811
    c, accounts, cats = month
    c.settings.set("sms_save_mode", "review")
    c.sms_imports.assign("2093", accounts["cib"].id)
    return c, accounts, cats


def _posted(c, before=0):
    return [c.transactions.get(row["id"]) for row in c.db.all("SELECT id FROM transactions WHERE id>? ORDER BY id", (before,))]


def _last(c):
    return c.db.scalar("SELECT COALESCE(MAX(id),0) FROM transactions")


def test_one_list_says_what_each_message_needs_and_nothing_else_is_open(inbox):
    c, accounts, _ = inbox
    _read(c, "IKEA CFC", "1250.00")
    _read(c, "SHELL MAADI", "300.00", ending="9876")
    c.sms_imports.read([("NBE", "Dear customer, an amount of EGP 200.00 was processed on your account.", WHEN)])
    page = _phone(c).get("/sms").text
    assert "3 to check" in page and len(_rows(page)) == 3
    said = {re.sub(r"<[^>]+>", "", who): re.sub(r"<[^>]+>", "", note) for _, who, note in _rows(page)}
    assert accounts["cib"].name in said["IKEA CFC"]
    assert "Card 9876: which account?" in said["SHELL MAADI"] and "Could not be read" in said["NBE"]
    main = page[page.index("<main"):]
    assert "<select" not in main[:main.index('id="sms-paste"')]             # no field on the page itself
    assert re.search(r'<details class="phone-sheet-row" id="sms-paste">', main)  # pasting waits behind the ⋯ menu
    assert 'href="#sms-saving-sheet" data-open-sheet' in main


def test_save_next_files_each_payment_and_opens_the_one_after(inbox):
    c, accounts, cats = inbox
    _read(c, "IKEA CFC", "1250.00")
    _read(c, "CILANTRO", "85.00")
    before, phone = _last(c), _phone(c)
    first, second = (href for href, _, _ in _rows(phone.get("/sms").text))
    sheet = phone.get(first).text
    assert "Save, next" in sheet and "1,250" in sheet and 'data-popup-return="popup"' in sheet and "Payee" not in sheet
    food = cats["EXP.PERSONAL.FOOD"].id
    nothing = phone.post(first, data={"__session": _token(sheet)})
    assert nothing.status_code == 400 and "Choose a category." in nothing.text and _last(c) == before
    opened = phone.post(first, data={"category": food, "__session": _token(sheet)})
    assert opened.url.path == second and "CILANTRO" in opened.text and ">Save</button>" in opened.text  # the last one
    done = phone.post(second, data={"category": "more", "other_category": food, "__session": _token(sheet)})
    assert done.url.path == "/sms/checked" and "All checked" in done.text
    ikea, cilantro = _posted(c, before)
    assert (ikea.counterparty, cilantro.counterparty) == ("IKEA", "CILANTRO")   # the ready-made payee
    assert {line.category_id for txn in (ikea, cilantro) for line in txn.lines if line.category_id} == {food}
    assert {line.account_id for line in ikea.lines} == {accounts["cib"].id}
    again = phone.post(first, data={"category": food, "__session": _token(sheet)})     # a second tap posts nothing
    assert again.url.path == "/sms/checked" and _last(c) == cilantro.id


def test_a_shop_filed_once_comes_back_with_its_category_chosen(inbox):
    c, _, cats = inbox
    _read(c, "CILANTRO", "85.00")
    phone = _phone(c)
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    food = cats["EXP.PERSONAL.FOOD"].id
    phone.post(href, data={"category": food, "__session": _token(phone.get(href).text)})
    c.sms_imports.read([(SENDER, TEXT.replace("Uber", "CILANTRO").replace("147.87", "60.00"), WHEN + timedelta(days=1))])
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    assert re.search(rf'name="category" value="{food}" required checked', phone.get(href).text)


def test_a_name_close_to_a_saved_shop_asks_instead_of_making_a_second_one(inbox):
    c, _, cats = inbox
    food = cats["EXP.PERSONAL.FOOD"].id
    saved = c.counterparties.create("Kiosk Nour", food)
    _read(c, "KIOSK NOR", "33.00")
    before, phone = _last(c), _phone(c)
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    sheet = phone.get(href).text
    assert "Is it a shop you already have?" in sheet and 'name="same_as" value="Kiosk Nour"' in sheet
    done = phone.post(href, data={"category": food, "same_as": "Kiosk Nour", "__session": _token(sheet)})
    assert done.url.path == "/sms/checked" and _posted(c, before)[0].counterparty == "Kiosk Nour"
    assert c.counterparties.resolve("KIOSK NOR")["id"] == saved        # the bank's spelling is learned with it


def test_a_new_card_is_answered_in_the_same_sheet_as_its_category(inbox):
    c, accounts, cats = inbox
    _read(c, "SHELL MAADI", "300.00", ending="9876")
    before, phone = _last(c), _phone(c)
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    sheet = phone.get(href).text
    assert "Which account is card 9876? Asked once." in sheet
    food = cats["EXP.PERSONAL.FOOD"].id
    refused = phone.post(href, data={"category": food, "__session": _token(sheet)})
    assert refused.status_code == 400 and "Choose the account for this card." in refused.text
    assert re.search(rf'value="{food}" required checked', refused.text)                # what was picked is kept
    done = phone.post(href, data={"category": food, "account": accounts["cib"].id, "__session": _token(sheet)})
    assert done.url.path == "/sms/checked" and c.sms_imports.account_for("9876") == accounts["cib"].id
    txn, = _posted(c, before)
    assert txn.counterparty == "SHELL MAADI" and {line.account_id for line in txn.lines} == {accounts["cib"].id}


def test_a_new_cards_category_can_be_missing_without_losing_the_card(inbox):
    c, accounts, _ = inbox
    _read(c, "SHELL MAADI", "300.00", ending="9876")
    before, phone = _last(c), _phone(c)
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    asked = phone.post(href, data={"account": accounts["cib"].id, "__session": _token(phone.get(href).text)})
    assert asked.status_code == 400 and "Choose a category." in asked.text and "Which account is card" not in asked.text
    assert _last(c) == before and c.sms_imports.account_for("9876") == accounts["cib"].id
    assert len(_rows(phone.get("/sms").text)) == 1


def test_a_withdrawal_asks_its_card_and_where_the_cash_went_never_a_category(inbox):
    c, accounts, _ = inbox
    c.sms_imports.read([("CIB", WITHDRAWAL, datetime(2026, 10, 4, 19, 29))])
    before, phone = _last(c), _phone(c)
    href, = (row[0] for row in _rows(phone.get("/sms").text))
    sheet = phone.get(href).text
    assert 'name="category"' not in sheet and "Which account is card 7351? Asked once." in sheet
    reply = phone.post(href, data={"account": accounts["cib"].id, "__session": _token(sheet)})
    if reply.url.path != "/sms/checked":   # more than one place the cash could be: the next sheet asks which
        assert "Which account received this transfer?" in reply.text
        to = re.search(r'name="account" value="(\d+)"', reply.text).group(1)
        reply = phone.post(reply.url.path, data={"account": to, "__session": _token(sheet)})
    assert reply.url.path == "/sms/checked"
    txn, = _posted(c, before)
    assert txn.type.value == "TRF" and sorted(line.quantity for line in txn.lines) == [-5000, 5000]


def test_not_a_payment_leaves_the_books_alone(inbox):
    c, accounts, _ = inbox
    _read(c, "IKEA CFC", "1250.00")
    _read(c, "SHELL MAADI", "300.00", ending="9876")
    c.sms_imports.read([("NBE", "Dear customer, an amount of EGP 200.00 was processed on your account.", WHEN)])
    before, phone = _last(c), _phone(c)
    for left in (2, 1, 0):
        href = _rows(phone.get("/sms").text)[0][0]
        phone.post(href, data={"skip": "1", "account": accounts["cib"].id, "__session": _token(phone.get(href).text)})
        assert len(_rows(phone.get("/sms").text)) == left
    page = phone.get("/sms").text
    assert "Nothing to check" in page and _last(c) == before


def test_a_payment_already_entered_is_linked_or_kept_as_new(inbox):
    c, accounts, cats = inbox
    food = cats["EXP.PERSONAL.FOOD"].id
    typed = c.transactions.record_outflow("2026-10-06", accounts["cib"].id, "147.87", food, counterparty="Uber")
    c.sms_imports.read([NBE_UBER])
    phone = _phone(c)
    href, _, note = _rows(phone.get("/sms").text)[0]
    sheet = phone.get(href).text
    assert "Already entered?" in note and "Is this a payment you already entered?" in sheet and 'name="category"' not in sheet
    unsaid = phone.post(href, data={"category": food, "__session": _token(sheet)})   # never posted twice by accident
    assert unsaid.status_code == 400 and _last(c) == typed.id
    assert 'name="new" value="1"' in phone.get(href + "?new=1").text
    assert phone.post(href, data={"link": typed.id, "__session": _token(sheet)}).url.path == "/sms/checked"
    assert _last(c) == typed.id and sms_queue.items(c) == []


def test_a_second_payment_like_one_already_entered_is_saved_as_new(inbox):
    c, accounts, cats = inbox
    food = cats["EXP.PERSONAL.FOOD"].id
    c.transactions.record_outflow("2026-10-06", accounts["cib"].id, "147.87", food, counterparty="Uber")
    c.sms_imports.read([NBE_UBER])
    before, phone = _last(c), _phone(c)
    href = _rows(phone.get("/sms").text)[0][0]
    sheet = phone.get(href + "?new=1").text
    assert phone.post(href, data={"new": "1", "category": food, "__session": _token(sheet)}).url.path == "/sms/checked"
    assert len(_posted(c, before)) == 1


def test_undo_puts_the_message_back_on_the_list(inbox):
    c, _, cats = inbox
    c.settings.set("sms_save_mode", "classified")
    own_payee(c, "Uber", cats["EXP.PERSONAL.FOOD"].id)
    assert c.sms_imports.read([NBE_UBER])["saved"] == 1
    phone = _phone(c)
    page = phone.get("/sms").text
    assert re.search(r'<details class="phone-sheet-row" id="saved">', page)
    back = phone.post("/sms/undo", data={"ref": c.sms_imports.saved()[0]["ref"], "return_to": "/sms", "__session": _token(page)})
    href, who, _ = _rows(back.text)[0]
    assert back.url.path == "/sms" and "Uber" in who and "Save</button>" in phone.get(href).text


def test_a_pc_address_never_opens_a_phone_sheet(inbox):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    c, _, _ = inbox
    _read(c, "IKEA CFC", "1250.00")
    key = sms_queue.items(c)[0]["key"]
    client = TestClient(create_app(c))
    assert client.get(f"/sms/item/{key}").url.path == "/sms" and client.get("/sms/checked").url.path == "/sms"


def test_a_new_profile_is_offered_everyday_categories_and_the_shops_own_first(tmp_path):
    """Seen in a first week walked by hand (2026-12-22): Talabat offered investment fees and property costs."""
    from lightning.accounts.domain import AccountType
    from lightning.bootstrap import build
    c = build(tmp_path / "new.db")
    try:
        c.accounts.create("CIB Current", AccountType.BANK, "2026-01-01", institution="CIB")
        _read(c, "TALABAT CAIRO", "420.00", ending="7351")
        _read(c, "KIOSK NOUR", "35.00", ending="7351")
        found = {item["who"]: item for item in sms_queue.items(c)}
        codes = {cat.id: cat.code for cat in c.categories.pickable()}
        for who, item in found.items():
            sheet = sms_queue.sheet(c, list(found.values()), item)
            chips = [codes[chip["id"]] for chip in sheet["chips"]]
            assert len(chips) == sms_queue.USUAL and all(code.startswith("EXP.PERSONAL.") for code in chips), (who, chips)
            assert not sheet["picked"]["category"]                       # offered first, never chosen for the person
        talabat = sms_queue.sheet(c, list(found.values()), next(i for who, i in found.items() if "TALABAT" in who.upper()))
        assert codes[talabat["chips"][0]["id"]] == "EXP.PERSONAL.DINING"
    finally:
        c.db.close()


def test_a_shops_name_ends_before_the_banks_words_about_the_card(c, setup):  # noqa: F811
    from lightning.sms_imports import parse_sms
    found = parse_sms("HSBC: EGP 310.00 spent at SPINNEYS with your card ending 1188 on 06/12/2026.",
                      received=datetime(2026, 12, 6, 12))
    assert found.place == "SPINNEYS" and str(found.amount) == "310.00"


OFFER = "Talabat offer: 50% discount, pay only EGP 120 with your card at Talabat"
DECLINED = "Your card ending 2093 was declined for EGP 900.00 at NOON on 12/10/2026"
CODE = "Your OTP is 482913 for EGP 750.00 at JUMIA"


def _in_app(c, texts):
    client = _phone(c)
    page = client.get("/sms").text
    client.post("/sms/paste", data={"messages": "\n\n".join(texts), "return_to": "/sms", "__session": _token(page)})
    return client


def test_something_missing_says_why_and_offers_the_way_on(inbox):
    """NF-12AU (owner, 2026-12-22): a payment that is not here is no dead end. A skipped message says why and what to do;
    a declined one moved no money, so it offers nothing."""
    c, accounts, _ = inbox
    client = _in_app(c, [DECLINED, OFFER, TEXT])
    page = client.get("/sms").text
    sheet = page[page.index('id="sms-skipped"'):page.index('id="sms-reads"')]
    assert "Something missing?" in page and 'href="#sms-paste" data-open-sheet' in page
    rows = re.findall(r'<div class="phone-row">(.*?)</div>', sheet, re.S)
    assert len(rows) == 2 and "Looked like an offer" in rows[0] and "120" in rows[0]
    assert "NOON" in rows[1] and "900" in rows[1] and "Payment declined" in rows[1] and "href" not in rows[1]
    add = re.search(r'href="(/accounts/add-transaction[^"]+)"', rows[0]).group(1).replace("&amp;", "&")
    assert "amount=120" in add and "sms_fp=" in add
    c.sms_imports.mark_seen(re.search(r"sms_fp=(\w+)", add).group(1))                # saved by hand: it is not missing now
    assert [m["why"] for m in c.sms_imports.skipped()] == ["declined"]


def test_a_message_read_before_opens_what_it_became(inbox):
    c, accounts, cats = inbox
    _in_app(c, [TEXT])
    batch = c.db.scalar("SELECT MAX(id) FROM bank_import_batches")
    _in_app(c, [TEXT])
    assert [(m["why"], m["ref"]) for m in c.sms_imports.skipped()] == [("read", "")]   # still waiting for its check
    txn = c.transactions.record_outflow("2026-10-04", accounts["cib"].id, "147.87", cats["EXP.PERSONAL.FOOD"].id)
    c.db.execute("UPDATE bank_import_rows SET status='POSTED',transaction_id=? WHERE batch_id=?", (txn.id, batch))
    page = _phone(c).get("/sms").text
    assert "Already saved" in page and f'href="/t/{txn.ref}"' in page


@pytest.mark.parametrize("text", [
    CODE, "Use 482913 to pay EGP 750 at JUMIA", "رمز التحقق 482913 لعملية بمبلغ 750 جنيه عند جوميا",
    "ك\u0640ود التأكيد 4829 لدفع EGP 750 at JUMIA", "Password 4829, declined for EGP 750 at NOON",
    "Discount! EGP 750 at JUMIA with 482913", "Your card was declined for EGP 750 at NOON. Your PIN is 4829",
])
def test_a_message_that_could_carry_a_code_is_never_kept(inbox, text):
    c, *_ = inbox
    page = _in_app(c, [text, text]).get("/sms").text
    assert c.sms_imports.skipped() == [] and 'id="sms-skipped"' not in page
    stored = " ".join(str(row["value"]) for row in c.db.all("SELECT value FROM settings"))
    assert "4829" not in stored and "JUMIA" not in stored and "جوميا" not in stored


def test_only_facts_are_kept_never_the_message(inbox):
    c, *_ = inbox
    _in_app(c, [DECLINED + ". Never share your OTP with anyone"])
    kept, = c.sms_imports.skipped()                                             # the bank's own advice is not a code
    assert set(kept) == {"id", "why", "who", "amount", "currency", "kind", "date", "ref"} and kept["who"] == "NOON"
    stored = " ".join(str(row["value"]) for row in c.db.all("SELECT value FROM settings"))
    assert "declined for" not in stored and "2093 was" not in stored
    before = c.sms_imports.skipped()
    good = {"id": "a" * 32, "why": "offer", "who": "Shop", "amount": "10", "currency": "", "kind": "out", "date": "2026-10-04"}
    c.sms_imports.note_skipped([good | {"who": "code 4829"}, good | {"why": "secret"}, good | {"amount": "1e9"}, "text"])
    assert c.sms_imports.skipped() == before                                    # another device cannot slip text in
    c.sms_imports.note_skipped([good | {"id": f"{n:032x}"} for n in range(40)])
    assert len(c.sms_imports.skipped()) == 30


def test_the_inbox_names_what_it_skipped_once(inbox):
    c, *_ = inbox
    stamp = int(WHEN.timestamp() * 1000)

    class Inbox:
        def permission(self): return "granted"
        def take_shared(self): return []
        def since(self, after): return [("CIB", DECLINED, stamp), ("+201001234567", "I owe you EGP 300 at the cafe", stamp),
                                        ("CIB", CODE, stamp), (SENDER, TEXT, stamp + 1)]

    for hour in (1, 2):
        c.sms_imports.read_source(Inbox(), now=WHEN + timedelta(hours=hour))
    assert [m["who"] for m in c.sms_imports.skipped()] == ["NOON"]               # no person's words, no code, no repeat
