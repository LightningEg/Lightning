# The PC Overview and every page's header: would a user like them, and are they easy?

Date: 2026-12-05 · Author/reviewer: Claude
Repository: app · Reviewed commit: 74b1bbc (main after #863)
Code: r60 · Pillar: feel · Status: built as IV-11AC

The PC pass goes on from Money ([r59](../r59-pc-money/report.md)) to the Overview, the first screen a user sees. Each screen is judged by one question: would a user like it, and is it easy to use?

## Method

The PC app ran on a dummy profile with the sample household (`/demo`) at 1440 × 900, in the default theme, Dendera night and Arabic. Evidence: [overview-before.jpg](evidence/overview-before.jpg) (the Overview before), [header-options.jpg](evidence/header-options.jpg) (today's header and the three reworks the owner chose from, on Overview and Spending).

## What works and stays

- Net worth leads, with what you own and owe under it and its line over time beside it.
- Needs you shows one row at a time, most urgent first.
- Your position breaks free cash down and shows what you own as one donut, four kinds then Other.

## Findings

- **F1. The page opens flat.** A bare "Overview" and a grey sentence; the phone greets you with a scene of the Nile and your name (r58), the PC with nothing.
- **F2. The header row says too much and looks flat (owner).** Four period buttons, Undo, "Ask AI" in words and the gear on one row; on a page with tabs it wraps to two rows and the answer is a small grey line.
- **F3. The KPI cards repeat the month.** "December 2026" sits on three of four cards although the header names it; Investing rate reads "−89.5 points on November 2026 (96.6%)".
- **F4. Next 7 days mixes paid and due.** "Car loan Paid Today" and "Vodafone Due 9 Dec" look alike apart from small grey words.
- **F5. Lines that say little.** "Bills due 0" is a row of its own; "In grams of 21K gold 43" sits under net worth; the Arabic period bar wraps to a second line.

## Proposed items (owner picks)

- **P1 (F1).** The phone's time-of-day scene, felucca and gradient name at the top of the PC Overview.
- **P2 (F3).** No period chip the header already names; a chip only when it says something else (Good, Watch, today, Over plan). Investing rate reads "on last month".
- **P3 (F4).** What is still due leads with its Pay; a paid row steps back in Ink 2 with a check.
- **P4 (F5).** Drop the zero Bills due row and the gold-grams line; the Arabic bar no longer wraps.
- **Header (F2, owner's own ask).** Three reworks were shown (A wash band, B answer as headline, C trimmed); the owner chose **A+B**: a soft brand band, the answer as the headline with its first figure in the vivid gradient, the tab's name small above it, the dates in a chip. All time, This year and Custom move **into the month's picker**, at its top.

## Validation and limits

- Screenshots on sample data at one window size; the scene and greeting follow the clock, so a shot shows one hour.

## Dated follow-ups

- 2026-12-05: filed; the owner picked P1–P4 and asked for the header row on every page to be reworked ("too much, not visually appealing and flat"); then chose A+B, with the other periods in the month's picker.
- 2026-12-05: built as IV-11AC on `claude/pc-home-pass`. Guideline A03 (vivid) and A05 (page header, period control, header colours) changed in both repos. Tests: `tests/test_pc_overview_pass.py`, `tests/test_pc_period_browser.py`. Evidence: [header-after.jpg](evidence/header-after.jpg).
