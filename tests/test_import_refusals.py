"""What a person is told when the file they pick for import is not one Lightning can load, or holds more than it reads."""
from __future__ import annotations

import ast
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook

from lightning.bootstrap import build
from lightning.ui.i18n import ARABIC_UI, translate
from lightning.workflows import ask_ai_words, starter_import, starter_result
from lightning.workflows.data_export import export_all
from lightning.workflows.workbook_import import prepare_import, read_workbook, workbook_kind
from test_starter_import import acct, entry, workbook

ROOT = Path(__file__).resolve().parents[1] / "lightning" / "workflows"


@pytest.fixture
def ledger():
    container = build(":memory:")
    yield container
    container.db.close()


def _book(**sheets):
    book = Workbook()
    book.remove(book.active)
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    return _bytes(book)


def _bytes(book):
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _edited(data, change):
    book = load_workbook(BytesIO(data))
    change(book)
    return _bytes(book)


def _saved_copy():
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name in ("manifest.json", "keys.json", "profile.db"):
            archive.writestr(name, "{}")
    return out.getvalue()


@pytest.mark.parametrize("data, says", [
    (_book(**{ask_ai_words.SHEETS["start"][0]: [["Read this"]], "Accounts": [["Account", "Type"]]}), "for asking an AI app"),
    (_book(**{ask_ai_words.SHEETS["start"][1]: [["Read this"]]}), "for asking an AI app"),
    (_book(Sheet1=[["Date", "Amount"], ["2026-01-01", -5]]), "does not know this workbook"),
    (b"Date,Description,Amount\n2026-01-01,Shop,-5\n", "CSV file"),
    ("\ufeffالتاريخ;المبلغ\n2026-01-01;5\n".encode(), "CSV file"),
    (_saved_copy(), "saved copy of a whole profile"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600, "password"),
    (b"", "Choose a valid Excel .xlsx workbook"),
    (b"\x93\x11" * 400, "Choose a valid Excel .xlsx workbook"),
])
def test_a_file_picked_by_mistake_is_named_with_what_to_do(data, says):
    with pytest.raises(ValueError, match=re.escape(says)) as refused:
        workbook_kind(data)
    assert not re.search("[A-Za-z]{6}", translate(str(refused.value), "ar"))


def test_a_full_copy_in_a_used_profile_says_what_to_do(ledger):
    full = export_all(ledger, "xlsx")[0]
    starter_import.confirm(ledger, workbook([acct("Bank")]))
    with pytest.raises(ValueError, match="skip its setup questions"):
        prepare_import(ledger, full)


def test_what_the_starter_workbook_does_not_read_is_listed_and_handed_back(ledger):
    def extra(book):
        book["Entries"].cell(1, 12, "Tags")
        book["Entries"].cell(2, 12, "trip")
        book["Entries"].cell(1, 13, "Blank")
        book.create_sheet("Investments").append(["Gold"])
        book.create_sheet("Empty")
    data = _edited(workbook([acct("Bank")], [], [entry("2026-01-05", "Bank", "Food & groceries", "Shop", -5)]), extra)
    preview = starter_import.prepare(ledger, data)
    assert {p.name for p in preview.problems} == {"Investments", "Entries › Tags"}
    result = starter_import.confirm(ledger, data)
    assert (result.accounts[0].status, len(result.entries)) == ("new", 1)
    back = read_workbook(starter_result.result_for(ledger, result))
    assert {row[2] for row in back["Not imported"][1:]} == {"Investments", "Entries › Tags"}
    assert not starter_import.prepare(ledger, starter_result.result_for(ledger, result)).problems  # its own sheets are known


def test_a_starter_workbook_needs_only_what_it_uses(ledger):
    data = _book(Accounts=[["Name", "Type", "Opening balance", "Opening date"], ["Bank", "Bank account", 100, "2026-01-01"]],
                 Entries=[["Date", "Account", "Category", "Amount"], ["2026-01-05", "Bank", "Food & groceries", -5]])
    assert workbook_kind(data) == "starter"
    preview = starter_import.prepare(ledger, data)
    assert not preview.problems and len(preview.entries) == 1
    with pytest.raises(ValueError, match="no Amount column"):
        starter_import.prepare(ledger, _book(Entries=[["Date", "Account", "Category"], ["2026-01-05", "Bank", "Food"]]))


def _said():
    """Every sentence the import modules can refuse with, each hole as 7 (IV-3BD2 reads only the app's own errors)."""
    for name in ("workbook_import.py", "starter_import.py", "replace_records.py"):
        for node in ast.walk(ast.parse((ROOT / name).read_text("utf-8"))):
            if not (isinstance(node, ast.Call) and node.args):
                continue
            called = getattr(node.func, "id", "") or getattr(node.func, "attr", "")
            if called == "ValueError" or (called == "append" and getattr(node.func.value, "id", "") == "problems"):
                arg = node.args[0]
                if isinstance(arg, ast.Constant):
                    yield name, node.lineno, arg.value
                elif isinstance(arg, ast.JoinedStr):
                    yield name, node.lineno, "".join(v.value if isinstance(v, ast.Constant) else "7" for v in arg.values)


def test_every_import_refusal_has_arabic():
    missing = [f"{n}:{line} {text}" for n, line, text in _said()
               if text not in ARABIC_UI and not re.search("[؀-ۿ]", translate(text, "ar"))]
    assert not missing, "\n".join(missing)
