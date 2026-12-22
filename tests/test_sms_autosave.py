"""NF-7AO: bank messages Lightning is sure about save themselves through the review's own post, marked and undoable;
everything else waits for the owner (owner decision 2026-11-09, r31 F3). Each condition that fails sends the
message to review; the same payment typed by hand first is linked, never posted twice."""
from __future__ import annotations

from datetime import date, datetime

import re
import pytest

from lightning.core.errors import ConflictError

NBE_UBER = ("NBE", "تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 2093 عند Uber                  Dow يوم 06/10/26 "
                   "الساعه 11:13 المتاح 3512.40", datetime(2026, 10, 6, 11, 13))
NBE_NEW_SHOP = ("NBE", "تم خصم 88.00 EGP من بطاقة الخصم المباشر رقم 2093 عند ZOOBA                 Dow يوم 06/10/26 "
                       "الساعه 12:00 المتاح 3424.40", datetime(2026, 10, 6, 12, 0))
# A wording no bank pattern knows: read by the general rule, so marked to check.
GENERAL_UBER = ("BankX", "Purchase of EGP 60.00 with card ending 2093 at Uber on 06/10/2026",
                datetime(2026, 10, 6, 13, 0))


@pytest.fixture
def known(c, setup):
    """CIB Current is card …2093, and Uber is a payee filed under Transport by habit."""
    accounts, _ = setup
    transport = c.categories.get_by_code("EXP.PERSONAL.TRANSPORT")
    c.counterparties.create("Uber", transport.id)
    c.sms_imports.assign("2093", accounts["cib"].id)
    return accounts["cib"], transport


def _posted(c, account_id):
    return [t for t in c.transactions.find(__import__("lightning.transactions.domain", fromlist=["TxnFilter"])
                                           .TxnFilter(account_id=account_id, limit=50))[0] if t.amount < 0]


def test_a_sure_message_saves_itself_and_the_rest_wait(c, known):
    cib, transport = known
    result = c.sms_imports.read([NBE_UBER, NBE_NEW_SHOP])
    assert result["saved"] == 1
    saved = c.sms_imports.saved()
    assert [(s["who"], s["amount"], s["linked"]) for s in saved] == [("Uber", "-147.87", False)]
    txn = c.transactions.get_by_ref(saved[0]["ref"])
    assert txn.lines and any(line.category_id == transport.id for line in txn.lines)
    _, rows = c.bank_imports.preview(result["staged"][cib.id])
    waiting = [r for r in rows if r["_status"] == "REVIEW"]
    assert [r["Counterparty"] for r in waiting] == ["ZOOBA"]  # a payee seen for the first time asks


def test_the_general_rule_never_saves_itself(c, known):
    result = c.sms_imports.read([GENERAL_UBER])
    assert result["staged"] and result["saved"] == 0 and c.sms_imports.saved() == []


def test_an_ending_not_assigned_yet_waits(c, setup):
    c.counterparties.create("Uber", c.categories.get_by_code("EXP.PERSONAL.TRANSPORT").id)
    result = c.sms_imports.read([NBE_UBER])
    assert result["saved"] == 0 and result["waiting"] == 1
    c.sms_imports.assign("2093", setup[0]["cib"].id)  # answered now: it goes to review, never posts unseen
    assert c.sms_imports.saved() == []


def test_a_possible_duplicate_waits(c, known):
    """The same date and amount from another message waiting in review: neither posts unnoticed."""
    cib, _ = known
    c.bank_imports.stage(cib.id, "statement.csv", b"Date,Amount,Counterparty\n2026-10-06,-147.87,Uber Egypt\n")
    assert c.sms_imports.read([NBE_UBER])["saved"] == 0


def test_the_same_payment_typed_by_hand_is_linked_not_posted_twice(c, known):
    """7AO3: the entry typed before its message arrived is the message's; the ledger keeps one payment."""
    cib, transport = known
    typed = c.transactions.record_outflow("2026-10-06", cib.id, "147.87", transport.id, counterparty="Uber")
    before = len(_posted(c, cib.id))
    result = c.sms_imports.read([NBE_UBER])
    assert result["saved"] == 1 and len(_posted(c, cib.id)) == before
    saved = c.sms_imports.saved()[0]
    assert saved["linked"] and saved["ref"] == typed.ref
    assert c.sms_imports.review_counts() == {"total": 1, "needed_review": 0, "automatic": 1, "changed": 0}
    c.sms_imports.undo_saved(saved["ref"])  # undoing a link keeps the typed entry
    assert c.sms_imports.review_counts()["changed"] == 1
    assert not c.transactions.get(typed.id).is_void


