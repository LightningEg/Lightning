"""A complete workbook loaded over a profile in use: compared first, a copy kept, then every record replaced."""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.database.backup import list_backups
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app
from lightning.workflows import replace_records, starter_import
from lightning.workflows.data_export import export_all
from lightning.workflows.workbook_import import prepare_import
from test_starter_import import acct, entry, workbook


@pytest.fixture
def ledger(tmp_path):
    container = build(tmp_path / "mine.db")
    starter_import.confirm(container, workbook([acct("Salary account", bal=5000), acct("Old account", bal=70)], [],
                                               [entry("2026-01-05", "Salary account", "Food & groceries", "Shop", -5)]))
    yield container
    container.db.close()


def _add(c, amount):
    starter_import.confirm(c, workbook([], [], [entry("2026-02-05", "Salary account", "Food & groceries", "Later", amount)]))


def _review(c, data):
    blank = build(":memory:")
    try:
        return replace_records.compare(c, prepare_import(c, data, replacing=True), blank)
    finally:
        blank.db.close()


def _balance(c, name):
    return next(value for label, value in replace_records._balances(c).values() if label == name)


def _hidden(html, name):
    return re.search(rf'name="{name}" value="([^"]*)"', html).group(1)


def test_the_review_compares_balances_and_counts_what_the_file_lacks(ledger):
    data = export_all(ledger, "xlsx")[0]
    _add(ledger, -100)
    before = ledger.db.scalar("SELECT COUNT(*) FROM transactions")
    review = _review(ledger, data)
    assert [(x.name, x.was, x.now) for x in review.lines if x.changed] == [("Salary account", 4895, 4995)]
    assert (review.records_here - review.records_coming, review.missing) == (1, 1)
    assert ledger.db.scalar("SELECT COUNT(*) FROM transactions") == before


def test_replacing_keeps_a_copy_and_this_devices_own_settings(ledger):
    account = next(a for a in ledger.accounts.list() if a.name == "Salary account")
    old = next(a for a in ledger.accounts.list() if a.name == "Old account")
    data = export_all(ledger, "xlsx")[0]
    _add(ledger, -100)
    for key, value in (("appearance_theme", "nile"), ("sms_last_read_ms", "123"),
                       ("sms_account_endings", json.dumps({"0285": account.code, "1111": str(old.id), "9999": "GONE"}))):
        ledger.settings.set(key, value)
    review = _review(ledger, data)
    count, kept = replace_records.replace(ledger, data, review.stamp)
    assert count == ledger.db.scalar("SELECT COUNT(*) FROM transactions") == review.records_coming
    assert _balance(ledger, "Salary account") == 4995
    assert (ledger.settings.get("appearance_theme"), ledger.settings.get("sms_last_read_ms")) == ("nile", "123")
    assert ledger.sms_imports.endings() == {"0285": account.id, "1111": old.id}
    entry_kept = next(b for b in list_backups(kept.parent, ledger.db.path) if b.path == kept)
    assert entry_kept.replaced and entry_kept.pre_upgrade
    copy = build(kept)
    try:
        assert _balance(copy, "Salary account") == 4895
    finally:
        copy.db.close()
    _add(ledger, -1)   # the profile goes on working, with Undo starting afresh
    assert _balance(ledger, "Salary account") == 4994


def test_records_saved_after_the_review_stop_the_replacement(ledger):
    data = export_all(ledger, "xlsx")[0]
    review = _review(ledger, data)
    _add(ledger, -100)
    with pytest.raises(ValueError, match="changed after this review"):
        replace_records.replace(ledger, data, review.stamp)
    assert _balance(ledger, "Salary account") == 4895


