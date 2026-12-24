"""IV-11X: the findings the phone polish pass logged (r51-r55) and did not fix in its rounds."""
from __future__ import annotations

import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app, templates


def _phone(c):
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-12")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def test_from_sms_goes_back_to_the_page_that_opened_it(mohab):
    """r53 F6: From SMS comes back to whoever opened it, else Money; with nothing waiting it says nothing about it."""
    phone = _phone(mohab)
    assert re.search(r'class="phone-back" href="/home"><svg[^>]*>.*?</svg><span>Home</span>', phone.get("/sms?return_to=%2Fhome").text)
    plain = phone.get("/sms").text
    assert re.search(r'class="phone-back" href="/money"><svg[^>]*>.*?</svg><span>Money</span>', plain)
    if "waiting for you" not in plain:
        assert "Nothing is waiting for you." not in plain


def test_a_name_in_a_to_do_line_keeps_its_own_direction():
    """r51 F7: in Arabic a Latin name must not carry the separator to the wrong side."""
    assert templates.env.filters["isolate"]("Fitness Time Gym") == "⁨Fitness Time Gym⁩"
    row = templates.env.from_string('{% from "partials/river.html" import row with context %}{{ row("Gym", "Due today", href="/x") }}').render(locale="ar")
    assert "<b><bdi>Gym</bdi></b><small>" in row   # V2: the name has its own line and its own direction


def test_compare_scenarios_has_no_pc_tabs_and_no_chart_before_a_change(mohab):
    """r52 F6: Back says Plan, no section tabs, and the chart waits for a scenario."""
    phone = _phone(mohab)
    html = phone.get("/plan/scenarios?what=purchase").text
    assert re.search(r'class="phone-back" href="/plan"><svg[^>]*>.*?</svg><span>Plan</span>', html)
    assert ">Recurring<" not in html and ">Loans<" not in html
    assert "Month-end cash, your plan and with this change" not in html
    back = phone.get("/plan/scenarios?what=purchase&purchase=8000&return_to=%2Fbudget").text
    assert re.search(r'class="phone-back" href="/budget"', back) and 'value="8000"' in back


def test_fill_amounts_are_plain_numbers_a_field_can_show():
    """r55: Fill's boxes for 1,000 or more were empty: the money formatter put commas into number fields, which then
    show nothing. Commas are for text fields only, and the value is never 4.7E+3 either."""
    app_js = open("lightning/ui/static/app.js", encoding="utf-8").read()
    assert """const moneySelector = 'input.money-input:not([type="number"]), """ in app_js
    assert templates.env.filters["typed"](Decimal("4700").normalize()) == "4700"
    for path in ("lightning/ui/templates/phone/budget_fill.html", "lightning/ui/templates/budget_fill.html"):
        assert "row.amount|string" not in open(path, encoding="utf-8").read(), path