def test_undo_deletes_the_entry_and_the_message_waits_on_its_review(c, known):
    cib, _ = known
    c.sms_imports.read([NBE_UBER])
    ref = c.sms_imports.saved()[0]["ref"]
    account_id, batch_id = c.sms_imports.undo_saved(ref)
    assert account_id == cib.id and c.transactions.get_by_ref(ref).is_void
    _, rows = c.bank_imports.preview(batch_id)
    assert [r["_status"] for r in rows] == ["REVIEW"] and c.sms_imports.saved() == []
    assert c.bank_imports.waiting(cib.id)


def test_home_says_what_saved_itself_and_from_sms_lists_it_with_undo(c, known):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    from lightning.workflows.review import ReviewInbox
    c.sms_imports.read([NBE_UBER])
    on = date.fromisoformat(c.sms_imports.saved()[0]["at"])
    items = [i for i in ReviewInbox(c).items(on) if i["label"] == "Saved from SMS"]
    assert len(items) == 1 and items[0]["href"] == "/sms#saved" and items[0]["action"] == "Undo"
    client = TestClient(create_app(c))
    page = client.get("/sms").text
    ref = c.sms_imports.saved()[0]["ref"]
    assert 'id="saved"' in page and f'href="/t/{ref}"' in page and 'action="/sms/undo"' in page
    assert client.get(f"/t/{ref}").status_code == 200
    undone = client.post("/sms/undo", data={"ref": ref})
    assert "/import/" in str(undone.url) and c.sms_imports.saved() == []
    assert not [i for i in ReviewInbox(c).items(on) if i["label"] == "Saved from SMS"]


def test_phone_saving_modes_with_a_top_up(c, known):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app

    cib, _ = known
    vodafone = c.counterparties.create("Vodafone", alias="Voda")
    client = TestClient(create_app(c))
    sender, text, when = NBE_UBER
    message = text.replace("Uber", "VODA TOP-UP")
    assert client.post("/sms/read-one", data={"text": message}).json()["counterparty"] == "Vodafone"
    for mode, amount, expected in [("review", "51.00", 0), ("classified", "52.00", 0), ("known", "53.00", 1)]:
        page = client.post("/sms/saving", data={"mode": mode})
        assert re.search(rf'value="{mode}"[^>]* checked', page.text)
        result = c.sms_imports.read([(sender, message.replace("147.87", amount), when)])
        assert result["saved"] == expected
        row = c.bank_imports.preview(result["staged"][cib.id])[1][0]
        assert row["_counterparty_id"] == vodafone
    assert c.sms_imports.saved()[0]["who"] == "Vodafone"
    txn = c.transactions.get_by_ref(c.sms_imports.saved()[0]["ref"])
    assert txn.counterparty == "Vodafone"
    assert any(line.category_id == c.categories.get_by_code("EXP.UNACCOUNTED").id for line in txn.lines)


def test_top_up_matches_only_a_complete_saved_name_or_alias(c):
    vodafone = c.counterparties.create("Vodafone")
    assert c.counterparties.sms_payee("vodafone top up")["id"] == vodafone
    assert c.counterparties.sms_payee("Top-up Vodafone")["id"] == vodafone
    wallet = c.counterparties.create("Vodafone Cash")
    assert c.counterparties.sms_payee("Vodafone Cash top up")["id"] == wallet
    exact = c.counterparties.create("Vodafone Top Up")
    assert c.counterparties.sms_payee("VODAFONE TOP-UP")["id"] == exact


def test_sms_matches_profile_spellings_inside_unfamiliar_labels(c):
    bookshop = c.counterparties.create("Cedar Books", alias="Papertrail")
    telco = c.counterparties.create("Vodafone")
    coffee = c.counterparties.create("بن النيل")
    for label, expected in [("POS CedarBooks terminal 42", bookshop), ("PAPERTRAIL monthly fee", bookshop),
                            ("web Papertrali invoice", bookshop), ("vodaphone top up", telco),
                            ("عمليّة بُنّ النّيل فرع ٣", coffee)]:
        assert c.counterparties.sms_payee(label)["id"] == expected
    assert c.counterparties.sms_match("Papertrail via Vodafone") == (None, True)
    assert c.counterparties.sms_payee("SuperPapertrailExpress") is None
    c.counterparties.create("Papertrain")
    assert c.counterparties.sms_match("POS Papertraix invoice") == (None, True)


def test_sms_account_label_blocks_an_embedded_payee(c, known):
    c.account_flows.open_account("Metro Wallet", "CASH", "2026-09-01", "0")
    c.counterparties.create("Metro")
    assert c.counterparties.sms_match("Metro Wallet payment") == (None, True)


