"""Egyptian fund prices from the regulator's page and EIMA's weekly files (lightning/workflows/fund_prices.py):
the newest wins and keeps its date, 0.000 is no price, and a price whose unit does not fit is asked for, never saved."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.assets import catalog
from lightning.market.model import SourceError
from lightning.market.sources import eima, fra_funds
from lightning.ui.web import create_app
from lightning.workflows import fund_prices, live_prices, market_prices
from lightning.workflows.live_prices import apply_finished, fetch_now, plan

ON = date(2026, 12, 24)
NOW = datetime(2026, 12, 24, 15, tzinfo=timezone.utc)
SAVINGS = 'صندوق إستثمار أزيموت لأدوات الدخل الثابت "إدخار"'
STAR = 'صندوق إستثمار زالدى النقدى ذو العائد اليومى التراكمى والدورى - "زالدى ستار".'
WAFRA, GOLD = "بلتون اسهم 33 (وفره)", "صندوق أزيموت للمعادن الثمينة"
OCTOBER = ["1 Edkhar Azimut Egypt Asset Management Aug-24 10 21.65049 0.26% 1",
           "49 Zaldi Star Zaldi Investments Jul-25 100 111.6577 0.35% 4",
           "3 Beltone EGX33 Shariah Index Tracker – Wafra Beltone Asset Management Mar-25 1 1.9547 -2.58%",
           "1 AZ Gold Azimut Egypt Asset Management Jun-23 10 24.37 0.60%"]


def regulator_page(*rows, serial=True) -> str:
    cells = [("م", "اسم الصندوق", "صافي قيمة الوثيقة", "تاريخ التحديث"), *(
        (str(n), *row) if serial else (row[0], "0.000", *row[1:]) for n, row in enumerate(rows, 1))]
    return "<table>" + "".join('<tr style="x">' + "".join(f"<td class='y'> <span>{cell}</span></td>" for cell in row)
                               + "</tr>" for row in cells) + "</table>"


def weekly_pdf(day: str, *lines) -> bytes:
    """A real one-page PDF with a line of text per row, as EIMA prints them."""
    title = date.fromisoformat(day).strftime("%d-%b-%y").lstrip("0")
    text = "".join(f"({line.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj T*\n"
                   for line in ("Open End- Money Market Funds", *lines, title))
    stream = f"BT /F1 9 Tf 12 TL 20 780 Td\n{text}ET".encode("cp1252")
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 800 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, body)
    table = b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % at for at in offsets)
    return out + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out)


class Sites:
    """Stands in for the network: the regulator's two pages, EIMA's list and files, and Mubasher refusing."""

    def __init__(self, funds=(), gold=(), files=None, fail=()):
        self.funds, self.gold, self.files, self.fail, self.asked = funds, gold, files or {}, set(fail), []

    def _check(self, what):
        self.asked.append(what)
        if what in self.fail:
            raise SourceError(f"{what} is down")

    def get_text(self, url, params=None):
        if url == fra_funds.PRICES:
            self._check("regulator")
            return regulator_page(("صندوق آخر", "5.000", "21/12/2026"), ("غيره", "0.000", "غير متاح"), *self.funds)
        if url == fra_funds.GOLD:
            self._check("gold")
            return regulator_page(("صندوق آخر", "5.00000", "21/12/2026"), ("غيره", "0.00000", "21/12/2026"), *self.gold,
                                  serial=False)
        if url == eima.REPORTS:
            self._check("list")
            return "".join(f'<li><a href="http://eima.org.eg/wp-content/uploads/2026/11/P-{day}.pdf">'
                           f'{date.fromisoformat(day):%B %dth,%Y}</a></li>' for day in self.files)
        raise SourceError(f"{url} is not expected here")

    def get(self, url, params=None):
        day = url.removesuffix(".pdf")[-10:]
        self._check(day)
        return weekly_pdf(day, *self.files[day])

    def get_json(self, url, params=None):
        self._check("mubasher" if "mubasher" in url else "yahoo")
        raise SourceError("HTTP 401")

    post_json = get_json


@pytest.fixture(autouse=True)
def online(monkeypatch, tmp_path):
    monkeypatch.delenv(live_prices.OFFLINE_ENV, raising=False)
    monkeypatch.setattr(live_prices, "_job", None)
    monkeypatch.setattr(market_prices, "BUNDLED", tmp_path / "absent" / "market.zip")


@pytest.fixture
def fund(c, setup):
    """Own a fund since a day, at a price paid."""
    accounts, _ = setup
    c.transactions.record_transfer("2026-09-01", accounts["cib"].id, accounts["thndr"].id, "40000")

    def own(ticker, day="2026-11-05", price="21.70", name=None):
        asset = c.assets.create_investment(name or f"{ticker} Fund", "FUND.FIXED_INCOME", ticker)
        c.investments.buy(day, accounts["thndr"].id, asset.id, "10", price)
        return asset
    return own


def shown(c, asset, day="2026-12-24"):
    value = c.reporting.value_of(asset.id, D(1), day)
    return value.price, str(value.price_date), value.source


def test_the_newest_price_wins_and_keeps_its_own_date(c, fund):
    savings, wafra, gold = fund("AZS"), fund("BWA", "2026-10-05", "1.90"), fund("AZG", "2026-10-05", "24.00")
    sites = Sites([(SAVINGS, "22.068", "21/12/2026"), (WAFRA, "1.854", "02/05/2026")],
                  [(GOLD, "22.13248", "21/12/2026")], {"2026-10-29": OCTOBER})
    report = fetch_now(c, ON, sites, NOW)
    assert shown(c, savings) == (D("22.068"), "2026-12-21", "ONLINE")   # the regulator's, three days old
    assert shown(c, gold) == (D("22.13248"), "2026-12-21", "ONLINE")    # its gold page
    assert shown(c, wafra) == (D("1.9547"), "2026-10-29", "ONLINE")     # EIMA's, newer than the regulator's of May
    assert shown(c, wafra, "2026-10-31")[:2] == (D("1.9547"), "2026-10-29")  # and it stands for the end of October
    assert not report.disagree and report.saved
    page = TestClient(create_app(c)).get("/investments/prices").text
    assert "29 Oct · online" in page and "21 Dec · online" in page                # every price shows its date


def test_a_price_in_another_unit_is_asked_for_until_yours_says_which(c, fund):
    star = fund("ZST", "2026-10-01", "110")
    sites = Sites([(STAR, "1.129", "21/12/2026")], files={"2026-10-29": OCTOBER})
    report = fetch_now(c, ON, sites, NOW)
    assert report.disagree == ["ZST Fund"] and "The sources disagree on ZST Fund; type the price." in report.summary()
    assert {"label": "ZST Fund", "value": "Check its price", "warn": True, "values": {}} in report.note()["rows"]
    assert shown(c, star)[0] != D("1.129")                              # a hundredth of its value is never saved
    assert shown(c, star, "2026-10-31")[:2] == (D("111.6577"), "2026-10-29")  # October's own price fits what was paid
    c.assets.set_price(star.id, "2026-12-20", "1.128")                  # the fund did split: the person says so
    report = fetch_now(c, ON, sites, NOW)
    assert not report.disagree and shown(c, star) == (D("1.129"), "2026-12-21", "ONLINE")


def test_no_price_is_not_a_price(c, fund):
    savings = fund("AZS", "2026-12-01", "21.95")
    report = fetch_now(c, ON, Sites([(SAVINGS, "0.000", "21/12/2026")], files={"2026-10-29": OCTOBER}), NOW)
    assert shown(c, savings) == (D("21.95"), "2026-12-01", "TRADE")     # and October's never replaces a newer trade
    assert not report.saved and not report.disagree


def test_a_weekly_file_is_read_once_and_only_when_needed(c, fund):
    fund("AZS")
    sites = Sites([(SAVINGS, "22.068", "21/12/2026")], files={"2026-10-22": OCTOBER, "2026-10-29": OCTOBER})
    fetch_now(c, ON, sites, NOW)
    assert "2026-10-29" in sites.asked and "2026-10-22" not in sites.asked
    sites.asked.clear()
    fetch_now(c, ON, sites, NOW)
    assert "2026-10-29" not in sites.asked and "list" in sites.asked
    fund("BWA", "2026-11-05", "1.95")                                   # bought later: its price was kept
    assert plan(c, ON, NOW).weekly["BWA"] == {"2026-10-29": D("1.9547")}


def test_month_ends_are_filled_from_the_weekly_file_before_each(c, fund):
    savings = fund("AZS", "2026-09-02", "21.10")
    files = {"2026-09-24": [OCTOBER[0].replace("21.65049", "21.20000")], "2026-10-29": OCTOBER,
             "2026-12-17": [OCTOBER[0].replace("21.65049", "22.03000")]}
    sites = Sites(files=files)
    fetch_now(c, ON, sites, NOW)
    fetch_now(c, ON, sites, NOW)                                        # two files a run: the oldest comes next time
    assert shown(c, savings) == (D("22.03"), "2026-12-17", "ONLINE")
    assert shown(c, savings, "2026-10-31")[1] == "2026-10-29" and shown(c, savings, "2026-09-30")[1] == "2026-09-24"
    assert not c.reevaluations.has_price(savings.id, "2026-11-30")      # no file near it: still asked for, never guessed


def test_sources_that_fail_are_named_and_mubasher_only_when_it_was_needed(c, fund):
    savings = fund("AZS", "2026-12-01", "21.95")
    good = Sites([(SAVINGS, "22.068", "21/12/2026")], files={"2026-10-29": OCTOBER})
    fetch_now(c, ON, Sites(fail={"regulator", "list"}), NOW)
    assert shown(c, savings)[2] == "TRADE"
    report = fetch_now(c, ON, Sites(fail={"regulator", "list"}), NOW)
    assert "Fund regulator (FRA)" in report.failed and "Fund managers (EIMA)" in report.failed
    assert fetch_now(c, ON, good, NOW).failed == []                     # Mubasher refused, and nothing needed it


def test_without_the_weekly_file_an_unchecked_unit_waits(c, setup):
    accounts, _ = setup
    star = c.assets.create_investment("Star", "FUND.FIXED_INCOME", "ZST")
    c.investments.add_holding(accounts["thndr"].id, star.id, "10", "1,100", "2026-12-01", "Opening")
    fetch_now(c, ON, Sites([(STAR, "1.129", "21/12/2026")], fail={"list"}), NOW)
    assert shown(c, star)[2] == "COST"


def test_update_prices_reads_a_new_weekly_file_behind_the_page(c, fund, monkeypatch):
    savings = fund("AZS", "2026-12-01", "21.95")
    sites = Sites([(SAVINGS, "22.068", "21/12/2026")], files={"2026-10-29": OCTOBER})
    monkeypatch.setattr(live_prices, "Polite", lambda **kw: sites)
    monkeypatch.setattr("lightning.ui.routes.investments.today", lambda: ON)
    client = TestClient(create_app(c))
    answer = client.post("/investments/prices/online", follow_redirects=False)
    assert answer.headers["location"] == "/investments/prices"          # no "No new prices" while they are on their way
    assert live_prices._job.done.wait(20)
    assert sites.asked.count("list") == 1 and sites.asked.count("2026-10-29") == 1
    assert apply_finished(c)["ok"] and shown(c, savings)[:2] == (D("22.068"), "2026-12-21")
    answer = client.post("/investments/prices/online", follow_redirects=False)  # nothing new to read: at once
    assert "msg=" in answer.headers["location"]


@pytest.mark.parametrize("day,close,other_day,other,same", [
    ("2026-12-21", "22.07", "2026-10-29", "21.65", True), ("2026-12-21", "1.129", "2026-10-29", "111.66", False),
    ("2026-10-29", "208.41", "2026-10-22", "2084", False), ("2026-12-21", "1.10", "2026-12-21", "1.00", False),
    ("2026-12-21", "22", "2025-01-01", "10", True), ("2026-12-21", "22", "2025-01-01", "2.2", False)])
def test_prices_fit_when_they_can_be_the_same_unit(day, close, other_day, other, same):
    assert fund_prices.fits(day, D(close), other_day, D(other)) is same


def test_the_regulators_table_is_read_with_its_quirks():
    page = regulator_page(("أ", "1,682.230", "21/12/2026"), ("أ", "191.188", "22/10/2025"), ("ب", "0.000", "21/12/2026"),
                          ("ج", "5.1", "غير متاح"), ("د  د", "2.5", "31/02/2026"))
    assert [(q.key, q.date, q.close) for q in fra_funds.parse(page).quotes] == [("أ", "2026-12-21", D("1682.230"))]
    with pytest.raises(SourceError):
        fra_funds.parse("<h1>Moved</h1>")


def test_the_weekly_file_leaves_out_what_is_not_a_pound_price_of_that_day():
    page = "\n".join(["Open End- Equity Funds", "1 *Maashy  Azimut Egypt Asset Management Jun-25 100 2,958.88 -1.25% 2",
                      "Open End- Equity Funds These Funds were separated because of difference in valuation date 31/12/2025",
                      "38 QNB AlAHLI (Tadawol) HC Securities & Investment Jul-11 100 947.84 -3.94%",
                      "Open End - Islamic Equity Funds", "2 Misr Money Market CI Asset Management Sep-04 10 117.97 0-Jan-00 23",
                      "9 Naeem Misr Fund Naeem for Financial Investments Dec-11 10 46.85 -0.64% 1",
                      "1 CIAM ($) CI Asset Management Jan-24 $10 10.71926 0.06%", "1 Ataa Azimut Egypt Asset Management Jan-20 10 0.00 -100.00%",
                      "12 Kenz 35 Arab African Investment Management Jul-26 100", "29-Oct-26"])
    report = eima.parse_text([page], "2026-10-29")
    assert [(q.key, q.close) for q in report.quotes] == [("Maashy Azimut Egypt Asset Management", D("2958.88")),
                                                         ("Naeem Misr Fund Naeem for Financial Investments", D("46.85"))]
    assert eima.find(report, "Maashy", "Azimut").close == D("2958.88") and eima.find(report, "Maashy", "Beltone") is None
    with pytest.raises(SourceError):        # the list named another day than the file holds
        eima.parse_text([page], "2026-10-22")
    for damaged in (b"<html>", b"%PDF-1.4 broken"):
        with pytest.raises(SourceError):
            eima.parse_report(damaged, "2026-10-29")


def test_the_reviewed_list_names_funds_the_picker_offers_once_each():
    sources = catalog.fund_sources()
    offered = {row["ticker"] for row in catalog.instruments() if row["kind"] == "Fund"}
    assert set(sources) <= offered and len(sources) == 71
    for printed in ([s.regulator for s in sources.values() if s.regulator],
                    [(s.eima, s.manager) for s in sources.values() if s.eima]):
        assert len(printed) == len(set(printed))    # one printed fund never prices two
    assert all(bool(s.eima) == bool(s.manager) for s in sources.values())
