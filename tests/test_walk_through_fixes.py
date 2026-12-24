"""IV-12BD: a new person's first day, walked through on PC and phone (owner, 2026-12-23). Each fault was met there first."""
from __future__ import annotations

import re
import socket
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi.testclient import TestClient

from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium
from tests.screens import said
from tests.payees import own_payee

TODAY = "2026-12-23"


@pytest.fixture
def day_one(c, monkeypatch):
    """CIB with 24,300 typed today, a saved payee, on both surfaces."""
    monkeypatch.setenv("LIGHTNING_TODAY", TODAY)
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    bank = c.account_flows.open_account("CIB", "BANK", "1900-01-01", "24300", opening_balance_date=TODAY, institution="CIB")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD")
    own_payee(c, "Carrefour", food.id)
    inner = create_app(c)
    mount_phone(inner)

    async def phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await inner(scope, receive, send)

    pc = create_app(c)
    return SimpleNamespace(c=c, bank=bank.id, food=food.id, pc_app=pc, phone_app=phone,
                           pc=TestClient(pc, base_url="http://127.0.0.1"), phone=TestClient(phone, base_url="http://127.0.0.1"))


def _staged(d, *rows):
    text = "Date,Counterparty,Amount\n" + "".join(f"{day},{name},{amount}\n" for day, name, amount in rows)
    batch, _ = d.c.bank_imports.stage(d.bank, "cib.csv", text.encode())
    return batch, {row["Counterparty"].casefold(): row["_import_row_id"] for row in d.c.bank_imports.preview(batch)[1]}


def _post(d, batch, ids, client=None):
    form = {}
    for name, row_id in ids.items():
        form |= {f"category_{row_id}": str(d.food), f"counterparty_{row_id}": name.title()}
    return (client or d.pc).post(f"/accounts/{d.bank}/import/{batch}/confirm", data=form)


def _entry(c, name):
    return c.db.scalar("SELECT id FROM transactions WHERE counterparty=? COLLATE NOCASE ORDER BY id DESC LIMIT 1", (name,))


def test_a_statement_older_than_the_balance_typed_leaves_that_balance(day_one):
    d = day_one
    batch, ids = _staged(d, ("2026-12-11", "Talabat", "-181"), ("2026-12-12", "Kiosk", "-91.25"), (TODAY, "Zooba", "-100"))
    assert _post(d, batch, ids).status_code == 200
    # The two older ones were already taken off the 24,300; the one of today is spent from it.
    assert d.c.reporting.account_balance(d.bank, TODAY) == Decimal("24200")
    assert d.c.reporting.account_balance(d.bank, "2026-12-11") == Decimal("24391.25")


def test_one_row_with_a_question_does_not_hold_back_the_others(day_one):
    d = day_one
    batch, ids = _staged(d, (TODAY, "Carrefour Maadi", "-320.50"), (TODAY, "Talabat", "-180"), (TODAY, "Kiosk", "-95"))
    page = _post(d, batch, ids)
    assert page.status_code == 200 and "2 posted" in page.text and said("This payee resembles a saved one") in page.text
    assert d.c.reporting.account_balance(d.bank, TODAY) == Decimal("24025")
    waiting = [r["Counterparty"] for r in d.c.bank_imports.preview(batch)[1] if r["_status"] == "REVIEW"]
    assert waiting == ["Carrefour Maadi"]
    # Alone it still saves nothing and says so.
    again = _post(d, batch, {"carrefour maadi": ids["carrefour maadi"]})
    assert "Nothing was imported yet" in again.text and _entry(d.c, "Carrefour Maadi") is None