def test_two_saved_payees_in_a_bank_label_wait_for_review(c, known):
    account, transport = known
    c.counterparties.create("Metroline", transport.id)
    c.settings.set("sms_save_mode", "known")
    sender, text, received = NBE_UBER
    result = c.sms_imports.read([(sender, text.replace("Uber", "Uber via Metroline"), received)])
    row = c.bank_imports.preview(result["staged"][account.id])[1][0]
    assert row["_identity_ambiguous"] and row["_status"] == "REVIEW"
    assert result["saved"] == 0


def test_one_remembered_purchase_label_covers_its_other_messages(c, known):
    """A decision to remember a label (older versions' From SMS, still replayed by a paired device) keeps its meaning."""
    account, transport = known
    c.settings.set("sms_save_mode", "review")
    party = c.counterparties.create("Mobile Company")
    sender, text, received = NBE_UBER

    def read(label, amount):
        msg = text.replace("Uber", label).replace("147.87", amount)
        batch = c.sms_imports.read([(sender, msg, received)])["staged"][account.id]
        return batch, c.bank_imports.preview(batch)[1][0]

    batch, first = read("TERMINAL TOP UP", "50.00")
    second, _ = read("terminal top up", "75.00")
    other, _ = read("TERMINAL HANDSET", "600.00")
    decision = {"match": "new", "category_id": transport.id, "counterparty_id": party, "counterparty": "Mobile Company",
                "remember_sms_category": True}
    assert not c.bank_imports.confirm(batch, {first["_import_row_id"]: decision})["errors"]
    assert c.bank_imports.preview(batch)[1][0]["_status"] == "POSTED"
    pending = c.bank_imports.preview(second)[1][0]
    assert (pending["_counterparty_id"], pending["_category_id"], pending["_status"]) == (party, transport.id, "REVIEW")
    assert c.bank_imports.preview(other)[1][0]["_counterparty_id"] is None
    with pytest.raises(ConflictError):
        c.bank_imports.confirm(batch, {first["_import_row_id"]: decision})
    assert c.bank_imports.summary(batch)["posted"] == 1
    c.settings.set("sms_save_mode", "classified")
    _, future = read("TERMINAL TOP UP", "80.00")
    assert future["_status"] == "POSTED" and future["_counterparty_id"] == party


def test_phone_links_the_sms_to_the_chosen_entry(c, known):
    import re
    from test_phone_capture import _phone
    account, category = known
    typed = c.transactions.record_outflow("2026-10-06", account.id, "147.87", category.id, counterparty="Uber")
    c.settings.set("sms_save_mode", "review")
    batch = c.sms_imports.read([NBE_UBER])["staged"][account.id]
    row = c.bank_imports.preview(batch)[1][0]
    phone = _phone(c)
    sheet = f"/sms/item/r{batch}-{row['_import_row_id']}"
    page = phone.get(sheet).text
    assert "Is this a payment you already entered?" in page
    token = re.search(r'name="__session" value="([^"]*)"', page).group(1)
    phone.post(sheet, data={"link": typed.id, "__session": token})
    assert c.bank_imports.summary(batch)["linked"] == 1
    assert len(_posted(c, account.id)) == 1


def test_a_message_another_app_shares_in_waits_for_review(c, known):
    """r64: any app can hand Lightning a text, so a shared message is never saved by itself, even one a bank
    pattern reads with a known card ending; the same text from the bank's sender in the inbox still saves."""
    from lightning.sms_imports import SHARED
    cib, _ = known
    result = c.sms_imports.read([(SHARED, NBE_UBER[1], NBE_UBER[2])])
    assert result["saved"] == 0 and c.sms_imports.saved() == []
    _, rows = c.bank_imports.preview(result["staged"][cib.id])
    assert [r["Counterparty"] for r in rows if r["_status"] == "REVIEW"] == ["Uber"]


def test_replacement_sms_returns_even_if_count_is_unchanged(c, known):
    import json
    from lightning.sms_imports import SAVED_KEY, UNREAD_KEY, WAITING_KEY
    from lightning.workflows.review import ReviewInbox

    on = date(2026, 10, 6)
    def identities(ref):
        for key in (SAVED_KEY, UNREAD_KEY, WAITING_KEY):
            c.settings.set(key, json.dumps([{"ref": ref, "at": on.isoformat()}]))
        return {item["review_id"] for item in ReviewInbox(c).items(on) if item["href"].startswith("/sms")}
    first = identities("A")
    assert len(first) == 3
    assert first == identities("A")
    assert first.isdisjoint(identities("B"))
    assert c.sms_imports.saved_recently(date(2026, 10, 5)) == 0
