"""Public API of the transactions module: record, edit, void, find.

Every write goes through ``validate_posting`` (core/ledger.py) before it is saved.
Edits happen in place — the ref never changes — and the audit log keeps before/after.
Search reads transactions, accounts and categories directly, so nothing derived is stored.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import timedelta
from decimal import Decimal

from lightning.accounts.domain import Account, AccountType
from lightning.accounts.institutions import READY_FIRST
from lightning.accounts.service import AccountService
from lightning.assets.service import AssetService
from lightning.categories.domain import Direction, Movement
from lightning.categories.service import CategoryService
from lightning.counterparties import CounterpartyService, normalize
from lightning.core.dates import entry_date, fmt_date, parse_date, today
from lightning.core.errors import LightningError, NotFoundError, ValidationError
from lightning.core.ledger import Effect, PostingLine, split_line_e6, validate_posting
from lightning.core.money import ONE, ZERO, check_places, fmt, from_e6, to_decimal, to_e6
from lightning.core.refs import DOC_LABELS, DocType, format_ref, ref_prefix
from lightning.database.audit import AuditLog
from lightning.database.checked_rows import keeping_checked_money
from lightning.database.connection import Database
from lightning.database.seed import ready_payees
from lightning.fx import MISSING_DAYS, rate_for

from . import conversion, known_balance, search, share_splits, submissions
from .balances import BalanceChecks
from .domain import Transaction, TxnFilter, TxnSource, TxnStatus, TxnSummary
from .repository import TransactionRepository

EDITABLE_TYPES = {DocType.IN, DocType.OUT, DocType.TRF}


class TransactionService:
    def __init__(
        self,
        db: Database,
        accounts: AccountService,
        assets: AssetService,
        categories: CategoryService,
        audit: AuditLog,
        base_currency: str,
    ):
        self.db = db
        self.repo = TransactionRepository(db)
        self.accounts = accounts
        self.assets = assets
        self.categories = categories
        self.counterparties = CounterpartyService(db)
        self.audit = audit
        self._submissions = submissions.SubmissionStore(db, self.repo, audit)
        self.base_currency = base_currency
        self._balances = BalanceChecks(db, accounts, assets)

    def merge_preview(self, keep_id: int, drop_id: int):
        """Describe a duplicate merge; the confirmation fingerprint must be submitted to merge."""
        from .merge import MergeService
        return MergeService(self).preview(keep_id, drop_id)

    def merge(self, keep_id: int, drop_id: int, fingerprint: str):
        """Merge a selected duplicate pair after a fresh preview was confirmed."""
        from .merge import MergeService
        return MergeService(self).merge(keep_id, drop_id, fingerprint)

    def record_instead(self, payment_id: int, post):
        """Record an investment in place of a payment already in the ledger; ``post`` records it (BT-12BE)."""
        from .merge import MergeService
        return MergeService(self).record_instead(payment_id, post)

    # ======================================================================
    # Recording
    # ======================================================================
    def record_inflow(self, date: str, account_id: int, amount, category_id: int, description: str = "",
                      counterparty: str = "", notes: str = "", source: TxnSource = TxnSource.MANUAL,
                      allow_system_category: bool = False, owner_id: int | None = None,
                      allow_archived_category: bool = False) -> Transaction:
        """Money in: salary, interest, a gift. Money back in an expense category is a refund.
        ``allow_archived_category``: a bill, loan or balance check set up before its category was archived."""
        category = self.categories.get(category_id) if category_id is not None else None
        if category is not None and category.movement == Movement.OUTFLOW and not category.is_system:
            # The register and import already record it this way; the account form now does too.
            return self.record_refund(date, account_id, amount, category_id, description=description,
                                      counterparty=counterparty, notes=notes, source=source, owner_id=owner_id)
        day, lines = self._money_lines(Movement.INFLOW, date, account_id, amount, category_id, allow_system_category,
                                       allow_archived_category)
        lines = [replace(line, owner_id=owner_id) for line in lines]
        return self._create(DocType.IN, day, lines, description, counterparty, notes, source)

    def record_outflow(self, date: str, account_id: int, amount, category_id: int, description: str = "",
                       counterparty: str = "", notes: str = "", source: TxnSource = TxnSource.MANUAL,
                       allow_system_category: bool = False, owner_id: int | None = None,
                       allow_archived_category: bool = False) -> Transaction:
        """Money out: groceries, fees, tax. On a credit card this increases what you owe.
        ``allow_archived_category``: as in record_inflow."""
        day, lines = self._money_lines(Movement.OUTFLOW, date, account_id, amount, category_id, allow_system_category,
                                       allow_archived_category)
        lines = [replace(line, owner_id=owner_id) for line in lines]
        return self._create(DocType.OUT, day, lines, description, counterparty, notes, source)

    def record_refund(self, date: str, account_id: int, amount, category_id: int, description: str = "",
                      counterparty: str = "", notes: str = "", source: TxnSource = TxnSource.MANUAL,
                      owner_id: int | None = None, allow_archived_category: bool = False) -> Transaction:
        """Money returned for a purchase; record it against the original expense category.
        ``allow_archived_category``: the refund names a purchase whose category was archived since."""
        account = self.accounts.require_usable(account_id)
        self._refuse_physical_asset(account)
        day = self._check_date(date)
        asset = self.assets.cash_asset(account.currency)
        value = self._positive_amount(amount, asset.quantity_decimals)
        category_obj = self.categories.get(category_id)
        category = self.categories.require(category_id, Movement.OUTFLOW, allow_system=category_obj.is_system,
                                           allow_inactive=allow_archived_category)
        if category.movement != Movement.OUTFLOW:
            raise ValidationError("Choose an expense category for a refund.", "category")
        if category.code == "EXP.SYSTEM.CUSTODY":
            raise ValidationError("Money held for others cannot be recorded as an expense refund.", "category")
        line = PostingLine.cash(account.id, asset.id, value, Effect.OUTFLOW, category.id,
                                memo="Refund", fx_rate=self._fx(account, day), owner_id=owner_id)
        return self._create(DocType.IN, day, [line], description or "Refund", counterparty, notes, source)

    def record_transfer(self, date: str, from_account_id: int, to_account_id: int, amount,
                        description: str = "", notes: str = "",
                        source: TxnSource = TxnSource.MANUAL, owner_id: int | None = None,
                        allow_legacy_deposit_cash: bool = False, into_property: bool = False) -> Transaction:
        """Money moving between your own accounts. Never income, expense or revaluation. ``into_property``: an
        instalment into a property (an Other account) bought by instalments, PropertyService only (NF-12M3)."""
        source_account = self.accounts.get(from_account_id)
        destination_account = self.accounts.get(to_account_id)
        if (destination_account.account_type == AccountType.DEPOSIT or
                (source_account.account_type == AccountType.DEPOSIT and not allow_legacy_deposit_cash)):
            raise ValidationError("CD portfolios cannot receive cash. Use the CD purchase action.")
        if allow_legacy_deposit_cash and source_account.account_type != AccountType.DEPOSIT:
            raise ValidationError("Legacy cash can only be moved out of a previous deposit account.")
        day, lines = self._transfer_lines(date, from_account_id, to_account_id, amount,
                                          allow_legacy_deposit_cash, into_property)
        lines = [replace(line, owner_id=owner_id) for line in lines]
        return self._create(DocType.TRF, day, lines, description, "", notes, source)

    def record_split(self, date: str, account_id: int, total, category_id: int,
                     shares: list[tuple[int, object, str]], description: str = "", counterparty: str = "",
                     notes: str = "", source: TxnSource = TxnSource.MANUAL) -> Transaction:
        """A cost paid in full and split with others (NF-12G3): one document. The account pays ``total``; only
        your share (``total`` less the shares) is spending in ``category_id``; each share moves to the person's Owed
        to you account (``shares``: receivable account id, amount, memo). PeopleMoneyService.split calls it."""
        day, lines = self._split_lines(date, account_id, total, category_id, shares)
        return self._create(DocType.OUT, day, lines, description, counterparty, notes, source)

    def update_split(self, txn_id: int, date: str, account_id: int, total, category_id: int,
                     shares: list[tuple[int, object, str]], description: str = "", counterparty: str = "",
                     notes: str = "") -> Transaction:
        """Replace every line of a split together; the ref never changes."""
        current = self._editable(txn_id, {DocType.OUT})
        if not self.is_people_split(current):
            raise ValidationError("This expense is not split with others.")
        unchanged = any(line.category_id == category_id for line in current.lines)
        day, lines = self._split_lines(date, account_id, total, category_id, shares, allow_inactive_category=unchanged)
        return self._update(current, day, lines, description, counterparty, notes)

    def is_people_split(self, t: Transaction) -> bool:
        """A money-out document that also moves shares to people's Owed to you accounts (NF-12G3)."""
        return t.type == DocType.OUT and any(
            self.accounts.get(line.account_id).account_type == AccountType.RECEIVABLE for line in t.lines)

    def _split_lines(self, date, account_id, total, category_id, shares, allow_inactive_category=False):
        account = self.accounts.require_usable(account_id, "account_id")
        if account.account_type not in (AccountType.BANK, AccountType.CASH):
            raise ValidationError("Choose a bank or cash account.", "account_id")
        day = self._check_date(date)
        asset = self.assets.cash_asset(account.currency)
        value = self._positive_amount(total, asset.quantity_decimals)
        category = self.categories.require(category_id, Movement.OUTFLOW, allow_inactive=allow_inactive_category)
        if category.movement != Movement.OUTFLOW or category.code == "EXP.SYSTEM.CUSTODY":
            raise ValidationError("Choose a spending category for your share.", "category_id")
        if not shares:
            raise ValidationError("Add at least one person and their share.", "shares")
        fx_rate = self._fx(account, day)
        moved, seen, others = ZERO, set(), []
        for receivable_id, raw, memo in shares:
            receivable = self.accounts.require_usable(receivable_id, "shares")
            if receivable.account_type != AccountType.RECEIVABLE or receivable.currency != account.currency:
                raise ValidationError(f"Split in {receivable.currency}, the currency of each person's account.",
                                      "shares")
            if receivable.id in seen:
                raise ValidationError("Name each person once.", "shares")
            seen.add(receivable.id)
            share = check_places(to_decimal(raw, "shares"), asset.quantity_decimals, "shares")
            if share <= ZERO:
                raise ValidationError("Each person's share must be above zero.", "shares")
            moved += share
            others += [PostingLine.cash(account.id, asset.id, -share, Effect.INTERNAL, fx_rate=fx_rate, memo=memo),
                       PostingLine.cash(receivable.id, asset.id, share, Effect.INTERNAL,
                                        fx_rate=self._fx(receivable, day), memo=memo)]
        if moved >= value:
            raise ValidationError(f"The others' shares ({fmt(moved)}) must add up to less than the total "
                                  f"({fmt(value)}); your share is what is left.", "shares")
        lines = [PostingLine.cash(account.id, asset.id, -(value - moved), Effect.OUTFLOW, category.id,
                                  fx_rate=fx_rate, memo="Your share"), *others]
        validate_posting(lines)
        return day, lines

    def change_cash_ownership(self, date: str, account_id: int, amount, from_owner_id: int | None,
                              to_owner_id: int | None, notes: str = "", txn_id: int | None = None) -> Transaction:
        """Reassign cash ownership inside one account without changing its gross balance."""
        return self._ownership_posting(date, account_id, amount, from_owner_id, to_owner_id,
                                       notes=notes, txn_id=txn_id)

    def record_expense_paid_by_person(self, date: str, account_id: int, amount, owner_id: int,
                                      category_id: int, notes: str = "",
                                      txn_id: int | None = None) -> Transaction:
        """Record an expense paid externally and credit the same value to that person's custody."""
        person = self._active_owner(owner_id)
        account = self.accounts.require_usable(account_id)
        if account.account_type not in {AccountType.CASH, AccountType.BANK, AccountType.BROKERAGE}:
            raise ValidationError("Choose a cash, bank, or brokerage account.", "account_id")
        day = self._check_date(date)
        cash = self.assets.cash_asset(account.currency)
        value = self._positive_amount(amount, cash.quantity_decimals)
        category = self.categories.require(category_id, Movement.OUTFLOW, allow_inactive=txn_id is not None
                                           and self._already_in(self.get(txn_id), category_id))
        if category.code == "EXP.SYSTEM.CUSTODY":
            raise ValidationError(f"Choose the expense category {person['name']} paid for.", "category")
        custody = self.categories.get_by_code("EXP.SYSTEM.CUSTODY")
        lines = [
            PostingLine.cash(account.id, cash.id, -value, Effect.OUTFLOW, category.id,
                             memo="Paid externally", fx_rate=self._fx(account, day)),
            PostingLine.cash(account.id, cash.id, value, Effect.INFLOW, custody.id,
                             memo=f"Held for {person['name']}", fx_rate=self._fx(account, day), owner_id=person["id"]),
        ]
        return self._save_ownership_document(day, account, lines, value,
                                             f"Ownership: expense paid by {person['name']}",
                                             person["name"], notes, txn_id)

    def _ownership_posting(self, date, account_id, amount, from_owner_id, to_owner_id,
                           notes="", txn_id=None):
        if from_owner_id == to_owner_id:
            raise ValidationError("Choose two different owners.", "to_owner_id")
        if from_owner_id is not None and to_owner_id is not None:
            raise ValidationError("A change must move between your money and one other person.", "to_owner_id")
        from_owner = self._active_owner(from_owner_id) if from_owner_id is not None else None
        to_owner = self._active_owner(to_owner_id) if to_owner_id is not None else None
        account = self.accounts.require_usable(account_id)
        if account.account_type not in {AccountType.CASH, AccountType.BANK, AccountType.BROKERAGE}:
            raise ValidationError("Choose a cash, bank, or brokerage account.", "account_id")
        day = self._check_date(date)
        cash = self.assets.cash_asset(account.currency)
        value = self._positive_amount(amount, cash.quantity_decimals)
        lines = [
            PostingLine.cash(account.id, cash.id, -value, Effect.INTERNAL, fx_rate=self._fx(account, day),
                             memo=f"Ownership from {from_owner['name'] if from_owner else 'you'}",
                             owner_id=from_owner["id"] if from_owner else None),
            PostingLine.cash(account.id, cash.id, value, Effect.INTERNAL, fx_rate=self._fx(account, day),
                             memo=f"Ownership to {to_owner['name'] if to_owner else 'you'}",
                             owner_id=to_owner["id"] if to_owner else None),
        ]
        description = (f"Ownership: {from_owner['name'] if from_owner else 'You'} → "
                       f"{to_owner['name'] if to_owner else 'You'}")
        return self._save_ownership_document(day, account, lines, value, description, "", notes, txn_id)

    def _save_ownership_document(self, day, account, lines, amount, description, counterparty,
                                 notes, txn_id=None):
        validate_posting(lines)
        for line in lines:
            self.accounts.require_usable(line.account_id)
        if txn_id is None:
            return self._create(DocType.ADJ, day, lines, description, counterparty, notes,
                                TxnSource.MANUAL, validate_all_cash=True)
        current = self.get(txn_id)
        if current.type != DocType.ADJ or not current.description.startswith("Ownership:") or current.is_void:
            raise ValidationError("This is not an active ownership entry.")
        return self._update(current, day, lines, description, counterparty, notes, validate_all_cash=True)

    def _active_owner(self, owner_id):
        if owner_id is None:
            return None
        person = self.db.one("SELECT id,name,active FROM counterparties WHERE id=?", (owner_id,))
        if not person or not person["active"]:
            raise ValidationError("Choose an active saved person.", "owner_id")
        return dict(person)

    def record_in_account(self, account_id: int, date: str, amount: object, category_id: int | None = None,
                          other_account_id: int | None = None, counterparty: str = "", notes: str = "",
                          description: str = "", owner_id: int | None = None) -> Transaction:
        """One register row -> the right transaction.

        ``amount`` is signed from this account's point of view: positive = money in, negative = money out.
        Give a category (money in / money out) — or another of your accounts, which makes it a transfer.
        Counterparty is the person or business; choosing an owned account makes a transfer.
        """
        if self.accounts.get(account_id).account_type.value == "DEPOSIT":
            raise ValidationError("CD portfolios cannot hold cash. Use the CD purchase or redemption action.")
        kind, value, category_id = self._register_kind(amount, category_id, other_account_id)
        if kind == DocType.TRF:
            src, dst = (account_id, other_account_id) if value < 0 else (other_account_id, account_id)
            return self.record_transfer(date, src, dst, abs(value), description=description, notes=notes,
                                        owner_id=owner_id)
        if kind == DocType.OUT:
            return self.record_outflow(date, account_id, -value, category_id, description=description,
                                       counterparty=counterparty, notes=notes, owner_id=owner_id)
        if self.categories.get(category_id).movement == Movement.OUTFLOW:
            return self.record_refund(date, account_id, value, category_id, description=description,
                                      counterparty=counterparty, notes=notes, owner_id=owner_id)
        return self.record_inflow(date, account_id, value, category_id, description=description,
                                  counterparty=counterparty, notes=notes, owner_id=owner_id)

    def update_in_account(self, txn_id: int, account_id: int, date: str, amount: object,
                          category_id: int | None = None, other_account_id: int | None = None,
                          counterparty: str = "", notes: str = "", owner_id: int | None = None) -> Transaction:
        """Edit a register row in place, seen from ``account_id`` (the register it was edited in).

        If the kind changes (e.g. a transfer becomes money out) the old one is voided and a new one recorded,
        because a ref's prefix (TRF/OUT/IN) must always tell the truth.
        """
        current = self.get(txn_id)
        if current.is_void:
            raise ValidationError("Restore this transaction before editing it.")
        if current.type == DocType.OPN:
            raise ValidationError("Change an opening balance from the account's edit page.")
        if current.type not in EDITABLE_TYPES:
            raise ValidationError(f"{current.type_label} transactions are edited from Investments.")
        cash_lines = [line for line in current.lines if self.assets.get_asset(line.asset_id).is_cash]
        if self.is_people_split(current):
            paid = sum((line.quantity for line in cash_lines if line.account_id == account_id), ZERO)
            if to_decimal(amount, "amount") != paid or category_id not in {None, *(l.category_id for l in cash_lines)}:
                raise ValidationError("This cost is split with others; change its amounts from the split itself. "
                                      "This edit only changes its notes or date.")
            return self.update_metadata(current.id, date, counterparty, notes)
        if current.type == DocType.OUT and len(cash_lines) > 1 and category_id is None:
            total = sum((line.quantity for line in cash_lines), ZERO)
            if account_id != cash_lines[0].account_id or to_decimal(amount, "amount") != total:
                raise ValidationError("Change split amounts on the transaction details page; this edit only changes its notes or date.")
            return self.update_metadata(current.id, date, counterparty, notes)
        kind, value, category_id = self._register_kind(amount, category_id, other_account_id)
        if kind != current.type and category_id is not None:
            category = self.categories.get(category_id)
            movement = Movement.INFLOW if kind == DocType.IN else Movement.OUTFLOW
            if category.is_system and category.movement != movement:
                raise ValidationError("This category can't switch between money in and money out. Choose another one.", "category")
        with self.db.transaction():
            if kind != current.type:
                self.void(current.id, f"Replaced when edited ({current.type_label} → {DOC_LABELS[kind]})")
                return self.record_in_account(account_id, date, value, category_id, other_account_id,
                                              counterparty, notes, current.description, owner_id)
            if kind == DocType.TRF:
                src, dst = (account_id, other_account_id) if value < 0 else (other_account_id, account_id)
                return self.update_transfer(current.id, date, src, dst, abs(value), current.description, notes,
                                            owner_id=owner_id)
            if kind == DocType.IN and self.categories.get(category_id).movement == Movement.OUTFLOW:
                return self.update_refund(current.id, date, account_id, abs(value), category_id,
                                          current.description, counterparty, notes, owner_id=owner_id)
            return self.update_money(current.id, date, account_id, abs(value), category_id,
                                     current.description, counterparty, notes, owner_id=owner_id)

    def set_transaction_owner(self, txn_id: int, owner_id: int | None) -> Transaction:
        """Assign the transaction's selected owner to each of its ledger lines."""
        txn = self.get(txn_id)
        proposed = [replace(line, owner_id=owner_id) for line in txn.lines]
        with self.db.transaction():
            self._refuse_linked_loan_edit(txn, txn.date, proposed)
            self._validate_owner_balances(proposed, txn.date, exclude_txn_id=txn_id,
                                         force_brokerage_cash=txn.type == DocType.BUY,
                                         extra_keys=self._affected_owner_keys(txn.lines + proposed,
                                             force_brokerage_cash=txn.type == DocType.BUY))
            with keeping_checked_money(self.db, txn_id):
                self.db.execute("UPDATE ledger_entries SET owner_id=? WHERE transaction_id=?", (owner_id, txn_id))
            updated = self.get(txn_id)
            self.audit.record("transaction", txn_id, "edit", f"Changed owner on {txn.ref}",
                              before=self._snapshot(txn), after=self._snapshot(updated))
        return self.get(txn_id)

    def mark_line_owner(self, txn_id: int, account_id: int, asset_id: int, quantity_e6: int,
                        owner_id: int) -> bool:
        """Mark ``quantity_e6`` (signed micro-units) of the transaction's first unowned line on this account and asset,
        with the same sign, as held for ``owner_id``. A part splits the line in two (2G3); returns False when no
        such line is left. Validated and audited like any other edit."""
        current = self.get(txn_id)
        if current.is_void:
            raise ValidationError("Restore this transaction before editing it.")
        index = next((i for i, line in enumerate(current.lines)
                      if line.account_id == account_id and line.asset_id == asset_id and line.owner_id is None
                      and to_e6(line.quantity) * quantity_e6 > 0), None)
        if index is None:
            return False
        cleared = {row["id"]: row["cleared"] for row in self.db.all(
            "SELECT id,cleared FROM ledger_entries WHERE transaction_id=?", (txn_id,))}
        lines = [PostingLine(account_id=ln.account_id, asset_id=ln.asset_id, quantity=ln.quantity, effect=ln.effect,
                             unit_price=ln.unit_price, fx_rate=ln.fx_rate, category_id=ln.category_id, memo=ln.memo,
                             amount=ln.amount, amount_base=ln.amount_base, owner_id=ln.owner_id,
                             is_cash=self.assets.get_asset(ln.asset_id).is_cash) for ln in current.lines]
        flags = [cleared.get(ln.id, 0) for ln in current.lines]
        line = lines[index]
        total = abs(to_e6(line.quantity))
        take = min(abs(quantity_e6), total)
        if take == total:
            lines[index] = replace(line, owner_id=owner_id)
        else:
            # Both parts keep whole cents and their own base amount (core/ledger.split_line_e6, 2G).
            owned_amount, owned_base, rest_amount, rest_base = split_line_e6(
                to_e6(line.amount), to_e6(line.fx_rate), take, total)
            if line.effect == Effect.INTERNAL and owned_base + rest_base != to_e6(line.amount_base):
                raise ValidationError("At this exchange rate that part leaves the transfer a cent out in "
                                      "your currency; mark a slightly different amount.", "amount")
            sign = -1 if line.quantity < ZERO else 1
            lines[index] = replace(line, quantity=from_e6(sign * (total - take)), amount=from_e6(rest_amount),
                                   amount_base=from_e6(rest_base))
            lines.append(replace(line, quantity=from_e6(sign * take), amount=from_e6(owned_amount),
                                 amount_base=from_e6(owned_base), owner_id=owner_id))
            flags.append(flags[index])
        validate_posting(lines)
        day = parse_date(current.date)
        self._refuse_linked_loan_edit(current, current.date, lines)
        # Both owners of the account and asset are checked: the person's part and what is left as yours.
        self._validate_owner_balances(lines, day, exclude_txn_id=txn_id,
                                      force_brokerage_cash=current.type == DocType.BUY,
                                      extra_keys={(account_id, asset_id, owner_id), (account_id, asset_id, None)})
        with self.db.transaction():
            self._refuse_linked_loan_edit(current, current.date, lines)
            with keeping_checked_money(self.db, txn_id):
                self.repo.replace_lines(txn_id, current.date, lines)
                for line_no, flag in enumerate(flags, start=1):
                    if flag:
                        self.db.execute("UPDATE ledger_entries SET cleared=? WHERE transaction_id=? AND line_no=?",
                                        (flag, txn_id, line_no))
            self.audit.record("transaction", txn_id, "edit", f"Changed owner on {current.ref}",
                              before=self._snapshot(current), after=self._snapshot(self.get(txn_id)))
        return True

    def update_refund(self, txn_id: int, date: str, account_id: int, amount, category_id: int,
                      description: str = "", counterparty: str = "", notes: str = "",
                      owner_id: int | None = None) -> Transaction:
        current = self._editable(txn_id, {DocType.IN})
        account = self.accounts.require_usable(account_id)
        self._refuse_physical_asset(account)
        day = self._check_date(date)
        asset = self.assets.cash_asset(account.currency)
        value = self._positive_amount(amount, asset.quantity_decimals)
        category_obj = self.categories.get(category_id)
        category = self.categories.require(category_id, Movement.OUTFLOW, allow_system=category_obj.is_system,
                                           allow_inactive=self._already_in(current, category_id))
        if category.movement != Movement.OUTFLOW:
            raise ValidationError("Choose an expense category for a refund.", "category")
        if category.code == "EXP.SYSTEM.CUSTODY":
            raise ValidationError("Money held for others cannot be recorded as an expense refund.", "category")
        line = PostingLine.cash(account.id, asset.id, value, Effect.OUTFLOW, category.id,
                                memo="Refund", fx_rate=self._fx(account, day), owner_id=owner_id)
        return self._update(current, day, [line], description or "Refund", counterparty, notes)

    def _register_kind(self, amount: object, category_id: int | None, other_account_id: int | None):
        value = to_decimal(amount, "amount")
        if value == ZERO:
            raise ValidationError("Enter an amount: negative for money out (-450), positive for money in.", "amount")
        if other_account_id is not None:
            return DocType.TRF, value, None
        if category_id is None:
            raise ValidationError("Choose a category — or pick one of your accounts for a transfer.",
                                  "category")
        category = self.categories.get(category_id)
        return (DocType.OUT if value < 0 else DocType.IN), value, category.id

    def tag_transaction_ids(self, tag: str) -> set[int]:
        """Posted transactions whose notes carry the tag (#eid matches #Eid, never #eid2026)."""
        return search.tag_transaction_ids(self.repo, tag)

    def tags(self) -> list[tuple[str, int]]:
        """Every tag in use, with how many posted transactions carry it, most used first."""
        return search.tags(self.repo)

    def search_ids(self, text: str, *, category_labels: dict[int, str] | None = None) -> set[int]:
        """Transaction ids matching a search (posted ones)."""
        return search.search_ids(self.repo, text, category_labels=category_labels)

    def newest_search_ids(self, text: str, limit: int) -> tuple[list[int], int]:
        """A bounded page of matching IDs, with the full count for the search page's See all link."""
        return self.repo.newest_search_ids(text, limit)

    # A counterparty's usual category is a habit, not one odd filing (as in Actual Budget): the same
    # category in at least 3 of its last 5 transactions, or in every one while it has 2 to 4. Only the
    # 180 days before its newest transaction count, so an old habit fades.
    USUAL_WINDOW = 5
    USUAL_MIN = 3
    USUAL_DAYS = 180

    def usual_categories(self) -> dict[str, dict]:
        """The category each counterparty is usually filed under, when it has one: picked in at least
        3 of its last 5 transactions in the 180 days before its newest, or in all of them while it has
        2 to 4. {name: {category_id, count, total}}."""
        return search.usual_categories(
            self.repo, window=self.USUAL_WINDOW, minimum=self.USUAL_MIN, days=self.USUAL_DAYS)

    def offered_categories(self) -> dict[str, dict]:
        """usual_categories, and for a ready-made payee never filed yet the category the app ships it with (total 0).
        Only for a name the person picks and sees filled; reading a statement or an SMS never files by it."""
        filed, by_code = self.recent_payee_categories(), {item.code: item.id for item in self.categories.pickable()}
        ready = {row["name"]: by_code.get(row["payee_category"]) for row in ready_payees().values()}
        return {name: {"category_id": category_id, "count": 0, "total": 0} for name, category_id in ready.items()
                if category_id and name not in filed} | self.usual_categories()

    def recent_payee_categories(self) -> dict[str, list[int]]:
        """Distinct category choices in each payee's last few transactions, newest first."""
        choices = {}
        for row in self.repo.recent_categories(self.USUAL_WINDOW):
            seen = choices.setdefault(row["counterparty"], [])
            if row["category_id"] not in seen:
                seen.append(row["category_id"])
        return choices

    def usual_payees(self, limit: int = 3, days: int = 30) -> list[dict]:
        """The payees used most in the last ``days`` days, for the Add sheet's first row (NF-7AM): [{name, kind,
        account_id, category_id}] from each payee's newest entry; a tap fills payee, category and account."""
        since = fmt_date(today() - timedelta(days=days))
        count: dict[str, int] = {}
        newest: dict[str, dict] = {}
        for row in self.repo.payee_entries_since(since):  # newest first
            count[row["counterparty"]] = count.get(row["counterparty"], 0) + 1
            newest.setdefault(row["counterparty"], row)
        # Rows arrive newest first. A stable sort keeps that order when frequencies tie.
        order = sorted(count, key=count.get, reverse=True)
        return [{"name": name, "kind": "in" if newest[name]["effect"] == "INFLOW" else "out",
                 "account_id": int(newest[name]["account_id"]), "category_id": int(newest[name]["category_id"])}
                for name in order[:limit]]

    def payees_first(self) -> list[str]:
        """Payee names in the order a short list shows them: used most in the last 180 days, then the common ready ones."""
        return list(dict.fromkeys([*(row["name"] for row in self.usual_payees(limit=1000, days=180)), *READY_FIRST]))

    def recent_expenses(self, limit: int = 3) -> list[dict]:
        """The payees paid most often among the last 60 expenses (money out), ties newest first, each with what its
        last payment was: [{name, kind, account_id, category_id, amount}] for the Add sheet's Log again chips
        (IV-11M4; IV-11U: the most frequent first). Computed here, never in the template."""
        seen: dict[str, dict] = {}
        count: dict[str, int] = {}
        for row in self.repo.recent_expense_entries():  # newest first
            key = row["counterparty"].casefold()
            count[key] = count.get(key, 0) + 1
            seen.setdefault(key, {"name": row["counterparty"], "kind": "out", "account_id": int(row["account_id"]),
                                  "category_id": int(row["category_id"]), "amount": from_e6(int(row["amount_e6"]))})
        # Rows arrive newest first. A stable sort keeps that order when counts tie.
        return [seen[key] for key in sorted(seen, key=count.get, reverse=True)[:limit]]

    def expense_extras(self) -> dict[str, dict[str, bool]]:
        """{payee name folded: {split, work}} for payees whose newest expense was split with others or claimed from
        work (IV-11U): the Add sheet opens those fields again when such a payee is chosen."""
        extras: dict[str, dict[str, bool]] = {}
        newest: set[str] = set()
        for row in self.repo.expense_extras():  # newest first
            key = row["counterparty"].casefold()
            if key in newest:
                continue
            newest.add(key)
            if row["split"] or row["work"]:
                extras[key] = {"split": bool(row["split"]), "work": bool(row["work"])}
        return extras

    def cash_after(self, account_id: int, day: str, txn_id: int) -> Decimal:
        """The account's balance just after one transaction (a transaction's sheet: Balance after)."""
        return from_e6(self.repo.cash_after(account_id, day, txn_id))

    def usual_accounts(self) -> dict[str, int]:
        """{counterparty name: the account it is usually paid from or into}, by the habit rule of `usual_categories`
        (IV-7AL): the Add sheet selects it when the payee is chosen."""
        return search.usual_accounts(self.repo, window=self.USUAL_WINDOW, minimum=self.USUAL_MIN, days=self.USUAL_DAYS)

    def common_categories(self, limit: int = 3) -> dict[str, list[int]]:
        """NF-7AB5 quick mode: the categories this person uses most for money out and money in, last 180 days."""
        since = (today() - timedelta(days=self.USUAL_DAYS)).isoformat()
        return {kind.lower(): self.repo.common_categories(kind, since, limit) for kind in ("OUT", "IN")}

    def last_accounts(self) -> dict[str, int]:
        """{counterparty name: the account its newest money in or out used}; quick add fills it in (IV-12C)."""
        return {row["counterparty"]: int(row["account_id"]) for row in self.repo.last_accounts()}

    CAPTURE_DAYS = 180

    def usual_capture_categories(self, kind: str, limit: int = 4, hour: int | None = None) -> list[int]:
        """The categories the Add sheet offers first as chips (3AN3): what this person files money of that kind
        under most often in the last 180 days, then the other categories in the tree's own order until there are
        ``limit``. kind is "out" or "in"; transfers have no category. Ids only; the page names them."""
        return search.usual_capture_categories(self.repo, self.categories, kind, limit, days=self.CAPTURE_DAYS, hour=hour)

    def usual_account(self, candidates: list[int]) -> int | None:
        """The account Add opens on when none was used last (3AN3): the one that took most of this person's own
        entries in the last 90 days among ``candidates``, else the first of them."""
        return search.usual_account(self.repo, candidates)

    def post(self, doc_type: DocType, date: str, lines: list[PostingLine], description: str = "",
             counterparty: str = "", notes: str = "", source: TxnSource = TxnSource.MANUAL) -> Transaction:
        """Record any document from lines built by another module (investments). Same rules as everything else:
        accounts usable, date not in the future, lines valid, holdings never below zero.
        """
        for account_id in {ln.account_id for ln in lines}:
            self.accounts.require_usable(account_id)
        self._validate_deposit_lines(lines, doc_type, source)
        day = self._check_date(date)
        validate_posting(lines)  # _create checks owner balances
        return self._create(doc_type, day, lines, description, counterparty, notes, source)

    def repost(self, txn_id: int, date: str, lines: list[PostingLine], description: str = "",
               counterparty: str = "", notes: str = "") -> Transaction:
        """Replace the lines of a document built by another module; the ref never changes."""
        current = self.get(txn_id)
        if current.is_void:
            raise ValidationError("Restore this transaction before editing it.")
        for account_id in {ln.account_id for ln in lines}:
            self.accounts.require_usable(account_id)
        self._validate_deposit_lines(lines, current.type, current.source)
        day = self._check_date(date)
        validate_posting(lines)  # _update checks owner balances, excluding this transaction
        return self._update(current, day, lines, description, counterparty, notes)

    def _affected_owner_keys(self, lines, *, force_brokerage_cash=False, validate_all_cash=False):
        """Include removed owners and the owned side of an ownership change (2H)."""
        cash_scopes = {(line.account_id, line.asset_id) for line in lines
                       if line.owner_id is not None or validate_all_cash or
                       (force_brokerage_cash and self.accounts.get(line.account_id).account_type == AccountType.BROKERAGE)}
        return {(line.account_id, line.asset_id, line.owner_id) for line in lines
                if not self.assets.get_asset(line.asset_id).is_cash or
                (line.account_id, line.asset_id) in cash_scopes}

    def _validate_owner_balances(self, lines, day, exclude_txn_id=None, force_brokerage_cash=False,
                                 validate_all_cash=False, extra_keys=(), ignore_before_day=False,
                                 validate_from=None):
        """An owner's dated account/asset position may never become negative."""
        return self._balances._validate_owner_balances(
            lines, day, exclude_txn_id, force_brokerage_cash, validate_all_cash,
            extra_keys, ignore_before_day, validate_from)

    def _refuse_cash_below_zero(self, lines, day, current: Transaction | None = None, *, removed=(), added=()) -> None:
        """Compare every affected cash history before/after the whole action (2G/2H).

        Snapshots of removed postings make this work before or after SQL changes,
        including multi-delete and restoring a void document. Imported/system
        posting history may contain deficits; unchanged or improved days remain editable.
        """
        return self._balances._refuse_cash_below_zero(lines, day, current, removed=removed, added=added)

    def _validate_deposit_lines(self, lines, doc_type: DocType, source: TxnSource) -> None:
        """CD portfolios hold certificate assets only; cash stays in bank and wallet accounts."""
        return self._balances._validate_deposit_lines(lines, doc_type, source)

    def set_opening_balance(self, account_id: int, amount: Decimal, date: str,
                            owner_id: int | None = None) -> Transaction | None:
        """Create, change or remove an account's opening balance (signed: liabilities are negative).

        Called by the workflow layer when an account is opened or edited.
        """
        account = self.accounts.get(account_id)
        day = entry_date(date, "opening_date")
        asset = self.assets.cash_asset(account.currency)
        amount = check_places(to_decimal(amount, "opening_balance"), asset.quantity_decimals, "opening_balance")
        existing_id = self.repo.opening_txn_id(account_id)  # the cash opening balance
        with self.db.transaction():
            if amount == ZERO:
                if existing_id:
                    current = self.get(existing_id)
                    if known_balance.remembers(current) and self.opening_balance(account_id) == ZERO:
                        return current  # nothing typed anew: the account starts at nothing and keeps the typed balance
                    self.void(existing_id, "Opening balance set to zero")
                return None
            lines = [PostingLine.cash(account.id, asset.id, amount, Effect.OPENING,
                                      fx_rate=self._fx(account, day), memo="Opening balance", owner_id=owner_id)]
            validate_posting(lines)  # _create/_update check owner balances, excluding the opening being replaced
            if existing_id:
                current = self.get(existing_id)
                if (current.date, self.opening_balance(account_id)) == (fmt_date(day), amount) \
                        and all(ln.owner_id == owner_id for ln in current.lines):
                    lines = list(current.lines)  # nothing typed anew: what known_balance remembers stays
                elif known_balance.remembers(current):
                    return known_balance.retype(self, current, account_id, amount, fmt_date(day), lines)
                return self._update(current, day, lines, current.description, "", current.notes)
            return self._create(DocType.OPN, day, lines, f"Opening balance — {account.name}", "", "",
                                TxnSource.SYSTEM)

    def opening_txn_id(self, account_id: int, asset_id: int | None = None, exclude_id: int | None = None) -> int | None:
        """The live opening transaction for an account's cash (asset_id None) or for one of its holdings."""
        return self.repo.opening_txn_id(account_id, asset_id, exclude_id)

    def opening_balance(self, account_id: int) -> Decimal:
        """The account's opening cash balance."""
        txn_id = self.repo.opening_txn_id(account_id)
        if not txn_id:
            return ZERO
        return sum((ln.quantity for ln in self.get(txn_id).lines if ln.account_id == account_id
                    and self.assets.get_asset(ln.asset_id).is_cash), ZERO)

    # ======================================================================
    # Editing, voiding
    # ======================================================================
    def update_money(self, txn_id: int, date: str, account_id: int, amount, category_id: int,
                     description: str = "", counterparty: str = "", notes: str = "",
                     owner_id: int | None = None) -> Transaction:
        current = self._editable(txn_id, {DocType.IN, DocType.OUT})
        if self.is_people_split(current):
            raise ValidationError("This cost is split with others; change it from the split itself.")
        movement = Movement.INFLOW if current.type == DocType.IN else Movement.OUTFLOW
        category = self.categories.get(category_id)
        unchanged_category = self._already_in(current, category_id)
        day, lines = self._money_lines(movement, date, account_id, amount, category_id,
                                       allow_system_category=category.is_system,
                                       allow_inactive_category=unchanged_category)
        lines = [replace(line, owner_id=owner_id) for line in lines]
        return self._update(current, day, lines, description, counterparty, notes)

    @staticmethod
    def _already_in(txn: Transaction, category_id: int) -> bool:
        """An edit may keep the category the entry already has, even archived since; only a new choice must be active."""
        return any(line.category_id == category_id for line in txn.lines)

    def update_metadata(self, txn_id: int, date: str, counterparty: str = "", notes: str = "") -> Transaction:
        """Edit transaction details without rebuilding or changing its ledger lines."""
        current = self._editable(txn_id, EDITABLE_TYPES)
        day = self._check_date(date)
        return self._update(current, day, list(current.lines), current.description, counterparty, notes)

    def set_category(self, txn_ids: list[int], category_id: int) -> tuple[list[int], list[int]]:
        """Give several money-in or money-out rows one category (the selection bar's control)."""
        return self.bulk_update(txn_ids, {"category_id": category_id})

    def bulk_update(self, txn_ids: list[int], changes: dict) -> tuple[list[int], list[int]]:
        """Edit many money-in or money-out rows at once, one DB transaction. ``changes`` holds only what the
        user changed: ``date``, ``counterparty``, ``notes``, ``category_id``, ``owner_id`` (Held for; only for
        money held for others). Amounts are never bulk-edited. Each row goes through the single-row edit
        path (``_update``). Rows that cannot take the change (transfers, investment and opening rows, split
        expenses, voided rows, a category for the other direction) are skipped whole. Returns (changed, skipped)."""
        category = self.categories.get(changes["category_id"]) if changes.get("category_id") else None
        # Money held for others needs an owner per row, so it is never set in bulk.
        if category and (category.is_system or category.code == "EXP.SYSTEM.CUSTODY"):
            raise ValidationError("Choose a spending or income category.", "category")
        day = self._check_date(changes["date"]) if "date" in changes else None
        changed, skipped = [], []
        with self.db.transaction():
            for txn_id in dict.fromkeys(txn_ids):
                current = self.get(txn_id)
                lines_with_category = [line for line in current.lines if line.category_id]
                wanted = Direction.IN if current.type == DocType.IN else Direction.OUT
                if (current.is_void or current.type not in {DocType.IN, DocType.OUT} or len(lines_with_category) != 1
                        or (category and category.direction not in (wanted, Direction.BOTH))):
                    skipped.append(txn_id)
                    continue
                lines = list(current.lines)
                if category:
                    lines = [replace(line, category_id=category.id) if line.category_id else line for line in lines]
                if "owner_id" in changes:
                    row_category = self.categories.get(lines_with_category[0].category_id if not category else category.id)
                    if row_category.code != "EXP.SYSTEM.CUSTODY":
                        skipped.append(txn_id)
                        continue
                    lines = [replace(line, owner_id=changes["owner_id"]) for line in lines]
                try:
                    self._update(current, day or parse_date(current.date), lines, current.description,
                                 changes["counterparty"] if "counterparty" in changes else current.counterparty,
                                 changes["notes"] if "notes" in changes else current.notes)
                except LightningError as exc:
                    raise ValidationError(f"{current.ref}: {exc.message}", exc.field) from exc
                changed.append(txn_id)
        return changed, skipped

    def update_expense_split(self, txn_id: int, allocations: list[tuple[int, object]]) -> Transaction:
        """Replace an expense's category allocation while preserving its total cash movement."""
        current = self._editable(txn_id, {DocType.OUT})
        cash_lines = [line for line in current.lines if self.assets.get_asset(line.asset_id).is_cash]
        if len(cash_lines) != len(current.lines) or not cash_lines:
            raise ValidationError("Only ordinary cash expenses can be split.")
        account_ids = {line.account_id for line in cash_lines}
        if len(account_ids) != 1:
            raise ValidationError("This expense cannot be split across accounts.")
        total = -sum((line.quantity for line in cash_lines), ZERO)
        if any(self.categories.get(line.category_id).code == "EXP.SYSTEM.CUSTODY"
               for line in cash_lines if line.category_id):
            raise ValidationError("Money held for others cannot be split as a personal expense.")
        account_id = next(iter(account_ids))
        account = self.accounts.require_usable(account_id)
        asset = self.assets.cash_asset(account.currency)
        parsed: list[tuple[int, Decimal]] = []
        for category_id, raw_amount in allocations:
            amount = check_places(to_decimal(raw_amount, "split_amount"), asset.quantity_decimals, "split_amount")
            if amount <= ZERO:
                raise ValidationError("Each split amount must be greater than zero.", "split_amount")
            category = self.categories.require(category_id, Movement.OUTFLOW,
                                               allow_inactive=self._already_in(current, category_id))
            if category.movement != Movement.OUTFLOW:
                raise ValidationError("Choose an expense category for each split row.", "split_category_id")
            if category.code == "EXP.SYSTEM.CUSTODY":
                raise ValidationError("Money held for others cannot be split as a personal expense.")
            parsed.append((category.id, amount))
        if not parsed:
            raise ValidationError("Add at least one category and amount.")
        if sum((amount for _, amount in parsed), ZERO) != total:
            raise ValidationError(f"Split amounts must add up to the transaction total ({fmt(total)}).", "split_amount")
        fx_rate = self._fx(account, parse_date(current.date))
        lines = [PostingLine.cash(account_id, asset.id, -amount, Effect.OUTFLOW, category_id,
                                 fx_rate=fx_rate) for category_id, amount in parsed]
        return self._update(current, parse_date(current.date), lines, current.description, current.counterparty,
                            current.notes)

    def update_transfer(self, txn_id: int, date: str, from_account_id: int, to_account_id: int, amount,
                        description: str = "", notes: str = "", owner_id: int | None = None) -> Transaction:
        current = self._editable(txn_id, {DocType.TRF})
        # An instalment into a property bought by instalments stays editable as one (NF-12M3).
        into_property = bool(self.db.scalar(
            "SELECT 1 FROM property_contracts pc JOIN ledger_entries le ON le.account_id=pc.account_id "
            "WHERE le.transaction_id=? AND pc.account_id=?", (txn_id, int(to_account_id))))
        day, lines = self._transfer_lines(date, from_account_id, to_account_id, amount, into_property=into_property)
        lines = [replace(line, owner_id=owner_id) for line in lines]
        return self._update(current, day, lines, description, "", notes)

    def record_conversion(self, date: str, from_account_id: int, to_account_id: int, sent, received, fee=None,
                          description: str = "", notes: str = "",
                          source: TxnSource = TxnSource.MANUAL) -> Transaction:
        """Your own money changing currency: `sent` leaves one account, `received` arrives in another, and an
        optional `fee` (in the sending currency) is an expense. The executed rate is kept as a dated rate."""
        day, lines = self._conversion_lines(date, from_account_id, to_account_id, sent, received, fee)
        with self.db.transaction():
            created = self.post(DocType.CNV, day, lines, description, "", notes, source)
            conversion.refresh_trade_rates(self, [created])
        return created

    def update_conversion(self, txn_id: int, date: str, from_account_id: int, to_account_id: int, sent, received,
                          fee=None, description: str = "", notes: str = "") -> Transaction:
        self._editable(txn_id, {DocType.CNV})
        day, lines = self._conversion_lines(date, from_account_id, to_account_id, sent, received, fee)
        with self.db.transaction():
            previous = self.get(txn_id)
            updated = self.repost(txn_id, day, lines, description, "", notes)
            conversion.refresh_trade_rates(self, [previous, updated])
        return updated

    def conversion_of(self, t: Transaction):
        """A conversion read back: amounts, currencies, fee, executed rate (None for any other document)."""
        return conversion.describe(self, t) if t.type == DocType.CNV else None

    def conversion_spread(self, t: Transaction):
        """What the bank kept beyond the market rate, in the profile currency (None: no market rate that day)."""
        described = self.conversion_of(t)
        return conversion.spread_cost(self, described, t.date) if described else None

    def conversion_quote(self, date: str, from_account_id: int, to_account_id: int, sent, received):
        """For the Convert form: the executed rate and its distance from the day's market rate."""
        return conversion.quote(self, fmt_date(parse_date(date)), self.accounts.get(from_account_id),
                                self.accounts.get(to_account_id), sent, received)

    def _conversion_lines(self, date: str, from_id: int, to_id: int, sent, received, fee):
        src = self.accounts.require_usable(from_id, "from_account")
        dst = self.accounts.require_usable(to_id, "to_account")
        day = self._check_date(date)
        lines = conversion.build(self, fmt_date(day), src, dst, sent, received, fee)
        validate_posting(lines)
        return day, lines

    def void(self, txn_id: int, reason: str = "") -> Transaction:
        """Cancel a transaction. It stays visible (greyed out) and can be restored."""
        t = self.get(txn_id)
        if t.type == DocType.VAL and t.source == TxnSource.SYSTEM:
            self.delete_many([txn_id])
            return self.get(txn_id)
        if t.is_void:
            return t
        with self.db.transaction():
            share_splits.follow(self, removed=[(t.date, t.id, t.lines)])
            self.repo.set_status(t.id, TxnStatus.VOID)
            self._keep_known_balances(t)
            custody_keys = self._affected_owner_keys(t.lines, force_brokerage_cash=t.type == DocType.BUY,
                                                      validate_all_cash=self._is_ownership_transaction(t))
            if custody_keys:
                self._validate_owner_balances([], t.date, validate_all_cash=True, extra_keys=custody_keys,
                                              ignore_before_day=True)
            self._refuse_cash_below_zero([], t.date, removed=[t])
            self._check_holdings(t.lines)
            self.audit.record("transaction", t.id, "void", reason or f"Voided {t.ref}")
            if t.type == DocType.CNV:
                conversion.refresh_trade_rates(self, [t])
        return self.get(txn_id)

    def delete_many(self, txn_ids: list[int]) -> int:
        """Hide selected transactions from normal views while retaining audit and restore history."""
        ids = list(dict.fromkeys(int(value) for value in txn_ids))
        transactions = [self.get(txn_id) for txn_id in ids]
        if any(txn.type == DocType.OPN and not txn.is_void for txn in transactions):
            raise ValidationError("Change an opening balance from the account edit page.")
        pending = [txn for txn in transactions if not txn.is_void]
        if not pending:
            return 0
        lines = [line for txn in pending for line in txn.lines]
        with self.db.transaction():
            share_splits.follow(self, removed=[(txn.date, txn.id, txn.lines) for txn in pending])
            for txn in pending:
                if txn.type == DocType.VAL and txn.source == TxnSource.SYSTEM:
                    post = self.db.one("SELECT period_id,account_id FROM reevaluation_account_posts WHERE transaction_id=?",
                                       (txn.id,))
                    if post:
                        self.db.execute("INSERT OR IGNORE INTO reevaluation_suppressed_accounts(period_id,account_id,created_at) "
                                        "VALUES(?,?,datetime('now'))", (post["period_id"], post["account_id"]))
                        self.db.execute("UPDATE reevaluation_periods SET source_hash='' WHERE date>"
                                        "(SELECT date FROM reevaluation_periods WHERE id=?)", (post["period_id"],))
                self.repo.set_status(txn.id, TxnStatus.VOID)
                self._keep_known_balances(txn)
                self.audit.record("transaction", txn.id, "void", f"Deleted by user: {txn.ref}")
            custody_keys = {key for txn in pending
                            for key in self._affected_owner_keys(txn.lines, force_brokerage_cash=txn.type == DocType.BUY,
                                                                 validate_all_cash=self._is_ownership_transaction(txn))}
            if custody_keys:
                self._validate_owner_balances([], min(txn.date for txn in pending),
                                              validate_all_cash=True, extra_keys=custody_keys,
                                              ignore_before_day=True)
            self._refuse_cash_below_zero([], min(txn.date for txn in pending), removed=pending)
            self._check_holdings(lines)
            if any(txn.type == DocType.CNV for txn in pending):
                conversion.refresh_trade_rates(self, pending)
        return len(pending)

    def restore(self, txn_id: int) -> Transaction:
        t = self.get(txn_id)
        if not t.is_void:
            return t
        if t.type == DocType.OPN:
            for line in t.lines:
                asset = self.assets.get_asset(line.asset_id)
                if self.repo.opening_txn_id(line.account_id, None if asset.is_cash else asset.id, exclude_id=t.id):
                    raise ValidationError("This account already has another opening balance for that.")
        with self.db.transaction():
            if t.type == DocType.VAL and t.source == TxnSource.SYSTEM:
                post = self.db.one("SELECT period_id,account_id FROM reevaluation_account_posts WHERE transaction_id=?",
                                   (t.id,))
                if not post:
                    # The engine voided it when it recalculated the checkpoint;
                    # the replacement is already posted.
                    raise ValidationError("This revaluation was replaced by a newer calculation, so it can't be restored.")
                if post:
                    self.db.execute("DELETE FROM reevaluation_suppressed_accounts WHERE period_id=? AND account_id=?",
                                    (post["period_id"], post["account_id"]))
                    self.db.execute("UPDATE reevaluation_periods SET source_hash='' WHERE date>="
                                    "(SELECT date FROM reevaluation_periods WHERE id=?)", (post["period_id"],))
            # re-validate against today's rules (accounts may have been deactivated)
            for line in t.lines:
                self.accounts.require_usable(line.account_id)
            self._check_date(t.date)
            share_splits.follow(self, added=[(t.date, t.id, t.lines)])
            if self._is_ownership_transaction(t):
                self._validate_owner_balances(t.lines, t.date, exclude_txn_id=t.id, validate_all_cash=True,
                                              ignore_before_day=True)
            else:
                self._validate_owner_balances(t.lines, t.date, exclude_txn_id=t.id, ignore_before_day=True,
                                             force_brokerage_cash=t.type == DocType.BUY)
            if t.source == TxnSource.MANUAL or t.type == DocType.OPN:  # as when it was first saved: see _create
                self._refuse_cash_below_zero(t.lines, t.date, t)
            self.repo.set_status(t.id, TxnStatus.POSTED)
            self._keep_known_balances(t)
            self._check_holdings(t.lines)
            self.check_reserve_links([t.id])
            self.audit.record("transaction", t.id, "restore", f"Restored {t.ref}")
            if t.type == DocType.CNV:
                conversion.refresh_trade_rates(self, [t])
        return self.get(txn_id)

    # ======================================================================
    # Reading
    # ======================================================================
    def replaced_revaluation_ids(self) -> set[int]:
        """System revaluations voided because the engine recalculated their checkpoint."""
        return {int(row["id"]) for row in self.db.all(
            "SELECT t.id FROM transactions t WHERE t.type='VAL' AND t.source='SYSTEM' AND t.status='VOID' "
            "AND NOT EXISTS (SELECT 1 FROM reevaluation_account_posts p WHERE p.transaction_id=t.id)")}

    # -- one save per submitted form (2J) ------------------------------------------------------------------
    def submitted(self, token, payload: dict) -> Transaction | None:
        """The transaction an earlier delivery of this same form created, if any. Call inside the write transaction."""
        return self._submissions.submitted(token, payload)

    def form_seen(self, token, payload: dict) -> bool:
        """True when an earlier delivery of this same form already saved something that is not one transaction (a
        plan, a held-for-others entry). The same token with other values is refused. Call inside the write transaction."""
        return self._submissions.form_seen(token, payload)

    def remember_form(self, token, payload: dict) -> None:
        """The same, for a form that saved something other than one transaction."""
        return self._submissions.remember_form(token, payload)

    def remember_submission(self, token, payload: dict, txn_id: int) -> None:
        """Saved in the audit log, in the same write as the transaction; the log is outside Undo and the journal."""
        return self._submissions.remember_submission(token, payload, txn_id)

    def get(self, txn_id: int) -> Transaction:
        found = self.repo.get(txn_id) if 0 < txn_id <= 9_223_372_036_854_775_807 else None  # SQLite's largest id (2E6)
        if not found:
            raise NotFoundError("Transaction not found.")
        return found

    def get_many(self, txn_ids: list[int]) -> dict[int, Transaction]:
        """Several transactions at once (the Activity list); an id that does not exist is left out."""
        return self.repo.get_many([int(i) for i in txn_ids])

    def revision(self, txn_id: int) -> str:
        """Opaque form version, covering the header and every posting line."""
        snapshot = self._snapshot(self.get(txn_id))
        estimate_date = self.db.scalar("SELECT estimate_date FROM budget_estimate_dates WHERE transaction_id=?", (txn_id,))
        if estimate_date is not None:
            snapshot["estimate_date"] = estimate_date
        return submissions.revision(snapshot)

    def require_revision(self, txn_id: int, expected: str | None) -> None:
        """Call inside the write transaction. None retains legacy client behavior."""
        if expected is not None and expected != self.revision(txn_id):
            raise ValidationError(
                "This transaction changed since you opened it. Reopen it before saving.", "revision")

    def get_by_ref(self, ref: str) -> Transaction:
        found = self.repo.get_by_ref((ref or "").strip().upper())
        if not found:
            raise NotFoundError("That transaction no longer exists.")
        return found

    def recorded_since(self, moment: str) -> int:
        """How many recording events came after ``moment`` (an ISO time): posted, value updates and opening
        balances left out. Rows recorded in the same minute are one event, so a bulk import or a sample load
        counts once. The Overview's "since your last visit" line (3G5, 3AY1)."""
        return int(self.db.scalar("SELECT COUNT(DISTINCT substr(created_at, 1, 16)) FROM transactions "
                                  "WHERE created_at > ? AND status='POSTED' "
                                  "AND type NOT IN ('VAL','OPN')", (moment,)) or 0)

    def editable_text(self, filters: TxnFilter, field: str, chosen: set[int] | None):
        return {row["id"]: row[field] or "" for row in self.repo.editable_text(filters)
                if chosen is None or row["id"] in chosen}

    def find(self, f: TxnFilter) -> tuple[list[TxnSummary], int]:
        txns, total = self.repo.list(f)
        return [self.summarize(t) for t in txns], total

    def count_for_account(self, account_id: int) -> int:
        return self.repo.count_for_account(account_id)

    def earliest_activity(self, account_id: int) -> str | None:
        """Date of the account's first posted transaction other than its opening balance."""
        return self.repo.earliest_activity(account_id)

    def history(self, txn_id: int) -> list[dict]:
        return self.audit.history("transaction", txn_id)

    def summarize(self, t: Transaction) -> TxnSummary:
        account_id = to_account_id = category_id = None
        amount = ZERO
        if t.type == DocType.TRF:
            out_line = next((ln for ln in t.lines if ln.quantity < 0), None)
            in_line = next((ln for ln in t.lines if ln.quantity > 0), None)
            account_id = out_line.account_id if out_line else None
            to_account_id = in_line.account_id if in_line else None
            amount = in_line.quantity if in_line else ZERO
        type_label = t.type_label
        to_amount, to_currency, rate = ZERO, "", None
        if t.type == DocType.CNV and (described := conversion.describe(self, t)):
            account_id, to_account_id = described.src_account_id, described.dst_account_id
            amount, to_amount, to_currency, rate = described.sent, described.received, described.received_currency, described.rate
        elif t.type == DocType.ADJ and self._is_ownership_transaction(t):
            cash = [ln for ln in t.lines if self.assets.get_asset(ln.asset_id).is_cash]
            outflow = next((ln for ln in cash if ln.effect == Effect.OUTFLOW), None)
            if outflow:
                type_label = "Expense paid for you"
                first = outflow
                account_id, category_id = first.account_id, first.category_id
                amount = outflow.quantity
            else:
                type_label = "Ownership change"
                first = cash[0] if cash else (t.lines[0] if t.lines else None)
                if first:
                    account_id, category_id = first.account_id, first.category_id
                    own_line = next((line for line in cash if line.owner_id is None), None)
                    amount = own_line.quantity if own_line else max((abs(line.quantity) for line in cash), default=ZERO)
        elif t.lines:
            cash = [ln for ln in t.lines if self.assets.get_asset(ln.asset_id).is_cash]
            first = (cash or t.lines)[0]
            account_id, category_id = first.account_id, first.category_id
            if t.type == DocType.VAL and t.source == TxnSource.SYSTEM:
                amount = first.amount
            elif self.is_people_split(t):
                # A split shows what your account paid, not the net after the others' shares (NF-12G3).
                amount = sum((ln.quantity for ln in cash if ln.account_id == account_id), ZERO)
            else:
                amount = sum((ln.quantity for ln in cash), ZERO)  # 0 for a holding-only document
        currency = self.accounts.get(account_id).currency if account_id else self.base_currency
        return TxnSummary(
            id=t.id,
            ref=t.ref,
            date=t.date,
            type=t.type,
            type_label=type_label,
            status=t.status,
            description=t.description,
            counterparty=t.counterparty,
            notes=t.notes,
            amount=amount,
            currency=currency,
            account_label=self.accounts.get(account_id).label if account_id else "",
            to_account_label=self.accounts.get(to_account_id).label if to_account_id else "",
            category_label=self.categories.display_name(category_id) if category_id else "",
            category_code=self.categories.get(category_id).code if category_id else "",
            account_id=account_id,
            to_account_id=to_account_id,
            category_id=category_id,
            to_amount=to_amount,
            to_currency=to_currency,
            rate=rate,
        )

    @staticmethod
    def _is_ownership_transaction(txn: Transaction) -> bool:
        return txn.type == DocType.ADJ and txn.description.startswith("Ownership:")

    # ======================================================================
    # Internals
    # ======================================================================
    def _money_lines(self, movement: Movement, date: str, account_id: int, amount, category_id: int,
                     allow_system_category: bool = False, allow_inactive_category: bool = False):
        account = self.accounts.require_usable(account_id)
        if account.account_type == AccountType.DEPOSIT:
            raise ValidationError("A CD portfolio cannot hold cash.")
        self._refuse_physical_asset(account)
        day = self._check_date(date)
        asset = self.assets.cash_asset(account.currency)
        value = self._positive_amount(amount, asset.quantity_decimals)
        category = self.categories.require(category_id, movement, allow_system=allow_system_category,
                                           allow_inactive=allow_inactive_category)
        signed = value if movement == Movement.INFLOW else -value
        effect = Effect.INFLOW if movement == Movement.INFLOW else Effect.OUTFLOW
        lines = [PostingLine.cash(account.id, asset.id, signed, effect, category.id,
                                  fx_rate=self._fx(account, day))]
        validate_posting(lines)
        return day, lines

    @staticmethod
    def _refuse_physical_asset(account: Account) -> None:
        if account.account_type == AccountType.PHYSICAL_ASSET:
            raise ValidationError("A physical asset account holds things, not cash. Use a bank or cash account for the money.",
                                  "account")

    def _transfer_lines(self, date: str, from_id: int, to_id: int, amount,
                        allow_legacy_deposit_cash: bool = False, into_property: bool = False):
        src = self.accounts.require_usable(from_id, "from_account")
        dst = self.accounts.require_usable(to_id, "to_account")
        if src.id == dst.id:
            raise ValidationError("Choose two different accounts.", "to_account")
        # A gam'eya circle receives instalments and pays out your turn as transfers (lightning/deposits/gameya.py);
        # a person's Owed to you account receives what you lend and pays back what they return (NF-12G).
        source_accounts = {AccountType.CASH, AccountType.BANK, AccountType.BROKERAGE, AccountType.GAMEYA,
                           AccountType.RECEIVABLE}
        if allow_legacy_deposit_cash:
            source_accounts.add(AccountType.DEPOSIT)
        destination_accounts = {AccountType.CASH, AccountType.BANK, AccountType.BROKERAGE, AccountType.GAMEYA,
                                AccountType.RECEIVABLE}
        if into_property:
            destination_accounts = {AccountType.OTHER_ASSET}
        if src.account_type not in source_accounts or dst.account_type not in destination_accounts:
            raise ValidationError("Transfers can move cash from wallets, banks, or legacy deposit balances into liquid accounts.", "to_account")
        if src.currency != dst.currency:
            raise ValidationError("Both accounts must use the same currency; to change currency, use Convert.", "to_account")
        day = self._check_date(date)
        asset = self.assets.cash_asset(src.currency)
        value = self._positive_amount(amount, asset.quantity_decimals)
        lines = [
            PostingLine.cash(src.id, asset.id, -value, Effect.INTERNAL, fx_rate=self._fx(src, day), memo="Transfer out"),
            PostingLine.cash(dst.id, asset.id, value, Effect.INTERNAL, fx_rate=self._fx(dst, day), memo="Transfer in"),
        ]
        validate_posting(lines)
        return day, lines

    def _create(self, doc_type: DocType, day, lines: list[PostingLine], description: str, counterparty: str,
                notes: str, source: TxnSource, validate_all_cash: bool = False) -> Transaction:
        with self.db.transaction():
            self._check_line_identity(lines)
            share_splits.follow(self, added=[(fmt_date(day), share_splits.NEWEST, lines)])
            self._validate_owner_balances(lines, day, force_brokerage_cash=doc_type == DocType.BUY,
                                          validate_all_cash=validate_all_cash,
                                          ignore_before_day=validate_all_cash)
            if source == TxnSource.MANUAL or doc_type == DocType.OPN:
                self._refuse_cash_below_zero(lines, day)
            ref = format_ref(doc_type, day, self.repo.next_seq(ref_prefix(doc_type, day)))
            header = Transaction(
                id=0, ref=ref, type=doc_type, date=fmt_date(day),
                description=(description or "").strip(), counterparty=(counterparty or "").strip(),
                status=TxnStatus.POSTED, source=source, notes=(notes or "").strip(),
                created_at="", updated_at="",
            )
            canonical = self._canonical_counterparty(doc_type, header.counterparty, lines)
            if canonical:
                header.counterparty = canonical["name"]
            txn_id = self.repo.insert(header, lines, canonical["id"] if canonical else None)
            self._check_holdings(lines)
            if doc_type != DocType.OPN:
                known_balance.hold_all(self, lines)
        return self.get(txn_id)

    def _keep_known_balances(self, txn: Transaction) -> None:
        if txn.type != DocType.OPN:
            known_balance.hold_all(self, txn.lines)

    def keep_balances_known_before(self, txn_ids: list[int]) -> None:
        """Entries just read from bank SMS or a statement: an account whose starting balance is newer than one of them already had it
        taken off, so its balance stays and the starting balance moves (lightning/transactions/known_balance.py)."""
        lines = [line for txn_id in txn_ids for line in self.get(txn_id).lines]
        for account_id in sorted({line.account_id for line in lines}):
            known_balance.hold(self, account_id, saved=tuple(txn_ids))

    def balance_typed_on(self, account_id: int) -> str | None:
        """The day the person typed this account's starting balance, wherever older payments moved it since."""
        opening_id = self.repo.opening_txn_id(account_id)
        return known_balance.typed_on(self.get(opening_id)) if opening_id else None

    @staticmethod
    def same_posting(current: Transaction, day, lines) -> bool:
        fields = ("account_id", "asset_id", "quantity", "unit_price", "fx_rate", "amount", "amount_base",
                  "effect", "category_id", "memo", "owner_id")
        def values(line):
            return tuple(getattr(line, name) for name in fields)
        return (current.date == str(day) and
                [values(line) for line in current.lines] == [values(line) for line in lines])

    def _own_expense(self, lines) -> tuple[Decimal, Decimal]:
        """The user's own cash spent by these lines: in the account's currency, and in the profile's."""
        own = [line for line in lines if line.owner_id is None and line.effect == Effect.OUTFLOW
               and self.assets.get_asset(line.asset_id).is_cash]
        return -sum((line.quantity for line in own), ZERO), -sum((line.amount_base for line in own), ZERO)

    def _refuse_linked_loan_edit(self, current, day, lines):
        """A confirmed repayment's principal/fee allocation cannot be guessed after a ledger edit."""
        if self.same_posting(current, day, lines):
            return
        if self.db.scalar("SELECT 1 FROM loan_extra_payments WHERE transaction_id=?", (current.id,)):
            raise ValidationError("Void this loan repayment and record a corrected payment from Loans.")
        if self.db.scalar("SELECT 1 FROM planned_payments p JOIN planned_items i ON i.id=p.planned_item_id "
                          "WHERE p.transaction_id=? AND i.kind='LOAN'", (current.id,)):
            raise ValidationError("Reopen this loan payment before changing its amount, date, account or category.")

    def _validate_linked_loan_amount(self, txn):
        """Undo may restore both the ledger and its settlement, but may not drift an existing link."""
        expected = self.db.all(
            "SELECT p.amount_e6 FROM planned_payments p JOIN planned_items i ON i.id=p.planned_item_id "
            "WHERE p.transaction_id=? AND i.kind='LOAN' AND p.status='PAID' "
            "UNION ALL SELECT principal_e6+fee_e6 AS amount_e6 FROM loan_extra_payments WHERE transaction_id=?",
            (txn.id, txn.id))
        if not expected:
            return
        actual = sum((abs(line.quantity) for line in txn.lines if line.owner_id is None and
                      line.effect == Effect.OUTFLOW and self.assets.get_asset(line.asset_id).is_cash), ZERO)
        if any(from_e6(row["amount_e6"]) != actual for row in expected):
            raise ValidationError("Reopen this loan payment before changing its amount, date, account or category.")

    def _update(self, current: Transaction, day, lines: list[PostingLine], description: str, counterparty: str,
                notes: str, validate_all_cash: bool = False, moves_history: bool = False) -> Transaction:
        """``moves_history``: a starting balance moved by known_balance. Days before the typed one may lack messages, so
        they are not held to "never below zero", as any imported history; the typed day onwards does not change."""
        with self.db.transaction():
            self._check_line_identity(lines)
            self._refuse_linked_loan_edit(current, day, lines)
            share_splits.follow(self, removed=[(current.date, current.id, current.lines)],
                                added=[(fmt_date(day), current.id, lines)])
            self._validate_owner_balances(lines, day, exclude_txn_id=current.id,
                                         force_brokerage_cash=current.type == DocType.BUY,
                                         validate_all_cash=validate_all_cash,
                                         ignore_before_day=validate_all_cash,
                                         validate_from=min(str(day), current.date),
                                         extra_keys=self._affected_owner_keys(current.lines + list(lines),
                                             force_brokerage_cash=current.type == DocType.BUY,
                                             validate_all_cash=validate_all_cash))
            if not moves_history:
                self._refuse_cash_below_zero(lines, day, current)
            updated = replace(
                current, date=fmt_date(day), description=(description or "").strip(),
                counterparty=(counterparty or "").strip(), notes=(notes or "").strip(),
            )
            canonical = self._canonical_counterparty(current.type, updated.counterparty, lines)
            if canonical:
                updated.counterparty = canonical["name"]
            with keeping_checked_money(self.db, current.id):
                self.repo.update_header(updated, canonical["id"] if canonical else None)
                # Metadata-only saves keep the actual rows and confirmed reserve links (2W). Replacing the rows clears the
                # links through the database trigger; they come back while the expense still spends the same money, so a new
                # category, date or split from any screen never loses them. A new amount does lose them: the entry form
                # puts back what still fits (ReserveService.carry_links).
                if not self.same_posting(current, day, lines):
                    spent_before, spent_after = self._own_expense(current.lines), self._own_expense(lines)
                    reserve_links = self.repo.reserve_links(current.id) if spent_before[0] == spent_after[0] else []
                    old_cleared = self.db.all(
                        "SELECT account_id,asset_id,quantity_e6,effect,category_id,memo,cleared "
                        "FROM ledger_entries WHERE transaction_id=? ORDER BY line_no", (current.id,))
                    self.repo.replace_lines(current.id, updated.date, lines)
                    if updated.date == current.date and len(old_cleared) == len(lines):
                        new_rows = self.db.all(
                            "SELECT id,account_id,asset_id,quantity_e6,effect,category_id,memo "
                            "FROM ledger_entries WHERE transaction_id=? ORDER BY line_no", (current.id,))
                        for old, new in zip(old_cleared, new_rows):
                            same_posting = all(old[key] == new[key] for key in
                                               ("account_id", "asset_id", "quantity_e6", "effect", "category_id", "memo"))
                            if same_posting and old["cleared"]:
                                self.db.execute("UPDATE ledger_entries SET cleared=1 WHERE id=?", (new["id"],))
                    self.repo.restore_reserve_links(reserve_links, spent_after[1])
            self._check_holdings(list(current.lines) + list(lines))
            if current.type != DocType.OPN:
                known_balance.hold_all(self, list(current.lines) + list(lines))
            after = self.get(current.id)
            self.audit.record("transaction", current.id, "edit", f"Edited {current.ref}",
                              before=self._snapshot(current), after=self._snapshot(after))
        return after

    def own_name(self, name: str) -> str:
        """The payee for a name Lightning already holds (a bill, a broker, a bank), as opposed to one just typed: a
        saved one that only looks alike is another payee, and there is nobody to ask, so a new name is saved as it is."""
        if not normalize(name or ""):
            return ""
        party = self.counterparties.resolve(name)
        return party["name"] if party else self.counterparties.get(self.counterparties.create(name))["name"]

    # Investment documents keep the name typed on them; every other one names a saved counterparty.
    _INVESTMENT_NAMED = {DocType.BUY, DocType.SEL, DocType.DIV, DocType.OPN}

    def _canonical_counterparty(self, doc_type: DocType, name: str, lines: list[PostingLine]):
        """The saved counterparty a new or edited document names, created when the name is new (None if none).
        A split or a move between brokers holds only units: its name is the investment's, never a payee's."""
        if doc_type in self._INVESTMENT_NAMED or not name:
            return None
        if doc_type in {DocType.TRF, DocType.ADJ} and not any(line.is_cash for line in lines):
            return None
        canonical = self.counterparties.resolve(name)
        if not canonical:
            if self.counterparties.suggestions(name):
                raise ValidationError("This payee resembles a saved one. Confirm reuse or explicitly create it.",
                                      "counterparty")
            canonical = self.counterparties.get(self.counterparties.create(name))
        return canonical

    def _editable(self, txn_id: int, allowed: set[DocType]) -> Transaction:
        t = self.get(txn_id)
        if t.is_void:
            raise ValidationError("Restore this transaction before editing it.")
        if t.type not in allowed:
            if t.type == DocType.OPN:
                raise ValidationError("Change an opening balance from the account's edit page.")
            raise ValidationError(f"{t.type_label} transactions cannot be edited here.")
        return t

    def check_reserve_links(self, txn_ids) -> None:
        """A reserve never pays out more than was assigned to it, also after a restore or an undo brings back an
        expense that was linked to it while another one took its place (audit 2026-10-26)."""
        marks = ",".join("?" * len(txn_ids))
        over = self.db.one(
            f"SELECT r.name FROM cash_reserves r WHERE r.id IN (SELECT reserve_id FROM reserve_transaction_links "
            f"WHERE transaction_id IN ({marks})) AND r.allocated_e6 < (SELECT COALESCE(SUM(l.amount_e6),0) "
            f"FROM reserve_transaction_links l JOIN transactions t ON t.id=l.transaction_id "
            f"WHERE l.reserve_id=r.id AND t.status='POSTED') LIMIT 1", tuple(txn_ids)) if txn_ids else None
        if over is not None:
            raise ValidationError(f"This would spend more from the reserve {over['name']} than is assigned to it. "
                                  "Assign more cash to it, or unlink a payment, first.")

    def _check_line_identity(self, lines) -> None:
        """Every writer, built-in or not, must agree with master data (2I): a line is cash exactly when its asset
        is, cash sits only in an account of its own currency, and profile-currency cash moves at a rate of 1."""
        for i, line in enumerate(lines, start=1):
            if not isinstance(line, PostingLine):
                continue  # Stored lines kept as they are by a metadata-only save.
            asset = self.assets.get_asset(line.asset_id)
            if line.effect != Effect.REVALUATION and line.is_cash != asset.is_cash:
                raise ValidationError(f"Line {i}: {asset.name} is {'' if asset.is_cash else 'not '}cash.")
            if not asset.is_cash:
                continue
            account = self.accounts.get(line.account_id)
            if asset.currency != account.currency:
                raise ValidationError(
                    f"Line {i}: {account.label} holds {account.currency}, not {asset.currency} cash.", "currency")
            if asset.currency == self.base_currency and line.fx_rate != ONE:
                raise ValidationError(f"Line {i}: {asset.currency} cash moves at a rate of 1.", "fx_rate")

    def _check_holdings(self, lines) -> None:
        """No holding may ever go below zero units (you cannot sell or remove what you did not have)."""
        for account_id, asset_id in {(ln.account_id, ln.asset_id) for ln in lines}:
            asset = self.assets.get_asset(asset_id)
            if asset.is_cash:
                continue
            lowest, on = self.repo.lowest_running_quantity(account_id, asset_id)
            if lowest < 0:
                account = self.accounts.get(account_id)
                raise ValidationError(
                    f"{account.label} would hold less than zero {asset.name} on {on}. "
                    "Check the quantities and dates of buys and sells.", "quantity")
        self._check_circles({ln.account_id for ln in lines})

    def _check_circles(self, account_ids) -> None:
        """A gam'eya takes at most one instalment per member and pays you once, however the transfer was entered
        or brought back (restore, undo, the register; audit 2026-10-26). Counted as the circle's own screen counts."""
        for account_id in account_ids:
            terms = self.db.one("SELECT members FROM gameya_terms WHERE account_id=?", (account_id,))
            if terms is None:
                continue
            counts = self.db.one(
                "SELECT COALESCE(SUM(le.quantity_e6>0),0) AS paid, COALESCE(SUM(le.quantity_e6<0),0) AS payouts "
                "FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id AND t.status='POSTED' "
                "AND t.type='TRF' JOIN financial_assets fa ON fa.id=le.asset_id AND fa.is_cash=1 "
                "WHERE le.account_id=? AND le.owner_id IS NULL AND le.effect='INTERNAL'", (account_id,))
            label = self.accounts.get(account_id).label
            if counts["paid"] > terms["members"]:
                raise ValidationError(f"{label} has {terms['members']} members: all its instalments are recorded.")
            if counts["payouts"] > 1:
                raise ValidationError(f"{label} has already paid you its pot.")

    def _check_date(self, date: str):
        day = entry_date(date)
        if day > today():
            raise ValidationError(
                f"{fmt_date(day)} is in the future. Record transactions on or after the day they happen.", "date")
        return day

    @staticmethod
    def _amount_or_zero(amount, places: int) -> Decimal:
        value = check_places(to_decimal(amount, "fee"), places)
        if value < ZERO:
            raise ValidationError("A fee cannot be negative.", "fee")
        return value

    @staticmethod
    def _positive_amount(amount, places: int) -> Decimal:
        value = check_places(to_decimal(amount), places)
        if value <= ZERO:
            raise ValidationError("Enter an amount greater than zero.", "amount")
        return value

    def _fx(self, account: Account, day) -> Decimal:
        return self._rate(account.currency, day)

    def _rate(self, currency: str, day) -> Decimal:
        """The profile-currency value of one unit of `currency`: the one lookup in lightning/fx.py."""
        if currency == self.base_currency:
            return ONE
        found = rate_for(self.db, currency, self.base_currency, fmt_date(parse_date(day)))
        if not found:
            raise ValidationError(
                f"No {currency}/{self.base_currency} exchange rate within {MISSING_DAYS} days before "
                f"{fmt_date(parse_date(day))}. Add a dated rate before recording this amount.",
                "currency",
            )
        return found.rate

    @staticmethod
    def _snapshot(t: Transaction) -> dict:
        return asdict(t)
