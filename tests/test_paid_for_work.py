"""An employer advance changes personal costs while the bank still shows each cash movement."""
from decimal import Decimal

from fastapi.testclient import TestClient

from lightning.core.dates import parse_month
from lightning.ui.web import create_app


def test_full_advance_partial_repayment_and_writeoff(c, setup):
    account = setup[0]["cib"]
    work = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    client = TestClient(create_app(c))
    form = {"kind": "out", "amount": "10000", "date": "2026-09-15", "category_id": work,
            "paid_for_work": "1", "submission": "work-trip-10000", "return_to": "/budget"}
    saved = client.post(f"/accounts/{account.id}/transaction/new", data=form, follow_redirects=False)
    assert saved.status_code == 303
    claim, = c.reimbursements.list_claims()
    assert claim["paid_for_work"] and claim["expected"] == 10000
    sep, oct_ = parse_month("2026-09"), parse_month("2026-10")
    assert c.budgets.owned_spending(*sep).get(work, 0) == 0
    assert sum(r["value"] for r in c.reporting.spending_lines(*sep)) == 0
    assert c.reporting.cash_flow(*sep).outflows == 10000
    receipt = c.transactions.record_inflow("2026-10-08", account.id, "8000", work)
    c.reimbursements.link_receipt(claim["id"], receipt.id, "8000")
    assert c.budgets.owned_spending(*oct_).get(work, 0) == 0
    assert c.budgets.estimate_spending(*oct_).get(work, 0) == 0
    assert c.reimbursements.work_period(*sep)[0]["owed"] == 10000
    assert c.reimbursements.work_period(*oct_)[0]["owed"] == 2000
    assert c.reporting.cash_flow(*oct_).outflows == -8000
    assert "Owed at period end" in client.get("/budget?month=2026-09").text
    c.reimbursements.close_work_claim(claim["id"], "2026-11-01")
    assert c.budgets.owned_spending(*sep)[work] == 2000
    assert c.reimbursements.work_period(*oct_)[0]["owed"] == 2000
    assert c.reimbursements.list_claims()[0]["outstanding"] == 0


def test_salary_includes_only_personal_share_and_sms_can_link_the_receipt(c, setup):
    account = setup[0]["cib"]
    work = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    salary = c.categories.get_by_code("EXP.WORK.SALARY").id
    employer = c.counterparties.create("Employer")
    expense = c.transactions.record_outflow("2026-09-15", account.id, "12000", work)
    claim = c.reimbursements.create_claim(expense.id, "10000", employer)
    c.reimbursements.mark_paid_for_work(claim["id"])
    receipt = c.transactions.record_inflow("2026-10-08", account.id, "35000", salary, counterparty="Employer")
    batch, _ = c.bank_imports.stage(account.id, "SMS 2026-10-08", b"Date,Amount,Counterparty\n2026-10-08,35000,Employer\n")
    row, = c.bank_imports.preview(batch)[1]
    assert not c.bank_imports.confirm(batch, {row["_import_row_id"]: {"match": f"link:{receipt.id}"}})["errors"]
    client = TestClient(create_app(c))
    assert "Apply to work claim" in client.get("/sms").text
    client.post(f"/reimbursements/{claim['id']}/receipts", data={"receipt_id": receipt.id, "amount": "10000"})
    assert c.budgets.owned_spending(*parse_month("2026-09"))[work] == 2000
    assert sum(g.value for g in c.reporting.money_in_by_category(*parse_month("2026-10"))) == Decimal("25000")
    assert c.reporting.cash_flow(*parse_month("2026-10")).inflows == 35000
    assert c.reimbursements.list_claims()[0]["outstanding"] == 0
    assert "Apply to work claim" not in client.get("/sms").text


def test_invalid_work_amount_rolls_back_expense(c, setup):
    account = setup[0]["cib"]
    count = c.db.scalar("SELECT COUNT(*) FROM transactions")
    response = TestClient(create_app(c)).post(f"/accounts/{account.id}/transaction/new", data={
        "kind": "out", "date": "2026-09-15", "amount": "100", "category_id": c.categories.get_by_code("EXP.WORK.TRANSPORT").id,
        "paid_for_work": "1", "work_expected": "110"})
    assert response.status_code == 400
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == count


