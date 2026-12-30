"""IV-11N, IV-11AU: the phone's first launch. Welcome, the five scenes, setup's steps 4 to 7 after the profile and its
recovery key, and Home's first day that follows (owner decisions, 2026-11-20). Dummy data only."""
from __future__ import annotations

import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.planning.domain import PlanKind
from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from lightning.samples.tour import COIN, cards
from lightning.ui.i18n import ARABIC_UI, translate
from lightning.ui.i18n_onboarding import DRAWN
from test_profile_app import PASSWORD, SECRET, create, token

D = Decimal


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-20")
    cfg = Credentials("http://127.0.0.1:9867")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as client:
        client.get("/__launch", params={"code": cfg.launch_code})
        yield client, app


def ask(client, app, read):
    """Read the open profile on its own thread (the encrypted database stays on the thread that opened it)."""
    return client.portal.call(lambda: read(app.session.container))


def create_in(client, locale):
    """Create a profile in English, then turn to ``locale`` on Welcome's cookie just before it is made."""
    page = client.get("/profiles/new")
    client.cookies.set("lightning_ui_locale", locale)
    return client.post("/profiles/new", data={"csrf": token(page.text), "name": "Home", "currency": "EGP",
                                              "password": PASSWORD, "confirm": PASSWORD, **SECRET})


def said(page) -> str:
    """The words on a page. A title's words are separate spans, so its question is read without the tags."""
    return re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<[^>]+>", "", page.text, flags=re.S))


def session_token(text):
    return token(text, "__session")


def post(client, path, page, **data):
    return client.post(path, data={"__session": session_token(page.text), **data})


# ---------------------------------------------------------------- Welcome and the tour (11N1, 11AU)

def test_welcome_shows_the_river_and_offers_the_tour_or_setup(phone):
    client, _ = phone
    page = client.get("/profiles")
    assert 'data-stop="hello"' in page.text and '<div class="nile' in page.text
    assert 'href="/profiles/tour"' in page.text and 'href="/profiles/new"' in page.text and "Skip to setup" in page.text
    assert "Already have a profile?" in page.text and 'href="/profiles/receive"' in page.text
    assert "passphrase" not in page.text.lower()


def test_start_fresh_beside_another_profile_goes_through_the_tour_once(phone):
    """Owner, 2026-12-23: with a profile, a backup or a removed profile here, Start fresh skipped the tutorial."""
    client, _ = phone
    create(client, "Home")
    page = client.get("/settings")
    client.post("/profiles/delete", data={"csrf": token(page.text.split('id="delete-sheet"', 1)[1])})
    assert '<a class="start-tile" href="/profiles/tour">' in client.get("/profiles").text
    last = client.get("/profiles/tour?card=5")
    assert 'href="/profiles/new"' in last.text
    assert '<a class="start-tile" href="/profiles/new">' in client.get("/profiles").text  # seen: straight to setup


def test_the_tour_is_five_scenes_in_the_owners_order_and_ends_on_setup(phone):
    client, _ = phone
    keys = [card.key for card in cards()]
    assert keys == ["safety", "quick", "went", "safe", "worth"]   # your numbers are safe first (owner, 2026-12-23)
    for n, card in enumerate(cards(), 1):
        page = client.get(f"/profiles/tour?card={n}")
        assert page.status_code == 200 and card.question in said(page) and f'data-stop="{card.stop}"' in page.text
        assert ("/profiles/tour?card=%d" % (n + 1) in page.text) == (n < 5)
        assert re.search(r'<a href="/profiles/new">\s*Skip\s*</a>', page.text)   # every scene can be skipped
    assert "Set up Lightning" in client.get("/profiles/tour?card=5").text
    assert client.get("/profiles/tour?card=9").text == client.get("/profiles/tour").text  # out of range: the first


def test_the_tours_figures_add_up():
    safety, quick, went, safe, worth = cards()
    assert went.lead == sum(r.amount for r in went.rows)
    assert safe.lead == sum(r.amount for r in safe.rows) == D("1000")
    assert safe.left == (D("11000"), D("8000"), D("3000"))            # what is on board after each place is filled
    assert [n * COIN for n in safe.coins] == [-r.amount for r in safe.rows[1:]]   # a coin for each 1,000 that leaves
    assert sum(safe.coins) * COIN + safe.lead == safe.rows[0].amount              # and the rest stays: one coin
    assert worth.own == sum(r.amount for r in worth.rows) == D("83000")
    assert worth.lead == worth.own - worth.owe == D("43000")
    assert worth.owe == sum(r.amount for r in worth.rows[:2])         # the water covers the bottom course exactly