def test_a_deleted_statement_payment_comes_back_by_undo_and_by_restore(day_one):
    d = day_one
    empty = d.c.account_flows.open_account("Old wallet", "CASH", "2026-01-01", "0").id
    d.bank, home = empty, d.bank
    batch, ids = _staged(d, ("2026-12-11", "Talabat", "-181"))          # an imported past may be below zero
    _post(d, batch, ids)
    d.bank = home
    entry = _entry(d.c, "Talabat")
    assert d.c.reporting.account_balance(empty, TODAY) == Decimal("-181")
    with TestClient(d.pc_app, base_url="http://127.0.0.1") as client:      # started as the app is, so its actions can be undone
        deleted = client.post(f"/transactions/{entry}/delete", data={})
        assert d.c.transactions.get(entry).is_void
        group = re.search(r'action="/history/undo".*?name="group_id" value="(\d+)"', deleted.text, re.S).group(1)
        assert "Action undone" in client.post("/history/undo", data={"group_id": group}).text
    assert not d.c.transactions.get(entry).is_void
    d.c.transactions.void(entry)
    d.c.transactions.restore(entry)
    assert d.c.reporting.account_balance(empty, TODAY) == Decimal("-181")


def test_a_balance_just_typed_is_asked_about_from_the_next_day(day_one, monkeypatch):
    d = day_one
    assert said("Check against the bank") not in d.phone.get(f"/accounts/{d.bank}").text
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-24")
    assert said("Check against the bank") in d.phone.get(f"/accounts/{d.bank}").text


def test_starting_balances_are_not_counted_as_transactions(day_one):
    d = day_one
    from lightning.core.dates import parse_date
    start, day = parse_date(TODAY).replace(day=1), parse_date(TODAY)
    assert d.c.reporting.entry_count(start, day) == 0
    d.c.transactions.record_outflow(TODAY, d.bank, "450", d.food, counterparty="Carrefour")
    assert d.c.reporting.entry_count(start, day) == 1


def test_saving_without_a_budget_only_says_saved(day_one):
    d = day_one
    from lightning.ui.routes.register import _budget_feedback
    paid = d.c.transactions.record_outflow(TODAY, d.bank, "450", d.food, counterparty="Carrefour")
    assert _budget_feedback(d.c, paid) == ""


@pytest.fixture
def screens(day_one):
    chromium = require_chromium()  # first: a machine without Playwright skips here, and CI's browser job fails
    from playwright.sync_api import sync_playwright
    servers = []

    def serve(app):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.02)
        servers.append(server)
        return f"http://127.0.0.1:{port}"

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium, args=["--no-sandbox"])

        def page(phone=False):
            size = {"width": 390, "height": 844} if phone else {"width": 1366, "height": 850}
            return browser.new_context(viewport=size, base_url=serve(day_one.phone_app if phone else day_one.pc_app)).new_page()
        yield page
        browser.close()
    for server in servers:
        server.should_exit = True


def _bank(page, name):
    page.locator("#institution").fill(name)
    page.locator("#institution").dispatch_event("change")
    return page.locator("#account_type").input_value()


@pytest.mark.parametrize("phone", [False, True])
def test_the_bank_never_changes_a_type_the_person_chose(day_one, screens, phone):
    page = screens(phone)
    for chosen in ("DEPOSIT", "BROKERAGE", "CASH"):
        page.goto(f"/accounts/new?type={chosen}")
        assert _bank(page, "CIB") == chosen
    page.goto("/accounts/new")
    assert _bank(page, "THNDR") == "BROKERAGE" and _bank(page, "CIB") == "BANK"     # nobody chose: the hint still helps
    page.locator("#account_type").select_option("DEPOSIT", force=True)
    assert _bank(page, "NBE") == "DEPOSIT"
    page.goto(f"/accounts/{day_one.bank}/edit")
    assert _bank(page, "THNDR") == "BANK"


def test_a_message_is_said_once_on_the_pc_too(screens):
    page = screens()
    page.goto("/activity?msg=Account%20CIB%20is%20ready.")
    assert page.locator(".flash", has_text="Account CIB is ready.").count() == 1
    assert "msg=" not in page.url
    page.reload()
    assert page.locator(".flash", has_text="Account CIB is ready.").count() == 0


def test_the_goal_form_fills_the_phones_sheet(screens):
    page = screens(True)
    page.goto("/plan/reserves")
    page.get_by_text("Add a goal").first.click()
    form = page.locator(".reserve-create-form:visible").first.bounding_box()
    for name in ("name", "target"):
        box = page.locator(f".reserve-create-form input[name={name}]:visible").first.bounding_box()
        assert abs(box["x"] - form["x"]) < 2 and abs(box["width"] - form["width"]) < 2