def test_merchant_refund_reduces_work_owed_and_keeps_personal_spending_zero(c, setup):
    account = setup[0]["cib"]
    work = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    client = TestClient(create_app(c), follow_redirects=False)
    response = client.post(f"/accounts/{account.id}/transaction/new", data={
        "kind": "out", "date": "2026-09-15", "amount": "1000", "category_id": work, "paid_for_work": "1"})
    assert response.status_code == 303
    claim, = c.reimbursements.list_claims()
    response = client.post(f"/transactions/{claim['expense_id']}/refund",
                           data={"date": "2026-10-08", "amount": "400"})
    assert response.status_code == 303
    refund, = c.refunds.refunds_of(claim["expense_id"])
    sep, oct_ = parse_month("2026-09"), parse_month("2026-10")

    updated, = c.reimbursements.list_claims()
    assert updated["outstanding"] == 600
    assert updated["received"] == 0
    assert c.reimbursements.work_period(*sep)[0]["owed"] == 1000
    october, = c.reimbursements.work_period(*oct_)
    assert (october["owed"], october["repaid"], october["refunded"]) == (600, 0, 400)
    assert "Merchant refund 400" in client.get("/budget?month=2026-10").text
    assert "Merchant refund 400" in client.get("/reimbursements").text
    assert c.budgets.owned_spending(*oct_).get(work, 0) == 0
    assert sum(row["value"] for row in c.reporting.spending_lines(*oct_)) == 0
    assert c.reporting.cash_flow(*oct_).outflows == -400
    assert c.reporting.account_balance(account.id, oct_[1]) == 49400
    assert all(r["transaction_id"] != refund["refund_id"] for r in c.reimbursements.available_receipts())

    c.refunds.unlink(refund["refund_id"])
    assert c.reimbursements.list_claims()[0]["outstanding"] == 1000
    assert c.budgets.owned_spending(*oct_)[work] == -400


def test_partial_work_claim_preserves_personal_refund_and_counts_refund_before_writeoff(c, setup):
    account = setup[0]["cib"]
    work = c.categories.get_by_code("EXP.WORK.TRANSPORT").id
    expense = c.transactions.record_outflow("2026-09-15", account.id, "1000", work)
    claim = c.reimbursements.create_work_claim(expense.id, "600")
    refund = c.refunds.record_refund(expense.id, "2026-10-08", "700")
    receipt = c.transactions.record_inflow("2026-10-09", account.id, "200", work)
    c.reimbursements.link_receipt(claim["id"], receipt.id, "200")
    sep, oct_ = parse_month("2026-09"), parse_month("2026-10")
    assert c.reimbursements.list_claims()[0]["outstanding"] == 100
    assert c.budgets.owned_spending(*sep)[work] == 0  # its own 400 share came back, and counts in September
    assert c.budgets.owned_spending(*oct_).get(work, 0) == 0
    assert c.budgets.estimate_spending(*sep).get(work, 0) == 0
    assert c.budgets.estimate_spending(*oct_).get(work, 0) == 0

    c.reimbursements.close_work_claim(claim["id"], "2026-11-01")
    assert c.budgets.owned_spending(*sep)[work] == 100
    assert c.budgets.estimate_spending(*sep)[work] == 100
    assert c.reimbursements.work_period(*oct_)[0]["owed"] == 100
    assert c.reimbursements.list_claims()[0]["outstanding"] == 0
    c.budgets.set_left_out(expense.id, True)
    assert c.budgets.estimate_spending(*sep).get(work, 0) == 0
    assert c.budgets.estimate_spending(*oct_).get(work, 0) == 0

    c.transactions.void(refund["refund_id"])
    assert c.budgets.owned_spending(*sep)[work] == 800


