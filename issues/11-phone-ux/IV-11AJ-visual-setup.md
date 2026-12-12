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

**Owner decisions (2026-12-12, final: mockup v3, [onboarding-redesign-v3.png](r65-phone-setup-look/evidence/onboarding-redesign-v3.png)).** The owner rejected v1 and v2 ("flat and incohesive"; "people don't want to use your password, they want theirs") and asked for a from-scratch design that makes the process smooth. Kept from v1: the bank logo grid and the tap-a-day calendar.
1. **Create your profile:** name, then the person's own password in one field with Show and a strength bar (no Confirm field, no suggested words), and an *Unlock with fingerprint* switch on the same screen, so the password is typed once. Currency stays EGP by default, changeable in Settings.
2. **Save your recovery key:** the key card with *Save or share* and *Copy*; the security question picked from a short list (or *Write my own…*), then the answer.
3. **Where does your salary land?** Bank / Mobile wallet tiles, the logo grid (four lines, then Other, type and pick), today's balance as an amount well; Skip for now.
4. **Your salary:** the amount, the usual day on a calendar, Lands in as chips with the logo; No fixed salary.
5. **Do you carry cash?** Yes / Hardly ever tiles; Yes asks about how much is in it now. The weekly-count story leaves setup (it can come back as a first-week tip).
6. **Let bank messages log themselves:** a sample SMS turning into a row, two plain points and *Exactly what is read* (the full current text, before the system's question; NF-11B2), then *Allow bank messages* / *Not now*.
7. **You're set:** the first answer, Safe to spend a day until payday (from the existing service, never computed in the template), with the accounts and salary under it, then *Go to Home*.
- Ships in one pull request with [IV-11AK](IV-11AK-add-sheet.md) (Add as a bottom sheet).
- To check while building: the fingerprint switch on step 1 must turn on once the profile exists, without asking for the password again.

**Steps.**
1. Guideline C11 setup rule (and the C01 exception for setup illustrations) in both repos.
2. Steps 1 and 2 (`profiles.html` phone setup mode; the PC keeps its IV-11AD steps).
3. Steps 3 to 6 (`phone/start/*.html`, `profiles.css`), drawings as inline SVG in tokens.
4. Arabic for every new string; Mohab and setup tests updated.

**Done when.** The six steps match the mockup in English and Arabic at 360 and 320, A16 and C12 pass, Mohab passes, and the Play SMS notice still meets NF-11B2.
