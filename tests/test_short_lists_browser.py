"""A list shows five, and Other opens the rest (owner, 2026-12-24): Add's pickers, a form's picker, Payees and Categories."""
import pytest

from tests.test_phone_add_browser import phone  # noqa: F401  the sample household on a phone, in a real browser


def _add(page, host):
    page.goto(host.origin + "/home")
    page.locator("a.phone-add").tap()
    page.wait_for_selector("#popup-amount")


@pytest.mark.parametrize("name", ["payee", "category"])
def test_adds_lists_open_on_five_and_other_opens_the_rest(phone, name):  # noqa: F811
    page, host = phone
    _add(page, host)
    page.locator(f'.add-tile[data-open="{name}"]').tap()
    options = page.locator("[data-choices] button")
    assert options.count() == 6
    rest = int(options.last.inner_text().split("·")[1])
    first = options.all_inner_texts()[:5]
    options.last.tap()
    assert options.count() == 5 + rest and options.all_inner_texts()[:5] == first
    assert page.locator("[data-choices] [data-other]").count() == 0


def test_search_still_finds_what_other_holds(phone):  # noqa: F811
    page, host = phone
    _add(page, host)
    page.locator('.add-tile[data-open="payee"]').tap()
    page.locator("[data-pane='pick'] [data-find]").fill("kazyon")
    page.locator("[data-choices] button", has_text="Kazyon").first.tap()
    assert page.input_value("#popup-counterparty") == "Kazyon"
    assert page.input_value("#popup-category")   # its usual category came with it


def test_the_bank_list_is_short_and_has_no_shops(phone):  # noqa: F811
    page, host = phone
    page.goto(host.origin + "/accounts/new")
    page.locator("#institution").press("ArrowDown")
    options = page.locator(".counterparty-option:visible")
    options.nth(5).wait_for()
    assert options.count() == 6 and "Other" in options.last.inner_text()
    options.last.tap()
    names = options.all_inner_texts()
    assert len(names) > 40 and not any("adidas" in name for name in names)


@pytest.mark.parametrize("path, search", [("/counterparties", None), ("/categories", "#category-search")])
def test_payees_and_categories_keep_the_rest_under_other(phone, path, search):  # noqa: F811
    page, host = phone
    page.goto(host.origin + path)
    group = page.locator(".phone-section").first
    rows = group.locator(".phone-sheet-summary:visible")
    extra = 1 if search else 0   # Add category
    assert rows.count() == 5 + extra
    group.locator("[data-other] > summary").tap()
    assert rows.count() > 8
    if search:
        group.locator("[data-other] > summary").tap()
        page.locator(search).fill("taxes")
        assert page.locator(".phone-sheet-summary:visible", has_text="Taxes").count() == 1
