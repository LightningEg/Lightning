"""IV-11AB (r59, the owner's PC Money round: would a user like it, and is it easy?): Transactions leads with this
month's money in and out; its button says what it does; a note shows whole under the payee; chart months read as
words ("Oct 2026"); Investments has one compared line, no zero rows and whole big unit prices."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-04")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c, TestClient(create_app(c))
    c.db.close()


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_transactions_lead_with_this_month_and_say_what_the_button_does(pc):
    """P1, P2: money in and out this month against last month by today; Add a transaction; no estimate date on a new row."""
    c, client = pc
    html = client.get("/transactions").text
    head = _text(html[html.index('class="page-title"'):html.index("</div>", html.index('class="page-title"'))])
    assert re.search(r"This month: \+[\d,]+ in · [\d,]+ out", head) and "Last month by today:" in head
    assert "transactions." not in head
    assert '<label class="btn primary" for="counterparty">Add a transaction</label>' in html
    assert ">Choose an account<" not in html
    new_row = html[html.index('id=counterparty') - 3000:html.index('id=counterparty')]
    assert "estimate-date-disclosure" not in new_row


def test_a_note_shows_whole_in_its_own_column(pc):
    """P3: a note is never cut. It has its own column again (owner, 2026-12-31) and a long one wraps there."""
    c, client = pc
    html = client.get("/transactions").text
    assert "<th>Notes</th>" in html and 'class="col-notes"' in html
    assert re.search(r'<td class="register-note-line">[^<]*instalment', html)
    css = open("lightning/ui/static/style.css", encoding="utf-8").read()
    assert ".main .register-rows .register-note-line { white-space:normal; overflow-wrap:anywhere;" in css


def test_chart_months_read_as_words(pc):
    """P4 (owner, 2026-12-05): "Oct 2026", then "Nov", "Dec"; never month numbers. The year sits under its month
    (owner, 2026-12-23), so the labels never overlap in a narrow window."""
    c, client = pc
    acct = next(a for a in c.accounts.list() if a.name == "CIB Payroll")
    html = client.get(f"/accounts/{acct.id}").text
    axis = html[html.index('class="chart-x"'):][:1500]
    assert re.search(r'%">(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)<small class="chart-year">20\d\d<', axis)
    assert not re.search(r'%">\d\d<', axis)


def test_investments_say_it_once(pc):
    """P5: one compared line under the value, no part of 0, whole EGP on a big unit price, the disclaimer behind ?."""
    c, client = pc
    waiting = client.get("/investments").text   # IV-11AL2: the sample's dollar rate is too old, so the page says what to add
    assert "Add the dollar rate" in waiting and 'id="what-changed"' not in waiting
    c.fx.save("USD", "2026-12-01", "50")
    html = client.get("/investments").text
    assert "Add the dollar rate" not in html
    assert "Holdings value change" not in html.split('id="what-changed"')[0] or "excluding" in html
    changed = html[html.index('id="what-changed"'):html.index("</section>", html.index('id="what-changed"'))]
    assert not re.search(r"<b[^>]*>[+−]?0 EGP</b>", changed)
    assert '<p class="muted small">This explains what happened.' not in changed and 'data-tip="This explains what happened.' in changed
    assert not re.search(r">\d{1,3}(,\d{3})+\.\d\d<", html.split('id="holdings-table"')[1].split("</table>")[0])
