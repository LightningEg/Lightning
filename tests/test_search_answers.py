"""NF-7AQ3: Search answers a typed question on the sample year: the figure is Spending's own, the link's filter
returns the same rows, and words it does not understand fall back to today's results."""
from __future__ import annotations

from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import SAMPLE_TODAY, load_mohab_2026
from lightning.ui.web import create_app
from lightning.workflows.answers import answer


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_TODAY", SAMPLE_TODAY.isoformat())
        c = build(tmp_path_factory.mktemp("answers") / "s.db")
        load_mohab_2026(c)
        yield c
        c.db.close()


def test_food_in_september_is_spendings_own_figure(sample):
    c = sample
    got = answer(c, "food 2026-09", SAMPLE_TODAY)
    spending = {g.code: g.value for g in c.reporting.spending_by_category("2026-09-01", "2026-09-30")}
    assert got["total"] == spending["EXP.PERSONAL.FOOD"] == D("5043.50")
    assert got["before"] == {g.code: g.value for g in c.reporting.spending_by_category("2026-08-01", "2026-08-31")}[
        "EXP.PERSONAL.FOOD"]
    assert got["period"] == "September 2026" and got["count"] == len(got["rows"]) or got["count"] >= len(got["rows"])
    assert got["href"] == f"/transactions?category_id={c.categories.get_by_code('EXP.PERSONAL.FOOD').id}" \
                          "&date_from=2026-09-01&date_to=2026-09-30"


def test_a_payee_with_a_year_and_a_word_that_matches_nothing(sample):
    c = sample
    carrefour = answer(c, "Carrefour 2026", SAMPLE_TODAY)
    assert carrefour["name"] == "Carrefour" and carrefour["total"] > 0 and carrefour["count"] >= len(carrefour["rows"])
    assert answer(c, "zzzz", SAMPLE_TODAY) is None