def test_totals_and_lines_take_off_what_work_covers_as_the_ledger_records_it(c, setup):
    """Reports read what work covers once and take it off their totals: the same as joining it to every line."""
    account = setup[0]["cib"]
    work, food = (c.categories.get_by_code(code).id for code in ("EXP.WORK.TRANSPORT", "EXP.PERSONAL.FOOD"))
    for day, amount, category, covered in (("2026-09-10", "1000", work, "600"), ("2026-09-10", "70", work, None),
                                           ("2026-09-30", "250", food, "250"), ("2026-10-01", "90", food, "40")):
        expense = c.transactions.record_outflow(day, account.id, amount, category)
        if covered:
            claim = c.reimbursements.create_work_claim(expense.id, covered)
    receipt = c.transactions.record_inflow("2026-10-09", account.id, "55", food)
    c.reimbursements.link_receipt(claim["id"], receipt.id, "40")
    q = c.reporting.q
    joined = [dict(row) for row in c.db.all(
        "SELECT le.date,le.category_id,le.effect,le.amount_base_e6-COALESCE(w.amount_e6,0) amount FROM ledger_entries le "
        "JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' LEFT JOIN work_claim_line_totals w "
        "ON w.transaction_id=le.transaction_id AND w.line_no=le.line_no "
        "WHERE le.category_id IN (?,?) AND le.effect IN ('INFLOW','OUTFLOW')", (work, food))]

    def expected(start, end, length):
        totals = {}
        for line in joined:
            if start <= line["date"] <= end:
                key = (line["date"][:length], line["category_id"], line["effect"])
                totals[key] = totals.get(key, 0) + line["amount"]
        return totals

    for start, end in (("2026-09-01", "2026-09-30"), ("2026-10-01", "2026-10-31"), ("2026-09-01", "2026-12-31")):
        assert {("", r["category_id"], r["effect"]): r["total"] for r in q.category_totals(start, end, personal=True)
                } == expected(start, end, 0)
        for length in (7, 10):
            assert {(r["key"], r["category_id"], r["effect"]): r["total"]
                    for r in q.category_totals_by_date(start, end, length, personal=True)} == expected(start, end, length)
        lines = {}
        for row in q.spending_lines(start, end):
            lines[("", row["category_id"], row["effect"])] = lines.get(("", row["category_id"], row["effect"]), 0) + row["amount"]
        assert lines == expected(start, end, 0)
    assert expected("2026-09-01", "2026-09-30", 0) == {("", work, "OUTFLOW"): -470_000_000, ("", food, "OUTFLOW"): 0}


def test_spent_is_what_the_spending_categories_add_up_to(c, setup, monkeypatch):
    """A 10,000 work trip put 10,400 over Spending while its only category said 400, 100%; the month work paid it back
    said you spent less than nothing."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-20")
    account = setup[0]["cib"]
    work, food = (c.categories.get_by_code(code).id for code in ("EXP.WORK.TRANSPORT", "EXP.PERSONAL.FOOD"))
    trip = c.transactions.record_outflow("2026-10-19", account.id, "10000", work)
    c.transactions.record_outflow("2026-10-20", account.id, "400", food)
    other = c.transactions.record_outflow("2026-10-20", account.id, "900", work)
    claim = c.reimbursements.create_work_claim(trip.id)
    c.reimbursements.create_work_claim(other.id, "600")
    receipt = c.transactions.record_inflow("2026-10-20", account.id, "4000", work)
    c.reimbursements.link_receipt(claim["id"], receipt.id, "4000")

    october = parse_month("2026-10")
    flow = c.reporting.cash_flow(*october)
    assert (flow.outflows, flow.spent) == (7300, 700)
    assert flow.spent == sum(g.value for g in c.reporting.spending_by_category(*october)) == c.reporting.day_payments("2026-10-20")[1]
    for by in ("day", "month"):
        rows = c.reporting.flows_by_date(*october, by).values()
        assert sum(r["spent"] for r in rows) == sum(r["spending"] for r in rows) == 700
    assert c.reporting.cash_flow("2026-10-20", "2026-10-20").spent == 700
    page = TestClient(create_app(c)).get("/birdview/expenses?period=month&month=2026-10").text
    lead = page[page.index("Spent so far"):][:400]
    assert "700" in lead and "7,300" not in lead


def test_the_calendar_day_lists_the_money_back_its_figure_counts(c, setup):
    account, food = setup[0]["cib"].id, c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.transactions.record_outflow("2026-10-07", account, "500", food, counterparty="Zara")
    c.transactions.record_inflow("2026-10-07", account, "200", food, counterparty="Noon")
    tile, = c.reporting.spending_calendar("2026-10-07", "2026-10-07")
    rows, total = c.reporting.day_payments("2026-10-07")
    assert ([row["value"] for row in rows], total, tile["amount"]) == ([500, -200], 300, 300)
    page = TestClient(create_app(c)).get("/spending/calendar?month=2026-10&day=2026-10-07").text
    day = page[page.index('id="day-head"'):]
    assert "1 payment · 300" in day and "noon" in day
    assert [row["value"] for row in c.reporting.largest_payments("2026-10-07", "2026-10-07")] == [500]
