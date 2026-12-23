---
name: no-gray-no-pale-blue
description: Find every field, tab strip, chip, button or tray filled with gray, pale blue or another colour the owner has ruled out, on every page, phone and PC, and move it to the mint tokens without touching data colours or paid themes. Use when the owner dislikes a fill colour, after adding a control, or before a release.
---

# No gray, no pale blue

Tool-neutral. Owner rule, 2026-12-23 (guideline A03 Mint): what you touch is mint. Gray, pale blue and white wells were each tried and disliked.

## Steps

1. **Measure.** Together: `python tools/look_check.py fills` and `python tools/look_check.py fills --pc`. Each line gives the colour, the element and the pages.
2. **Give it the token for its job** (`:root` in `style.css`), never a hex value:
   | What it is | Token |
   |---|---|
   | The strip behind tabs, segments or a month | `--strip`, its words `--strip-ink` |
   | The chosen tab | `--strip-on`, its words `--strip-on-ink` |
   | A field, or a small pill | `--field` (`--field-focus` in focus), the hint `--placeholder` |
   | A small button on the phone, a calendar's day, a plain icon's circle, a hover | `--hover` (`--c-well` and `--v2-pill` on the phone) |
3. **Leave data alone.** `--track` is the empty part of a meter. Azure means money you hold (A03), so its icon circles and the transfer mark stay. Heat-map cells and an off switch stay.
4. **Themes keep their own look.** Each token has its theme value in `theme-surfaces.css`; a new one needs one there too, or a dark theme gets a mint box. Check one dark theme.
5. **Contrast.** Words on the fill need 4.5 to 1 (`tests/test_field_well.py` has the sum). Muted text fails on `--field`: use Ink 2 or `--placeholder`.
6. **Another colour is the owner's choice.** Mock up three or four on real pages and ask in the question dialog; then change the tokens, the guideline (both languages and *Versions*) and the tests together.
7. **Rebuild the CSS** (skill `guideline-audit`, step 6), repeat the walks until both say 0, and run `tests/test_look_browser.py tests/test_brand_audit.py`.
