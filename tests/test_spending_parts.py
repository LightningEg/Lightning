"""Everyday money and bills apart on the phone's Spending (owner, 2026-12-28): rent is the biggest payment every month,
so the charts read everything but bills, and one tap lists the bills. The two always add up to Spent."""
from __future__ import annotations

import html
import re
from datetime import date
from decimal import Decimal


from lightning.reporting.spending_parts import split
from tests.test_swipe_box import sample  # noqa: F401 - Mohab's year, once for the module

SEPTEMBER = (date(2026, 9, 1), date(2026, 9, 30))
PAGE = "/birdview/expenses?period=month&month=2026-09"


def _parts(c):
    return split(c.reporting, c.schedules.view().bill_payments())


def _halves(page: str) -> tuple[list[Decimal], str]:
    nav = re.search(r'<nav class="rv-seg rv-halves".*?</nav>', page, re.S)[0]
    figures = [Decimal(re.sub(r"[^\d.]", "", html.unescape(f))) for f in re.findall(r'class="fig">(.*?)</bdi>', nav)]
    return figures, re.search(r'aria-current="true"><small>(.*?)</small>', nav)[1]


def test_the_two_parts_add_up_to_every_figure_of_spent(sample):  # noqa: F811
    c, _ = sample
    parts = _parts(c).values()
    for first, last in (SEPTEMBER, (date(2026, 1, 1), date(2026, 9, 30))):
        assert sum(p.total(first, last) for p in parts) == c.reporting.cash_flow(first, last).spent
        for by in ("day", "month"):
            whole = {k: v["spent"] for k, v in c.reporting.flows_by_date(first, last, by).items() if v["spent"]}
            added: dict[str, Decimal] = {}
            for part in parts:
                for key, flow in part.flows_by_date(first, last, by).items():
                    added[key] = added.get(key, Decimal(0)) + flow["spent"]
            assert {k: v for k, v in added.items() if v} == whole
        whole = {g.code: (g.label, g.value) for g in c.reporting.spending_by_category(first, last)}
        for part in parts:
            for group in part.spending_by_category(first, last):
                assert whole[group.code][0] == group.label
                whole[group.code] = (group.label, whole[group.code][1] - group.value)
        assert not any(left for _, left in whole.values())


def test_rent_and_what_a_plan_pays_are_bills(sample):  # noqa: F811
    c, _ = sample
    bills = dict(_parts(c)["bills"].spending_by_counterparty(*SEPTEMBER))
    everyday = dict(_parts(c)["everyday"].spending_by_counterparty(*SEPTEMBER))
    assert {"Landlord", "Netflix", "Vodafone"} <= set(bills) and not set(bills) & set(everyday)
    # Rent is a bill with no plan behind it; the subscriptions then are not.
    unplanned = dict(split(c.reporting, (frozenset(), frozenset()))["bills"].spending_by_counterparty(*SEPTEMBER))
    assert "Landlord" in unplanned and "Netflix" not in unplanned


def test_the_phone_opens_on_everyday_money_and_one_tap_lists_the_bills(sample):  # noqa: F811
    c, clients = sample
    page = clients["phone"].get(PAGE).text
    (everyday, bills), shown = _halves(page)
    assert shown == "Everyday" and abs(everyday + bills - c.reporting.cash_flow(*SEPTEMBER).spent) <= 1
    box = page[page.index("rv-swipe"):]
    assert "Housing &amp; rent" not in box and "Landlord" not in box and "part=everyday" in box
    listed = clients["phone"].get(PAGE + "&part=bills").text
    assert _halves(listed)[1] == "Bills" and "rv-swipe" not in listed
    sheet = listed[listed.index('id="bills-heading"'):]
    assert sheet.index("Landlord") < sheet.index("valU") and "Carrefour" not in sheet
    assert '<input type="hidden" name="part" value="bills">' in listed      # another month stays on Bills
    whole = clients["phone"].get("/birdview/expenses/payees?period=month&month=2026-09&part=bills").text
    assert "Netflix" in whole and "Carrefour" not in whole


def test_the_pc_shows_everyday_money_and_the_bills_side_by_side(sample):  # noqa: F811
    c, clients = sample
    sums = {name: part.total(*SEPTEMBER) for name, part in _parts(c).items()}
    for page in (clients["pc"].get(PAGE).text, clients["pc"].get(PAGE + "&part=bills").text):   # a phone's link is the same page
        assert "rv-halves" not in page
        where, bills = page[page.index('id="where-heading"'):page.index('id="against-heading"')], page[page.index('id="bills-heading"'):]
        assert f"{sums['everyday']:,.0f}" in where and "Housing &amp; rent" not in where
        assert f"{sums['bills']:,.0f}" in bills and bills.index("Landlord") < bills.index("valU") and "Carrefour" not in bills


def test_one_category_keeps_all_its_spending(sample):  # noqa: F811
    c, clients = sample
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    for client in clients.values():
        page = client.get(f"{PAGE}&category_id={food}").text
        assert "rv-halves" not in page and "bills-heading" not in page


def test_no_switch_when_everything_is_one_kind(tmp_path, monkeypatch):
    from tests.test_swipe_box import _as_phone, build, create_app, mount_phone, TestClient
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "t.db")
    try:
        account = c.account_flows.open_account("Bank", "BANK", "2026-09-01", "20000")
        account = getattr(account, "id", account)
        food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
        c.transactions.record_outflow("2026-10-02", account, "300", food)
        app = create_app(c)
        mount_phone(app)
        page = TestClient(_as_phone(app)).get("/birdview/expenses?period=month&month=2026-10").text
        assert "rv-halves" not in page and "Food" in page
    finally:
        c.db.close()
