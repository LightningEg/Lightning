# Home on the phone: a light journey (taps, words, charts, flows)

Date: 2026-12-04 · Author/reviewer: Claude
Repository: app · Reviewed commit: f7aef52bf992db6f218a396828d03ff061904ed2
Code: r51 · Pillar: everywhere · Status: owner picked P1, P2, P3, P5; P4 kept as is (IV-11S)

This is the second round of the owner's phone polish pass. The owner direction and the method are the same as [r50](../r50-money-tab-light-journey/report.md) (Money), and so is the tap budget: daily tasks on opening or 1 tap, weekly and monthly in 2, occasional ones in 3. Home's own rule is guideline C11.1: "Am I OK today, and what do I do next?" in one glance, at most 1.2 screens, at most 8 figures, and the first Latest row above 600 px.

## Method

The phone app ran on a dummy profile with the sample household (`/demo`), at 390 × 844 with reduced motion, after IV-11R and BV-11Q had merged. A crawler followed every link from `/home`, two taps deep (80 screens). It captured Home and every first-tap page in the default theme, Dendera night and Arabic. Evidence:

- [home-three-looks.jpg](evidence/home-three-looks.jpg): Home in full, default, night and Arabic. The tab bar sits mid-page only because the capture is full-page.
- [home-first-taps.jpg](evidence/home-first-taps.jpg): To do (All), Payday, the Pay sheet, the certificate Match page, and Home at night.

## What works and stays

- The ladder (Cash and banks → Free cash → Safe to spend) answers first, and the verdict *On pace* is bold in its colour.
- The quick-action strip: expense, income, transfer or a bill is one tap away. A due bill is paid in two (Pay, then Record it now).
- To do holds three rows with one verb each. The neutral chips are soft azure since IV-11R.
- Arabic is mirrored, with Arabic digits and no clipping.

## Journeys and taps (from opening the app)

| Task | Taps | Budget | Verdict |
|---|---|---|---|
| Am I OK today? | 0 | 0 | Met, but the daily line contradicts the answer (F1) |
| Record an expense | 1 | 1 | Met |
| Pay a bill that is due | 2 (Pay, Record) | 1–2 | Met |
| Confirm interest that arrived | 1, then a dense page under Money | 1 | The tap count is met, but the page loses Home (F3, F5) |
| See the latest transactions | 0, after scrolling more than a screen | 0 | Below the fold (F4) |
| All transactions | 1 (Latest's All) | 1 | Met |

## Findings

- **F1. The daily line contradicts the answer (confusing).** "Safe to spend today 51,420" sits over "About 195 a day until payday". 51,420 ÷ 28 days is about 1,836, so a reader cannot square the two. The line is Budget's *everyday* money (r40). It does not say so, so it reads as Safe to spend split by day. This is inbox r40 F2, held back then because it needs guideline C11.1's wording changed in both repos. The website repo is now reachable from this session.
- **F2. Pay is unreadable at night (bug).** The To do *Pay* pill is `var(--c-nile)` with a fixed `#fff` label (`phone.css` `.phone-pill.is-strong`). In Dendera night Nile is the theme's pale gold, so the word disappears. Any theme with a light Nile does the same. The fix uses the theme's text-on-Nile token, not white.
- **F3. A job from Home leaves Home.** The Pay sheet opens under *Plan*, with no Back. Payday opens under Plan, and the certificate's Match opens under *Money*, again with no Back. All three come from Home's To do or quick strip, so after the job the person has to find Home themselves. This is r50 P2 again. IV-11R fixed it for pages Money opens, and the same `return_to` rule serves Home.
- **F4. Home is 1.5 screens and twelve figures.** It is 1,296 px tall at 844 px (the rule is 1.2 screens). The first Latest row starts about 870 px down (the rule is 600), and Home shows 12 figures (the rule is 8). Payday is said twice: "Payday in 28 days" under the greeting and "until payday on 1 Jan 2027" in the hero line.
- **F5. "Match" says nothing to a person.** The row reads "NBE 3-year certificate 3,667 · 2 to match". Its page leads with a certificate card, then "Expected 1,833.33 EGP · Confirmed 0.00 · Remaining 1,833.33" in three decimal blocks. The job is "the bank paid your certificate interest: confirm it", but neither the row nor the page says that first.
- F6 (inbox). Payday's equation chips (*Cash available to assign 71,868 = Free cash 71,868 …*) are hard to read in 3 seconds. They belong to the Plan and Budget rounds.
- F7 (inbox). In Arabic, the gym suggestion's separator lands on the wrong side ("٩٠٠ · Fitness Time Gym"). A Latin name inside an RTL sentence needs bidi isolation in `partials/todo.html`.

## Proposed items (owner picks; at most five)

- **P1 (F2).** Pay and every strong pill take the theme's text-on-Nile colour, so they read in every theme. Size S, bug.
- **P2 (F3).** A page opened from Home keeps Home chosen, has a Back to Home, and shows no foreign tabs, the same as IV-11R did for Money. This covers the Pay sheet, Payday and Match. Size S.
- **P3 (F1, F4).** The daily line says what it is, and payday is said once: "On pace. Everyday budget: about 195 a day." This changes guideline C11.1 in both repos. Size S.
- **P4 (F4).** Home ends sooner. The owner picks how: Latest shows three rows, or To do shows two on Home with All. Size S.
- **P5 (F5).** The certificate row says the job in plain words, "NBE certificate interest arrived · 3,667", with *Confirm*. Its page leads with that answer and keeps the working below. Size M.

## Validation and limits

- These are screenshots and a crawl on sample data. Real devices check through #579 after the build.
- Tap counts start from opening the app on Home.
- Figures were counted on the default theme with the sample household. A household with no To do rows is shorter.

## Dated follow-ups

- 2026-12-04: filed; waiting for the owner's pick of P1–P5.
- 2026-12-04: the owner picked P1, P2, P3 and P5. On P4, Home keeps its length and guideline C11.1's length rule changes to match. Built as IV-11S on `claude/phone-home-light-journey`.
