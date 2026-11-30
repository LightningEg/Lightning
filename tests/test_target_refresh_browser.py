"""Investment target controls still work after each save replaces their rows."""
import pytest

from test_bulk_action_safety import ui  # noqa: F401 (shared browser fixture)


@pytest.mark.parametrize("phone", [False, True])
def test_target_controls_work_after_in_place_refresh(ui, setup, phone):
    from playwright.sync_api import expect

    page, origin = ui(phone=phone)
    page.goto(origin + "/investments/targets")
    forms = page.locator("[data-target-save]")
    for index, value in enumerate(("20", "30")):
        row = forms.nth(index)
        field = row.locator('[name="target_weight"]')
        field.fill(value)
        field.press("Enter")
        expect(forms.nth(index + 1).locator('[name="target_weight"]')).to_be_focused()
        expect(field).to_have_value(value)
        expect(row.locator(".pct-stepper")).to_have_count(1)
    page.reload()
    expect(forms.nth(0).locator('[name="target_weight"]')).to_have_value("20")
    expect(forms.nth(1).locator('[name="target_weight"]')).to_have_value("30")
