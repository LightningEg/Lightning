"""The phone's Transactions tab (phone overhaul 2026-10-22): find, check and sort a payment with one thumb.

Search, the chips (All, In, Out, Transfers, To sort), the month stepper with Select beside it, the period's
Money in and Money out, the list with each day's net. The chips are ?kind= on the register route; without it,
and on the PC, the register is what it always was."""
from __future__ import annotations

import re
from decimal import Decimal as D
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from lightning.ui.web import create_app


# The every-account register on the phone. Its bare address is the Activity slot now (3AY10); any other address still
# opens the register, and one that names no period opens on this month (the phone router adds it).
REGISTER = "/transactions?page=1"


def _phone(c) -> TestClient:
    from lightning.ui.phone.router import mount_phone
    app = create_app(c)
    mount_phone(app)   # the real phone app: its router answers first (3AY11)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    return TestClient(app)


@pytest.fixture
def month(c, setup):
    """September 2026: pay in, food and a software bill out, a move to the wallet, and two rows nobody has sorted."""
    accounts, cats = setup
    cib, wallet = accounts["cib"], accounts["wallet"]
    t = c.transactions
    t.record_in_account(cib.id, "2026-09-02", "45000", cats["EXP.WORK.SALARY"].id, None, "ACME Egypt", "")
    t.record_in_account(cib.id, "2026-09-03", "-1200", cats["EXP.PERSONAL.FOOD"].id, None, "Carrefour", "")
    t.record_in_account(cib.id, "2026-09-04", "-300", cats["EXP.WORK.SOFTWARE"].id, None, "Figma", "")
    t.record_transfer("2026-09-05", cib.id, wallet.id, "2000")
    # What an import posts before anyone chose a category.
    t.record_outflow("2026-09-06", cib.id, "80", c.categories.get_by_code("EXP.UNACCOUNTED").id, counterparty="Kiosk",
                     allow_system_category=True)
    t.record_inflow("2026-09-07", cib.id, "500", c.categories.get_by_code("INC.UNACCOUNTED").id, counterparty="Someone",
                    allow_system_category=True)
    t.record_in_account(cib.id, "2026-10-02", "-700", cats["EXP.PERSONAL.FOOD"].id, None, "Seoudi", "")
    return c, accounts, cats


def _queries(html: str, path: str = "/transactions") -> list[dict]:
    """Every link on the page into ``path``, as its query."""
    found = []
    for href in re.findall(r'href="([^"]*)"', html):
        url = urlsplit(unescape(href))
        if url.path == path:
            found.append({k: v[0] for k, v in parse_qs(url.query).items()})
    return found


def _has(queries: list[dict], **wanted: str) -> bool:
    return any(all(query.get(k) == v for k, v in wanted.items()) for query in queries)


def _names(html: str) -> list[str]:
    return re.findall(r'<span class="phone-txn-who"><b>([^<]+)</b>', html)


def test_the_chips_are_one_row_with_the_count_of_rows_to_sort(month):
    c, accounts, _ = month
    page = _phone(c).get("/transactions?month=2026-09").text
    chips = re.search(r'<nav class="phone-chips phone-reg-chips".*?</nav>', page, re.S).group(0)
    assert [re.sub(r"<[^>]+>", " ", chip).split() for chip in re.findall(r"<a [^>]*>.*?</a>", chips, re.S)] == [
        ["All"], ["In"], ["Out"], ["Transfers"], ["To", "sort", "2"]]
    assert 'class="phone-chip is-chosen"' in chips and chips.count("is-chosen") == 1
    # The count is the period's: October has nothing to sort.
    october = _phone(c).get("/transactions?month=2026-10").text
    assert 'class="phone-chip-n"' not in october and ">To sort<" in october


def test_each_chip_narrows_the_list(month):
    c, accounts, _ = month
    phone = _phone(c)
    everything = _names(phone.get("/transactions?month=2026-09").text)
    assert {"ACME Egypt", "Carrefour", "Figma", "Kiosk", "Someone"} <= set(everything)
    assert set(_names(phone.get("/transactions?month=2026-09&kind=in").text)) == {"ACME Egypt", "Someone"}
    assert set(_names(phone.get("/transactions?month=2026-09&kind=out").text)) == {"Carrefour", "Figma", "Kiosk"}
    moved = phone.get("/transactions?month=2026-09&kind=transfer").text
    assert "Transfer" in moved and not {"ACME Egypt", "Carrefour"} & set(_names(moved))
    assert set(_names(phone.get("/transactions?month=2026-09&kind=unsorted").text)) == {"Kiosk", "Someone"}
    # An unknown kind is ignored, as is a missing one.
    assert _names(phone.get("/transactions?month=2026-09&kind=nonsense").text) == everything
    # The chip keeps the other choices, and the chosen one is Nile.
    out = phone.get("/transactions?month=2026-09&q=a&kind=out").text
    assert re.search(r'<a class="phone-chip is-chosen" href="[^"]*kind=out"', out)
    assert _has(_queries(out), month="2026-09", q="a", kind="in")
    assert {"month": "2026-09", "q": "a"} in _queries(out)      # All drops only the kind


