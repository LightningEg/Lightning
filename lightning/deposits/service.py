from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from lightning.accounts.domain import AccountType
from lightning.core.dates import entry_date, fmt_date, parse_date, today
from lightning.core.errors import NotFoundError, ValidationError
from lightning.core.ledger import Effect, PostingLine
from lightning.core.money import ZERO, check_places, fmt, from_e6, to_decimal, to_e6
from lightning.core.refs import DocType
from lightning.database.connection import Database
from lightning.transactions.service import TransactionService

from .domain import (CertificateTerms, CompoundingFrequency, DepositEvent, DepositTerms, InterestMethod,
                     PayoutFrequency)
from lightning.core import certificate_schedule as schedule
from .repository import DepositRepository

_MICRO = Decimal("0.000001")
_MONTHS = {PayoutFrequency.MONTHLY: 1, PayoutFrequency.QUARTERLY: 3,
           PayoutFrequency.YEARLY: 12}
_COMPOUND_MONTHS = {CompoundingFrequency.MONTHLY: 1, CompoundingFrequency.QUARTERLY: 3,
                    CompoundingFrequency.YEARLY: 12}


class DepositService:
    """Store CD terms and produce future cash events without posting ledger entries."""

    def __init__(self, db: Database, accounts, assets=None, transactions: TransactionService | None = None,
                 gameya=None):
        self.db = db
        self.gameya = gameya  # savings circles forecast through the same events (lightning/deposits/gameya.py)
        self.accounts = accounts
        self.assets = assets
        self.transactions = transactions
        self.repo = DepositRepository(db)

    def list_certificates(self, account_id: int):
        self._portfolio(account_id)
        return self.repo.list_certificates(account_id)

    def certificate(self, certificate_id: int):
        certificate = self.repo.get_certificate(certificate_id)
        if certificate is None:
            raise NotFoundError("Certificate was not found.")
        return certificate

    def maturity_outlook(self, certificate) -> dict:
        """NF-3AZ8: what a certificate says about its maturity. ``expected`` is a forecast from its terms (principal and
        the interest due that day), never received cash; ``received`` appears only once a redemption is recorded and
        posted, from the actual amount that reached the destination account."""
        terms = certificate.terms
        maturity = date.fromisoformat(terms.maturity_date)
        events = self._certificate_events(terms, date.fromisoformat(terms.start_date) - timedelta(days=1), maturity)
        expected = sum((e.amount for e in events if e.date == terms.maturity_date), ZERO)
        row = self.db.one(
            "SELECT r.transaction_id,r.destination_account_id,t.date FROM cd_redemptions r JOIN transactions t "
            "ON t.id=r.transaction_id WHERE r.certificate_id=? AND t.status='POSTED' ORDER BY t.date DESC LIMIT 1",
            (terms.id,))
        received = None
        if row:
            amount_e6 = self.db.scalar("SELECT COALESCE(SUM(amount_e6),0) FROM ledger_entries WHERE transaction_id=? "
                                       "AND account_id=?", (row["transaction_id"], row["destination_account_id"]))
            received = {"transaction_id": row["transaction_id"], "date": row["date"], "account_id": row["destination_account_id"],
                        "amount": from_e6(amount_e6)}
        return {"expected_date": terms.maturity_date, "expected": expected if expected > ZERO else None, "received": received}

    def holding(self, certificate, day: date, received: Decimal, sale_factor: Decimal) -> dict:
        """IV-12J1: what a certificate's own page says on ``day``, in the bank's words: its rate and payout schedule,
        interest received (``received``: what the ledger attributes to it) against what its terms expected by now,
        the next payment, days to unlock and to maturity, its value (principal plus interest earned and not yet
        paid, an estimate: IV-12J3) and what cashing it in would bring (``sale_factor`` percent of that value between
        unlock and maturity, all of it once matured, nothing while locked)."""
        terms = certificate.terms
        rates = self.rates(terms.id)
        start, unlock, maturity = (parse_date(terms.start_date), parse_date(terms.lockup_end_date),
                                   parse_date(terms.maturity_date))
        purchase = self.db.one("SELECT date,type FROM transactions WHERE id=?", (terms.purchase_transaction_id,))
        counted_from = parse_date(purchase["date"]) if purchase and purchase["type"] == DocType.OPN.value else start
        held = not certificate.redeemed and certificate.units > ZERO
        payments = [{"date": fmt_date(when), "amount": amount, "kind": kind, "past": when <= day}
                    for when, amount, kind in schedule.events(terms, rates)]
        interest = [p for p in payments if p["kind"] == "INTEREST"]
        expected = sum((p["amount"] for p in interest
                        if p["past"] and counted_from < parse_date(p["date"])), ZERO)
        coming = self.next_payment(certificate, day)
        next_date = coming["date"] if coming else None
        earned = schedule.accrued(terms, min(day, maturity), rates) if held else ZERO
        value = terms.principal + earned if held else ZERO
        if not held or day < unlock:
            cash_in = None
        elif day >= maturity:
            cash_in = value
        else:
            cash_in = (value * sale_factor / Decimal(100)).quantize(Decimal("0.01"))
        return {
            "terms": terms, "held": held, "rate": schedule.rate_on(terms, rates, day), "rates": rates,
            "pays_at_maturity": schedule.pays_at_maturity(terms),
            "payments": payments, "interest_payments": len(interest),
            "expected": expected, "received": received, "earned": earned, "value": value,
            "next_date": next_date,
            "next_amount": coming["amount"] if coming else None,
            "next_days": (parse_date(next_date) - day).days if next_date else None,
            "unlock_days": (unlock - day).days if held and unlock > day else None,
            "can_cash_in": held and fmt_date(day) >= terms.cash_in_from,
            "maturity_days": (maturity - day).days if held and maturity > day else None,
            "sale_factor": sale_factor, "cash_in": cash_in,
            "maturity_amount": sum((p["amount"] for p in payments if p["date"] == terms.maturity_date), ZERO),
        }

    def next_payment(self, certificate, day: date) -> dict | None:
        """The bank's next payment on a held certificate after ``day``: {date, amount} (interest and principal paid the
        same day together), or None once it is redeemed or has nothing left to pay."""
        if certificate.redeemed or certificate.units <= ZERO:
            return None
        ahead = [(when, amount) for when, amount, _ in schedule.events(certificate.terms, self.rates(certificate.terms.id))
                 if when > day]
        if not ahead:
            return None
        first = ahead[0][0]
        return {"date": fmt_date(first), "amount": sum((amount for when, amount in ahead if when == first), ZERO)}

    def open_certificates(self):
        """Every certificate still held (not redeemed), oldest maturity first."""
        return [item for item in self.repo.list_certificates() if not item.redeemed and item.units == Decimal(1)]

    def attention(self, on: date) -> list[dict]:
        """IV-12J4: Needs you rows for a certificate that matured and is not yet recorded as redeemed, and for one
        whose earliest withdrawal date arrived in the last 14 days. Nothing is posted."""
        rows = []
        for item in self.open_certificates():
            terms = item.terms
            maturity, unlock = parse_date(terms.maturity_date), parse_date(terms.lockup_end_date)
            account = self.accounts.get(terms.account_id)
            href = f"/deposits/{terms.account_id}?redeem={terms.id}#certificate-{terms.id}"
            if maturity <= on:
                expected = self.maturity_outlook(item)["expected"] or terms.principal
                rows.append({"label": f"Certificate matured: {terms.name}",
                             "detail": f"Matured {terms.maturity_date} · about {fmt(expected, 0)} {account.currency} "
                                       "expected · record what the bank paid.",
                             "href": href, "action": "Record what the bank paid", "priority": 1,
                             "glance": {"name": terms.name, "verb": "Record", "amount": expected,
                                        "when": "matured {sa}", "n": None, "sa": terms.maturity_date}})
            elif unlock != parse_date(terms.start_date) and unlock <= on <= unlock + timedelta(days=14):
                rows.append({"label": f"Certificate can now be withdrawn: {terms.name}",
                             "detail": f"Earliest withdrawal {terms.lockup_end_date} · matures {terms.maturity_date}.",
                             "href": href, "action": "Open", "priority": 2,
                             "glance": {"name": terms.name, "verb": "Open", "amount": terms.principal,
                                        "when": "unlocked {sa}", "n": None, "sa": terms.lockup_end_date}})
        return rows

    def certificate_for_asset(self, asset_id: int):
        return self.repo.get_certificate_by_asset(asset_id)

    def legacy_cash_balance(self, account_id: int, as_of=None) -> Decimal:
        self._portfolio(account_id)
        return Decimal(self.repo.owned_balance_e6(account_id, fmt_date(as_of or today()))).scaleb(-6)

    def move_legacy_cash(self, account_id: int, date_value, amount, destination_account_id: int):
        """Move pre-portfolio cash out of a legacy DEPOSIT account into a liquid account."""
        if self.transactions is None:
            raise RuntimeError("Certificate transaction dependencies are not configured.")
        portfolio = self._portfolio(account_id)
        destination = self._typed_account(destination_account_id, {AccountType.BANK, AccountType.CASH},
                                          "destination_account_id")
        if destination.currency != portfolio.currency:
            raise ValidationError("Choose a destination in the CD portfolio's currency.", "destination_account_id")
        day = parse_date(date_value, "date")
        value = check_places(to_decimal(amount, "amount"), 2, "amount")
        if value <= ZERO:
            raise ValidationError("Enter an amount above zero.", "amount")
        if value > self.legacy_cash_balance(account_id, day):
            raise ValidationError("The old deposit account does not have that much cash to move.", "amount")
        return self.transactions.record_transfer(fmt_date(day), account_id, destination.id, value,
                                                 description="Move legacy CD cash to liquid account",
                                                 allow_legacy_deposit_cash=True)

    def purchase(self, account_id: int, name: str, start_date, lockup_end_date, maturity_date,
                 principal, annual_rate, interest_method, payout_frequency,
                 compounding_frequency, destination_account_id: int, funding_account_id: int | None,
                 term_years="", *, _owned=False):
        """Buy one named certificate into a bank's deposit portfolio from chosen liquid cash."""
        owned = _owned
        if self.assets is None or self.transactions is None:
            raise RuntimeError("Certificate purchase dependencies are not configured.")
        portfolio = self._portfolio(account_id)
        if not portfolio.institution.strip():
            raise ValidationError("Set the bank under Institution on this account before adding its CDs.",
                                  "institution")
        name = (name or "").strip()
        if not name:
            raise ValidationError("Enter a name for this certificate.", "name")
        start = entry_date(start_date, "start_date")
        maturity = _maturity_date(start, maturity_date, term_years)
        lockup = parse_date(lockup_end_date or maturity, "lockup_end_date")
        if start > today():
            raise ValidationError("A certificate purchase cannot be in the future.", "start_date")
        if start >= maturity:
            raise ValidationError("Maturity must be after the purchase date.", "maturity_date")
        if not start <= lockup <= maturity:
            raise ValidationError("Earliest withdrawal must be between the purchase and maturity dates.",
                                  "lockup_end_date")
        amount = check_places(to_decimal(principal, "principal"), 2, "principal")
        if amount <= ZERO:
            raise ValidationError("Enter a principal above zero.", "principal")
        to_e6(amount)
        rate = to_decimal(annual_rate, "annual_rate")
        if not ZERO <= rate <= Decimal("100"):
            raise ValidationError("Annual rate must be between 0 and 100 percent.", "annual_rate")
        method = self._method(interest_method)
        payout = self._payout_frequency(payout_frequency)
        compounding = self._compounding_frequency(compounding_frequency)
        if method == InterestMethod.COMPOUND and payout != PayoutFrequency.AT_MATURITY:
            raise ValidationError("Compound interest is paid at maturity only.", "payout_frequency")
        destination = self._typed_account(destination_account_id, {AccountType.BANK, AccountType.CASH},
                                    "destination_account_id")
        if owned:
            if destination.currency != portfolio.currency:
                raise ValidationError("The portfolio and payout account must use the same currency.",
                                      "destination_account_id")
            return self._record_owned(portfolio, name, start, lockup, maturity, amount, rate, method, payout,
                                      compounding, destination)
        funding = self._typed_account(funding_account_id, {AccountType.BANK, AccountType.CASH}, "funding_account_id")
        if funding.currency != portfolio.currency or destination.currency != portfolio.currency:
            raise ValidationError("The portfolio, funding account and payout account must use the same currency.",
                                  "funding_account_id")
        with self.db.transaction():
            available_e6 = self.repo.owned_balance_e6(funding.id, fmt_date(start))
            amount_e6 = to_e6(amount)
            if available_e6 < amount_e6:
                available = Decimal(available_e6).scaleb(-6)
                raise ValidationError(
                    f"{funding.name} had {fmt(available, 2)} {funding.currency} of your cash on "
                    f"{fmt_date(start)}; this purchase needs {fmt(amount, 2)} {funding.currency}.", "principal")
            remaining_e6 = available_e6 - amount_e6
            for movement in self.repo.owned_cash_deltas_after(funding.id, fmt_date(start)):
                remaining_e6 += int(movement["delta_e6"] or 0)
                if remaining_e6 < 0:
                    remaining = Decimal(remaining_e6).scaleb(-6)
                    raise ValidationError(
                        f"After activity dated {movement['date']}, {funding.name} would have "
                        f"{fmt(remaining, 2, True)} {funding.currency}. This CD purchase is dated "
                        f"{fmt_date(start)}; check the already-recorded activity on or after that date.",
                        "principal")
            asset = self.assets.create_certificate_asset(name)
            cash_asset = self.assets.cash_asset(funding.currency)
            lines = [
                PostingLine.cash(funding.id, cash_asset.id, -amount, Effect.INTERNAL,
                                 memo=f"Buy certificate · {name}"),
                PostingLine.units(portfolio.id, asset.id, Decimal(1), amount, Effect.INTERNAL, amount,
                                  memo=f"Certificate purchase · {name}"),
            ]
            txn = self.transactions.post(DocType.BUY, fmt_date(start), lines,
                                         f"Buy CD · {name}", portfolio.institution)
            terms = CertificateTerms(
                id=0, account_id=portfolio.id, asset_id=asset.id, name=name,
                start_date=fmt_date(start), lockup_end_date=fmt_date(lockup), maturity_date=fmt_date(maturity),
                principal=amount, annual_rate=rate, interest_method=method, payout_frequency=payout,
                compounding_frequency=compounding, destination_account_id=destination.id,
                purchase_transaction_id=txn.id,
            )
            certificate_id = self.repo.save_certificate(terms)
        return self.certificate(certificate_id), txn

    def record_owned(self, account_id: int, name: str, start_date, lockup_end_date, maturity_date, principal,
                     annual_rate, interest_method, payout_frequency, compounding_frequency,
                     destination_account_id: int, term_years=""):
        """NF-12I: a certificate bought before tracking began. No cash moves: it posts an opening (``OPN``) unit
        line at the principal on the day tracking starts (``tracking_start``), keeps the true purchase date in the
        terms for the schedule and maturity, and counts as a baseline, never new money."""
        return self.purchase(account_id, name, start_date, lockup_end_date, maturity_date, principal, annual_rate,
                             interest_method, payout_frequency, compounding_frequency, destination_account_id, None,
                             term_years, _owned=True)

    def tracking_start(self, on=None) -> date:
        """The day this profile's records begin: its earliest posted entry, or today when it has none."""
        first = self.db.scalar("SELECT MIN(date) FROM transactions WHERE status='POSTED'")
        current = parse_date(on or today())
        return min(parse_date(first), current) if first else current

    def _record_owned(self, portfolio, name, start: date, lockup: date, maturity: date, amount: Decimal,
                      rate: Decimal, method, payout, compounding, destination):
        if maturity <= today():
            raise ValidationError("This certificate has already matured; record what the bank paid as money in.",
                                  "maturity_date")
        counted_from = max(start, self.tracking_start())
        with self.db.transaction():
            asset = self.assets.create_certificate_asset(name)
            lines = [PostingLine.units(portfolio.id, asset.id, Decimal(1), amount, Effect.OPENING, amount,
                                       memo=f"Certificate already owned · {name}")]
            txn = self.transactions.post(DocType.OPN, fmt_date(counted_from), lines,
                                         f"Certificate already owned · {name}", portfolio.institution)
            terms = CertificateTerms(
                id=0, account_id=portfolio.id, asset_id=asset.id, name=name,
                start_date=fmt_date(start), lockup_end_date=fmt_date(lockup), maturity_date=fmt_date(maturity),
                principal=amount, annual_rate=rate, interest_method=method, payout_frequency=payout,
                compounding_frequency=compounding, destination_account_id=destination.id,
                purchase_transaction_id=txn.id,
            )
            certificate_id = self.repo.save_certificate(terms)
        return self.certificate(certificate_id), txn

    def update_certificate(self, certificate_id: int, *, name: str, lockup_end_date, maturity_date,
                           annual_rate, interest_method, payout_frequency, compounding_frequency,
                           destination_account_id: int, term_years=""):
        certificate = self.certificate(certificate_id)
        terms = certificate.terms
        name = (name or "").strip()
        if not name:
            raise ValidationError("Enter a name for this certificate.", "name")
        lockup = parse_date(lockup_end_date, "lockup_end_date")
        start = parse_date(terms.start_date)
        maturity = _maturity_date(start, maturity_date, term_years)
        if maturity <= start:
            raise ValidationError("Maturity must be after the purchase date.", "maturity_date")
        if not start <= lockup <= maturity:
            raise ValidationError("Earliest withdrawal must be between purchase and maturity.",
                                  "lockup_end_date")
        rate = to_decimal(annual_rate, "annual_rate")
        if not ZERO <= rate <= Decimal("100"):
            raise ValidationError("Annual rate must be between 0 and 100 percent.", "annual_rate")
        method = self._method(interest_method)
        payout = self._payout_frequency(payout_frequency)
        compounding = self._compounding_frequency(compounding_frequency)
        if method == InterestMethod.COMPOUND and payout != PayoutFrequency.AT_MATURITY:
            raise ValidationError("Compound interest is paid at maturity only.", "payout_frequency")
        destination = self._typed_account(destination_account_id, {AccountType.BANK, AccountType.CASH},
                                    "destination_account_id")
        portfolio = self._portfolio(terms.account_id)
        if destination.currency != portfolio.currency:
            raise ValidationError("The payout account must use the CD's currency.", "destination_account_id")
        with self.db.transaction():
            self.repo.set_certificate_terms(
                certificate_id, name=name, lockup_end_date=fmt_date(lockup), maturity_date=fmt_date(maturity),
                annual_rate=rate, interest_method=method, payout_frequency=payout,
                compounding_frequency=compounding, destination_account_id=destination.id,
            )
            self.assets.update_investment(terms.asset_id, name, notes="Certificate of deposit; interest is forecast only.")
        return self.certificate(certificate_id)

    def set_rate_change(self, certificate_id: int, effective_date, annual_rate):
        """IV-12J4: a variable certificate's new rate from a date (after purchase, before maturity): periods starting
        on or after it earn the new rate, earlier ones keep theirs; the purchase rate is not rewritten. Saving the
        same date again replaces that change."""
        terms = self.certificate(certificate_id).terms
        day = parse_date(effective_date, "rate_from")
        if not parse_date(terms.start_date) < day < parse_date(terms.maturity_date):
            raise ValidationError("A new rate starts after the purchase date and before maturity.", "rate_from")
        rate = to_decimal(annual_rate, "annual_rate")
        if not ZERO <= rate <= Decimal("100"):
            raise ValidationError("Annual rate must be between 0 and 100 percent.", "annual_rate")
        with self.db.transaction():
            self.repo.set_rate_change(certificate_id, fmt_date(day), rate)
            # A payout matched before the new rate was typed kept the old rate's amount, and asked for the difference for good.
            for event in self._certificate_events(terms, day, parse_date(terms.maturity_date)):
                if event.kind == "INTEREST" and event.amount > ZERO:
                    self.repo.expect_receipt(certificate_id, event.date, event.amount)

    def redeem(self, certificate_id: int, date_value, proceeds, destination_account_id: int):
        """Record the actual whole-CD redemption amount supplied from the bank statement."""
        if self.transactions is None:
            raise RuntimeError("Certificate redemption dependencies are not configured.")
        certificate = self.certificate(certificate_id)
        terms = certificate.terms
        if certificate.redeemed or certificate.units != Decimal(1):
            raise ValidationError("This certificate is no longer available to redeem.")
        day = parse_date(date_value, "date")
        if day < parse_date(terms.cash_in_from):
            raise ValidationError("The bank's earliest withdrawal date has not arrived.", "date")
        amount = check_places(to_decimal(proceeds, "proceeds"), 2, "proceeds")
        if amount <= ZERO:
            raise ValidationError("Enter the actual amount received from the bank.", "proceeds")
        portfolio = self._portfolio(terms.account_id)
        destination = self._typed_account(destination_account_id, {AccountType.BANK, AccountType.CASH},
                                    "destination_account_id")
        if destination.currency != portfolio.currency:
            raise ValidationError("Choose a destination in the CD's currency.", "destination_account_id")
        cash_asset = self.assets.cash_asset(destination.currency)
        lines = [
            PostingLine.units(portfolio.id, terms.asset_id, Decimal(-1), -amount, Effect.INTERNAL, amount,
                              memo=f"Redeem certificate · {terms.name}"),
            PostingLine.cash(destination.id, cash_asset.id, amount, Effect.INTERNAL,
                             memo=f"Certificate redemption · {terms.name}"),
        ]
        with self.db.transaction():
            txn = self.transactions.post(DocType.SEL, fmt_date(day), lines,
                                         f"Redeem CD · {terms.name}", portfolio.institution)
            self.repo.record_redemption(txn.id, certificate_id, destination.id)
        return txn

    def get(self, account_id: int) -> DepositTerms:
        terms = self.repo.get(account_id)
        if terms is None:
            raise NotFoundError("CD terms were not found.")
        return terms

    def save(self, account_id: int, start_date, maturity_date, principal, annual_rate,
             interest_method, payout_frequency, destination_account_id: int,
             lockup_end_date=None, compounding_frequency="MONTHLY") -> DepositTerms:
        account = self._account(account_id, "DEPOSIT", "deposit account")
        destination = self._account(destination_account_id, None, "destination account")
        if destination.account_type not in {AccountType.BANK, AccountType.CASH}:
            raise ValidationError("Choose an active bank or cash account.", "destination_account_id")
        if destination.id == account.id:
            raise ValidationError("The destination must differ from the CD account.", "destination_account_id")
        if destination.currency != account.currency:
            raise ValidationError("Choose a destination in the same currency as the CD.",
                                  "destination_account_id")

        start = entry_date(start_date, "start_date")
        maturity = _maturity_date(start, maturity_date, None)
        if start >= maturity:
            raise ValidationError("Maturity must be after the start date.", "maturity_date")
        lockup_end = parse_date(lockup_end_date if lockup_end_date is not None else maturity,
                                "lockup_end_date")
        if not start <= lockup_end <= maturity:
            raise ValidationError("Lockup end must be on or after start and on or before maturity.",
                                  "lockup_end_date")
        amount = to_decimal(principal, "principal")
        if amount <= ZERO:
            raise ValidationError("Enter a principal above zero.", "principal")
        to_e6(amount)
        rate = to_decimal(annual_rate, "annual_rate")
        if not ZERO <= rate <= Decimal("100"):
            raise ValidationError("Annual rate must be between 0 and 100 percent.", "annual_rate")
        try:
            method = InterestMethod(interest_method)
        except (ValueError, TypeError):
            raise ValidationError("Choose SIMPLE or COMPOUND interest.", "interest_method") from None
        try:
            frequency = PayoutFrequency(payout_frequency)
        except (ValueError, TypeError):
            raise ValidationError("Choose a supported payout frequency.", "payout_frequency") from None
        if method == InterestMethod.COMPOUND and frequency != PayoutFrequency.AT_MATURITY:
            raise ValidationError("Compound interest must be paid at maturity.", "payout_frequency")
        try:
            compounding = CompoundingFrequency(compounding_frequency or "MONTHLY")
        except (ValueError, TypeError):
            raise ValidationError("Choose a monthly, quarterly, or yearly compounding frequency.",
                                  "compounding_frequency") from None

        current_owned = Decimal(self.repo.owned_balance_e6(account_id, fmt_date(today()))).scaleb(-6)
        if amount > current_owned:
            raise ValidationError("Principal cannot exceed what this certificate holds now.", "principal")
        terms = DepositTerms(account_id, fmt_date(start), fmt_date(lockup_end), fmt_date(maturity),
                             amount, rate, method, frequency, compounding, destination.id)
        with self.db.transaction():
            self.repo.save(terms)
        return terms

    def delete(self, account_id: int) -> None:
        with self.db.transaction():
            self.repo.delete(account_id)

    def future_events(self, as_of, end) -> list[DepositEvent]:
        day, horizon = parse_date(as_of, "as_of"), parse_date(end, "end")
        if horizon <= day:
            return []
        events: list[DepositEvent] = []
        for account in self.accounts.list(active_only=True):
            if account.account_type != AccountType.DEPOSIT:
                continue
            terms = self.repo.get(account.id)
            if terms is None:
                continue
            # The terms are only a cash-flow projection while their principal remains
            # represented by owned ledger cash on the as-of date.
            funded_e6 = self.repo.owned_balance_e6(account.id, fmt_date(day))
            if funded_e6 < to_e6(terms.principal):
                continue
            events.extend(self._events(terms, day, horizon))
        for item in self.open_certificates():
            events.extend(self._certificate_events(item.terms, day, horizon))
        if self.gameya is not None:
            events.extend(self.gameya.future_events(day, horizon))
        return sorted(events, key=lambda event: (event.date, event.deposit_account_id, event.kind))

    def _certificate_events(self, terms: CertificateTerms, day: date, horizon: date) -> list[DepositEvent]:
        """The bank's payments after ``day`` up to ``horizon``, from lightning/core/certificate_schedule.py."""
        if min(date.fromisoformat(terms.maturity_date), horizon) <= day:
            return []
        return [DepositEvent(fmt_date(when), terms.destination_account_id, amount, kind, terms.account_id, terms.id)
                for when, amount, kind in schedule.events(terms, self.rates(terms.id))
                if day < when <= horizon and amount > ZERO]

    def rates(self, certificate_id: int) -> list[tuple[date, Decimal]]:
        """IV-12J4: dated rate changes of a variable certificate, oldest first (none for a fixed one)."""
        return [(parse_date(when), rate) for when, rate in self.repo.rate_changes(certificate_id)]

    def _portfolio(self, account_id: int):
        return self._typed_account(account_id, {AccountType.DEPOSIT}, "account_id")

    def _typed_account(self, account_id: int, allowed: set[AccountType], field: str):
        try:
            account = self.accounts.require_usable(int(account_id), field)
        except (NotFoundError, ValueError, TypeError):
            raise ValidationError("Choose an active account.", field) from None
        if account.account_type not in allowed:
            raise ValidationError("Choose an account of the required type.", field)
        return account

    @staticmethod
    def _method(value) -> InterestMethod:
        try:
            return InterestMethod(value)
        except (ValueError, TypeError):
            raise ValidationError("Choose simple or compound interest.", "interest_method") from None

    @staticmethod
    def _payout_frequency(value) -> PayoutFrequency:
        try:
            return PayoutFrequency(value)
        except (ValueError, TypeError):
            raise ValidationError("Choose a supported payout frequency.", "payout_frequency") from None

    @staticmethod
    def _compounding_frequency(value) -> CompoundingFrequency:
        try:
            return CompoundingFrequency(value or "MONTHLY")
        except (ValueError, TypeError):
            raise ValidationError("Choose monthly, quarterly or yearly compounding.",
                                  "compounding_frequency") from None

    def _events(self, terms: DepositTerms, day: date, horizon: date) -> list[DepositEvent]:
        start = date.fromisoformat(terms.start_date)
        maturity = date.fromisoformat(terms.maturity_date)
        end = min(maturity, horizon)
        if end <= day:
            return []
        principal = terms.principal
        rate = terms.annual_rate / Decimal("100")
        found: list[DepositEvent] = []

        def emit(when: date, amount: Decimal, kind: str) -> None:
            if day < when <= horizon and amount > ZERO:
                found.append(DepositEvent(fmt_date(when), terms.destination_account_id,
                                          amount.quantize(_MICRO, rounding=ROUND_HALF_UP),
                                          kind, terms.account_id))

        if terms.interest_method == InterestMethod.COMPOUND:
            accrued = ZERO
            previous = start
            # Capitalize each selected interval at its anniversary; accrue a final
            # stub to maturity, then round once for the single maturity event.
            index = 1
            months = _COMPOUND_MONTHS[terms.compounding_frequency]
            while True:
                period_end = min(_add_months(start, index * months), maturity)
                accrued += (principal + accrued) * rate * Decimal((period_end - previous).days) / Decimal(365)
                previous = period_end
                if period_end == maturity:
                    break
                index += 1
            emit(maturity, principal + accrued, "MATURITY")
            return found

        previous = start
        if terms.payout_frequency == PayoutFrequency.AT_MATURITY:
            interest = principal * rate * Decimal((maturity - start).days) / Decimal(365)
            emit(maturity, interest, "INTEREST")
        else:
            step = _MONTHS[terms.payout_frequency]
            index = 1
            while True:
                period_end = min(_add_months(start, index * step), maturity)
                interest = principal * rate * Decimal((period_end - previous).days) / Decimal(365)
                emit(period_end, interest, "INTEREST")
                previous = period_end
                if period_end == maturity:
                    break
                index += 1
        emit(maturity, principal, "PRINCIPAL")
        return found

    def _account(self, account_id: int, expected_type: str | None, field: str):
        try:
            account = self.accounts.get(account_id)
        except NotFoundError:
            raise ValidationError("Choose an existing account.", field) from None
        if not account.active:
            raise ValidationError("Choose an active account.", field)
        if expected_type and account.account_type.value != expected_type:
            raise ValidationError("Choose a DEPOSIT account.", field)
        return account


_add_months = schedule.add_months  # lightning/deposits/gameya.py reads it from here
LONGEST_TERM_YEARS = 100


def _maturity_date(start: date, maturity_date, term_years) -> date:
    """Use an explicitly selected date, or calculate one from a term in quarter-years."""
    if str(maturity_date or "").strip():
        maturity = entry_date(maturity_date, "maturity_date")
        if maturity > _add_months(start, LONGEST_TERM_YEARS * 12):  # the interest schedule is worked out to the end
            raise ValidationError("That term is outside the supported date range.", "maturity_date")
        return maturity
    if not str(term_years or "").strip():
        raise ValidationError("Choose a maturity date or enter a term in years.", "maturity_date")
    years = to_decimal(term_years, "term_years")
    months = years * 12
    if years < Decimal("0.25") or years > LONGEST_TERM_YEARS or months != months.to_integral_value():
        raise ValidationError("Enter a term from 0.25 to 100 years in three-month increments.",
                              "term_years")
    try:
        return _add_months(start, int(months))
    except ValueError:
        raise ValidationError("That term is outside the supported date range.", "term_years") from None
