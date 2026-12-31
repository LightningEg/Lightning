"""Derive how posted spending is funded without changing ledger cash flow."""
from collections import defaultdict
from types import SimpleNamespace

from lightning.core.dates import fmt_date
from lightning.core.memo import request_cached
from lightning.core.money import ZERO, from_e6
from lightning.reporting.queries import effective_parts, has_work_claims, work_totals
from lightning.reporting.service import flow_of



def _allocate(amount, weights):
    """Split ``amount`` over ``weights`` by largest remainders: the parts keep the total and never exceed a weight."""
    weight_total = sum(weights.values())
    if not weight_total:
        return {cid: 0 for cid in weights}
    parts = {cid: divmod(amount * weight, weight_total) for cid, weight in weights.items()}
    out = {cid: part[0] for cid, part in parts.items()}
    remainder = amount - sum(out.values())
    for cid in sorted(weights, key=lambda key: (-parts[key][1], key))[:remainder]:
        out[cid] += 1
    return out


class BudgetFunding:
    def __init__(self, db):
        self.db = db

    def adjustments(self, start, end):
        """Current links: past periods reflect today's confirmed assignments, on each entry's effective date. Keyed by
        the transaction, or (payment, expense) for money back, and the category."""
        start = fmt_date(start) if not isinstance(start, str) else start
        end = fmt_date(end) if not isinstance(end, str) else end
        return {(txn_id, cid): amounts for (day, txn_id, cid), amounts in self._all_adjustments().items()
                if start <= day <= end}

    @request_cached(deep=True)
    def _all_adjustments(self):
        # Read only transactions with a confirmed link, once per request. Each line follows the
        # reporting spending rule: owned, categorised, not custody, and not income-class inflow.
        rows = self.db.all(
            "SELECT t.id,COALESCE(d.estimate_date,t.date) date,le.category_id,"
            "le.amount_base_e6-COALESCE(w.amount_e6,0) amount_base_e6,le.effect,c.income_class, "  # work's part is out already
            "COALESCE((SELECT SUM(l.amount_e6) FROM reserve_transaction_links l "
            "WHERE l.transaction_id=t.id),0) AS reserve_e6, "
            "COALESCE((SELECT SUM(p.principal_e6) FROM loan_extra_payments p "
            "WHERE p.transaction_id=t.id AND p.due_date IS NULL),0) AS principal_e6, "
            "EXISTS(SELECT 1 FROM budget_outside_plan o WHERE o.transaction_id=t.id) AS outside "
            "FROM transactions t JOIN ledger_entries le ON le.transaction_id=t.id "
            "JOIN categories c ON c.id=le.category_id LEFT JOIN budget_estimate_dates d ON d.transaction_id=t.id "
            f"LEFT JOIN {work_totals(self.db)} w ON w.transaction_id=le.transaction_id AND w.line_no=le.line_no "
            "WHERE t.status='POSTED' "
            "AND le.owner_id IS NULL AND le.effect IN ('INFLOW','OUTFLOW') "
            "AND le.amount_base_e6<0 AND c.code!='EXP.SYSTEM.CUSTODY' "
            "AND t.id IN (SELECT transaction_id FROM reserve_transaction_links "
            "UNION SELECT transaction_id FROM loan_extra_payments WHERE due_date IS NULL "
            "UNION SELECT transaction_id FROM budget_outside_plan)")
        work_back = self._work_back()
        wanted, dates, outside = {}, {}, set()
        categories = defaultdict(lambda: defaultdict(int))
        for row in rows:
            _, spent = flow_of(row['effect'], from_e6(row['amount_base_e6']),
                               SimpleNamespace(income_class=row['income_class']))
            if spent <= ZERO:
                continue
            txn_id = row['id']
            wanted[txn_id] = (int(row['principal_e6']), max(int(row['reserve_e6']) - work_back.get(txn_id, 0), 0))
            if row['outside']:
                outside.add(txn_id)
            dates[txn_id] = row['date']
            categories[txn_id][row['category_id']] -= row['amount_base_e6']
        result, in_plan = {}, {}  # in_plan: what each purchase left inside its month's plan
        for txn_id, (principal, reserve) in wanted.items():
            amounts = categories.get(txn_id, {})
            total = sum(amounts.values())
            if not total:
                continue
            principal = min(principal, total)
            reserve = min(reserve, total - principal)
            principal_parts = _allocate(principal, amounts)
            remaining_weights = {cid: amount - principal_parts[cid] for cid, amount in amounts.items()}
            reserve_parts = _allocate(reserve, remaining_weights)
            in_plan[txn_id] = total - principal - reserve
            for cid in amounts:
                # NF-12AR1: a purchase kept outside its month's plan funds the rest of each line outside it.
                parts = {'principal': from_e6(principal_parts[cid]), 'reserve': from_e6(reserve_parts[cid])}
                if txn_id in outside:
                    parts['outside'] = from_e6(amounts[cid] - principal_parts[cid] - reserve_parts[cid])
                result[(dates[txn_id], txn_id, cid)] = parts
        result.update(self._money_back(in_plan))
        return result

    def _work_back(self):
        """Per work expense, what came back to a reserve for work's part. That part is out of the expense's line already,
        so the reserve no longer pays for any of the rest with it; the person's own part of a refund is `_money_back`'s."""
        if not has_work_claims(self.db):
            return {}
        back = self.db.all("SELECT b.refund_id,b.expense_id,SUM(b.amount_e6) amount_e6 FROM reserve_refunds b "
                           "JOIN reimbursement_claims rc ON rc.expense_id=b.expense_id AND rc.paid_for_work=1 "
                           "GROUP BY b.refund_id,b.expense_id")
        if not back:
            return {}
        own = defaultdict(int)
        for part in effective_parts(self.db):
            if part['kind'] == 'refund':
                own[(part['payment_id'], part['transaction_id'])] += int(part['amount_e6'])
        result = defaultdict(int)
        for row in back:
            result[row['expense_id']] += max(int(row['amount_e6']) - own[(row['refund_id'], row['expense_id'])], 0)
        return result

    def _money_back(self, in_plan):
        """What money back gives back to the funding of the expense it pays: a refund, or what someone who owed you
        paid, goes back to the reserve that paid first (NF-12AK4; owner, 2026-12-23) and lowers the plan's part with
        the rest, and money for a purchase kept outside the plan stays outside it whole (NF-12AR1), so the plan is
        never reduced twice. Each part is a negative adjustment on
        the money's effective date, keyed by the payment and its expense."""
        linked = [part for part in effective_parts(self.db) if part['kind'] != 'own']  # its transaction is the expense it pays
        if not linked:
            return {}
        kept_out = {int(row['transaction_id']) for row in self.db.all("SELECT transaction_id FROM budget_outside_plan")}
        funded = {int(row['transaction_id']) for row in self.db.all("SELECT transaction_id FROM reserve_transaction_links")}
        totals = defaultdict(int)
        for part in linked:
            if part['transaction_id'] in kept_out or part['transaction_id'] in funded:
                totals[tuple(part[name] for name in ('posting_date', 'payment_id', 'kind', 'transaction_id', 'category_id',
                                                     'effective_date'))] += int(part['amount_e6'])
        parts, dates, outside = defaultdict(dict), {}, set()
        for (_, payment_id, _, expense_id, category_id, day), amount in sorted(totals.items()):
            key = (payment_id, expense_id)
            parts[key][category_id] = amount
            dates[key] = day
            if expense_id in kept_out:
                outside.add(key)
        reserve = {(int(row['refund_id']), int(row['expense_id'])): int(row['amount_e6']) for row in self.db.all(
            "SELECT refund_id,expense_id,SUM(amount_e6) amount_e6 FROM reserve_refunds GROUP BY refund_id,expense_id")
            } if parts else {}
        result = {}
        for key, lines in parts.items():
            if key in outside:
                back = lines
            else:
                amount, plan = sum(lines.values()), in_plan.get(key[1], 0)
                undone = max(min(reserve.get(key, 0), amount), amount - plan)  # never more off the plan than it paid
                in_plan[key[1]] = max(0, plan - (amount - undone))
                back = _allocate(undone, lines)
            name = 'outside' if key in outside else 'reserve'
            for cid, part in back.items():
                if part:
                    result[(dates[key], key, cid)] = {'principal': ZERO, 'reserve': ZERO, name: -from_e6(part)}
        if outside:
            result.update(self._rest_outside_plan())
        return result

    def _rest_outside_plan(self):
        """The part of a refund beyond what its purchase still had to return, when that purchase is kept outside the
        plan and is the only one it names: it stays outside too, on the refund's own date."""
        rows = self.db.all(
            "SELECT t.id,COALESCE(d.estimate_date,t.date) day,le.category_id,"
            "SUM(le.amount_base_e6-COALESCE(w.amount_e6,0))-COALESCE((SELECT SUM(v.amount_e6) FROM effective_lines v "
            "WHERE v.transaction_id=t.id AND v.kind<>'own' AND v.category_id=le.category_id),0) rest_e6 "
            "FROM payback_links p JOIN budget_outside_plan o ON o.transaction_id=p.expense_id "
            "JOIN transactions t ON t.id=p.payment_id JOIN ledger_entries le ON le.transaction_id=t.id "
            "LEFT JOIN budget_estimate_dates d ON d.transaction_id=t.id "
            f"LEFT JOIN {work_totals(self.db)} w ON w.transaction_id=t.id AND w.line_no=le.line_no "
            "WHERE p.kind='refund' AND t.status='POSTED' AND le.owner_id IS NULL AND le.effect IN ('INFLOW','OUTFLOW') "
            "AND le.amount_base_e6>0 AND le.category_id IN (SELECT category_id FROM ledger_entries "
            "WHERE transaction_id=p.expense_id) AND (SELECT COUNT(*) FROM payback_links n WHERE n.payment_id=t.id)=1 "
            "GROUP BY t.id,le.category_id")
        return {(row['day'], int(row['id']), int(row['category_id'])):
                {'principal': ZERO, 'reserve': ZERO, 'outside': -from_e6(int(row['rest_e6']))}
                for row in rows if row['rest_e6'] > 0}

    def by_category(self, start, end):
        totals = defaultdict(lambda: {'principal': ZERO, 'reserve': ZERO})
        for (_, cid), amounts in self.adjustments(start, end).items():
            for key, value in amounts.items():  # 'outside' only where a purchase is kept outside (NF-12AR1)
                totals[cid][key] = totals[cid].get(key, ZERO) + value
        return dict(totals)
