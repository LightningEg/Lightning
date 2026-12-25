"""A damaged, locked or wrong file is refused in words on every upload box, never with an error page."""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from lightning.core.errors import ValidationError
from lightning.market.packs import read_zip
from lightning.market.bundle import MarketFile, MarketFileError
from lightning.statement_files import _excel_workbook
from lightning.ui.web import create_app


def _workbook() -> bytes:
    book = Workbook()
    for row in range(400):
        book.active.append([row, f"line {row * 7919}", row * 3])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _changed(data: bytes, kind: str) -> bytes:
    """`data` with every entry damaged inside, marked as locked with a password, or packed in an unknown way."""
    out = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries, directory = archive.infolist(), archive.start_dir
    for entry in entries:
        start = entry.header_offset + 30 + len(entry.filename.encode())
        if kind == "damaged":
            out[start:start + 8] = b"\xff" * 8
        elif kind == "locked":
            out[entry.header_offset + 6] |= 1
    at = directory
    while out[at:at + 4] == b"PK\x01\x02":
        if kind == "locked":
            out[at + 8] |= 1
        elif kind == "unknown":
            out[at + 6] = 151
        at += 46 + sum(int.from_bytes(out[at + i:at + i + 2], "little") for i in (28, 30, 32))
    return bytes(out)


@pytest.mark.parametrize("kind", ["damaged", "locked", "unknown"])
def test_a_workbook_or_zip_that_cannot_be_read_is_refused_in_words(c, kind):
    data = _changed(_workbook(), kind)
    client = TestClient(create_app(c), headers={"origin": "http://testserver"})
    for path in ("/exports/starter", "/exports/import"):
        reply = client.post(path, files={"workbook": ("mine.xlsx", data)})
        assert reply.status_code == 400 and "Choose a valid Excel .xlsx workbook" in reply.text, path
    for read in (read_zip, MarketFile.from_zip):
        with pytest.raises(MarketFileError, match="not a Lightning market file"):
            read(data)
    with pytest.raises(ValidationError, match="could not be read"), _excel_workbook(data):
        pass


def test_an_excel_file_in_the_price_csv_box_is_refused_in_words(c):
    client = TestClient(create_app(c), headers={"origin": "http://testserver"})
    for data in (_workbook(), b"Symbol,Price\nCOMI,\"" + b"9" * 200_000 + b"\"\n"):
        reply = client.post("/investments/prices/csv", files={"file": ("prices.csv", data)})
        assert reply.status_code == 200 and "column naming the investment" in reply.text


def test_a_price_file_with_old_mac_line_ends_is_read():
    from types import SimpleNamespace

    from lightning.assets.price_csv import read_prices

    asset = SimpleNamespace(id=7, name="CIB", ticker="COMI")
    rows = read_prices(b"Symbol,Date,Price\rCOMI,2026-12-01,95.5\r", [asset], "2026-12-24")
    assert [(asset_id, str(price)) for asset_id, _day, price in rows.matched] == [(7, "95.5")]
