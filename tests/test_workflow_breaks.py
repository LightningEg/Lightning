"""IV-11AP: jobs that broke on the way (section 3, 2026-12-22). A real browser for what a tap does, the app for the rest."""
import html
import re
import time
from datetime import date

from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from lightning.workflows import todo
from tests.test_phone_add_browser import phone  # noqa: F401  (the fixture)


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def on_phone(scope, receive, send):
        scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(on_phone, follow_redirects=False)


def _choose_payee(page, name):
    page.locator('.add-tile[data-open="payee"]:visible').tap()
    page.locator('[data-pane="pick"] [data-find]').fill(name)
    page.locator("[data-choices] button:visible", has_text=name).first.tap()


def test_the_payees_usual_account_opens_and_save_saves_to_the_account_on_screen(phone, c):  # noqa: F811
    """Koshary is usually paid from the cash wallet: choosing it moves the sheet there with the amount kept, a tap on
    Save meanwhile never saves to the account that is leaving the screen, and one tap saves to the one that is shown."""
    page, host = phone
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.fill("#popup-amount", "25")
    wallet = c.db.scalar("SELECT id FROM accounts WHERE name='Cash wallet'")
    page.route(f"**/accounts/{wallet}/transaction/new*", lambda route: (time.sleep(.4), route.continue_())[1])
    _choose_payee(page, "Koshary El Tahrir")
    page.locator(".add-foot .phone-save").evaluate("button => button.click()")
    page.wait_for_url(f"**/accounts/{wallet}/transaction/new*")
    page.locator('[data-value="account"]:visible', has_text="Cash wallet").wait_for()
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before and page.input_value("#popup-amount") == "25"
    page.locator(".add-foot .phone-save").tap()
    page.wait_for_selector(".phone-flash")
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 1
    saved = c.transactions.get(c.db.scalar("SELECT MAX(id) FROM transactions"))
    assert saved.counterparty == "Koshary El Tahrir"
    assert c.db.scalar("SELECT account_id FROM ledger_entries WHERE transaction_id=? LIMIT 1", (saved.id,)) == wallet


def test_an_empty_expense_says_each_thing_once_and_it_can_be_read(phone, c):  # noqa: F811
    page, host = phone
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")
    page.locator(".add-foot .phone-save").tap()
    page.wait_for_selector(".phone-amount .field-error")
    shown = page.locator("#app-popup-content .field-error:visible")
    assert shown.all_inner_texts() == ["Enter an amount."]
    assert shown.evaluate("e => getComputedStyle(e).color") == "rgb(176, 26, 80)"      # rose on the white top
    page.fill("#popup-amount", "25")
    page.locator(".add-foot .phone-save").tap()                                         # now it asks for the category, by showing them
    assert page.locator('.add-tile[data-open="category"]').get_attribute("aria-expanded") == "true"


