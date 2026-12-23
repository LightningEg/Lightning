---
name: nothing-out-of-bounds
description: Find and fix words, figures and charts that spill out of their tile, card, button or cell, on every page, phone and PC, English and Arabic, at narrow widths and with seven-digit figures. Use when the owner says something is out of bounds, cut off or overlapping, after adding a tile, chart or big figure, or before a release.
---

# Nothing out of bounds

Tool-neutral. A figure that fits today's sample breaks for someone with a flat and gold, so measure with big figures.

## Steps

1. **Measure.** Four walks, at the same time, about a minute each:
   `python tools/look_check.py fit --big`, the same with `--width 320`, with `--arabic`, and with `--pc`. Each line names the words, how many pixels they spill, the element and the pages. Add `--shots <folder>` for pictures and `--only /money,/home` to repeat a few pages.
2. **Look before you fix.** Open the picture of each kind of finding once. Words hidden on purpose for screen readers, or a mark that only touches its neighbour, is a false alarm: teach the tool (`FIT` in `tools/look_check.py`), never the page.
3. **Fix the kind, not the page.** In order of preference:
   - The tile gives way: let words wrap, let a flex child shrink (`min-width: 0`), let a button grow with its words.
   - The figure gives way: on the phone wrap it in `fit_figure` (`templates/phone/partials/fit.html`); it shrinks a long figure to its tile and leaves a short one at full size. Its parent needs `container-type: inline-size`.
   - The chart gives way: an axis takes its width from its longest tick (`--axis` in `partials/charts.html`), never a fixed margin.
   - Never cut a figure with "…", never `overflow: hidden` over a figure, never drop digits.
4. **Rebuild the CSS** (skill `guideline-audit`, step 6), then repeat the four walks until each says 0.
5. **Keep it.** `tests/test_look_browser.py` walks the main pages in CI. A page of a new kind joins its list.