def test_the_safe_to_spend_scene_draws_every_coin(phone):
    """Owner, 2026-12-23: the coins leave for the places that wait for them; what stays on board is yours."""
    client, _ = phone
    page = client.get("/profiles/tour?card=4").text
    assert page.count('class="go go-') == page.count('class="slot"') == 10 and page.count('class="mine"') == 1
    for text in ("Bills", "Budget", "Savings", "You have", "Safe to spend", "11,000", "1,000"):
        assert text in page, text


def test_your_numbers_are_safe_says_why_and_what_goes_out(phone):
    client, _ = phone
    page = client.get("/profiles/tour?card=1").text
    for text in ("No account", "Locked", "Public code", "What goes out:"):
        assert text in page, text
    assert "open source" not in page.lower()   # the code is public to read; its licence is its own


@pytest.mark.parametrize("words", [*DRAWN, "EGP"])
def test_words_the_drawing_says_are_never_translated_in_the_app(words):
    """A payee called Carrefour keeps its name, and EGP stays the app's own ج.م."""
    assert words not in ARABIC_UI


def test_the_tour_reads_in_arabic(phone):
    client, _ = phone
    client.cookies.set("lightning_ui_locale", "ar")
    for n, card in enumerate(cards(), 1):
        page = client.get(f"/profiles/tour?card={n}").text
        for text in filter(None, (card.question, card.answer, card.lead_label, *(r.label for r in card.rows))):
            assert text in DRAWN or translate(text, "ar") != text, text
            assert f">{text}<" not in page, text


@pytest.mark.parametrize("path", ["/profiles", "/profiles/tour?card=1", "/profiles/tour?card=2", "/profiles/tour?card=3",
                                  "/profiles/tour?card=4", "/profiles/tour?card=5", "/profiles/new"])
def test_every_scene_before_the_profile_reads_in_arabic(phone, path):
    client, _ = phone
    client.cookies.set("lightning_ui_locale", "ar")
    page = re.sub(r'<b class="suggestion-words".*?</b>|<span translate="no">.*?</span>', "", client.get(path).text)
    body = re.sub(r"<script.*?</script>|<[^>]+>", " ", re.sub(r"^[^>]*>", "", page.split("<body", 1)[1]), flags=re.S)
    english = [w for w in re.findall(r"[A-Za-z]{4,}", body) if w not in ("Lightning", "github", "LightningEg", "https")]
    assert not english, english


# ---------------------------------------------------------------- setup's steps 4 to 7 (11N2, 11AU)

def test_a_new_phone_profile_goes_on_to_its_first_account(phone):
    client, app = phone
    page = create(client, setup=True)
    assert page.url.path == "/start/account"
    assert "4 of 7" in page.text and "Where does your money land?" in said(page)
    assert ask(client, app, lambda c: c.settings.get("phone_start")) == "open"


def test_the_whole_setup_bank_salary_cash_then_home(phone):
    client, app = phone
    page = create(client, setup=True)
    page = post(client, "/start/account", page, account_type="BANK", institution="CIB", name="",
                opening_balance="18,500")
    assert page.url.path == "/start/salary" and "5 of 7" in page.text
    bank = ask(client, app, lambda c: next(a for a in c.accounts.list() if a.account_type.value == "BANK"))
    assert bank.institution == "CIB" and bank.name.startswith("CIB")
    page = post(client, "/start/salary", page, amount="30,000", payday="25", account_id=str(bank.id))
    assert page.url.path == "/start/cash" and "One week with your wallet" in page.text
    income = ask(client, app, lambda c: c.planning.items((PlanKind.INCOME,)))
    assert len(income) == 1 and income[0].account_id == bank.id
    page = post(client, "/start/cash", page, opening_balance="2,000")
    assert page.url.path == "/start/phone" and "7 of 7" in page.text
    wallet = ask(client, app, lambda c: next(a for a in c.accounts.list() if a.cash_at_hand))
    assert wallet.name == "Cash wallet"
    page = post(client, "/start/finish", page)
    assert page.url.path == "/profiles/ready" and "Ready," in page.text   # morning, then Home
    assert ask(client, app, lambda c: c.settings.get("phone_start")) == "done"
    assert ask(client, app, lambda c: c.settings.get("first_day_bills")) == "open"
    assert client.get("/start").url.path in ("/", "/home")   # setup does not come back once done


