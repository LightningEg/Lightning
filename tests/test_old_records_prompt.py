"""The prompt a person gives their own AI app to turn old records into the starter workbook (NF-7AC): what it asks for is
what the import reads, in both languages."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.ui.web import create_app
from lightning.workflows import starter_import as si
from lightning.workflows.ai_prompts import import_categories, old_records_prompt
from lightning.workflows.starter_workbook import HEADERS
from test_starter_import import acct, entry, workbook


@pytest.mark.parametrize("arabic", [False, True])
def test_the_prompt_names_the_import_s_own_sheets_headings_types_and_currency(c, arabic):
    text = old_records_prompt(c.categories.tree(), "SAR", arabic=arabic)
    for name, headings in HEADERS.items():
        assert f"{name}: {' | '.join(headings)}" in text
    assert "SAR" in text and "EGP" not in text and not re.search(r"\{\w+\}", text)
    types = si._type_lookup()
    assert all(word in text and word.casefold() in types for word in ("Bank account", "Cash", "Brokerage"))
    assert all(word.title() in text for word in si.GROUP_PARENT)


def test_every_category_in_the_prompt_is_one_the_import_can_place(c):
    parent = c.categories.get_by_code("EXP.PERSONAL")
    c.categories.create(parent.id, "قهوة", "COFFEE")
    spending, income = import_categories(c.categories.tree())
    assert "قهوة" in spending and "Salary" in income and "Personal / Transportation" in spending
    assert not {"Adjustment", "Internal transfers", "Loan payments"} & {*spending, *income}
    rows = [entry("2026-01-05", "Bank", name, "", -5) for name in spending] + [entry("2026-01-05", "Bank", name, "", 5) for name in income]
    preview = si.prepare(c, workbook([acct("Bank")], entries=rows))
    assert [r.error for r in preview.problems] == [] and preview.count("entries", si.NEW) == len(rows)


def test_the_prompt_follows_the_app_s_language(c):
    client = TestClient(create_app(c))
    assert "STEP 1: READ, THEN ASK" in client.get("/exports/import").text
    c.settings.set("locale", "ar")
    page = client.get("/exports/import").text
    assert "الخطوة ١: اقرا وبعدين اسأل" in page and "STEP 1" not in page and "هات سجلاتك القديمة" in page
