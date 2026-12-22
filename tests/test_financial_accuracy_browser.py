"""Browser regressions for financial entry and requests that finish while the user edits."""
import pytest

from test_bulk_action_safety import expect, ui  # noqa: F401


@pytest.mark.parametrize("phone", [False, True])
def test_ambiguous_input_survives_validation(ui, setup, phone):
    page, origin = ui(phone=phone)
    page.goto(f"{origin}/accounts/{setup[0]['cib'].id}/transaction/new")
    amount = page.locator("#popup-amount")
    for text in ("12,50", "12.3.4", "12 50"):
        amount.fill(text)
        expect(amount).to_have_value(text)
        assert not amount.evaluate("field => field.checkValidity()")
    amount.fill("١٢٫٥٠")
    expect(amount).to_have_value("12.50")
    assert amount.evaluate("field => field.checkValidity()")
    amount.fill("")
    amount.press_sequentially("1234567")
    expect(amount).to_have_value("1,234,567")


@pytest.mark.parametrize("phone", [False, True])
def test_latest_target_survives_delayed_response(ui, setup, phone):
    page, origin = ui(phone=phone)
    page.goto(origin + "/investments/targets")
    field = page.locator('[data-target-save] [name="target_weight"]').first
    field.fill("20")
    held = []
    page.route("**/investments/targets", lambda route: held.append(route), times=1)
    with page.expect_request("**/investments/targets"):
        field.press("Enter")
    field.fill("30")
    held[0].continue_()
    expect(page.locator(".targets .save-state")).to_have_text("Saved")
    page.reload()
    expect(field).to_have_value("30")


def test_changed_preview_cannot_be_confirmed(c, setup, ui):
    bank, food = setup[0]["cib"], setup[1]["EXP.PERSONAL.FOOD"]
    txn = c.transactions.record_outflow("2026-09-03", bank.id, "10", food.id, counterparty="Market Cairo")
    page, origin = ui()
    page.goto(f"{origin}/accounts/{bank.id}")
    page.locator(".transaction-select").first.check()
    page.locator("#replace-selected-label").click()
    form = page.locator("#replace-selected-form")
    form.locator("[name=find]").fill("Cairo")
    held = []
    page.route("**/find-replace/preview", lambda route: held.append(route))
    with page.expect_request("**/find-replace/preview"):
        form.get_by_role("button", name="Preview").click()
    form.locator("[name=replace]").fill("Alex")
    held[0].continue_()
    expect(page.locator("dialog.ask-dialog[open]")).to_contain_text("Check them again.")
    assert c.transactions.get(txn.id).counterparty == "Market Cairo"


def test_target_failed_save_is_retryable(ui, setup):
    page, origin = ui()
    page.goto(origin + "/investments/targets")
    field = page.locator('[data-target-save] [name="target_weight"]').first
    field.fill("20")
    page.route("**/investments/targets", lambda route: route.abort(), times=1)
    field.press("Enter")
    status = page.locator(".targets .save-state")
    expect(status).to_contain_text("Could not save")
    expect(field).to_have_value("20")
    field.press("Enter")
    expect(status).to_have_text("Saved")
    page.reload()
    expect(field).to_have_value("20")