def test_every_step_can_be_skipped_and_a_cash_salary_waits_for_the_wallet(phone):
    client, app = phone
    page = create(client, setup=True)
    page = post(client, "/start/skip", page, step="account")
    assert page.url.path == "/start/salary" and "Cash, in hand" in page.text
    page = post(client, "/start/salary", page, amount="12000", payday="1", account_id="cash")
    assert page.url.path == "/start/cash" and not ask(client, app, lambda c: c.planning.items((PlanKind.INCOME,)))
    assert "I never use cash" not in page.text   # the salary needs the wallet
    page = post(client, "/start/cash", page, opening_balance="")
    wallet = ask(client, app, lambda c: next(a for a in c.accounts.list() if a.cash_at_hand))
    income = ask(client, app, lambda c: c.planning.items((PlanKind.INCOME,)))
    assert len(income) == 1 and income[0].account_id == wallet.id
    page = post(client, "/start/skip", page, step="phone")
    assert page.url.path == "/profiles/ready" and ask(client, app, lambda c: c.settings.get("phone_start")) == "done"


def test_a_closed_app_comes_back_to_the_step_it_left(phone):
    client, app = phone
    page = create(client, setup=True)
    post(client, "/start/account", page, account_type="CASH", institution="Vodafone Cash", name="Wallet")
    assert client.get("/").url.path == "/start/salary"


def test_a_bad_amount_keeps_the_step_and_says_why(phone):
    client, _ = phone
    page = create(client, setup=True)
    page = post(client, "/start/skip", page, step="account")
    page = post(client, "/start/salary", page, amount="lots", payday="40", account_id="cash")
    assert page.status_code == 400 and "5 of 7" in page.text


def test_a_sample_instead_ends_setup(phone):
    client, app = phone
    create(client, setup=True)
    page = client.get("/start/samples")  # looking changes nothing: there is a way back to your own setup
    assert ask(client, app, lambda c: c.settings.get("phone_start")) != "done"
    assert 'action="/sample/amr"' in page.text and "Back to my own setup" in page.text
    assert "Your payday" not in page.text and 'href="/start"' in page.text
    post(client, "/sample/amr", page)
    assert ask(client, app, lambda c: c.settings.get("phone_start")) == "done"
    assert client.get("/start/samples").url.path == "/"  # not over records that exist


@pytest.mark.parametrize("kind, bills", [("import", "none"), ("starter", "open")])
def test_a_lightning_file_instead_of_the_bank_salary_and_cash_steps(phone, kind, bills):
    from lightning.bootstrap import build
    from lightning.workflows import starter_import
    from lightning.workflows.data_export import export_all
    from test_starter_import import acct, entry, workbook
    source = build(":memory:")
    starter = workbook([acct("Old bank", bal=900)], [], [entry("2026-01-05", "Old bank", "Food & groceries", "Shop", -5)])
    starter_import.confirm(source, starter)
    full = export_all(source, "xlsx")[0]
    source.db.close()
    client, app = phone
    page = create(client, setup=True)
    assert 'href="/exports/import/copy"' in page.text and "I have a Lightning file" in page.text
    upload = client.get("/exports/import/copy")
    assert 'class="phone-back" href="/start"' in upload.text
    session = token(upload.text, "__session")
    review = client.post("/exports/import", files={"workbook": ("mine.xlsx", full if kind == "import" else starter)}, data={"__session": session})
    done = client.post(f"/exports/{kind}", data={"action": "confirm", "__session": session, "token": token(review.text, "token"),
                                     "payload": token(review.text, "payload")})
    assert 'href="/start/phone"' in done.text, done.text[-900:]
    assert client.get("/").url.path == "/start/phone"  # a closed app comes back to what is left
    page = post(client, "/start/finish", client.get("/start/phone"))
    assert page.url.path == "/profiles/ready"
    assert ask(client, app, lambda c: (c.settings.get("phone_start"), c.settings.get("first_day_bills"))) == ("done", bills)


def test_the_bank_step_offers_tiles_a_search_and_nothing_that_holds_no_money(phone):
    client, app = phone
    create(client, setup=True)
    page = client.get("/start/account").text
    for bank in ("CIB", "NBE", "Banque Misr", "QNB", "Vodafone Cash", "Other"):
        assert bank in page, bank
    assert "InstaPay" not in page  # it moves money between banks and keeps none
    assert 'data-bank-pick="Banque du Caire" data-kind="BANK"' in page and 'data-bank-pick="Orange Cash" data-kind="CASH"' in page


def test_a_wallet_picked_at_the_bank_step_is_saved_as_a_wallet(phone):
    client, app = phone
    page = create(client, setup=True)
    post(client, "/start/account", page, institution="Vodafone Cash", account_type="BANK", opening_balance="300")
    kinds = ask(client, app, lambda c: [a.account_type for a in c.accounts.list()])
    assert len(kinds) == 1 and "bank" not in str(kinds[0]).lower()


