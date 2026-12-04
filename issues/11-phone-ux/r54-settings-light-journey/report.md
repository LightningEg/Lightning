# Settings on the phone: a light journey (taps, words, flows)

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 0764b96 (main after IV-11T)
Code: r54 · Pillar: everywhere · Status: built as IV-11V

This is the fifth round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md) (Money), [r51](../r51-home-tab-light-journey/report.md) (Home), [r52](../r52-plan-tab-light-journey/report.md) (Plan) and [r53](../r53-add-tab-light-journey/report.md) (Add). The direction, the method and the tap budget are the same. Settings answers "change how Lightning works for me". Most of its jobs are occasional, so the budget is 3 taps from opening the app.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. Settings, and every page it opens in one tap, was captured in the default theme, Dendera night and Arabic (12 screens per look). Evidence:

- [settings-three-looks.jpg](evidence/settings-three-looks.jpg): Settings in full, default, night and Arabic. Each look is cut in two columns. The tab bar shows halfway down the first column because of the full-page capture; it is not there on the phone.
- [settings-one-tap-pages.jpg](evidence/settings-one-tap-pages.jpg): the first screen of the ten pages Settings opens.
- [settings-night-arabic.jpg](evidence/settings-night-arabic.jpg): four of those pages at night and in Arabic.

## What works and stays

- Settings is the gear on Money's header: 2 taps from opening the app.
- The sections read top to bottom in the order people need them: you, how it looks, your data, safety, your setup, about.
- Theme, language and *Hide amounts* change in place, and *Back up now* works without leaving the page.
- Arabic is mirrored, and the dark theme keeps its sections apart.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| Change the theme or language | Money, gear, the field | 3 | Met |
| Back up now | Money, gear, *Back up now* (after a scroll) | 3 | Met |
| Fix a payee or a category | Money, gear, *Payees*, the name | 4 | One over. Back then lands on Money, not Settings, so a second fix costs the gear again (F1) |
| Check the data | Money, gear, *Data checks* | 3 | Met, but the answer ("every check passes") is only on the next page (F3) |
| Bring in a statement | Money, gear, *Bring in a statement* | 3 | Met, but the page has no Back (F1) |

## Findings

- **F1. Settings' pages do not come back to Settings (bug).** *Categories*, *Payees*, *Rules*, *Currencies*, *Data checks* and *Bank messages* all say "‹ Money", and Back goes there. To fix two payees, the person goes Money, gear, Payees, Back to Money, gear again. *Bring in a statement* (`/import`) has no Back at all. Instead it shows the PC's section tabs: Import, Accounts, Held for others and Zakat.
- **F2. Two cards about you, and the version twice.** The profile card (name, "Encrypted on this phone · Lightning v2.3.3") is followed by a second card, *What should we call you?*, with a field, Save and two lines of help. The version also shows again under *About and licences*.
- **F3. Words where figures belong.** Each section's subtitle lists its own rows: "Theme, language, privacy", "Categories, rules and checks", "Privacy, version, your data", "Who can open Lightning". Rows explain the obvious: "The words Lightning uses, in plain language", "Lightning and the parts it is built from". Meanwhile no row carries its figure: Payees (16 saved), Rules (none yet), Data checks (all 8 pass), Categories (how many).
- **F4. Your data says things in the wrong place.** *Export everything* says "No backup yet." while the next row, *Back up now*, says "One is made each time the app starts." Two rows import: *Bring in a statement* and a bare *Import* ("A full copy, or records in from another profile."). In Safety, *Password and fingerprint* ("Password, recovery key, lock") and *Recovery key* open the same page.
- **F5. Fields that do not match the look (bug).** At night, the Theme and Language values sit in dark boxes, while in the default theme they read as plain values. In Arabic, *Import your data*'s file field reads "Choose File / No file chosen" in English (the browser's own control), while *Bring in a statement* has its own Arabic *اختار الملفات*.

## Proposed items (owner picks; at most five)

- **P1 (F1).** Every page Settings opens says "‹ Settings" and comes back to it, with Money still chosen. *Bring in a statement* gets that Back and loses the PC section tabs. Size S, bug.
- **P2 (F2).** One card for you: the name is edited in the profile card (tap the name), and the version shows only in *About*. Size S.
- **P3 (F3).** Rows carry their figure: Payees 16, Rules *None yet*, Data checks *All 8 pass*, Categories with their count. Subtitles that only list rows, or explain the obvious, are cut; any longer help goes behind "?". Size S.
- **P4 (F4).** *Back up now* carries the last backup and how many are kept. *Export everything* drops "No backup yet". The two imports are named by what they bring in (*Bring in a statement*, *Bring in a Lightning copy*). *Recovery key* folds into *Password and fingerprint*. Size S.
- **P5 (F5).** At night, Theme and Language read as values with no dark box. In Arabic, *Import your data*'s file field uses Lightning's own Arabic button. Size S, bug.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.
- Tap counts start from opening the app on Home.
- Pages two taps below Settings (a payee, a category, the PC pairing flow) were covered by r50's Money crawl and are not repeated here.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five. Built as IV-11V on `claude/phone-settings-light-journey`.
- 2026-12-04: built. Tests: `tests/test_phone_settings_journey.py`.