def _money_line(page: str) -> str:
    return re.search(r'<p class="phone-money-line".*?</p>', page, re.S).group(0)


def test_money_in_and_out_are_one_quiet_line_of_the_periods_cash_flow(month):
    """D2, C08.3 (3AN12): "In +45,500 · Out −1,580" on one line, not two tiles; the move to the wallet is neither."""
    c, accounts, _ = month
    flow = c.reporting.cash_flow("2026-09-01", "2026-09-30")
    page = _phone(c).get("/transactions?month=2026-09").text
    assert "phone-kpis" not in page.split('<section class="phone-list', 1)[0].rsplit("</nav>", 1)[-1]
    line = _money_line(page)
    assert f"+{flow.inflows:,.0f}" in line and f"−{flow.outflows:,.0f}" in line
    assert re.sub(r"<[^>]+>", " ", line).split() == ["In", "+45,500", "·", "Out", "−1,580"]
    assert flow.inflows == D("45500") and flow.outflows == D("1580")
    # All time is the whole ledger's; an account's own page has its own, and only once a period is chosen.
    whole = c.reporting.cash_flow("1900-01-01", "9999-12-31")
    assert f"+{whole.inflows:,.0f}" in _phone(c).get("/transactions?preset=all_time").text
    cib = accounts["cib"].id
    assert "phone-money-line" not in _phone(c).get(f"/accounts/{cib}").text
    assert "+45,500" in _phone(c).get(f"/accounts/{cib}?month=2026-09").text


def test_a_search_makes_the_line_that_of_what_it_found(month):
    c, _, _ = month
    line = _money_line(_phone(c).get("/transactions?q=Carrefour").text)
    assert "−1,200" in line and ">0<" in line


def test_the_register_and_an_accounts_page_both_have_a_way_back(month):
    """IV-11AJ1 (C03.1): the register opens from Money, so it says ‹ Money and its own name."""
    c, accounts, _ = month
    phone = _phone(c)
    tab = phone.get(REGISTER).text
    assert 'class="phone-back" href="/money"' in tab and 'class="phone-appbar-title"' in tab
    assert 'class="phone-back" href="/accounts"' in phone.get(f"/accounts/{accounts['cib'].id}").text


def test_a_day_carries_its_net_only_with_two_or_more_rows(month):
    """3AN12: one row already says what the day was; the net appears from the second row on."""
    c, accounts, cats = month
    page = _phone(c).get("/transactions?month=2026-09").text
    assert 'class="phone-day-net"' not in page          # every day of the fixture has one row
    c.transactions.record_in_account(accounts["cib"].id, "2026-09-02", "-20", cats["EXP.PERSONAL.FOOD"].id, None, "Bakery", "")
    page = _phone(c).get("/transactions?month=2026-09").text
    assert re.search(r'<span class="phone-day-net"><bdi class="fig">\+44,980</bdi></span>', page) or '+44,980' in page
    assert page.count('class="phone-day-net"') == 1


def test_a_move_between_your_accounts_and_a_buy_have_no_sign(month):
    """3AN8 (C08.2): a transfer or a buy moves nothing in or out, so its row has no sign and the day's net, Money in and
    Money out agree with what is on screen."""
    c, accounts, _ = month
    page = _phone(c).get("/transactions?month=2026-09").text
    row = re.search(r'(?s)<a class="phone-txn"[^>]*>(?:(?!</a>).)*Transfer(?:(?!</a>).)*</a>', page).group(0)
    amount = re.search(r'<span class="phone-txn-amount">(.*?)</span>', row, re.S).group(1)
    assert "2,000" in amount and "+" not in amount and "−" not in amount and "-" not in amount
    assert 'is-move' in row


