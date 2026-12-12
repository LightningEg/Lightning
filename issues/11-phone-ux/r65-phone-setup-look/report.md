# Phone setup and Add: text walls, no pictures, mixed styles

Date: 2026-12-12 · Author/reviewer: Claude
Repository: app · Reviewed commit: c52632f
Code: r65 · Pillar: feel · Status: planned as IV-11AJ

The owner sent the six phone setup steps (profile, recovery key, first account, salary, cash wallet, this phone) and said they are text walls with no visuals, no simplicity and no visual coherency.

## Findings

- **F1. Step 1 asks for more than C11 allows.** Name, currency, suggested password, own password, confirm, security question, answer: seven fields; C11 says a name and a password.
- **F2. Explanations are paragraphs.** Step 2's warning is 45 words, step 5's week story about 80, step 6's SMS notice about 75.
- **F3. Six card styles in six steps.** A checkbox card, a rose-edged box, a gradient key card, radio rows, a numbered timeline, icon-box cards; the rose edge, the edge-barred "Salary saved." notice and the icon boxes break C01.
- **F4. Small breaks.** No Back on steps 2 and 3; titles mix full stops; step 2 says "this computer" on a phone.
- **F5. No pictures.** The institution logos and the Nile scene exist and setup uses neither.

## Proposal

[evidence/onboarding-redesign.png](evidence/onboarding-redesign.png): the same six steps, each with one visual that carries the explanation and about 70% fewer words. The owner's decisions are in [IV-11AJ](../IV-11AJ-visual-setup.md).

## Add (same day)

The owner: the Add popup "feels uncomfortable and not polished" (owner's screenshot, the pre-polish audit of 2026-12-03/04).

- **F6. Add is a page, not a sheet.** Back, search and hide-amounts above it and the tab bar with its + below, while Add is already open.
- **F7. The keypad dominates.** Raised white tiles and a tall Done take about half the screen; the categories, the "what was it", sit below the fold.
- **F8. Three actions stack at the foot.** Save, Save and add another, then the tab bar's +.
- **F9. Mixed shapes.** Pills, a segment, icon chips, tiles and a dark button, each with its own radius; the account is a dropdown (A16: type and pick); Log again names wrap.

Proposal: [evidence/add-redesign.png](evidence/add-redesign.png). Decisions in [IV-11AK](../IV-11AK-add-sheet.md).
