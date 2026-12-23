# Onboarding and error pages on the PC: would a new user like them, and are they easy?

Date: 2026-12-05 · Author/reviewer: Claude
Repository: app · Reviewed commit: c571d907 (IV-11AC branch)
Code: r62 · Pillar: feel · Status: built as IV-11AD

The PC pass goes on from the Overview ([r60](../r60-pc-overview/report.md)) to the first minutes in Lightning: the profile screens, the first home, and what you see when something goes wrong.

## Method

A fresh encrypted profile on the PC (`profile_app`, dummy data) at 1440 × 900, in English and Arabic. The error pages were also checked in Dendera night on the sample household. Evidence: [onboarding-before.jpg](evidence/onboarding-before.jpg) (the launch screen, the profile form, the recovery key, the first home, the 404 page and the expired-form page before).

## Findings

- **F1. The first screen is a list of panels.** "Choose a profile" over an empty list, Connect to your phone, From a saved copy, From your phone and a folder form: five boxes before a new user has anything.
- **F2. The profile form is one long page.** Name, currency, a password box, the suggestion with a checkbox, two password fields and the security question at once. "Use this password" did not even hide the two password fields: the script that does it stops early on the profile pages.
- **F3. The recovery key reads like a warning.** A red box, the key in a grey well, and "Will create: /tmp/…/Mohab_2026-12-05_001_….db" above it.
- **F4. The first home is a form.** "First step: Your currencies" leads, then five rows of account kinds; nothing says how far you are from the answer.
- **F5. Errors are bare (owner).** "Not found" over one line, and an expired form is black text with two links on a white page.

## Proposed items (owner picks)

- **O1 (F1).** A warm first screen: the Nile scene, "Welcome to Lightning" with one plain promise, three picture tiles: Start fresh, Open a saved copy, Bring it from my phone.
- **O2 (F2).** The profile in three short steps with progress dots: name, password (the suggested four words as a chip you tap), security question.
- **O3 (F3).** The recovery key as a key tag with Copy and Print, one plain sentence, no file path.
- **O4 (F4).** The first home greets you by name over the scene, with the three steps to your first answer and a ring (the account your salary lands in, your salary, see what is safe to spend), and the account kinds as icon tiles.
- **Errors (F5, owner's own ask).** "Felucca adrift": a small Nile scene with the felucca off course, a plain title, one sentence, Go back first and Home, on the PC, the phone and the runtime's own refusal page, in the language the app last showed.

## Validation and limits

- The phone keeps its own welcome and steps (IV-11M8 mockup v2.0); this round changes the PC screens and the error pages on both.
- The scene follows the clock, so a shot shows one hour. Themes do not reach the profile screens, which run before a profile opens.

## Dated follow-ups

- 2026-12-05: filed; the owner picked O1–O4 and chose "Felucca adrift" for the error pages.
- 2026-12-05: built as IV-11AD on `claude/onboarding-pass`. Guideline A09.3 (first run and errors, version 3.51) added in both repos at the owner's pick; the phone keeps its own welcome (owner). Tests: `tests/test_onboarding_pass.py`, `tests/test_error_pages_adrift.py`; the browser tests fill the stepped form through `tests/browser_support.fill_new_profile`. Evidence: [onboarding-after.jpg](evidence/onboarding-after.jpg), [onboarding-after-ar.jpg](evidence/onboarding-after-ar.jpg), [first-home-after.jpg](evidence/first-home-after.jpg), [error-pages-after.jpg](evidence/error-pages-after.jpg).
- 2026-12-23: replaced by IV-11AU (owner: "currently it looks unstylized, just like a block of text everywhere"). First run on the phone and the PC is a trip down the Nile, mockup approved in two rounds: flat, not 3D; an ordinary felucca with the mark on its sail; why your numbers are safe comes first; Safe to spend redrawn as coins that go ashore. O4 (the first home) and the error pages stay. Guideline 3.53. Tests: `tests/test_phone_onboarding.py`, `tests/test_onboarding_pass.py`. Evidence: [nile-phone.jpg](evidence/nile-phone.jpg), [nile-phone-ar.jpg](evidence/nile-phone-ar.jpg), [nile-pc.jpg](evidence/nile-pc.jpg).
