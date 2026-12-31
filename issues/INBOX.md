# Inbox

Things seen, not yet planned. One line each: date, pillar, what and where (a page, a file, a test). Rules:
[AGENTS.md](../AGENTS.md) section 3.

- A line costs nothing and promises nothing. It becomes an item only when someone starts it or the owner picks it.
- Fixed in the same sitting? Fix it and delete the line; it never needs an item.
- Wrong money or lost data is never a line: it gets an item at once.
- Lines older than 30 days that nobody picked are deleted in the next plan sweep.

## Lines
- **The Arabic phone guideline has gaps (feel, 2026-12-23, docs sweep):** `guideline/phone-ar.html` links to C05, C07, C09 and C10 but holds none of them, and the Arabic *Versions* tables stop at 3.44. The English documents govern meanwhile.
- **Transactions for every account formats rows it does not show (understand, 2026-12-22, bug hunt):** once a monthly value update exists, `routes/register.py` skips `matched_statement_page` and builds every row (0.17 s with 7,800 entries).
- **Match your columns, amount choice clipped (plan, 2026-12-22, same walk):** at 390 px the picked *In and out columns* pill cuts its first letter and touches its neighbours.
- **Placing import rows repeats itself (plan, 2026-12-22, same walk):** each group on the phone says *Needs you* twice and offers *Transfer across currencies* on pound rows.
- **Plan counts a balance typed today as one to update (plan, 2026-12-23, walk-through):** a new person's Plan says "2 balances or prices to update" minutes after typing both; the question on the account itself now waits a day (IV-12BD).
- **Theme drawings never show on the phone Home (feel, 2026-12-05, from the Christmas theme):** the phone's hero band (`.phone-hero::before`, theme-materials.css) sits under the newer Home cards, so Dendera's winged disc is invisible there (Christmas dresses the welcome scene instead, 2026-12-22; seen in `tools/theme_shots.py --only phone`); give a theme's hero artwork a place on the ladder card or the welcome card.
- **"Show the numbers" on Overview (understand, 2026-12-05, from the Christmas theme review):** the PC Overview's Over time card still says *Show the numbers*; A08.1 names a figure's working *How it adds up* everywhere.
- **Outside code review, 2026-12-04, what is not yet fixed (protect, everywhere):** B1 (SMS clock), S4 (workbook XML) and B2/B3 (duplicate translations, ruff widened) are fixed; still open: S1 legacy v1 pairing allows 20 failed two-digit tries per window and calls `node.pair()` with no phone approval (`lightning/sync/transport.py`); S3 market price manifest is unsigned (`lightning/market/update.py`); U3 phone data is lost on uninstall unless the folder copy was found in Settings (`allowBackup="false"`); A1 errors leave no local trace (110 `except Exception`, 8 log calls). S2 (password minimum) was declined by the owner.
- **Calendar payee names (plan, 2026-11-27, r40 F6):** PC Cash planning's calendar shows a payee's first letter (L, V, W); at desktop widths show a short name for the first entry and +n for the rest (`partials/upcoming_calendar.html`).
- **Two open items reuse finished codes (build, 2026-12-03, BV-11Q):** `NF-12AC` (holdings cost) and `NF-12AE` (counterparties) share their codes with the finished `BT-12AC` and `IT-12AE`; `tools/issues.py next` ignored tagged `done:` entries (fixed in BV-11Q). Give the two open items new codes, then make `--check` compare `done:` without tags.
- **Header finishes vanish under the PC header band (feel, 2026-12-05):** Dendera's lotus frieze drew on `.main > .topbar`; since the band (IV-11AC) it does not show on PC. Christmas's garland had the same fault, fixed 2026-12-22 by drawing it on `.topbar-main::before`; do the same for the frieze once its place is mocked up.
- **The crash dialog also shows after recovered errors (reach, 2026-12-11, r64):** `CrashLog.offer` says "Lightning hit a problem" when the safety net or a WebView guard recovered; say "Lightning recovered from a problem" for those, or offer only real closes.
- **The Play build carries a test fixture (reach, 2026-12-11, r64):** the probe's dummy round-trip fixture ships in it (`build.gradle.kts`). Settings › Licences lists the Google Play Billing Library without naming its licence: read it from Google's own file and add it (`routes/settings.py` `licences`).
- **Any app can steer an open session to a page (protect, 2026-12-11, r64):** `reminder_href` is accepted from any caller (`MainActivity` safeHrefForActivity keeps it same-origin); require a per-install secret, or a non-exported alias. A market URL setting takes any scheme (`routes/investments.py`); require https.
- **A payment's page keeps bare links (polish, 2026-12-22, IV-11AM):** "Change estimate date", "Claim reimbursement", "Make a recurring plan" and "Merge duplicate transactions" are plain text beside each other; rows would read better.
- **Goals on Reserves say Edit twice (polish, 2026-12-22, IV-11AM):** each goal has one Edit by its amount and one under it.
- **Marking part of a purchase as someone else's before a split (own, 2026-12-25):** the split stays whole on your units, so yours read too high and theirs too low until a split is recorded for them (`transactions/service.py` `mark_line_owner`; every other earlier entry is followed by `transactions/share_splits.py`).
- **Undo by a tap once left the payment changed (feel, 2026-12-29):** `tests/test_device_line.py::test_popup_success_preserves_phone_undo_as_well_as_device_action` failed once on GitHub and once in about 120 local runs under load; the cause is not known. It now checks the undo's own answer, so the next failure says whether the undo was refused or lost.
- **Back drops what was typed on a page without asking (feel, 2026-12-31, fast tabs):** a tab asks "Discard your changes?" when a form on the page holds something typed; Back and ‹ do not (`static/phone-nav.js` `unsaved`). Sheets do ask.
- **Two ledger views still read by status, not by date (feel, 2026-12-31, fast tabs):** `effective_lines` and `reserve_spending` cost 10 to 18 ms on the first page after a save with a large ledger; the fix is a migration that rewrites the views.
- **A backup folder renamed the same day gets its copy the next day (protect, 2026-12-31, fast tabs):** once today's copy is there the folder is not asked again until tomorrow or a restart (`runtime/outside_copy.py`).