def test_the_pc_and_phone_search_show_the_answer_first(sample):
    client = TestClient(create_app(sample))
    page = client.get("/search", params={"q": "food last month"}).text
    assert 'class="search-answer"' in page and "Open in Transactions" in page
    assert page.index("search-answer") < page.index("search-group")
    phone = client.get("/search", params={"q": "food last month", "fragment": "1"},
                       headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile"}).text
    assert "search-answer" in phone


def test_pc_and_phone_list_the_same_first_payments(sample):
    """NF-7AQ1: one search for both devices; the PC lists payments first, as the phone does."""
    import re
    from lightning.ui.phone.presenters.search import phone_results
    client = TestClient(create_app(sample))
    page = client.get("/search", params={"q": "food"}).text
    pc = re.findall(r'<a class="recent-row" href="/transactions/(\d+)"', page)[:5]
    phone = [str(row.txn_id) for row in phone_results(sample, "food")["payments"][:5]]
    assert pc and pc == phone
    assert page.index("search-group") < page.index('<a class="recent-row" href="/transactions/' + pc[0])


def test_an_account_answers_its_money_out(sample):
    """NF-7AQ5: "CIB last month" is the account's money out, Spending's own per-account figure."""
    c = sample
    got = answer(c, "CIB last month", SAMPLE_TODAY)
    cib = next(a for a in c.accounts.list() if a.name == "CIB Payroll")
    assert got["name"] == "CIB Payroll"
    assert got["total"] == dict(c.reporting.spending_by_account("2026-09-01", "2026-09-30"))[cib.id] > 0
    assert got["before"] == dict(c.reporting.spending_by_account("2026-08-01", "2026-08-31"))[cib.id]
    assert got["count"] >= len(got["rows"]) > 0 and all(row.amount < 0 for row in got["rows"])
    assert got["href"] == f"/transactions?account_id={cib.id}&date_from=2026-09-01&date_to=2026-09-30"


def test_a_tag_answers_the_money_out_of_its_transactions(sample):
    """NF-7AQ5: "#eid 2026" totals Spending's lines of the transactions the tag marks; without the # the
    words are a category, account or payee first ("eid" is the payee Eidiya)."""
    c = sample
    ids = c.transactions.tag_transaction_ids("eid")
    expected = sum(row["value"] for row in c.reporting.spending_lines("2026-01-01", "2026-12-31")
                   if row["transaction_id"] in ids)
    got = answer(c, "#eid 2026", SAMPLE_TODAY)
    assert got["name"] == "#eid" and got["total"] == expected > 0
    assert all(row.id in ids for row in got["rows"])
    assert got["href"].startswith("/transactions?tag=eid&date_from=2026-01-01")
    assert answer(c, "eid 2026", SAMPLE_TODAY)["name"] == "Eidiya"


@pytest.mark.parametrize("phone", [False, True])
def test_search_page_ranks_names_and_reads_the_payment_window_once(sample, monkeypatch, phone):
    from lightning.ui import search_index
    from lightning.ui.phone.router import mount_phone

    app = create_app(sample)
    if phone:
        mount_phone(app)

    async def layout(scope, receive, send):
        scope.setdefault("state", {})["phone"] = phone
        await app(scope, receive, send)

    calls = []
    for owner, name in [(search_index, "matches"), (sample.transactions, "newest_search_ids"),
                        (sample.reporting, "rows_for_transactions"), (search_index, "answer")]:
        original = getattr(owner, name)

        def counted(*args, _name=name, _original=original, **kwargs):
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(owner, name, counted)
    response = TestClient(layout).get("/search", params={"q": "food", "fragment": "1"})
    assert response.status_code == 200
    assert sorted(calls) == ["answer", "matches", "newest_search_ids", "rows_for_transactions"]


def test_search_window_keeps_register_order_and_both_sides_of_transfers(sample):
    c = sample
    ordered = c.reporting.newest_first(c.transactions.search_ids(""))
    assert len(ordered) > 20
    ids, total = c.transactions.newest_search_ids("", 8)
    assert ids == ordered[:8] and total == len(ordered)
    assert c.transactions.newest_search_ids("no-such-name-397", 8) == ([], 0)
    transfer = c.db.scalar("SELECT id FROM transactions WHERE type='TRF' AND status='POSTED' LIMIT 1")
    sparse = [ordered[0], transfer, ordered[-1], transfer]
    days = c.reporting.q.transaction_days(sparse)
    baseline = c.reporting.q.statement_lines(None, min(days.values()), max(days.values()))
    expected = [r for r in reversed(c.reporting._rows(baseline, None)) if r.txn_id in sparse]
    assert c.reporting.rows_for_transactions(sparse) == expected
    assert len([r for r in expected if r.txn_id == transfer]) == 2


def test_answer_finds_large_older_payment_beyond_first_500_and_only_counts_its_share(c, setup):
    from datetime import date
    from lightning.core.memo import request_cache

    accounts, cats = setup
    bank, food = accounts["cib"].id, cats["EXP.PERSONAL.FOOD"].id
    with c.db.transaction():
        first = c.transactions.record_outflow("2026-09-01", bank, "900", food, notes="#trip", counterparty="Cafe")
        c.transactions.update_expense_split(first.id, [(food, "700"), (cats["EXP.WORK.SOFTWARE"].id, "200")])
        for _ in range(500):
            c.transactions.record_outflow("2026-09-02", bank, "1", food, counterparty="Cafe")
    with request_cache(c.db):
        for subject, count, largest in (("food", 501, 700), ("Cafe", 501, 900), ("#trip", 1, 900)):
            got = answer(c, f"{subject} 2026-09", date(2026, 9, 30))
            assert got["count"] == count
            assert got["rows"][0].id == first.id and got["rows"][0].amount == -largest


# --- r67 F1: search understands the app's own Arabic ---------------------------------------------------------

def test_every_page_action_and_category_is_found_by_its_arabic_name(sample):
    from lightning.ui.i18n import translate
    from lightning.ui.search_index import ACTIONS, ARABIC_ACTION_WORDS, ARABIC_PAGE_WORDS, PAGES, matches

    c = sample
    assert set(ARABIC_PAGE_WORDS) == {href for _, href, _ in PAGES}
    assert set(ARABIC_ACTION_WORDS) == {href for _, href, _ in ACTIONS}
    for label, href, _ in PAGES + ACTIONS:
        if href != "/zakat" or c.zakat.enabled():
            assert href in {row["href"] for row in matches(c, translate(label, "ar"))}, label
    for category in c.categories.tree():
        if category.active and not category.is_root:
            assert "Category" in {row["kind"] for row in matches(c, translate(category.name, "ar"))}, category.name


@pytest.mark.parametrize("query,href", [("مصاريف", "/birdview/expenses"), ("قروض", "/plan/loans"), ("اشتراكات", "/plan/recurring"),
                                        ("نسخه احتياطيه", "/settings"), ("خبي المبالغ", "#")])
def test_everyday_arabic_words_find_the_page(sample, query, href):
    from lightning.ui.search_index import matches

    assert href in {row["href"] for row in matches(sample, query)}


@pytest.mark.parametrize("arabic,english", [("المطاعم الشهر اللي فات", "eating out last month"),
                                            ("مطاعم الشهر اللي فات", "eating out last month"),
                                            ("الأكل والبقالة الشهر ده", "food & groceries this month")])
def test_an_arabic_question_gets_the_same_answer_as_the_english_one(sample, arabic, english):
    from lightning.ui.search_index import page_results

    got, expected = page_results(sample, arabic, False)["answer"], page_results(sample, english, False)["answer"]
    assert expected and got == expected


@pytest.mark.parametrize("query", ["المواصلات 120", "مواصلات ١٢٠", "120 المواصلات"])
def test_quick_add_picks_a_category_typed_in_arabic(sample, query):
    from lightning.ui.search_index import entry

    assert entry(sample, query)["href"] == entry(sample, "transportation 120")["href"]
    assert "counterparty=" in entry(sample, "عم حسن 120")["href"]