def test_loading_the_demo_from_setup_ends_it(phone):
    """The browser tests make a profile, then load the demo from the page they land on: setup's first account."""
    client, app = phone
    page = create(client, setup=True)
    assert 'name="lightning-session"' in page.text
    home = post(client, "/demo", page)
    assert ask(client, app, lambda c: c.settings.get("phone_start")) == "done"
    assert home.url.path in ("/", "/home") and "/start/" not in str(home.url)


def test_step_six_explains_sms_before_asking(phone):
    client, _ = phone
    page = create(client, setup=True)
    for step in ("account", "salary", "cash"):
        page = post(client, "/start/skip", page, step=step)
    assert page.url.path == "/start/phone"
    assert "never from people" in page.text and "Finish setup" in page.text


@pytest.mark.parametrize("path", ["/start/account", "/start/salary", "/start/cash", "/start/phone"])
def test_every_step_reads_in_arabic(phone, path):
    client, app = phone
    create_in(client, "ar")   # chosen on Welcome, before the profile exists
    assert ask(client, app, lambda c: c.settings.get("locale")) == "ar"
    text = client.get(path).text
    body = re.sub(r"<script.*?</script>|<[^>]+>", " ", re.sub(r"^[^>]*>", "", text.split("<body", 1)[1]), flags=re.S)
    english = [w for w in re.findall(r"[A-Za-z]{4,}", body) if w not in ("Lightning", "Vodafone", "InstaPay", "Cash")]
    assert not english, english


# ---------------------------------------------------------------- Home's first day after setup (11N3)

def _set_up(client):
    page = create(client, setup=True)
    page = post(client, "/start/account", page, account_type="BANK", institution="NBE", name="NBE", opening_balance="9,000")
    bank_id = re.search(r'name="account_id" value="(\d+)"', page.text).group(1)
    page = post(client, "/start/salary", page, amount="20,000", payday="1", account_id=bank_id)
    page = post(client, "/start/cash", page, opening_balance="1,500")
    post(client, "/start/finish", page)
    return client.get("/")


def test_after_setup_home_asks_for_bills_and_a_first_payment(phone):
    client, _ = phone
    home = _set_up(client)
    assert "Your regular bills" in home.text and "Your first payment" in home.text
    assert "Your salary account" not in home.text and "Your payday" not in home.text  # setup did both
    assert "10,500" in said(home) and "Two quick things left" in said(home) and "steps done" not in said(home) and "I have no regular bills" in home.text


def test_no_regular_bills_passes_the_bills_step(phone):
    client, app = phone
    home = _set_up(client)
    home = post(client, "/start/no-bills", home)
    assert ask(client, app, lambda c: c.settings.get("first_day_bills")) == "none"
    assert "One quick thing left" in said(home) and "I have no regular bills" not in home.text


def test_a_skipped_payday_stays_on_the_first_day(phone):
    client, _ = phone
    page = create(client, setup=True)
    for step in ("account", "salary"):
        page = post(client, "/start/skip", page, step=step)
    page = post(client, "/start/cash", page, opening_balance="800")
    post(client, "/start/finish", page)
    page = client.get("/")
    assert "Your payday" in page.text and "Your regular bills" in page.text and "800" in said(page)
    assert "Your salary account" not in page.text   # the cash wallet is an account


def test_skipping_everything_ends_on_the_empty_profiles_page(phone):
    client, _ = phone
    page = create(client, setup=True)
    for step in ("account", "salary", "cash", "phone"):
        page = post(client, "/start/skip", page, step=step)
    page = client.get("/")
    assert "Where do you keep your money?" in page.text and 'id="samples"' in page.text


def test_a_new_phone_profile_is_offered_its_bank_sms(phone):
    """IV-11AF (Play, r63): reading bank SMS is the core of capture, so a profile that skipped setup is offered it on
    its first screen; From SMS then shows the disclosure before Android's question."""
    client, _ = phone
    page = create(client, setup=True)
    for step in ("account", "salary", "cash", "phone"):
        page = post(client, "/start/skip", page, step=step)
    page = client.get("/")
    assert 'href="/sms?return_to=%2F"' in page.text and "Read your bank SMS" in page.text
    assert page.text.index('id="bank-sms"') < page.text.index('id="samples"')
    assert client.get("/sms?return_to=%2F").status_code == 200


def test_a_profile_from_before_setup_keeps_its_three_steps(tmp_path, monkeypatch):
    from datetime import date
    from lightning.ui.phone.screens import home
    from test_phone_home import build
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "old.db")
    screen = home.build(c, date(2026, 10, 4))
    assert [key for key, _ in screen.steps] == ["account", "payday", "payment"] and screen.state == "first_run"
    c.db.close()
