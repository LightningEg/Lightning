---
title: Add on the phone is a calm bottom sheet
type: polish
pillar: feel
size: M
model: opus
status: ready
post: no
created: 2026-12-12
by: Claude
skills: add-screen, guideline-audit, arabic-check
repo: app
---

**Why.** The owner (2026-12-12): Add "feels uncomfortable and not polished". Findings F6 to F9 in [r65](r65-phone-setup-look/report.md); proposal [add-redesign.png](r65-phone-setup-look/evidence/add-redesign.png).

**Owner decisions (2026-12-12).**
- Add is a real bottom sheet over the page you were on: dimmed behind, a grabber, swipe down to close (asking "Discard your changes?" if something was typed, C09.1); no Back, search, hide-amounts, tab bar or + while it is open. The tab bar's + opens it from anywhere.
- Order in the sheet: title with Paste a bank SMS and Pay a bill as two round icons; Expense · Income · Transfer; the amount large and centred; the account (with its logo) and the day as two quiet chips, the account type and pick; "What was it?" with the usual categories, four then More; Log again as one quiet line ("Again: Gym 900 · Landlord 12,000"); then the keypad.
- The keypad is flat keys (no tiles), 1 to 9 then . 0 ⌫; Done goes; the sheet's one Save is the Primary under it.
- Save and add another leaves the sheet: after saving, the "Saved" toast offers Add another for a few seconds.
- Ships in one pull request with [IV-11AJ](IV-11AJ-visual-setup.md).

**Done when.** New entries and edits work as before (route, checks, SMS paste, split, work claim, voice), the categories and Save show without scrolling at 360 × 800 and 320, English and Arabic, A16 and C12 pass, and Mohab passes.
