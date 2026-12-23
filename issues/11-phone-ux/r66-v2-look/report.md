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

- **2026-12-23, questions first (owner).** Before approving the look, the owner asked to "compile the questions of
  users and revisit how we answer them in the app", down to "simplify and change; we should not be strict to what we
  have". The list below comes from [r14](../../3-polish-and-arabic/r14-users-main-questions/report.md),
  [r35](../../12-desktop-ux/r35-ux-against-users-questions/report.md),
  [r43](../../12-desktop-ux/r43-budget-need-understand-clicks/report.md), `feedback/`, Mohab's year and the app reviews
  in `ai/COMPETITION.md`. Outside studies and forums could not be opened from the session, so none is counted. Each
  answer was read from the running phone app (31 pages, taps counted from the links on them) on the sample household.
  Boards: *Questions first* on the canvas; screens: [Home and Spending](evidence/v2-questions-screens.jpg).

### The questions

| How often | Question | Today on the phone | Simpler |
| --- | --- | --- | --- |
| Every day | How much can I spend? | 7 numbers: Home shows 85,645, 65,645, 51,420 and 431 a day. Budget shows 5,225, 4,745 and 34,350. | 431 a day until payday. 51,420 more is spare. One number leads. The rest wait behind How it adds up. |
| Every day | Can I afford this? | Hidden: On Budget and on Plan, but not on Home, beside the number it depends on. | Yes for 6,000. You still have 45,420 spare. Moves to Home, under the number. |
| Every day | What needs me? | 3 doors: One list of 6, opened from Home, Activity and Money. Plan keeps one more item outside it. | 6 things on Home, the most urgent first. The other two doors go. Plan’s item joins the list. |
| Every day | Did I write it down? | Good: One tap to add, one to search, one to see the latest. | Stays. Home’s four shortcuts go, because Add does all four. |
| Every week | Where did my money go? | 7 places: Spending, Compare, Calendar, Reports, More analysis, Report, and a view inside Budget. The nearest is two taps and a scroll away. | 20,374 Housing 12,000, Food 3,251, Loan 2,500. One page, one tap away. One door to everything deeper. |
| Every week | How much is left for food? | Split in two: Budget says 1,415 left. Spending says 3,251 spent. One category, two pages. | 1,415 left of 4,666 for food. 3,251 spent. Budget and Spending become one page. |
| Every week | Am I doing better than before? | Repeated: Spending compares twice, −659 and −1,332. Compare, Reports and More analysis compare again. | 1,332 less than by 21 September, mostly Shopping. One comparison, in words. |
| Every payday | My salary arrived. Now what? | Too much to read: Five amounts, two notes and three buttons, on Budget. | Save 5,404 Bills and your plan are covered. 34,350 is yours to decide. One line and one button, on Home, the day it arrives. |
| Every payday | What do I have to pay? | 3 lists: Coming up, Recurring and Bills list the same payments. The next one, 480, shows on seven pages. | 480 before payday. Covered. One list, on Plan. |
| Every payday | How much did I save? | 3 answers: 56% on Report. 45.2% and 43.1% on Financial health. | 26,459 kept this month, 56% of what came in. One answer, for the month you are looking at. |
| Now and then | What do I have? | Good: Net worth, one tap away. | Stays. Every account shows on Money itself. |
| Now and then | What do I owe, and when does it end? | No end date: Money says 66,500. Loans says 52,500 and leaves the gam’eya in a note. Neither says when it ends. | 66,500 The car ends in July 2028, the gam’eya in May 2027. One page for both, with the last month. |
| Now and then | How are my investments doing? | 28 numbers: Three screens, and four ways to say gain: +7,506, +5,673, +1,833 and +8.7%. | +7,506 this month. Worth 177,903. The total, the month and what you hold. The rest behind two doors. |
| Now and then | Am I safe if something goes wrong? | 2 aims: Goals and reserves aims for six months. Financial health asks for three. | 0.8 months covered. Add 5,404 this month. One page, one aim. |
| Now and then | Are my figures healthy? | A page of ratios: Eight ratios, such as Debt to cash 77.3%. Two are off. | Only if off a ratio speaks up beside what it is about. Financial health stops being a page. |
| Now and then | Where is that setting? | 23 rows: One list, 2.8 screens long. | Find it by typing. Or pick one of five groups. As in the V2 mockup. |

### The map that leaves (proposal)

