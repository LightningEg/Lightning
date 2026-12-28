"""IV-12BC: ten findings from the inbox, each reproduced on the sample year before it was fixed."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def pages(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    load_mohab_2026(c)
    inner = create_app(c)
    mount_phone(inner)

    async def phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await inner(scope, receive, send)

    return SimpleNamespace(c=c, pc=TestClient(create_app(c)), phone=TestClient(phone))


def _text(response) -> str:
    assert response.status_code == 200
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", response.text))


def test_a_mistyped_year_does_not_stop_spending_for_all_time(pages):
    c = pages.c
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    entry = c.transactions.record_outflow("2026-10-01", c.accounts.list()[0].id, "55", food)
    for table, key in (("transactions", "id"), ("ledger_entries", "transaction_id")):  # as an older version could save it
        c.db.execute(f"UPDATE {table} SET date='1026-10-01' WHERE {key}=?", (entry.id,))
    assert "Where did it go?" in _text(pages.pc.get("/birdview/expenses?period=all"))


def test_an_early_loan_payment_has_no_due_date_to_show(pages):
    paid = pages.c.db.scalar("SELECT transaction_id FROM loan_extra_payments WHERE due_date IS NULL OR due_date=''")
    for client in (pages.pc, pages.phone):
        assert "due None" not in _text(client.get(f"/transactions/{paid}"))


def test_a_conversion_names_its_currency_and_home_what_is_set_aside(pages):
    home = pages.phone.get("/").text
    conversion = re.search(r'<a class="phone-txn"(?:(?!</a>).)*Conversion.*?USD.*?</a>', pages.phone.get("/activity?month=2026-09").text, re.S).group(0)
    assert "1,000" in conversion and "· </span>" not in conversion
    rows = pages.c.position.at("2026-10-02").free_cash_working
    assert "Set aside" in home and "Set aside" in str(rows)


def test_a_missing_rate_is_not_called_a_missing_price(pages):
    pages.c.db.execute("DELETE FROM fx_rates")
    text = _text(pages.pc.get("/investments"))
    assert "An exchange rate is missing" in text and "A price is missing" not in text


def test_words_the_app_uses_inside_stay_inside(pages):
    category = pages.c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    for client in (pages.pc, pages.phone):
        assert "M5" not in _text(client.get(f"/categories/{category}/edit"))
    bills = _text(pages.phone.get("/plan/recurring"))
    assert re.search(r"Bills \d+ bills", bills) and not re.search(r"\d+ every month", bills)


def test_an_account_of_certificates_lists_them_until_it_has_transactions(pages):
    account = next(a for a in pages.c.accounts.list() if a.account_type.value == "DEPOSIT")
    for client in (pages.pc, pages.phone):
        page = client.get(f"/accounts/{account.id}")
        assert ("Your certificates" if client is pages.pc else "Your certificate") in page.text and "/investments/holding/" in page.text
        assert "No transactions yet" not in page.text and 'type="search" name="q"' not in page.text.split("<main")[1]
        assert "Your certificate" not in client.get(f"/accounts/{account.id}?q=rent").text  # a search says it found nothing


def test_the_free_cash_page_has_a_title_and_its_popup_keeps_one(pages):
    page = pages.pc.get("/explain/free-cash").text
    assert re.search(r"<h1[^>]*>\s*Free cash", page) and 'id="app-popup-title" class="popup-only"' in page


def test_the_screens_on_a_pc(c, monkeypatch):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    load_mohab_2026(c)
    bank = c.accounts.list()[0].id
    batch, _ = c.bank_imports.stage(bank, "bank.csv", b"Date,Amount,Counterparty\n2026-10-18,-120,Zed Shop\n")
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-ten-session", csrf="test-ten-csrf")
    app = create_app(c)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    host = Host(lambda cfg: Guard(SessionGate(app, session), cfg)).start()
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=require_chromium(), args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 1024, "height": 768}, reduced_motion="reduce")
            page.goto(host.launch_url)
            page.goto(host.origin + "/investments/prices")
            assert page.evaluate("""() => [...document.querySelectorAll('.price-table .price-field')].filter(e => e.offsetParent)
              .every(e => e.getBoundingClientRect().right <= e.closest('.card').getBoundingClientRect().right)""")
            page.goto(host.origin + "/")
            assert page.evaluate("""() => { const b = [...document.querySelector('.chart-x').children].map(e => e.getBoundingClientRect());
              return b.length > 6 && b.slice(1).every((x, i) => x.left >= b[i].right); }""")
            page.set_viewport_size({"width": 1366, "height": 900})
            page.goto(host.origin + "/budget/fill")
            assert page.evaluate("""() => { const mid = e => { const b = e.getBoundingClientRect(); return b.top + b.height / 2; };
              const rows = [...document.querySelectorAll('.fill-table tbody tr')], b = document.querySelector('.fill-from .btn');
              return rows.length > 2 && Math.abs(mid(b) - mid(document.querySelector('.fill-from select'))) < 3 && rows.every(r =>
                Math.abs(mid(r.querySelector('input[type=checkbox]')) - mid(r.querySelector('input[type=number]'))) < 3); }""")
            page.goto(f"{host.origin}/accounts/{bank}/import/{batch}")
            post, place = page.get_by_role("button", name="Post ready rows"), page.get_by_role("button", name="Place them")
            assert not post.is_visible() and "primary" in place.get_attribute("class")
            place.click()
            post.wait_for(state="visible")
    finally:
        host.stop()
