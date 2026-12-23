---
name: no-bare-text
description: Find everything that can be pressed but looks like plain or underlined text, on every page, phone and PC, and give it the app's style: a row, a mint pill or a button. Use when the owner says something has no button or no style, after adding a link or an action, or before a release.
---

# No bare text

Tool-neutral. Owner rule, 2026-12-23 (guideline A03.3, A10.1, C08.2): a way on is never plain words.

## Steps

1. **Measure.** Together: `python tools/look_check.py bare` and `python tools/look_check.py bare --pc`. Each line gives the words, the element and its parent, and the pages.
2. **Pick the style by its place.**
   | Where it stands | Give it |
   |---|---|
   | The end of a phone page, or alone on the page | A row in a card: `<div class="phone-section phone-rows"><a class="phone-row">` with `row_icon(name, 'plain')` (`partials/rows.html`), a title, one short line, and `chevron()` |
   | A short link in a card or after a line, phone or PC | A mint pill: `class="pill-link"` (rose with `neg` when it needs you) |
   | Several short links together | Pills in `<p class="pill-row">`, no "·" between them |
   | Beside other buttons | `class="btn"` |
   | A fold that opens | Its own chevron, or the pill |
   | A name in a table, or a row's name | It stays a link |
3. **Words.** Title and short line say what is there now, not "Change it": "Unused money", "Stays in your accounts". No new sentence on the page. Drop the sentence the row replaces. Put each new string in Arabic (skill `arabic-check`) and take out the ones nothing uses.
4. **A look the owner has not seen is mocked up first** (AGENTS.md, section 4). Rows and pills as above are already approved.
5. **Repeat the walk until it says 0**, look at one picture of each kind, and run `tests/test_look_browser.py`. A false alarm is taught to the tool (`BARE` in `tools/look_check.py`), with its reason.
