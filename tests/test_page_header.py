"""One page header: a single .topbar CSS block, and the account header has one Secondary and one ⋯ (batch 004, T10)."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from lightning.ui.web import create_app

STATIC = Path(__file__).resolve().parents[1] / "lightning" / "ui" / "static"


def test_topbar_is_defined_in_one_css_block():
    for name in ("style.css", "style.rtl.css"):
        css = (STATIC / name).read_text(encoding="utf-8")
        assert len(re.findall(r"^\.topbar \{", css, flags=re.M)) == 1, name


def test_the_account_header_has_a_tile_a_figure_strip_two_secondaries_and_a_menu(c, setup):
    accounts, _ = setup
    client = TestClient(create_app(c), base_url="http://127.0.0.1")
    page = client.get(f"/accounts/{accounts['cib'].id}").text
    head = page[page.index('<div class="topbar">'):page.index('<div class="actions page-controls">')]
    start = page.index('<div class="actions page-controls">')
    actions = page[start:page.index("</details>", page.index("More actions", start))]
    assert 'class="inst-tile"' in head and "CIB Current" in head
    assert "Bank account · CIB · EGP" in head
    assert 'class="page-figures"' in head and "Balance" in head
    assert len(re.findall(r'<summary class="btn">', actions)) == 1 and "Money actions" in actions  # the Secondary menu
    assert re.search(r'<a class="btn" href="/accounts/\d+/import">Import statement</a>', actions)  # never buried in ⋯ (owner, 2026-10-30)
    assert len(re.findall(r'class="action-menu"', actions)) == 1
    assert "Import statement" not in actions.split('class="action-menu"')[1]
    for item in ("Adjust balance", "Edit account"):
        assert item in actions.split('class="action-menu"')[1]
    for item in ("Convert currency", "Change ownership", "Bought in instalments"):
        assert item in actions.split('class="action-menu"')[0]


def test_spending_and_investments_bands_carry_their_landscape(c, setup):
    """IV-11AJ5 (A05): the band carries its section's scene at its end, in its own height; others carry none."""
    client = TestClient(create_app(c), base_url="http://127.0.0.1")
    for path in ("/investments", "/birdview/expenses"):
        page = client.get(path).text
        assert '<div class="topbar has-landscape">' in page and page.count("pc-landscape") == 1, path
    assert "pc-landscape" not in client.get(f"/accounts/{setup[0]['cib'].id}").text
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert re.search(r"\.pc-landscape \{[^}]*height:calc\(100% - 70px\)", css)
    rtl = (STATIC / "style.rtl.css").read_text(encoding="utf-8")
    assert "scaleX(-1)" in rtl[rtl.index("pc-landscape"):]
    phone_css = (STATIC / "phone.css").read_text(encoding="utf-8")
    assert re.search(r"phone-hero > \.phone-landscape \{[^}]*height:\s*96px", phone_css)
