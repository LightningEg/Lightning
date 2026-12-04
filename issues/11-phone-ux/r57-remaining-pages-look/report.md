# The remaining pages on the phone: Accounts, Goals, Gam'eya, Search, Held for others

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: 8aa6b19 (main after #857)
Code: r57 · Pillar: understand · Status: built as IV-11Z

This is the eighth round of the owner's phone polish pass, after [r50](../r50-money-tab-light-journey/report.md)–[r56](../r56-deeper-pages-look/report.md). It covers the pages no round has looked at yet: the Accounts list, Reserves and Goals, a gam'eya, Search and Held for others.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion. Each page, and every page it opens in one tap, was captured in the default theme, Dendera night and Arabic. Evidence: [remaining-pages-three-looks.jpg](evidence/remaining-pages-three-looks.jpg) (the five pages; default, night, Arabic from top to bottom).

## What works and stays

- The Accounts list leads with what is in your accounts and lists them as flat rows with their logos.
- A gam'eya says where you stand (instalments paid, the next one, your turn) and records the next instalment on the same page.
- Search answers a payee first: "Carrefour · December 2026 3,251", last month beside it, then the payments.
- Night and Arabic read well; Arabic is mirrored and its figures are Arabic digits.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| Record a gam'eya instalment | Money, the gam'eya | 2 | Met (monthly) |
| See my goals | Plan, Reserves, then scroll past the Reserves card | 2 + 1,300 px | Met in taps, but the goals sit at the foot (F2) |
| Find a payee | Search, type | 1 | Met |
| Money I hold for someone | Money, Accounts, Held for others | 3 | Met, but no Back and the PC's tabs (F1) |

## Findings

- **F1. Held for others from the Accounts list (bug).** Opened from the Accounts list it shows the PC's tabs (Import, Accounts, Held for others, Zakat) and no Back; from Money it is right. "No investments are held for others." stands alone under the card, and *Investment ownership history* shows a row of 0.
- **F2. Reserves explains itself; Goals sits at the foot.** Under the emergency fund: "Your emergency target is more than the cash you own." and "? Change in Settings · Sep – Nov 2026 · 2 months with spending". The Goals card says "Nothing yet. Add a reserve below…" over a separate *Add a reserve* card, a card alone that repeats it.
- **F3. Gam'eya: decimals and a paragraph (A16).** The instalment field is filled "2,000.00". "Instalments and your payout move money between your accounts. They are never income or spending." stands under *Where you stand*. Back always says Accounts, even when opened from Money.
- **F4. Search's empty page is a second menu.** Before you type, Search lists 15 rows (*Overview*, *Budget*, *Investments*, … *Hide amounts*) that repeat the tab bar; what people search for (a payee, an amount) is not suggested.
- **F5. Small faults.** The NBE logo is squeezed into its square tile on the Accounts list and on an account. Searching "500" lists salaries of 45,000 and an opening balance of 138,500, since the digits match inside the amount.

## Proposed items (owner picks; at most five)

- **P1 (F1).** Held for others: Back to where it came from and no PC tabs however it opens; the lone line and the 0 row go. Size S, bug.
- **P2 (F2).** Reserves: the explanations behind "?"; Goals one card with its own *Add a goal*, nearer the top when there are none. Size S.
- **P3 (F3).** Gam'eya: whole EGP in the field, the paragraph behind "?", Back to where it came from. Size S.
- **P4 (F4).** Search's empty page: four suggestions (recent payees) and *All pages* folded. Size S.
- **P5 (F5).** Logos fit their tile; an amount search matches whole amounts. Size S, bug.

## Validation and limits

- These are screenshots on sample data. Real devices are checked through #579 after the build.
- Tap counts start from opening the app on Home.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked all five. Built as IV-11Z on `claude/phone-remaining-pages`. Tests: `tests/test_phone_remaining_pages.py`. Logos: 36 of the bundled bank logos are wide wordmarks drawn inside a 64 px square, so no tile style can make them fill it; the owner asked for them to be retouched, so each now shows its emblem (or, for a text-only mark, its wordmark cropped tight) in a 96 px square (`lightning/ui/static/institutions/`).
