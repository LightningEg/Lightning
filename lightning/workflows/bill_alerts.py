"""Conservative, evidence-backed bill warnings; detection never changes money or plans."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from statistics import median

from lightning.core.money import from_e6


def _payments(c, on, people):
    """What was paid to and got back from these payees in the last ten months, by account, payee and category."""
    found = defaultdict(list)
    for row in c.db.all(
            "SELECT t.id,t.ref,t.date,SUM(l.quantity_e6) quantity,t.type,l.account_id,t.counterparty_id,l.category_id "
            "FROM transactions t JOIN ledger_entries l ON l.transaction_id=t.id JOIN financial_assets f ON f.id=l.asset_id "
            f"WHERE +t.status='POSTED' AND t.type IN ('IN','OUT') AND t.counterparty_id IN ({','.join('?' * len(people))}) "
            "AND l.owner_id IS NULL AND f.is_cash=1 AND l.effect IN ('INFLOW','OUTFLOW') AND t.date BETWEEN ? AND ? "
            "GROUP BY t.id,l.account_id,l.category_id ORDER BY t.date,t.id",
            (*people, str(on - timedelta(days=300)), str(on))):
        found[row['account_id'], row['counterparty_id'], row['category_id']].append(
            {key: row[key] for key in ('id', 'ref', 'date', 'quantity', 'type')})
    return found


def bill_alerts(c, on):
    alerts = []
    items = [item for item in c.planning.items()
             if item.kind.value in ('BILL', 'SUBSCRIPTION') and item.frequency.value == 'MONTHLY' and item.interval_count == 1
             and item.account_id and item.counterparty_id and item.category_id]
    payments = _payments(c, on, sorted({item.counterparty_id for item in items})) if items else {}
    for item in items:
        currency = c.accounts.get(item.account_id).currency
        rows = payments.get((item.account_id, item.counterparty_id, item.category_id), [])
        charges = [dict(r) | {'amount': -from_e6(r['quantity'])} for r in rows if r['quantity'] < 0 and r['type'] == 'OUT']
        if not charges:
            continue
        latest_month = charges[-1]['date'][:7]
        current = [r for r in charges if r['date'][:7] == latest_month]
        if current[-1]['date'] < str(on - timedelta(days=45)):
            continue
        # A refund in the current period makes a duplicate inference unsafe.
        if any(r['quantity'] > 0 and r['date'][:7] == latest_month for r in rows):
            continue
        by_month = defaultdict(list)
        for row in charges:
            if row['date'][:7] < latest_month:
                by_month[row['date'][:7]].append(row)
        history = [group[0] for _, group in sorted(by_month.items()) if len(group) == 1][-6:]
        variable = 'UTILITIES' in c.categories.get(item.category_id).code
        if len(history) < (6 if variable else 3):
            continue
        amounts = [r['amount'] for r in history]
        center = median(amounts)
        mad = median([abs(value - center) for value in amounts])
        stable = center > 0 and max(amounts) - min(amounts) <= center * Decimal('.2')
        if not variable and not stable:
            continue
        # Monthly history must establish a cadence, not just several isolated purchases.
        gaps = [(date.fromisoformat(b['date']) - date.fromisoformat(a['date'])).days for a, b in zip(history, history[1:] + current[:1])]
        if not all(21 <= gap <= 40 for gap in gaps):
            continue
        candidates = []
        threshold = max(center * (Decimal('.5') if variable else Decimal('.2')), mad * (6 if variable else 4))
        if len(current) == 1 and current[0]['amount'] > center + threshold:
            candidates.append(('drift', current, 'Bill amount changed',
                               'Latest {amount} {currency}; historical median {median}; review above {threshold}.',
                               {'amount': f"{current[0]['amount']:f}", 'currency': currency,
                                'median': f'{center:f}', 'threshold': f'{center + threshold:f}'}))
        if not variable and len(current) == 2:
            first, second = current
            if (date.fromisoformat(second['date']) - date.fromisoformat(first['date'])).days <= 3 and all(abs(r['amount'] - center) <= max(mad*3, center*Decimal('.05')) for r in current):
                candidates.append(('repeat', current, 'Possible repeated bill charge',
                                   'Two charges within three days; prior months show one charge near {amount} {currency}.',
                                   {'amount': f'{center:f}', 'currency': currency}))
        for kind, evidence, label, detail_key, values in candidates:
            # Stable references carry the identity across local database ids. New evidence reopens a handled warning.
            version = [(r['ref'], r['date'], str(r['amount'])) for r in history + evidence]
            key = sha256(json.dumps([kind, version, currency], sort_keys=True).encode()).hexdigest()
            alerts.append({'key': key, 'plan_id': item.id, 'label': label, 'name': item.name, 'detail_key': detail_key,
                           'values': values, 'detail': detail_key.format(**values), 'evidence': evidence,
                           'history': history, 'priority': 2, 'href': f'/plan/bill-alerts/{key}', 'action': 'Review',
                           'source_version': version})
    # Two plans naming the same merchant must not produce the same warning twice.
    return list({row['key']: row for row in alerts}.values())
