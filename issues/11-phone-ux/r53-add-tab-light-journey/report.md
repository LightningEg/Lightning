# Add on the phone: a light journey (taps, words, flows)

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 2041e151eebb81746d099ad21b339aeef664d3df plus IV-11T (#851)
Code: r53 · Pillar: capture · Status: built as IV-11U

This is the fourth round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md) (Money), [r51](../r51-home-tab-light-journey/report.md) (Home) and [r52](../r52-plan-tab-light-journey/report.md) (Plan). The direction, the method and the tap budget are the same. Add answers "Record it now" (guideline C03.1). Recording an expense is the app's most frequent job, so its budget is the tightest: done from the Add tab without scrolling.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. Add and every page it opens in one tap were captured in the default theme, Dendera night and Arabic. The first screen was also captured as a person sees it, with the pinned Save and the tab bar in place. Evidence:

- [add-first-screens.jpg](evidence/add-first-screens.jpg): Add's first screen in default, night and Arabic, then the same page scrolled one screen.
- [add-full-and-taps.jpg](evidence/add-full-and-taps.jpg): Add in full, *Pay a bill*, and *From SMS*.

## What works and stays

- Expense, Income and Transfer sit in one switch, and the usual categories are chips, so most expenses need no picker.
- *Log again* repeats a recent expense in one tap, and *Paste a bank SMS* reads the clipboard in place.
- Back and Save return to the tab Add was opened from (Home, Budget, Plan or Money).
- *Pay a bill* lists what is due with its amount, and Arabic is mirrored.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| Record an expense | Add, amount, category, Save | 1 screen | Two scrolls: the keypad is a screen below the amount, and Save sits under the tab bar (F1, F2) |
| Repeat a usual expense | Add, a *Log again* chip, Save | 1 screen | Met, but the chips cut names to "Fitn…", "L…" (F4) |
| Pay a bill | Add, *Pay a bill*, the bill | 2 | *Pay a bill* is below the keypad, two screens down (F2) |
| Paste a bank SMS | Add, *Paste a bank SMS* | 1 | Met |

## Findings

- **F1. Save is under the tab bar (bug).** The pinned *Save expense* bar sits behind the tab bar on the first screen. The Add button covers its label ("Sav… nse"), so the person scrolls to find the button that ends the job.
- **F2. The keypad is at the end of the form.** The amount is at the top, and its keypad follows Payee, Split with others, the work claim, More options and Pay a bill, about a screen below. Typing 350 means scrolling away from the figure being typed. *Pay a bill* sits between the form and the keypad, so it is easy to miss.
- **F3. The amount does not read in Arabic or at night (bug).** In Arabic the big amount shows no "٠", only a pink caret mark beside ج.م. In Dendera night the "0" sits on a dark square, the field's own well, which the other themes do not show.
- **F4. Log again cuts the names.** The three chips share one row, so *Fitness Time Gym*, *Landlord* and *Carrefour* read as "Fitn…", "L…" and "C". The Arabic row reads "…lord" and "… Gym". The figure keeps its piastres (3,250.75) while the name loses its letters.
- **F5. Rare fields on every expense.** *Split with others* (with *I paid*), and the work claim's *Expected reimbursement* and *Payer*, are open on every expense. Most expenses are neither shared nor claimed, yet these fields take half a screen between the category and Save.
- F6 (inbox). *From SMS* opens under Money, with Back to Money, when it is reached from Add's empty paste. It also says "Nothing is waiting for you." above an empty box.

## Proposed items (owner picks; at most five)

- **P1 (F1).** The pinned Save sits above the tab bar on Add, never under it, in every theme and in Arabic. Size S, bug.
- **P2 (F2).** The keypad opens right under the amount while it is being typed, and closes on Done or when a chip is tapped. *Pay a bill* moves up beside *Paste a bank SMS*. Size M.
- **P3 (F3).** The amount shows "0" (Arabic "٠") in every language, with no well behind it in any theme. Size S, bug.
- **P4 (F4).** *Log again* shows two chips with whole names, or one row that scrolls sideways (the owner picks), and whole EGP on the chip. Size S.
- **P5 (F5).** *Split with others* and the work claim move into *More options*. They open by themselves when a payee has a usual split or claim, so nothing is lost. Size S.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.
- Tap counts start from opening the app on Home.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five; for P4, two chips with whole names. Built as IV-11U on `claude/phone-add-light-journey`.
- 2026-12-04: built. The keypad also gained *Done* (without it the categories stayed a screen down while it was open). In Arabic the amount's placeholder is the Arabic zero ٠, a dot by design, now at half strength instead of a third; the owner kept ٠ (2026-12-04). The tab's sheet already hid the tab bar; F1 was the page form (a reload or a direct link), now fixed. Tests: `tests/test_phone_capture.py`, `tests/test_phone_add_browser.py`.
