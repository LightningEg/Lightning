"""Minimal, in-memory OOXML writer for local analysis exports (no temporary plaintext files)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape, quoteattr


MAX_ROWS = 1_048_576
MAX_CELL_TEXT = 32_767


def _column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def clean_text(value: str) -> str:
    # XML 1.0 disallows these control characters. Keep tabs and line breaks as data.
    return "".join(char for char in value
                   if char in "\t\n\r" or 0x20 <= ord(char) <= 0xD7FF
                   or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF)


def _cell(value, ref: str, style: int = 0) -> str:
    style_attr = f' s="{style}"' if style else ""
    if value is None:
        return f'<c r="{ref}"{style_attr}/>'
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"{style_attr}><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int, float, Decimal)):
        return f'<c r="{ref}"{style_attr}><v>{value}</v></c>'
    text = clean_text(str(value))
    if len(text) > MAX_CELL_TEXT:
        raise ValueError("A cell contains more text than Excel can store (32,767 characters). Shorten that note and prepare the export again.")
    # inlineStr is always data, including strings beginning with =, +, - or @.
    return f'<c r="{ref}" t="inlineStr"{style_attr}><is><t xml:space="preserve">{escape(text)}</t></is></c>'


def _worksheet(headers: list[str], rows: list[tuple], widths: list[int]) -> bytes:
    if len(rows) + 1 > MAX_ROWS:
        raise ValueError("This period has more rows than one Excel sheet can hold. Narrow the period and prepare the export again; no records were truncated.")
    widths = [min(54, max(12, len(str(header)) + 3,
                  max((max((len(part) for part in str(row[i] or "").splitlines()), default=0)
                       for row in rows if i < len(row)), default=0) + 2))
              for i, header in enumerate(headers)]
    max_col = max(1, len(headers))
    max_row = max(1, len(rows) + 1)
    cols = "".join(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
                   for i, width in enumerate(widths, 1))
    output = [('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
               'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">')]
    output.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
                  'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
    output.append(f'<cols>{cols}</cols>')
    output.append('<sheetData>')
    output.append('<row r="1">' + "".join(_cell(value, f"{_column_name(i)}1", 1)
                                           for i, value in enumerate(headers, 1)) + '</row>')
    for row_number, row in enumerate(rows, 2):
        output.append(f'<row r="{row_number}">')
        output.extend(_cell(value, f"{_column_name(i)}{row_number}",
                            2 if isinstance(value, Decimal) else 0)
                      for i, value in enumerate(row, 1))
        output.append('</row>')
    output.append('</sheetData>')
    if rows:
        output.append(f'<autoFilter ref="A1:{_column_name(max_col)}{max_row}"/>')
    output.append('</worksheet>')
    return "".join(output).encode("utf-8")


def _check_names(names: list[str]) -> None:
    if not names or len(set(name.casefold() for name in names)) != len(names) or any(
            not name or len(name) > 31 or any(ch in name for ch in '[]:*?/\\') for name in names):
        raise ValueError("Workbook sheet names must be unique and at most 31 characters.")


PLAIN_STYLES = (
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00####"/></numFmts>'
    '<fonts count="1"><font><sz val="11"/><color rgb="FF000000"/><name val="Arial"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf>'
    '</cellXfs>')


def tabular_workbook_bytes(sheets: list[tuple[str, list[str], list[tuple], list[int]]]) -> bytes:
    """An inline-text workbook, for complete local data exports with any set of tables."""
    return _package([name for name, *_ in sheets], (_worksheet(headers, rows, widths) for _, headers, rows, widths in sheets),
                    PLAIN_STYLES)


# ---------------------------------------------------------------------------- a workbook made to be read
@dataclass
class Page:
    """A sheet of written lines: (style, text), style being h1, h2 or p."""
    name: str
    lines: list[tuple[str, str]]


@dataclass
class Table:
    """A sheet with a heading row, a format for each column (text, money, exact, percent, date, whole) and, if it has
    one, a last row of totals."""
    name: str
    headers: list[str]
    formats: list[str]
    rows: list[tuple]
    total: tuple | None = None


_FORMATS = {"text": 0, "money": 3, "exact": 164, "percent": 9, "date": 165, "whole": 3}
_KINDS = [*_FORMATS, *(f"total-{name}" for name in _FORMATS), "head", "h1", "h2", "p"]
_STYLE = {kind: i for i, kind in enumerate(_KINDS)}
_EXCEL_EPOCH = date(1899, 12, 30)


def _report_styles() -> str:
    fonts = ['<sz val="11"/><color rgb="FF0B2342"/><name val="Arial"/>', '<b/><sz val="11"/><color rgb="FF0B2342"/><name val="Arial"/>',
             '<b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Arial"/>', '<b/><sz val="16"/><color rgb="FF0B2342"/><name val="Arial"/>']
    fills = ['<patternFill patternType="none"/>', '<patternFill patternType="gray125"/>',
             *(f'<patternFill patternType="solid"><fgColor rgb="{colour}"/><bgColor indexed="64"/></patternFill>'
               for colour in ("FF0B2342", "FFDFF0E8"))]
    looks = {"head": (0, 2, 2), "h1": (0, 3, 0), "h2": (0, 1, 3), "p": (0, 0, 0)}
    xfs = []
    for kind in _KINDS:
        total, plain = kind.startswith("total-"), kind.removeprefix("total-")
        number, font, fill = looks.get(kind) or (_FORMATS[plain], int(total), 3 if total else 0)
        wrap = ' wrapText="1"' if kind in looks or plain == "text" else ""
        xfs.append(f'<xf numFmtId="{number}" fontId="{font}" fillId="{fill}" borderId="0" xfId="0" applyNumberFormat="1" '
                   f'applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="{"center" if kind == "head" else "top"}"{wrap}/></xf>')
    return ('<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00####"/><numFmt numFmtId="165" formatCode="yyyy\\-mm\\-dd"/></numFmts>'
            f'<fonts count="{len(fonts)}">' + "".join(f"<font>{font}</font>" for font in fonts) + "</fonts>"
            f'<fills count="{len(fills)}">' + "".join(f"<fill>{fill}</fill>" for fill in fills) + "</fills>"
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            f'<cellXfs count="{len(xfs)}">' + "".join(xfs) + "</cellXfs>")


def _shown(value, kind: str) -> int:
    """How many characters wide a cell reads."""
    if value is None:
        return 0
    if isinstance(value, Decimal):
        return 5 if kind == "percent" else len(f"{value:,.{2 if kind == 'exact' else 0}f}")
    return 10 if isinstance(value, date) else max((len(line) for line in str(value).splitlines()), default=0)


def _report_sheet(sheet: Page | Table, rtl: bool) -> bytes:
    view = ' rightToLeft="1"' if rtl else ""
    head = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">')
    if isinstance(sheet, Page):
        rows = "".join(f'<row r="{n}">{_cell(text, f"A{n}", _STYLE[style])}</row>' for n, (style, text) in enumerate(sheet.lines, 1))
        return (f'{head}<sheetViews><sheetView{view} showGridLines="0" workbookViewId="0"/></sheetViews>'
                f'<cols><col min="1" max="1" width="96" customWidth="1"/></cols><sheetData>{rows}</sheetData></worksheet>').encode()
    body = [*sheet.rows, *([sheet.total] if sheet.total else [])]
    if len(body) + 1 > MAX_ROWS:
        raise ValueError("This period has more rows than one Excel sheet can hold. Narrow the period and prepare the export again; no records were truncated.")
    out = [head, f'<sheetViews><sheetView{view} workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>']
    for i, (header, kind) in enumerate(zip(sheet.headers, sheet.formats), 1):
        width = min(54, max(11, min(18, len(header) + 2), max((_shown(row[i - 1], kind) for row in body), default=0) + 3))
        out.append(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
    out.append('</cols><sheetData><row r="1">' + "".join(
        _cell(header, f"{_column_name(i)}1", _STYLE["head"]) for i, header in enumerate(sheet.headers, 1)) + "</row>")
    for n, row in enumerate(body, 2):
        prefix = "total-" if sheet.total and n == len(body) + 1 else ""
        out.append(f'<row r="{n}">' + "".join(
            _cell((value - _EXCEL_EPOCH).days if isinstance(value, date) else value, f"{_column_name(i)}{n}", _STYLE[prefix + kind])
            for i, (value, kind) in enumerate(zip(row, sheet.formats), 1)) + "</row>")
    out.append("</sheetData>")
    if sheet.rows:                                    # the totals row stays outside the filter, so filtering never hides it
        out.append(f'<autoFilter ref="A1:{_column_name(len(sheet.headers))}{len(sheet.rows) + 1}"/>')
    return ("".join(out) + "</worksheet>").encode()


def report_workbook_bytes(sheets: list[Page | Table], rtl: bool = False) -> bytes:
    """A workbook for a person (or their AI tool) to read: bold headings, dates and percents as Excel's own, totals marked."""
    return _package([sheet.name for sheet in sheets], (_report_sheet(sheet, rtl) for sheet in sheets), _report_styles())


def _package(names: list[str], worksheets, styles: str) -> bytes:
    """The .xlsx around finished worksheets, in memory."""
    _check_names(names)
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        content_overrides = ''.join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(names) + 1))
        archive.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + content_overrides + '</Types>'))
        archive.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'))
        entries = ''.join(f'<sheet name={quoteattr(name)} sheetId="{i}" r:id="rId{i}"/>'
                          for i, name in enumerate(names, 1))
        archive.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{entries}</sheets></workbook>'))
        rel_entries = ''.join(
            f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(names) + 1))
        rel_entries += (f'<Relationship Id="rId{len(names)+1}" '
                        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
        archive.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{rel_entries}</Relationships>'))
        archive.writestr("xl/styles.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            + styles + '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'))
        for i, worksheet in enumerate(worksheets, 1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", worksheet)
    return output.getvalue()