def test_top_up_opens_the_page_that_tops_up(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    client = _phone(c)
    row = re.search(r'<a [^>]*href="([^"]+)"[^>]*>(?:(?!</a>).)*Top up', client.get("/todo").text, re.S)
    assert row and row.group(1).split("?")[0] == "/plan/reserves"
    assert 'action="/reserves/emergency"' in client.get(row.group(1)).text


def test_a_recurring_card_offers_an_answer_not_a_page_in_a_sheet(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    client = _phone(c)
    for waiting in todo.build(c, date(2026, 10, 20)).review:   # the cards reach the ideas once nothing needs the person
        todo.set_dismissed(c, date(2026, 10, 20), waiting.key, True)
    rows = todo.build(c, date(2026, 10, 20)).rows
    here = "/todo/cards?i=" + str(next(i for i, row in enumerate(rows) if row.href.startswith("/plan/recurring#")))
    page = client.get(here).text
    assert 'href="/plan/recurring' not in page.split("<main", 1)[1].split("Up next", 1)[0]
    action = re.search(r'action="(/plan/suggestions/\d+/not-recurring)"', page).group(1)
    names = [s["name"] for s in c.planning.suggestions()]
    answer = client.post(action, headers={"referer": "http://testserver" + here})
    assert answer.headers["location"].startswith(here)
    assert len(c.planning.suggestions()) == len(names) - 1
    elsewhere = client.post(action, data={"return_to": "//example.com"})
    assert elsewhere.headers["location"].startswith("/plan/recurring")


def test_an_import_with_no_row_ready_says_so_and_saves_nothing(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    batch = c.db.one("SELECT id, account_id FROM bank_import_batches ORDER BY id DESC LIMIT 1")
    url = f"/accounts/{batch['account_id']}/import/{batch['id']}"
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    answer = _phone(c).post(url + "/confirm", data={"view": "summary"})
    assert answer.status_code == 400 and "No row is ready yet. Answer one first." in answer.text
    assert "0 posted" not in answer.text and c.db.scalar("SELECT COUNT(*) FROM transactions") == before


def _todo_links(client):
    page = client.get("/todo").text.split("todo-hidden")[0]
    return [(html.unescape(href), "data-popup-open" in tag) for tag, href in
            re.findall(r'<div class="todo-item">(<a class="rv-row" href="([^"]+)"[^>]*>)', page)]


def test_every_page_opened_from_to_do_goes_back_to_it(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    client = _phone(c)
    links = _todo_links(client)
    assert len(links) >= 8
    for href, popup in links:
        page = client.get(href.partition("#")[0])
        assert page.status_code == 200, href
        if not popup:
            assert re.search(r'class="phone-back" href="/todo".*?<span>To do</span>', page.text, re.S), href
    c.settings.set("locale", "ar")
    assert 'href="/todo"' in client.get("/plan/reserves?return_to=/todo").text


def test_the_save_that_finishes_a_job_returns_to_to_do(c, monkeypatch):
    """The page stays open while it still has something waiting; the save that ends it lands on To do."""
    from lightning.ui import from_todo
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    here = "http://testserver/plan/reserves?return_to=/todo"
    rows = iter([{("other", "Fund")}, {("other", "Fund")}, {("other", "Fund")}, set()])   # before and after each save
    monkeypatch.setattr(from_todo, "jobs", lambda c, page: next(rows))
    client = _phone(c)
    form = {"action": "/reserves/emergency"}
    fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', re.search(
        rf'<form[^>]*action="{form["action"]}".*?</form>', client.get("/plan/reserves").text, re.S).group(0)))
    stay = client.post(form["action"], data=fields, headers={"referer": here})
    assert stay.status_code == 303 and "return_to=%2Ftodo" in stay.headers["location"]
    done = client.post(form["action"], data=fields, headers={"referer": here})
    assert done.headers["location"].split("?")[0] == "/todo"
    elsewhere = client.post(form["action"], data=fields, headers={"referer": "http://testserver/plan/reserves"})
    assert elsewhere.headers["location"].split("?")[0] == "/reserves"


def test_topping_up_from_to_do_ends_on_to_do_with_the_row_gone(phone, c, monkeypatch):  # noqa: F811
    """The whole way, by hand: To do, Top up, the amount, Save, To do."""
    page, host = phone
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    page.goto(host.origin + "/todo")
    row = page.locator(".todo-item .rv-row", has_text="Top up")
    page.locator(".rv-group", has=row).locator("summary").tap()
    row.first.tap()
    page.wait_for_selector('.fund-acts form[action="/reserves/emergency"]')
    assert page.locator(".phone-back").inner_text().strip() == "To do"
    page.locator('.fund-acts form[action="/reserves/emergency"] button.primary').tap()
    page.wait_for_selector(".phone-flash:not([hidden])")
    left = page.url.split("?")[0].endswith("/todo")
    page.goto(host.origin + "/todo")
    assert left == (row.count() == 0)


def test_making_one_of_several_suggestions_a_bill_returns_to_to_do(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    load_mohab_2026(c)
    client = _phone(c)
    suggested = c.planning.suggestions()[0]
    done = client.post(f"/plan/suggestions/{suggested['counterparty_id']}/not-recurring",
                       headers={"referer": "http://testserver/plan/recurring?return_to=/todo"})
    assert done.headers["location"].startswith("/todo?msg=") and suggested["name"] not in client.get("/todo").text
