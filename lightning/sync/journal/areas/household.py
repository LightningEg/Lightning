"""Household records: saved register views, reimbursement claims and their receipts, refund links and the zakat settings."""
from .spec import AMOUNT, DATE, FLAG, TEXT, Command, filtered, listof, optional, ref

TABLES = ("saved_views", "reimbursement_claims", "reimbursement_receipts", "refund_links", "refund_matches", "zakat_settings")
# The one zakat row exists on every device from the start, so its identity is fixed rather than random.
NATURAL = {"zakat_settings": ("id",)}

CLAIM = ("reimbursement_claims", "claim_id")
# The register's own filters; the form posts more fields than a view keeps.
VIEW = filtered(preset=TEXT, date_from=TEXT, date_to=TEXT, q=TEXT, tag=TEXT, category_id=optional(ref("categories")))
COMMANDS = {
    "saved_views.save": Command("saved_views.save", dict(name=TEXT, filters=VIEW, account_id=optional(ref("accounts"))),
                                creates="saved_views"),
    "saved_views.delete": Command("saved_views.delete", dict(view_id=ref("saved_views"), account_id=optional(ref("accounts"))),
                                  target=("saved_views", "view_id")),
    "reimbursements.create_claim": Command("reimbursements.create_claim", dict(
        transaction_id=ref("transactions"), expected=AMOUNT, payer_id=optional(ref("counterparties")),
        due_date=optional(DATE)), creates="reimbursement_claims"),
    "reimbursements.create_work_claim": Command("reimbursements.create_work_claim", dict(
        transaction_id=ref("transactions"), expected=optional(AMOUNT), payer_id=optional(ref("counterparties"))),
        creates="reimbursement_claims"),
    "reimbursements.mark_paid_for_work": Command("reimbursements.mark_paid_for_work", dict(claim_id=ref("reimbursement_claims")), target=CLAIM),
    "reimbursements.close_work_claim": Command("reimbursements.close_work_claim", dict(claim_id=ref("reimbursement_claims"), on=DATE), target=CLAIM),
    "reimbursements.link_receipt": Command("reimbursements.link_receipt", dict(
        claim_id=ref("reimbursement_claims"), transaction_id=ref("transactions"), amount=AMOUNT), target=CLAIM,
        creates="reimbursement_receipts"),
    "reimbursements.unlink_receipt": Command("reimbursements.unlink_receipt", dict(
        claim_id=ref("reimbursement_claims"), link_id=ref("reimbursement_receipts")), target=CLAIM),
    "reimbursements.delete_claim": Command("reimbursements.delete_claim", dict(claim_id=ref("reimbursement_claims")),
                                           target=CLAIM),
    # NF-12AK3: a refund names its purchase; one link per refund, so the refund identifies it.
    "refunds.link": Command("refunds.link", dict(
        refund_id=ref("transactions"), expense_id=ref("transactions"), amount=optional(AMOUNT)),
        target=("transactions", "refund_id"), creates="refund_links"),
    "refunds.record_refund": Command("refunds.record_refund", dict(
        expense_id=ref("transactions"), date=DATE, amount=AMOUNT, notes=TEXT), creates="transactions"),
    "refunds.link_dated": Command("refunds.link_dated", dict(
        refund_id=ref("transactions"), expense_id=ref("transactions"), amount=optional(AMOUNT),
        estimate_date=optional(DATE)), target=("transactions", "refund_id"), creates="refund_links"),
    "refunds.record_dated_refund": Command("refunds.record_dated_refund", dict(
        expense_id=ref("transactions"), date=DATE, amount=AMOUNT, notes=TEXT, estimate_date=DATE), creates="refund_links"),
    "reimbursements.link_dated_receipt": Command("reimbursements.link_dated_receipt", dict(
        claim_id=ref("reimbursement_claims"), transaction_id=ref("transactions"), amount=AMOUNT,
        estimate_date=DATE), target=CLAIM, creates="reimbursement_receipts"),
    "refunds.set_estimate_date": Command("refunds.set_estimate_date",
        dict(link_id=ref("refund_links"), estimate_date=optional(DATE)), target=("refund_links", "link_id")),
    "reimbursements.set_estimate_date": Command("reimbursements.set_estimate_date",
        dict(link_id=ref("reimbursement_receipts"), estimate_date=optional(DATE)), target=("reimbursement_receipts", "link_id")),
    # NF-12AT: the expenses one payment pays back, as one choice.
    "paybacks.set_links": Command("paybacks.set_links", dict(
        payment_id=ref("transactions"), expense_ids=listof(ref("transactions"))), target=("transactions", "payment_id")),
    "refunds.unlink": Command("refunds.unlink", dict(refund_id=ref("transactions")),
                              target=("transactions", "refund_id")),
    # The settings are one row that always exists; the last save wins.
    "zakat.save_settings": Command("zakat.save_settings", dict(
        zakat_day=optional(TEXT), typed_nisab=optional(AMOUNT), count_worn_gold=FLAG, deduct_debts_due=FLAG)),
    "zakat.save_nisab_basis": Command("zakat.save_nisab_basis", dict(nisab_basis=TEXT, typed_silver=optional(AMOUNT))),
}
