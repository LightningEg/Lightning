"""Investment target controls still work after each save replaces their rows."""
from test_bulk_action_safety import ui  # noqa: F401 (shared browser fixture)


def test_target_controls_work_after_in_place_refresh(ui, setup):
    from playwright.sync_api import expect

    page, origin = ui()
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


def test_the_phone_edits_the_three_targets_together_and_they_always_make_100(ui, setup):
    from playwright.sync_api import expect

    page, origin = ui(phone=True, screens=True)
    page.goto(origin + "/investments/targets/edit")
    shares = lambda: [float(field.input_value()) for field in page.locator(".rv-step3 input").all()]  # noqa: E731
    assert sum(shares()) == 100
    for i in (0, 1, 2):
        for by in ("1", "-1", "-1"):
            page.locator(".rv-step3").nth(i).locator(f"[data-step='{by}']").click()
            assert sum(shares()) == 100
    box = page.locator(".rv-split").bounding_box()
    for _ in range(3):
        page.locator(".rv-step3").nth(1).locator("[data-step='-1']").click()
    assert shares()[1] == 0   # both handles on one spot: they part the way the finger goes
    for i, at in ((1, .3), (1, .6)):
        handle = page.locator(f"[data-handle='{i}']").bounding_box()
        page.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + 40)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] * at, handle["y"] + 40, steps=5)
        page.mouse.up()
    assert shares() == [30, 30, 40]
    page.locator("[data-handle='0']").press("ArrowRight")
    assert shares() == [31, 29, 40]
    page.get_by_role("button", name="Save").click()
    page.wait_for_url("**/investments/targets")
    page.locator(".phone-flash:visible").wait_for()
    page.goto(origin + "/investments/targets/edit")
    assert shares() == [31, 29, 40]
    expect(page.get_by_role("button", name="Remove targets")).to_be_visible()
