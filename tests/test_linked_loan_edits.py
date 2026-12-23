"""2V: ledger corrections cannot silently invalidate confirmed loan repayments."""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.errors import ValidationError
from lightning.ui.web import create_app
from lightning.undo import user_action


def loan_payment(c, setup, amount='100'):
    accounts, cats = setup
    bank, food = accounts['cib'].id, cats['EXP.PERSONAL.FOOD'].id
    item = c.planning.create(kind='LOAN', name='Car', amount='100', payment_count='3', principal='300',
                             start_date='2026-09-02', account_id=bank, category_id=food)
    txn = c.planning.record_payment(item, '2026-09-02', '2026-09-02', amount, bank)
    return item, txn, bank, food


@pytest.mark.parametrize('change', ['amount_down', 'amount_up', 'date', 'account', 'category', 'owner', 'split_owner'])
def test_linked_repayment_changes_are_refused_atomically(c, setup, change):
    item, txn, bank, food = loan_payment(c, setup)
    before = c.transactions.get(txn)
    owner = c.counterparties.create('Saved person')
    with pytest.raises(ValidationError, match='Reopen this loan payment'):
        if change == 'owner':
            c.transactions.set_transaction_owner(txn, owner)
        elif change == 'split_owner':
            c.transactions.mark_line_owner(txn, bank, before.lines[0].asset_id, -10000000, owner)
        else:
            c.transactions.update_money(txn, '2026-09-03' if change == 'date' else before.date,
                setup[0]['wallet'].id if change == 'account' else bank,
                '10' if change == 'amount_down' else '120' if change == 'amount_up' else '100',
                setup[1]['EXP.WORK.SOFTWARE'].id if change == 'category' else food)
    assert c.transactions.get(txn) == before
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('200')


def test_normal_http_edit_explains_reopen_and_keeps_loan_and_cash(c, setup):
    item, txn, bank, food = loan_payment(c, setup)
    response = TestClient(create_app(c)).post(f'/transactions/{txn}/edit-popup', data={
        'kind': 'out', 'date': '2026-09-02', 'amount': '10', 'category_id': food,
        'account_id': bank, 'revision': c.transactions.revision(txn)}, follow_redirects=False)
    assert response.status_code == 400 and 'Reopen this loan payment' in response.text
    assert c.reporting.account_balance(bank) == Decimal('49900')
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('200')


def test_explicit_reopen_and_correction_undo_together(c, setup):
    item, txn, bank, food = loan_payment(c, setup)
    with user_action('Correct linked loan payment'):
        c.planning.reopen(item, '2026-09-02')
        c.transactions.update_money(txn, '2026-09-02', bank, '60', food)
        c.planning.mark_paid(item, '2026-09-02', txn)
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('240')
    c.undo.replay()
    assert c.transactions.get(txn).lines[0].amount == Decimal('-100')
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('200')


def test_partial_and_extra_loan_payments_require_explicit_correction(c, setup):
    item, txn, bank, food = loan_payment(c, setup, '10')
    c.transactions.update_money(txn, '2026-09-02', bank, '10', food, notes='Receipt note')
    assert c.transactions.get(txn).notes == 'Receipt note'
    extra = c.planning.record_payment(item, '2026-09-02', '2026-09-03', '20', bank)
    with pytest.raises(ValidationError, match='Void this loan repayment'):
        c.transactions.update_money(extra, '2026-09-03', bank, '15', food)
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('270')
    c.transactions.void(extra)
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('290')


def test_undo_of_an_older_edit_cannot_drift_a_later_confirmation(c, setup):
    bank, food = setup[0]['cib'].id, setup[1]['EXP.PERSONAL.FOOD'].id
    txn = c.transactions.record_outflow('2026-09-02', bank, '50', food)
    with user_action('Correct expense'):
        c.transactions.update_money(txn.id, '2026-09-02', bank, '100', food)
    item = c.planning.create(kind='LOAN', name='Car', amount='100', payment_count='3',
                             start_date='2026-09-02', account_id=bank, category_id=food)
    c.planning.mark_paid(item, '2026-09-02', txn.id)
    with pytest.raises(ValidationError, match='Reopen this loan payment'):
        c.undo.replay()
    assert c.transactions.get(txn.id).lines[0].amount == Decimal('-100')
    assert c.planning.loan_progress(c.planning.get(item))['still_to_pay'] == Decimal('200')


def _phone_in_instalments(c, setup, fee):
    c.transactions.record_inflow("2026-05-01", setup[0]["cib"].id, "10000", c.categories.get_by_code("EXP.WORK.SALARY").id)
    return c.planning.create_purchase(name="Phone", price="1000", fee=fee, months=7, first_date="2026-05-31",
                                      account_id=setup[0]["cib"].id)


def test_an_early_payment_dated_before_an_instalments_balance_loses_nothing(c, setup, monkeypatch):
    """A loan of 1,000 paid 1,000 and still owed 95.24: the early payment also took the balance of July's instalment,
    which its own later payment had settled."""
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    phone, bank = _phone_in_instalments(c, setup, "0"), setup[0]["cib"].id
    c.planning.record_payment(phone, "2026-07-31", "2026-09-15", "47.62", bank)
    c.planning.record_payment(phone, "2026-07-31", "2026-10-06", "95.24", bank)
    c.planning.skip(phone, "2026-05-31")
    from lightning.planning.loan_actions import preview_early_payment
    before = preview_early_payment(c.planning, phone, "857.14", "0", "2026-09-15")["remaining_before"]
    c.planning.record_early_payment(phone, "857.14", "0", "2026-09-15", bank, before)
    progress = c.planning.loan_progress(c.planning.get(phone))
    assert (progress["still_to_pay"], progress["paid_amount"], progress["total_amount"]) == (0, 1000, 1000)


def test_a_skipped_instalment_stays_skipped_while_its_replacement_is_paid(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-06")
    phone, bank = _phone_in_instalments(c, setup, "0"), setup[0]["cib"].id
    owed = lambda: c.planning.loan_progress(c.planning.get(phone))["still_to_pay"]
    c.planning.skip(phone, "2026-09-30")
    last = c.planning.payments(c.planning.get(phone), "2999-12-31")[-1]
    assert last.due_date == "2026-12-31"
    c.planning.record_payment(phone, last.due_date, "2026-10-01", last.still_owed, bank)
    left = owed()
    with pytest.raises(ValidationError, match="Reopen that one first"):
        c.planning.reopen(phone, "2026-09-30")
    assert owed() == left
    c.planning.reopen(phone, last.due_date)
    c.planning.reopen(phone, "2026-09-30")
    assert owed() == 1000
