"""Trust section (owner, 2026-12-22): a phone total that leaves accounts out says so behind a small "!", and an account
that holds money for others explains its two balances behind a small "?". No sentence is added to the page."""
from __future__ import annotations

import html
import re

import pytest
from test_figures_agree import _client

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026

WARN = re.compile(r'<button type="button" class="info-tip is-warn" data-tip="([^"]+)"')


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "trust.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


@pytest.mark.parametrize("path", ["/money", "/money/accounts"])
def test_a_missing_rate_is_named_beside_the_total_and_only_then(mohab, path):
    client = _client(mohab, True)
    assert not WARN.search(client.get(path).text)
    with mohab.db.transaction():
        mohab.db.execute("DELETE FROM fx_rates")
    found = WARN.findall(client.get(path).text)
    assert found == ["Dollar brokerage and Dollar savings are not counted yet: the dollar rate is missing."]


def test_home_explains_a_balance_that_holds_money_for_others(mohab):
    page = html.unescape(_client(mohab, True).get("/home").text)
    row = re.search(r'<a class="rv-row" href="/accounts/1">.*?</a>', page, re.S).group(0)   # V2: said on the row itself
    assert "CIB Payroll" in row and ">150,682<" in row and "6,900 more is held for others" in row
    assert page.count("more is held for others") == 1  # the wallets hold nothing for others: nothing to say


def test_the_held_part_and_your_part_add_up_to_the_account(mohab):
    rows = mohab.reporting.owned_spendable_cash_by_account("2026-10-20")
    assert rows and all(r["value"] + r["held"] == r["in_account"] for r in rows)


def test_the_warning_and_the_held_part_speak_arabic(mohab):
    mohab.settings.set("locale", "ar")
    with mohab.db.transaction():
        mohab.db.execute("DELETE FROM fx_rates")
    client = _client(mohab, True)
    assert "سعر الدولار ناقص" in WARN.findall(client.get("/money").text)[0]
    home = client.get("/home").text
    assert "أمانة لغيرك" in re.search(r'<a class="rv-row" href="/accounts/1">.*?</a>', home, re.S).group(0)
