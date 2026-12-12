---
title: Phone setup shows instead of tells (six steps, visuals, one style)
type: polish
pillar: feel
size: L
model: opus
status: ready
post: no
created: 2026-12-12
by: Claude
skills: add-screen, guideline-audit, arabic-check
repo: both
---

**Why.** The owner (2026-12-12): the six setup steps on the phone are "text walls, no visuals, no simplicity, no visual coherency". Evidence: the owner's PDF of steps 1 to 6 (summarised here); proposal: [mockup](r65-phone-setup-look/evidence/onboarding-redesign.png), report [r65](r65-phone-setup-look/report.md).

**Found.** Step 1 has 7 fields against C11's "a name and a password, nothing else". Paragraphs of 45 to 80 words on steps 2, 5 and 6. Six different card styles across six steps; a rose-edged box (2) and edge-barred notices ("Salary saved.") break C01's no coloured edges; icon boxes (6) break C01. No Back on steps 2 and 3; titles mix full stops. Step 2 says "this computer" (INBOX line, fixed here). No logo or picture anywhere though 100+ institution logos and the Nile scene exist.

**Owner decisions (2026-12-12).**
- Build the full mockup: one visual per step that carries the explanation. 1: a shield, the suggested password as four tappable word chips. 2: "Key + Answer = Back in"; the security question moves here. 3: Bank / Mobile wallet as two tiles, then a logo grid (four lines, then Other, type and pick) and the balance as a 56 amount well. 4: the amount, a tap-a-day calendar, Lands in as chips with the logo. 5: the week as three frames. 6: a sample bank SMS becoming a row; both helpers are switches, the fingerprint password asked in a sheet.
- Step 5's frames are custom brand drawings in the theme's tokens (like the Nile scene), not emoji.
- Step 6's SMS notice: three visible points (only bank senders; stays on your devices, encrypted; you approve what saves) and the full current text one tap away before Allow; check against r64 before the Play upload.
- Ships in one pull request with [IV-11AK](IV-11AK-add-sheet.md) (Add as a bottom sheet).
- Step 1 keeps currency as a small "Currency: EGP" link that opens the picker.
- One style for every part: soft wells, white choice tiles, one ✓ line for what was saved, the Primary at the bottom, Back on every step but the first, titles without full stops, subtitles of about eight words.

**Steps.**
1. Guideline C11 setup rule (and the C01 exception for setup illustrations) in both repos.
2. Steps 1 and 2 (`profiles.html` phone setup mode; the PC keeps its IV-11AD steps).
3. Steps 3 to 6 (`phone/start/*.html`, `profiles.css`), drawings as inline SVG in tokens.
4. Arabic for every new string; Mohab and setup tests updated.

**Done when.** The six steps match the mockup in English and Arabic at 360 and 320, A16 and C12 pass, Mohab passes, and the Play SMS notice still meets NF-11B2.
