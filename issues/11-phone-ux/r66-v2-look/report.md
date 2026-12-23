# Lightning V2: what the app looks like today, what V2 looks like, and the way there

Date: 2026-12-23 · Author/reviewer: Claude
Repository: app · Reviewed commit: 2c8ad1af4fc37a6c38804d383485cfdb5de14aa8
Code: r66 · Pillar: feel · Status: mockup, waiting for the owner's approval; nothing is built

## Scope and method

The owner (2026-12-23): V1 works; V2 should be distinctive. Every page looks the same, so you cannot tell where you
are; small parts do not match; expense analysis, "the most important feature that we have", is too deep; Settings is too
long. Asked for: an inventory, a game plan and a mockup. Onboarding is out of scope: it is fine.

Every main page was opened on the sample household (21 October 2026) and measured: 31 on the phone (390 × 844), 26 on
the PC (1440 × 900). The figures in the mockup are that household's.

## Owner's direction (question dialog, 2026-12-23)

1. **The header draws the answer.** Each section opens on its own full-width Egyptian scene, and the scene is the chart.
2. **Spending is its own phone tab, with Budget inside:** Home · Spending · Add · Plan · Money; *Where it went* and *Budget* are its two views.
3. **Mockup:** the phone in full, and two PC pages (Overview, Spending).

## Findings

| ID | Severity | Today | V2 |
| --- | --- | --- | --- |
| F1 | high | 22 of 31 phone pages open on the same hero, and all 26 PC pages on the same band | One scene per section |
| F2 | high | 112 of 154 phone cards are the same white box with a tinted header | Six shapes, one job each |
| F3 | high | Expense analysis on the phone: Money, past one screen, Spending, past the list, *More analysis* (3 taps, 2 scrolls) | 1 tap to the answer, 2 to the detail |
| F4 | medium | Settings on the phone: 23 rows, 2.8 screens; six more settings pages behind gears on the PC | Search, four tiles, five groups |
| F5 | medium | 22 button looks | Six |
| F6 | medium | 21 text sizes on the phone, 17 on the PC; 153 bare text links on the PC, 5 on the phone (#949 replaces the bare links) | Links become doors or rows |
| F7 | medium | *Reports* (a group on Money), *Report* (a page) and *Reports* (a tab in Spending) are three things | *Monthly report*, and *Closer look* |
| F8 | medium | Budget shows two paces on the PC: its header says 1,040 under pace (`EverydayBudget.pace_gap`), its chart draws a straight line at 6,516 against 4,874 spent, 1,642 under (`charts.pace`) | One pace. Filed in `issues/INBOX.md` |

## The mockup

Canvas for the owner: <https://claude.ai/artifact/7E1wZgrvwaHYZF3BTdW3d9> (private). Copies:
[phone](evidence/v2-phone.jpg) · [Closer look](evidence/v2-closer-look.jpg) · [PC](evidence/v2-pc.jpg) · [parts](evidence/v2-parts.jpg).

**Scenes.** Home: the boat's way to payday. Spending: Cairo at night, one building per category, from zero. Budget: the
Nilometer; the water is what is left, the dashes are today's pace. Plan: first light, then the river runs down the page
with a jetty per payment. Money: an island; each block is as wide as its value, the water is what you owe.
Investments: a pyramid; each layer covers its share of the area. Deeper pages keep a slim band of their section's sky.

**Cards.** Scene (the answer, never boxed) · Ledger (rows on the page, no box) · Ticket (something to do; the only
notched shape) · Panel (a chart; its title asks, the line under it answers) · Door (the way deeper, with a live picture
of the page behind it in an arch) · Well (where you type).

**Buttons.** Main · Second · Small · Quiet · Icon · Add.

**Charts.** Reflection (this month above the water, last month under it) · Usual range · In and out · Over time ·
Calendar · Level · River · Pyramid. They replace the donut, treemap, paired columns, flow diagram, column waterfall,
sparkline, payday line and six kinds of bar.

## The game plan

Each step ships alone; its remaining screens are shown as mockups first.

| Step | What | Done when |
| --- | --- | --- |
| 0 | Agree the look | The owner has approved it |
| 1 | The parts and the rules: guideline A05, A07, A08, A10, A12, C03, C04, C06, C07, C08 first, then the shared templates | The parts show on one page in the app |
| 2 | Spending (phone): the new tab, skyline, four doors, Closer look, Nilometer; old links keep working | Expense analysis is one tap from anywhere |
| 3 | Settings (phone, then PC) | Any setting in one search or two taps |
| 4 | Home and Money (phone) | Home is no longer than now |
| 5 | Plan and Investments (phone) | Every main phone page has its own shape |
| 6 | The PC: Overview and Spending, then the other six sections | No collapsed sections on Spending |
| 7 | Every theme and Arabic; then the website and store pictures | All themes and both languages checked |

**Stays:** every figure and where it is worked out, what each colour means, the fonts, the mark, Add, Ask AI, *How it
adds up*, one To do list.

**Watch:** a drawing must never bend a number (buildings start at zero, layers are measured); empty and first-day pages
need their own scene; large text must fit; scenes take their colours from theme tokens and mirror in Arabic; positions
are worked out in Python, never in templates; pages must not get slower. #949 (mint, no bare links) and #946 (less text)
touch the same screens: start after both are merged.

## Validation and limits

Every measured page answered 200. All 13 boards were rendered and looked at; none overflows its frame. The mockup shows
the Original theme in English only: Arabic, night, paid themes, first-day pages, 320 px, large text and the other PC
sections are not drawn. The counts come from a browser crawl, not a device. No app code changed, so the app's test suite
was not run.

## Dated follow-ups

None yet.