def test_the_month_stepper_keeps_what_you_searched_and_ends_at_this_month(month):
    c, _, _ = month
    phone = _phone(c)
    page = phone.get("/transactions?month=2026-09&q=Kiosk&kind=out").text
    bar = re.search(r'<div class="phone-reg-bar">.*?<div class="phone-reg-bar-end">', page, re.S).group(0)
    assert {"q": "Kiosk", "kind": "out", "month": "2026-08"} in _queries(bar)
    assert {"q": "Kiosk", "kind": "out", "month": "2026-10"} in _queries(bar)
    # This month is the last: the arrow forward is a dimmed mark, not a link.
    now = phone.get("/transactions?month=2026-12").text   # conftest pins today to 2026-12-31
    assert 'class="phone-reg-step is-off"' in now
    # The tab opens on this month (IV-3AL3); All time is a choice in the sheet, and then the control has no arrows.
    opened = phone.get(REGISTER).text
    assert '<summary class="phone-period-now" aria-label="Choose period">December 2026</summary>' in opened
    assert {"preset": "all_time"} in _queries(opened)
    free = phone.get("/transactions?preset=all_time").text
    assert "All time" in free and 'aria-label="Previous month"' not in free
    assert {"preset": "all_time", "kind": "out"} in _queries(free)                # a chip keeps All time
    assert "Kiosk" in phone.get("/transactions?q=Kiosk").text                      # a search still looks at every month


def test_the_sheet_offers_the_periods_and_year_to_date_is_the_registers_own_preset(month):
    c, _, _ = month
    phone = _phone(c)
    page = phone.get(REGISTER).text
    asked = _queries(page)
    assert {"preset": "year_to_date"} in asked and {"month": "2026-11"} in asked   # last month, with today pinned to December
    ytd = phone.get("/transactions?preset=year_to_date").text
    assert "Year to date" in ytd and "ACME Egypt" in ytd
    custom = phone.get("/transactions?preset=custom&date_from=2026-09-03&date_to=2026-09-04").text
    assert set(_names(custom)) == {"Carrefour", "Figma"} and "3–4 Sep" in custom


def test_select_value_updates_views_and_activity_are_still_there(month):
    c, accounts, _ = month
    phone = _phone(c)
    page = phone.get("/transactions?month=2026-09").text
    assert _has(_queries(page), month="2026-09", select="1")                      # Select (C08.5)
    assert 'href="/activity"' in page and 'href="/transactions/deleted"' in page  # in the ⋯ menu
    assert 'id="phone-view-name"' in page and "Save view" in page                # Views, a sheet the ⋯ menu opens (3AN12)
    assert 'href="#phone-views" data-open-sheet' in page and 'class="phone-reg-quiet"' not in page
    selecting = phone.get("/transactions?month=2026-09&select=1").text
    assert 'id="phone-merge-selected"' in selecting and 'id="phone-bulk"' in selecting and "Done" in selecting
    # An account's ⋯ is about the account; Select and Views stand over its whole list, one tap from the last five (owner, 2026-12-29).
    path = f"/accounts/{accounts['cib'].id}"
    brief = phone.get(path).text
    menu = brief.split('phone-more-menu"', 1)[1].split("</details>", 1)[0]
    assert "/transactions/deleted" not in menu and "/activity" not in menu and "select=1" not in brief and 'id="phone-views"' not in brief
    assert f'href="{path}?preset=all_time"' in brief
    whole = phone.get(f"{path}?preset=all_time").text
    assert "select=1" in whole and 'href="#phone-views" data-open-sheet' in whole and 'id="phone-views"' in whole


def test_the_account_menu_is_one_sheet_with_its_settings_as_switches(month):
    """Actions first, then Settings; a switch saves by itself, and Deactivate waits at the foot of Edit account (owner, 2026-12-29)."""
    c, accounts, _ = month
    phone, broker = _phone(c), accounts["thndr"].id
    def menu(account=broker):
        return phone.get(f"/accounts/{account}").text.split('phone-more-menu"', 1)[1].split("</details>", 1)[0]
    page = menu()
    order = ["/import", "/reconcile", "/ownership/new", ">Settings<", 'id="count-cash"', 'id="oldest-first"', "/edit"]
    assert [page.index(item) for item in order] == sorted(page.index(item) for item in order)
    assert "deactivate" not in page and "broker-import" not in page
    assert "oldest-first" not in menu(accounts["cib"].id) and "/convert" in menu(accounts["cib"].id)
    # The switch sends "no" from its hidden field, and its own value after it when it is on: the last one counts.
    session = re.search(r'name="__session" value="([^"]*)"', page).group(1)
    checked = lambda name: re.search(rf'id="{name}"[^>]*checked', menu())
    assert not checked("count-cash") and not checked("oldest-first")
    phone.post(f"/accounts/{broker}/spendable", data={"__session": session, "spendable": ["no", "yes"]})
    phone.post(f"/accounts/{broker}/cost-method", data={"__session": session, "method": ["average", "fifo"]})
    assert checked("count-cash") and checked("oldest-first") and c.accounts.get(broker).cost_method == "fifo"
    phone.post(f"/accounts/{broker}/spendable", data={"__session": session, "spendable": "no"})
    phone.post(f"/accounts/{broker}/cost-method", data={"__session": session, "method": "average"})
    assert not checked("count-cash") and not checked("oldest-first")
    assert f"/accounts/{broker}/deactivate" in phone.get(f"/accounts/{broker}/edit").text
    assert f"/accounts/{broker}/broker-import" in phone.get(f"/accounts/{broker}/import").text
    c.account_flows.deactivate(broker)
    assert f"/accounts/{broker}/reactivate" in menu() and "deactivate" not in phone.get(f"/accounts/{broker}/edit").text