def test_nothing_changes_when_no_copy_can_be_kept_or_the_load_fails(ledger, monkeypatch):
    data = export_all(ledger, "xlsx")[0]
    _add(ledger, -100)
    stamp = _review(ledger, data).stamp
    with monkeypatch.context() as patch:
        patch.setattr(type(ledger), "keep_before_replacing", lambda self: None)
        with pytest.raises(ValueError, match="could not save a copy"):
            replace_records.replace(ledger, data, stamp)
    with monkeypatch.context() as patch:
        patch.setattr(replace_records, "_after_load", lambda *_: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            replace_records.replace(ledger, data, stamp)
    assert _balance(ledger, "Salary account") == 4895 and ledger.db.undo is not None


def test_a_whole_year_with_checked_months_is_replaced_by_itself(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "year.db")
    try:
        load_mohab_2026(c)
        bank = next(a for a in c.accounts.list() if a.account_type.value == "BANK")
        c.reconciliation.close(bank.id, "2026-08-31", c.reconciliation.balance(bank.id, "2026-08-31"))
        data = export_all(c, "xlsx")[0]
        before = replace_records._balances(c)
        review = _review(c, data)
        assert not [x for x in review.lines if x.changed] and review.missing == 0
        replace_records.replace(c, data, review.stamp)
        assert replace_records._balances(c) == before
        assert export_all(c, "xlsx")[0] and c.db.one("PRAGMA foreign_key_check") is None
    finally:
        c.db.close()


@pytest.mark.parametrize("phone", [False, True])
@pytest.mark.parametrize("locale", ["en", "ar"])
def test_the_screens_from_upload_to_done(ledger, phone, locale):
    from test_arabic_no_english import _english
    data = export_all(ledger, "xlsx")[0]
    _add(ledger, -100)
    ledger.settings.set("locale", locale)
    ledger.settings.set("first_day_bills", "open")
    app = create_app(ledger)
    if phone:
        from lightning.ui.phone.router import mount_phone
        mount_phone(app)

        @app.middleware("http")
        async def on_phone(request, call_next):
            request.state.phone = True
            return await call_next(request)
    client = TestClient(app)
    assert client.get("/exports/import/copy").status_code == 200
    review = client.post("/exports/import", files={"workbook": ("mine.xlsx", data)})
    assert review.status_code == 200 and (locale == "ar" or "4,895" in review.text)
    assert ("Save a copy, then replace" in review.text) == (locale == "en")
    done = client.post("/exports/import", data={"action": "confirm", "token": _hidden(review.text, "token"),
                                                 "payload": _hidden(review.text, "payload")})
    assert done.status_code == 200 and ("Your records are replaced" in done.text or "سجلاتك اتبدلت" in done.text)
    assert _balance(ledger, "Salary account") == 4995 and ledger.settings.get("first_day_bills") == "none"
    if locale == "ar":
        names = {"Salary account", "Old account"}
        assert not _english(review.text, names) and not _english(done.text, names)


def test_in_a_real_profile_the_copy_is_one_tap_away(tmp_path):
    from test_profile_app import create
    from test_way_back import App
    app = App(tmp_path / "profiles")
    try:
        create(app.client, "Mohab")
        run = app.client.portal.call
        c = app.session.container
        run(starter_import.confirm, c, workbook([acct("Salary account", bal=5000)]))
        data = run(export_all, c, "xlsx")[0]
        run(_add, c, -100)
        session = _hidden(app.client.get("/exports/import/copy").text, "__session")
        review = app.client.post("/exports/import", files={"workbook": ("mine.xlsx", data)}, data={"__session": session})
        assert "Check your balances" in review.text, review.text[-600:]
        done = app.client.post("/exports/import", data={"action": "confirm", "__session": session, "token": _hidden(review.text, "token"),
                                                         "payload": _hidden(review.text, "payload")})
        assert run(_balance, c, "Salary account") == 5000
        link = re.search(r'href="(/profiles/back\?copy=[^"]+)"', done.text).group(1)
        page = app.client.get(link)
        assert "Before you replaced your records" in page.text
        app.back(page)
        assert run(_balance, app.session.container, "Salary account") == 4900
    finally:
        app.close()


def test_a_long_list_of_changed_accounts_folds_after_four(ledger):
    data = export_all(ledger, "xlsx")[0]
    starter_import.confirm(ledger, workbook([acct(f"Bank {n}", bal=100 * n) for n in range(1, 8)]))
    review = _review(ledger, data)
    assert [x.name for x in review.lines] == ["Bank 7", "Bank 6", "Bank 5", "Bank 4"]
    assert [x.name for x in review.more] == ["Bank 3", "Bank 2", "Bank 1"] and review.unchanged == 2