22 pages to read become 13, in four places. **Home** (Am I OK?): Home with *Can I afford it?*, To do, Activity.
**Spending** (Where does it go, and what is left?): Spending with Budget in it; Closer look, which takes in Compare,
Calendar, Reports, More analysis and Report. **Plan** (What is coming?): Coming up with Bills; Repeating payments
(Recurring); Goals and cushion, which takes in Reserves and Financial health. **Money** (What do I have?): Money with
every account; What you owe (Loans and the gam'eya); Investments; Where new money goes (Planner); Prices with
Currencies. Nothing is deleted: what few people ask for moves behind More or into Settings.

This changes earlier owner decisions if approved: Safe to spend leading the phone Home (2026-11-25), the four shortcuts
on Home (2026-11-25) and *Left in plan* beside *Left for everyday* on Budget (2026-12-03).

### The full mockup (2026-12-23)

The owner's answers: 431 a day leads Home; *Safe to spend* keeps its name; Spending and Budget are one page; the answer
comes first and breaks down inside, without a fixed number of levels; merge, reshape and drop the rest as the AI judges
best; an investment account simulates the broker, an overview and then a tab for each market.

[The mockup](evidence/v2-mockup.html) opens in a browser and works on the phone and the PC, by day and by night. The
file now holds the look in *The whole app in the picked look* below; this section keeps the pages and what merged. Ten main pages: Home, To do,
Activity, Spending, The month, Plan, Set aside, Money, What you owe, Investments.

- **Merged:** Compare, Calendar, Reports, More analysis and Report into *The month*; Coming up, Bills and Recurring into
  *Plan*; goals, reserves and the emergency fund into *Set aside*; loans, gam'eya and instalments into *What you owe*; a
  category's limit and its history into one page; every suggestion into *To do*.
- **Dropped:** Financial health as a page (a ratio speaks up beside its subject when it is off), Age of money, Home's
  four shortcuts. Planner and Prices become buttons on Investments.
- **PC menu:** seven places (Home, Spending, Plan, Money, Investments, Activity, Settings) instead of eight.
- **Broker:** Overview, Egypt, Clouds and UAE as tabs, each in its own currency, the overview in EGP. A *Counts as cash*
  switch stands on every holding, in the broker's tabs and inside *How it adds up*. The dirham rate in it is an example.
- **Not in it:** Arabic, themes other than the original, and counting only a part of a holding as cash, which the app has
  today and keeps. The broker's tabs extend the 2026-10-16 decision (a tab per currency pocket) to markets and Clouds.

### The owner's five points (2026-12-23)

The owner looked at the full mockup and did not approve the look. The same mockup file was redrawn. This
drawn version was turned down too (next section); the points about focus, three items and comparing still hold.

| The owner said | Now |
|---|---|
| The header is a block of text: where should my eye go? | One figure in a cartouche, a label above it and one small tag under it. The sentences are gone from every scene page. |
| Latest is text on the background, not styled | Every list has a card made for its job: a receipt for payments, a wallet for accounts, stone for holdings, a river for what is coming. A small picture for each kind of money replaces the pale line icons. |
| No more than three items in a section on a main page | Three, then *Other* with its total, which opens the full page. New full pages: *All categories*, *What's coming*, *Everything you hold*. |
| The month's river is awkward | A train through the wheat: the whole train is what came in, the pink coach what was spent, the green one what was kept, on one scale. |
| The mirrored chart is not good for comparing | Two bars from one starting line, the gap marked, then the three categories that changed most. |

Also fixed: the title bar turned solid too late, so the header's text slid under it while scrolling. A category that is
over its limit now shows a dry Nilometer. Settings keep three groups and *Other*. Checked with scripts at 390 and 360
wide and on the PC at 1440 and 1100: nothing cut off or overlapping, no section of a main page above three items, and 29
click-through steps with the same figures as before. Still a drawing with sample figures; nothing in the app changed.

### The direction turned down (2026-12-23)

The owner's words on the redrawn mockup: "ugly, non artistic and not cohesive"; "we need to design how numbers appear
(different colour or font or size) and how sections are divided"; "your illustrations are also far away, not everything
needs to be a drawing, you can have charts and simple graphs". So the drawn scenes, the cartouche and the card made for
each job are out; the page structure (431 a day first, one Spending page, three items then *Other*) was not objected to.

[A small study](evidence/v2-numbers-and-sections.html) asks only those two things, on Home, Spending and Money at once,
with no drawing in it. Each page has one colour and one simple chart, and the line under every row is its bar.

- **First round:** numbers *Fading*, *Tall* (a narrow face) or *By colour* (a slab face); sections *Bands*, *Lines* or
  *Cards*. The owner: "something between bands and cards, I dislike your numbers, tall is not it, it looks weird, you can
  make it size bigger but not tall or elongated".
- **Second round:** three faces of normal width (*Clean*, *Round*, *Wide*) and two shapes (*Sheets*, *Blocks*). **The owner
  picked Clean:** every number in Manrope, the app's text face, large. And "sheets but not monotonous, make the inside
  edge has a colour or something".
- **Third round:** sheets (a band with a card's round shoulders, each lying over the one before)
  whose inside edge carries the colour of the money in it: pink goes out, green is yours to spend, blue you hold, teal
  is invested, ink is the record. The edge is *Rim* (one coloured edge, tinted sheet), *Layers* (three steps of the
  colour, white sheet) or *Glow* (the colour fades into the sheet). Sections no longer repeat one chart: bills on a
  timeline, columns by category, October beside September, a line for what is invested, and bars under rows only where a
  row has a limit or a share.
  **The owner picked Glow**, "but pick a good colour hierarchy", and asked for the whole app in this look.

### The whole app in the picked look (2026-12-23, waiting for approval)

[The same mockup file](evidence/v2-mockup.html), redrawn from nothing: every page and popup, phone and PC, day and night.
Its *Guide* tab shows each rule with the parts the pages use. No drawings are left. The colour hierarchy is two rules:

1. **Which colour: what the money is.** Green is still yours (can spend, left, set aside, kept). Pink is gone or owed.
   Amber is coming. Blue is what you hold (accounts, cash, investments). Ink is a record or a setting. A section wears
   the colour of its money, and the page its title opens starts in that colour. This folds the study's teal into blue. A
   category over its limit turns its page pink.
2. **How strong: how much it matters.** The answer is a solid deep header (figure up to 132 px on the phone, 150 on the
   PC); the first sheet has the full glow (42), the next half of it (34), a record almost none, its figure in ink (28).

- **Graphs:** one per question, 14 in all, listed in the Guide. A row has a bar only if it has a limit or a share.
- **Boxes** stay only for savings the owner of the money named: Clouds and goals.
- **Checked by script:** 78 screens at each of 390, 360, 1440 and 1100 wide, nothing cut, overlapping or too small to
  tap; the palette's text contrast by day and night; no section of a main page above three rows; 37 click-through steps;
  axe-core 4.10.3 on 75 pages and popups (phone by day and night, PC by day) without a finding.
- **Not in it:** Arabic, the other themes, and counting only a part of a holding as cash.
- **If approved:** the app's guideline changes first (A03 colours, headers, cards and charts; the same for Part C), in
  English and Arabic, then the app page by page. The amber header is the closest to call: it is the one deep colour that
  can read as brown.

### What a second budgeting review changed (2026-12-23)

The owner gave a 33-page outside review of the app at `ee8cf1bc`, the same commit as `main` that day, "as a guide, not an
order". It does not question the look. It asks whether each screen's answer is true and complete. Its four main faults
and its late-posting case were run again here on a clean copy of `main`, and all five are real (lines in
[the inbox](../../INBOX.md)).

| The review | V2 now |
|---|---|
| A purchase check can say yes while the paying account misses a bill | *Can I afford it?* asks which account pays, names the bill, the day and the amount short, and offers an account that works. It writes nothing. Exactly zero says *nothing left over*. |
| Hide amounts leaves amounts readable | An amount is marked where it is drawn, so buttons, graphs, notes and spoken labels hide too. Counts and dates stay. |
| Two pace references on one screen | One: last month on the same day. The category bar's tick was an even spread over the month; now it is *21 September*, as on Spending. |
| The To do count mixes what costs money with suggestions | Home and the PC menu count what needs you (3); *5 can wait* is a row under them. |
| A covered bill is not a paid one | New state, *A bill is late*: its section turns pink and the row says *2 days late*. |

**It supports:** one leading figure instead of three balances and a daily amount; one Spending page; comparing equal days;
fewer charts. **Left out:** shared household budgets, more import formats and receipt reading (new products, not this
look); its study with 12 people (the owner waived tester checks, 2026-11-22); its table of 34 apps, whose sources it calls
uneven. **For the build:** large text at 200%, and the calendar as a real table for screen readers.

### Lightning, back in V2 (2026-12-23, waiting for approval)

The owner on the mockup above: the direction is good (simple, polished), but nothing on it says Lightning: no logo, no welcome, no drawing in the header; the charts are very basic; grey is everywhere and the meadow palette is gone; Add has no number pad and no microphone and shows every category at once. "I want you to look at Lightning, what we have today, to see what you omitted." Today's app was photographed page by page on the phone and the PC and compared.

| Left out of V2 | Now |
|---|---|
| The two leaves | On every main tab of the phone, on the PC's side and on the felucca's sail |
| The welcome | *Good morning, Mohab*, the day and how far payday is, above 431 |
| The header's drawing | One river, five places: the Nile (Home), Cairo at rose dusk (Spending), the felucca on its way to the payday flag (Plan), the valley (Money), Giza (Investments); each with its night. In the header only, never behind words. The shapes are those of the approved first run (IV-11AU) |
| The meadow palette | Mint, azure and rose only. Amber, plum and grey fills are gone; a comparison is a paler step of the same colour; records wear a mint into azure wash |
| Icons and bank logos on rows | Back, tinted by the money: rose out, green in, azure moved or held |
| Rich charts | Tiles for where it went, two months as two lines, bills as circles on the river, cash ahead with its lowest day, the month as a flow, a ring of what is held, a gauge for a limit, a share against what was paid. A finger along a line reads any day |
| Add | The river at dusk, a number pad, the microphone, bank messages, one category chip filled by the payee; account, day, note and split are one chip each, and Save never moves |

Kept simple on purpose: one figure on each page, three rows a section, no strip of shortcuts on Home (Add does all four), no drawing below a header.

**A third outside review, of the version before (an AI's; the owner had not checked it).** Agrees, and is built: a category opened from September stays in September; a transfer changes both accounts, has one Undo and refuses the same account; the message repeats the exact amount (*150.50 saved to Food*); Add has a day; Save is always in reach; a half-typed payment survives a turned phone; Arabic digits are read, and 1,50, −250 or 1.2.3 is refused with an example; a purchase that was checked can be added with the result the check gave; the first payment finishes the first day; *over your safe money* offers one step that fixes it; Home says how much of the safe money is still invested; a popup keeps the focus and gives it back. Does not fit: a smaller 431 with its trend in a popup, *Review* in place of *Pay* and *Confirm*, a sale scenario in place of the count-as-cash switch (the owner asked for the switch), and a study with 8 to 12 people (tester checks are waived, 2026-11-22).

Checked: 70 steps through the pages, 93 screens at four sizes, contrast and hidden amounts by day and night, and an accessibility scan of 88 screens on the phone and the PC, day and night, with no finding. Not a real phone. The same file as online: [v2-mockup.html](evidence/v2-mockup.html).

### Small touches (2026-12-23, waiting for approval)

The owner likes this direction a lot and asked for small touches:

| The owner said | Now |
|---|---|
| Home is monotonous: one colour and its shades. The welcome should break it, slightly larger and maybe white | The welcome is white and larger, on a sky that runs from deep azure through mint to gold at the water. The other four main pages do the same in their own colours (Cairo rose, Plan teal, Money green, Giza azure into sand); the pages inside them stay light |
| A section is good, its header looks like someone put text there | Three soft banks of the river in the section's own colour run behind the title |
| (on a draft) No to the new leaf icons on the sections; the title must not be grey, it reads as subtext | The icons are gone. The title is larger, bolder and in the deepest step of the section's colour |
| Compare with a 6-month average, not only last month | Two buttons, *September* and *6-month average*, on Spending, on a category and on The month. It is the Glossary's *Usual month*: the six months before, up to the same day. In the sample it changes the answer: 1,332 less than September, 744 more than the average |
| A fund's goal belongs to the brokerage; the gain and XIRR are enough | A Cloud shows what it is worth, what it gained and its XIRR, over a line against what was put in. No goal, not even when a new one is added, and Clouds left the goals on Plan |

Open for the owner: today's app shows XIRR only after 365 days and the plain return before that. The mockup shows XIRR on Clouds from the start and keeps the plain return for shares and gold.

Checked: 80 steps, 93 screens at four sizes, the words on every sky and section head against the pixels behind them, and an accessibility scan of 88 screens, on the phone and the PC, day and night, with no finding. Not a real phone. The same file as online: [v2-mockup.html](evidence/v2-mockup.html).

### Your mix, sums in Add, a plain logo (2026-12-23, waiting for approval)

| The owner said | Now |
|---|---|
| A white thing is drawn around the logo, remove it | Gone. On a deep sky and at night the logo is the app's own `lightning-mark-on-dark.svg`, with nothing around it |
| Add needs + − × ÷ so a sum can be done inside | A fourth column of signs on the number pad. The answer shows under the sum and is what is saved. × and ÷ go first, as on any calculator; an unfinished sum, a division by 0 or an answer of 0 or less is refused with an example |
| Investments is understated; the biggest thing is my % in funds or stocks against what I want, and whether I am sticking to it | *Your mix* is the first thing under the total on Investments: a wide ring for what is held, a thin one for the target, and each kind as "30% under" or "On target". Its page shows now over target, this month's money against the target, and the new money it takes to get there without selling. *Invest new money* fills the kind furthest under first. Money opens Investments from its header and as its second section, Settings and Search find the targets, and To do speaks up when a kind drifts |

Open for the owner: since 2026-11-14 (NF-12AM) targets are set by risk level. The mockup sets them by kind (certificates, gold, stocks, funds) and still reads them by risk with one tap. "On target" is within 5% of the target, a figure the AI chose.

Checked again on this build: 106 steps with the mix and the sums worked out by hand, 95 screens at four sizes, contrast day and night, hidden amounts, and the accessibility scan of 90 screens, with no finding.