def test_value_updates_stay_reachable(c, setup):
    account = c.account_flows.open_account("THNDR 2", "BROKERAGE", "2026-09-01", "10000")
    asset = c.assets.create_investment("First fund", "FUND.EQUITY", "F1")
    c.investments.add_holding(account.id, asset.id, "10", "1000", "2026-09-01")
    c.assets.set_price(asset.id, "2026-09-30", "110")
    assert c.reevaluations.process_date("2026-09-30", "MONTH_END")
    phone = _phone(c)
    assert f"/accounts/{account.id}?preset=all_time" in phone.get(f"/accounts/{account.id}").text
    page = phone.get(f"/accounts/{account.id}?preset=all_time").text
    assert "Show value updates (1)" in page and 'href="#phone-views" data-open-sheet' in page


def test_the_pc_register_is_unchanged_without_kind(month):
    c, accounts, _ = month
    pc = TestClient(create_app(c))
    page = pc.get("/transactions?month=2026-09").text
    assert "phone-reg" not in page and "phone-chip" not in page and "phone-kpi" not in page
    assert {"ACME Egypt", "Carrefour", "Kiosk"} <= set(re.findall(r"ACME Egypt|Carrefour|Kiosk", page))
    assert "kind=" not in page   # no chip, no parameter
    # The parameter is there for a PC caller too, and narrows the same way.
    only_in = pc.get("/transactions?month=2026-09&kind=in").text
    assert "row-in" in only_in and "row-out" not in only_in and "row-transfer" not in only_in


def test_the_unsorted_rows_are_counted_in_the_reporting_service(month):
    c, accounts, cats = month
    found = c.reporting.register_unsorted(None, "2026-09-01", "2026-09-30")
    assert len(found) == 2 and len(c.reporting.register_unsorted(accounts["wallet"].id, "2026-09-01", "2026-09-30")) == 0
    assert c.reporting.register_flows(accounts["cib"].id, "2026-09-01", "2026-09-30") == (D("45500"), D("1580"))
    assert c.reporting.register_flows(None, "2026-09-01", "2026-09-30") == (D("45500"), D("1580"))


def test_saved_views_are_listed_in_their_sheet_and_open_with_their_summary(month):
    c, _, _ = month
    phone = _phone(c)
    opened = phone.post("/transactions/views", follow_redirects=True,
                        data={"name": "September", "preset": "custom", "date_from": "2026-09-01", "date_to": "2026-09-30"})
    assert opened.status_code == 200 and "Views: September" in opened.text
    assert "Summary and export" in opened.text and "Delete view" in opened.text
    assert "September 2026" in opened.text and "Carrefour" in opened.text and "Seoudi" not in opened.text
    assert 'class="phone-row is-chosen"' in opened.text      # the open view is ticked in the sheet
    listed = phone.get(REGISTER).text
    assert "<span>September</span>" in listed and "Summary and export" not in listed
    # A view of all time says All time, not the far dates behind it.
    everything = phone.post("/transactions/views", follow_redirects=True, data={"name": "Everything", "preset": "all_time"})
    assert re.search(r'<summary class="phone-period-now"[^>]*>All time</summary>', everything.text)
    assert "9999-12-31" not in "".join(re.findall(r'<nav class="phone-chips.*?</nav>', everything.text, re.S))


def test_an_empty_month_offers_last_month_with_its_figures(month):
    """3AN9: a month with nothing in it offers the month before, with its money in and out, not a wall of zeros."""
    c, accounts, cats = month
    phone = _phone(c)
    body = phone.get("/transactions?month=2026-11").text.split('<p class="empty">')[0]
    assert "<small>October 2026</small>" in body and "month=2026-10" in body and "−700" in body
    assert "<small>August 2026</small>" not in phone.get("/transactions?month=2026-09").text
