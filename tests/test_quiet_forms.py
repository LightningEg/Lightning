"""U3 layout, U8, U9 display, U12, U13: quiet forms with fewer words."""
import pytest
from fastapi.testclient import TestClient

from lightning.ui.web import create_app


@pytest.fixture
def client(c):
    return TestClient(create_app(c))


@pytest.fixture
def thndr(c, setup):
    accounts, _ = setup
    return accounts["thndr"]


def test_picker_results_are_one_line_with_exchange_and_no_type_word():
    js = open("lightning/ui/static/app.js", encoding="utf-8").read()
    assert "${item.kind} · ${item.ticker}" not in js
    assert "${item.ticker}${item.exchange ? ` · ${item.exchange}` : \"\"}" in js
    css = open("lightning/ui/static/style.css", encoding="utf-8").read()
    assert ".instrument-results { position: absolute;" in css


def test_salary_setup_asks_when_it_arrives(client, setup):
    html = client.get("/setup/salary").text
    assert "Salary arrives on" in html and "of each month" in html
    assert ">Payday<" not in html


def test_recurring_item_form_is_compact_and_hides_unused_schedule_fields(client):
    html = client.get("/plan/items/new?kind=BILL").text
    assert "form-grid" in html and "plan-form-compact" in html
    monthly_end = html[html.index('id="end_date"') - 120:html.index('id="end_date"')]
    assert "hidden" not in monthly_end
    once = client.get("/plan/items/new?kind=BILL&frequency=ONCE").text
    assert once.count("data-repeat-only hidden") == 2  # Every and Ends only show for a repeating schedule
    assert "data-repeat-only hidden" not in html
