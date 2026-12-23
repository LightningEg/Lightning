from __future__ import annotations

from decimal import Decimal

from lightning.core.memo import request_cached
from lightning.core.money import from_e6, to_e6
from lightning.database.connection import Database

from .domain import (Certificate, CertificateTerms, CompoundingFrequency, DepositTerms, GameyaFrequency,
                     GameyaTerms, InterestMethod, PayoutFrequency)


class DepositRepository:
    def __init__(self, db: Database):
        self.db = db

    @request_cached(deep=True)
    def get(self, account_id: int) -> DepositTerms | None:
        row = self.db.one("SELECT * FROM cd_terms WHERE account_id=?", (account_id,))
        if row is None:
            return None
        return DepositTerms(
            account_id=row["account_id"], start_date=row["start_date"],
            lockup_end_date=row["lockup_end_date"],
            maturity_date=row["maturity_date"], principal=from_e6(row["principal_e6"]),
            annual_rate=Decimal(row["annual_rate"]),
            interest_method=InterestMethod(row["interest_method"]),
            payout_frequency=PayoutFrequency(row["payout_frequency"]),
            compounding_frequency=CompoundingFrequency(row["compounding_frequency"]),
            destination_account_id=row["destination_account_id"],
        )

    def save(self, terms: DepositTerms) -> None:
        self.db.execute(
            "INSERT INTO cd_terms(account_id,start_date,lockup_end_date,maturity_date,principal_e6,annual_rate,"
            "interest_method,payout_frequency,compounding_frequency,destination_account_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET start_date=excluded.start_date,"
            "lockup_end_date=excluded.lockup_end_date,"
            "maturity_date=excluded.maturity_date,principal_e6=excluded.principal_e6,"
            "annual_rate=excluded.annual_rate,interest_method=excluded.interest_method,"
            "payout_frequency=excluded.payout_frequency,"
            "compounding_frequency=excluded.compounding_frequency,"
            "destination_account_id=excluded.destination_account_id",
            (terms.account_id, terms.start_date, terms.lockup_end_date, terms.maturity_date, to_e6(terms.principal),
             str(terms.annual_rate), terms.interest_method.value, terms.payout_frequency.value,
             terms.compounding_frequency.value, terms.destination_account_id),
        )

    def delete(self, account_id: int) -> None:
        self.db.execute("DELETE FROM cd_terms WHERE account_id=?", (account_id,))

    @request_cached(deep=True)
    def owned_balance_e6(self, account_id: int, as_of: str) -> int:
        value = self.db.scalar(
            "SELECT COALESCE(SUM(le.quantity_e6),0) FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' "
            "JOIN financial_assets fa ON fa.id=le.asset_id AND fa.is_cash=1 "
            "WHERE le.account_id=? AND le.owner_id IS NULL AND le.date<=?",
            (account_id, as_of),
        )
        return int(value or 0)

    @request_cached
    def owned_cash_deltas_after(self, account_id: int, after: str):
        """Posted, user-owned cash movements after a proposed CD purchase date."""
        return self.db.all(
            "SELECT le.date,SUM(le.quantity_e6) AS delta_e6 FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' "
            "JOIN financial_assets fa ON fa.id=le.asset_id AND fa.is_cash=1 "
            "WHERE le.account_id=? AND le.owner_id IS NULL AND le.date>? "
            "GROUP BY le.date ORDER BY le.date",
            (account_id, after),
        )

    # -- gam'eya terms (one row per circle account) -------------------------------------------------
    @request_cached(deep=True)
    def get_gameya(self, account_id: int) -> GameyaTerms | None:
        row = self.db.one("SELECT * FROM gameya_terms WHERE account_id=?", (account_id,))
        if row is None:
            return None
        return GameyaTerms(
            account_id=row["account_id"], organiser=row["organiser"], members=row["members"],
            installment=from_e6(row["installment_e6"]), frequency=GameyaFrequency(row["frequency"]),
            first_date=row["first_date"], my_turn=row["my_turn"], payout=from_e6(row["payout_e6"]),
            annual_rate=Decimal(row["annual_rate"]), funding_account_id=row["funding_account_id"],
            payout_account_id=row["payout_account_id"])

    def save_gameya(self, terms: GameyaTerms) -> None:
        self.db.execute(
            "INSERT INTO gameya_terms(account_id,organiser,members,installment_e6,frequency,first_date,my_turn,"
            "payout_e6,annual_rate,funding_account_id,payout_account_id) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET organiser=excluded.organiser,members=excluded.members,"
            "installment_e6=excluded.installment_e6,frequency=excluded.frequency,first_date=excluded.first_date,"
            "my_turn=excluded.my_turn,payout_e6=excluded.payout_e6,annual_rate=excluded.annual_rate,"
            "funding_account_id=excluded.funding_account_id,payout_account_id=excluded.payout_account_id,"
            "updated_at=CURRENT_TIMESTAMP",
            (terms.account_id, terms.organiser, terms.members, to_e6(terms.installment), terms.frequency.value,
             terms.first_date, terms.my_turn, to_e6(terms.payout), str(terms.annual_rate),
             terms.funding_account_id, terms.payout_account_id))

    @request_cached(deep=True)
    def gameya_transfers(self, account_id: int, as_of: str) -> tuple[int, int]:
        """Posted, user-owned transfers into and out of a circle account up to a date: (instalments paid,
        payouts received). Interest and other money in are not transfers and are not counted."""
        rows = self.db.all(
            "SELECT le.quantity_e6 FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' AND t.type='TRF' "
            "JOIN financial_assets fa ON fa.id=le.asset_id AND fa.is_cash=1 "
            "WHERE le.account_id=? AND le.owner_id IS NULL AND le.effect='INTERNAL' AND le.date<=?",
            (account_id, as_of))
        return (sum(1 for r in rows if int(r["quantity_e6"]) > 0), sum(1 for r in rows if int(r["quantity_e6"]) < 0))

    def save_certificate(self, terms: CertificateTerms) -> int:
        cursor = self.db.execute(
            "INSERT INTO cd_certificates(account_id,asset_id,name,start_date,lockup_end_date,maturity_date,"
            "principal_e6,annual_rate,interest_method,payout_frequency,compounding_frequency,"
            "destination_account_id,purchase_transaction_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (terms.account_id, terms.asset_id, terms.name, terms.start_date, terms.lockup_end_date,
             terms.maturity_date, to_e6(terms.principal), str(terms.annual_rate), terms.interest_method.value,
             terms.payout_frequency.value, terms.compounding_frequency.value,
             terms.destination_account_id, terms.purchase_transaction_id),
        )
        return int(cursor.lastrowid)

    @request_cached(deep=True)
    def get_certificate(self, certificate_id: int) -> Certificate | None:
        row = self.db.one(
            "SELECT cd.*,COALESCE((SELECT SUM(le.quantity_e6) FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' AND le.owner_id IS NULL "
            "AND le.account_id=cd.account_id AND le.asset_id=cd.asset_id),0) AS units_e6,"
            "EXISTS(SELECT 1 FROM cd_redemptions r JOIN transactions rt ON rt.id=r.transaction_id "
            "WHERE rt.status='POSTED' AND r.certificate_id=cd.id) AS redeemed "
            "FROM cd_certificates cd WHERE cd.id=?", (certificate_id,),
        )
        return self._certificate(row) if row else None

    @request_cached(deep=True)
    def get_certificate_by_asset(self, asset_id: int) -> Certificate | None:
        row = self.db.one(
            "SELECT cd.*,COALESCE((SELECT SUM(le.quantity_e6) FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' AND le.owner_id IS NULL "
            "AND le.account_id=cd.account_id AND le.asset_id=cd.asset_id),0) AS units_e6,"
            "EXISTS(SELECT 1 FROM cd_redemptions r JOIN transactions rt ON rt.id=r.transaction_id "
            "WHERE rt.status='POSTED' AND r.certificate_id=cd.id) AS redeemed "
            "FROM cd_certificates cd WHERE cd.asset_id=?", (asset_id,),
        )
        return self._certificate(row) if row else None

    @request_cached(deep=True)
    def list_certificates(self, account_id: int | None = None) -> list[Certificate]:
        """One portfolio's certificates, or all of them. One whose purchase was deleted is not a certificate (it was
        listed as redeemed); restoring the purchase brings it back."""
        rows = self.db.all(
            "SELECT cd.*,COALESCE((SELECT SUM(le.quantity_e6) FROM ledger_entries le "
            "JOIN transactions t ON t.id=le.transaction_id WHERE t.status='POSTED' AND le.owner_id IS NULL "
            "AND le.account_id=cd.account_id AND le.asset_id=cd.asset_id),0) AS units_e6,"
            "EXISTS(SELECT 1 FROM cd_redemptions r JOIN transactions rt ON rt.id=r.transaction_id "
            "WHERE rt.status='POSTED' AND r.certificate_id=cd.id) AS redeemed "
            "FROM cd_certificates cd JOIN transactions p ON p.id=cd.purchase_transaction_id AND p.status='POSTED' "
            + ("WHERE cd.account_id=? " if account_id is not None else "")
            + "ORDER BY cd.maturity_date,cd.id", (account_id,) if account_id is not None else (),
        )
        return [self._certificate(row) for row in rows]

    def set_certificate_terms(self, certificate_id: int, *, name: str, lockup_end_date: str,
                              maturity_date: str, annual_rate: Decimal, interest_method: InterestMethod,
                              payout_frequency: PayoutFrequency, compounding_frequency: CompoundingFrequency,
                              destination_account_id: int) -> None:
        self.db.execute(
            "UPDATE cd_certificates SET name=?,lockup_end_date=?,maturity_date=?,annual_rate=?,"
            "interest_method=?,payout_frequency=?,compounding_frequency=?,destination_account_id=?,"
            "updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (name, lockup_end_date, maturity_date, str(annual_rate), interest_method.value,
             payout_frequency.value, compounding_frequency.value, destination_account_id, certificate_id),
        )

    @request_cached(deep=True)
    def rate_changes(self, certificate_id: int) -> list[tuple[str, Decimal]]:
        """IV-12J4: dated rate changes, oldest first: [(effective date, annual rate)]."""
        return [(row["effective_date"], Decimal(row["annual_rate"])) for row in self.db.all(
            "SELECT effective_date,annual_rate FROM cd_rate_changes WHERE certificate_id=? ORDER BY effective_date",
            (certificate_id,))]

    def set_rate_change(self, certificate_id: int, effective_date: str, annual_rate: Decimal) -> None:
        self.db.execute(
            "INSERT INTO cd_rate_changes(certificate_id,effective_date,annual_rate) VALUES (?,?,?) "
            "ON CONFLICT(certificate_id,effective_date) DO UPDATE SET annual_rate=excluded.annual_rate,"
            "updated_at=CURRENT_TIMESTAMP", (certificate_id, effective_date, str(annual_rate)))

    def expect_receipt(self, certificate_id: int, event_date: str, amount: Decimal) -> None:
        """The payout already matched on this date is now expected to pay this much."""
        self.db.execute("UPDATE cd_interest_receipt_events SET expected_amount_e6=? WHERE certificate_id=? AND event_date=?",
                        (to_e6(amount), certificate_id, event_date))

    def record_redemption(self, transaction_id: int, certificate_id: int, destination_account_id: int) -> None:
        # A voided redemption no longer redeems; the new one replaces its row, so restoring the old one is a
        # plain sale the holding check refuses (audit 2026-10-26).
        self.db.execute("DELETE FROM cd_redemptions WHERE certificate_id=? AND transaction_id IN "
                        "(SELECT id FROM transactions WHERE status='VOID')", (certificate_id,))
        self.db.execute("INSERT INTO cd_redemptions(transaction_id,certificate_id,destination_account_id) "
                        "VALUES(?,?,?)", (transaction_id, certificate_id, destination_account_id))

    def _certificate(self, row) -> Certificate:
        terms = CertificateTerms(
            id=row["id"], account_id=row["account_id"], asset_id=row["asset_id"], name=row["name"],
            start_date=row["start_date"], lockup_end_date=row["lockup_end_date"],
            maturity_date=row["maturity_date"], principal=from_e6(row["principal_e6"]),
            annual_rate=Decimal(row["annual_rate"]), interest_method=InterestMethod(row["interest_method"]),
            payout_frequency=PayoutFrequency(row["payout_frequency"]),
            compounding_frequency=CompoundingFrequency(row["compounding_frequency"]),
            destination_account_id=row["destination_account_id"],
            purchase_transaction_id=row["purchase_transaction_id"],
        )
        return Certificate(terms, from_e6(row["units_e6"]), bool(row["redeemed"]))
