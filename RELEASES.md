# Release notes

What changed in each version, in plain words. Generated from `ai/changelog/` by `python tools/release_notes.py`; do not edit by hand. The full detail for each version is in the same folder.

## 3.6.0 · 2027-01-02

**Capture**

- On the PC, a transaction now edits on its own line, notes have their own column, and the actions for ticked rows stand quietly above the list instead of pushing it down.

**Plan**

- Budget suggests a limit for what you spend on every month, as your average, a share of income or a fixed amount, and the limits you already set move into your monthly budget.

**Own**

- A broker such as THNDR opens on what it holds: every holding with its units, value and gain, and its cash in a row of its own.
- Selling on the phone shows how much you and anyone you hold for have, and fills in the money from the latest price; new prices, total losses, dividends into a bank or more units, and changes of owner are recorded in the same place.
- Count as cash is one page now, with a switch for each account and investment, and it shows at once what that leaves safe to spend.
- Buying, selling, dividends and new prices on the PC now use one form, with your investments and who holds what beside it.

## 3.5.1 · 2026-12-31

**Capture**

- A transaction in a month you checked against the bank can take a new payee, note, category or split; only its amount, date and account stay locked.
- A full copy of your records saved by an older Lightning loads again instead of asking for sheets it never had.
- Setting up a new phone? If you already have a Lightning file, tap "I have a Lightning file" and skip the bank, salary and cash questions.
- Load a corrected Lightning file into the profile you are already in: compare your balances first, a copy is saved, and you can go back to it.
- When a file cannot be imported, Lightning now says what the file is and what to do with it, in English and Arabic, and lists any sheet or column it did not read.
- Import your data gives you a prompt for ChatGPT, Claude or Gemini that turns your old records into one file Lightning can read, in English and Arabic.
- The starter workbook has a Transfers sheet, so cash withdrawals and card payments come in with everything else and never count as spending.
- Bringing in your own workbook now accepts similar payee names and Arabic category names, and uploading it twice never repeats a payment.
- Typing "thndr cloud" in the investment search finds every Cloud you hold, even misspelt, and a name that is not there can be added in one tap.

**Understand**

- The Ask AI file's movements now add up to every account's balance, even for a month that is still running, and interest from a bank account is shown apart from what your investments paid.

**Own**

- Delete inside a window or sheet now waits for your answer, so Cancel really keeps the entry, and Undo is no longer covered by "Loading…".
- On the phone, Count in Safe to spend and Sell the oldest first in an account's menu now save when you tap them.
- Investments names the cash ready at your broker, and everyone you hold investments for has a page with what they own, what they paid and what it gained; "Whose is it?" gives them units you already recorded.
- When you sell, Add shows how many units you hold and what is left, with Sell all, and Update value turns the new worth of a Cloud or fund into its gain.
- Searching your investments now finds them by Arabic name, by words in any order and with small spelling mistakes, and the main search opens the investment itself.
- Clouds no longer ask for a new price, and Add shows each one by its own name.
- When you hold investments for someone else, Add and your broker's total now show the value of your own share only.

**Everywhere**

- On Windows, Plan and Investments open again instead of saying that something went off course.

**Feel**

- On the phone, Back returns to the place you left on every page, and asks before it throws away something you typed and did not save.
- On the phone, every tap on a tab and every press of Back now goes where you meant, and pages open much sooner after you save something or while prices are loading.

**Reach**

- Themes can be bought on Google Play: Lightning now asks for them under the names they have in the store.
- On Google Play, the Library waits longer for prices on a slow connection, and when a theme cannot be bought it now says why.

## 3.5.0 · 2026-12-30

**Understand**

- Forget a whole group of things on your to-do list in one tap, undo it, or bring any of them back later.

**Own**

- A refund that exactly matches your latest purchases now links to them by itself, with Undo; when more than one match is possible, the likeliest is ticked for you to check.
- Matching a refund to its purchases now shows how much is left to pick after every tick, and stops when the refund is used up.

**Feel**

- On the phone, Settings is now at the top of every page, in the same place, and it takes you back to the page you came from.
- The strip at the top of the phone now takes each section's colour as you move between tabs, and matches Cotton and Papyrus instead of turning black.

## 3.4.0 · 2026-12-29

**Understand**

- Your holdings now show each group's share of the total, and each holding's gain as a percentage beside the amount.
- Investments and the month now show one bar of what came in: how much you invested, kept as cash and spent, adding up to 100%.
- Spending › Days shows what you usually spend apart from one-offs, day by day or in whole weeks, and one tap puts a wrong guess right.
- The boxes of where your money went are now easy to read, however small a category is.

**Protect**

- The first opening of the day is quicker: the daily backup copy is now made just after Home appears.

**Feel**

- On Android, the strip with your phone's back and home buttons now matches the app's bar above it.
- The Christmas theme now dresses the whole phone: a new scene and colour for every section, a garland, snow on the cards and lights along the bottom bar.
- In the Christmas theme the Add button is now an icy snowflake.
- The three-dots menu on the phone is now one clear sheet: what you can do first, then settings with switches.
- On the phone, a little boat sails at the top while your profile opens, so you can see it is working.
- Menna's sample story on the welcome screen opens again instead of saying it could not be added.
- Moving between Home, Spending, Plan and Money is much faster on a phone, and pages open while a backup copy is being written.
- Tapping a switch, a filter or a month no longer throws the page back to the top.

## 3.3.0 · 2026-12-29

**Understand**

- Ask AI now asks what about and when, then gives you one Excel file with your question already inside. On the phone you share it straight to your AI app; payees and notes stay out unless you switch them on.

**Protect**

- On Android, your phone's own Google backup can keep a locked copy of your records, so a new phone says Welcome back and your 4 numbers open them. A switch in Backups turns it off.
- Forgot your password? Type the four numbers you picked, on your own device, and choose a new one. There is no long recovery key to write down any more.
- If an update or a damaged file ever stops your records from opening, one button takes you back to your last good copy, and Backups lets you go back to an earlier day.
- A good backup now restores even when your current file is damaged.
- Updating Lightning while your PC has your records no longer locks you out: both devices open, and the PC's changes come home to the phone.

**Everywhere**

- Connect your PC to your phone without typing anything: the same number shows on both, and you tap Yes on the phone.

**Feel**

- On the phone, themes have a library of their own: tap a card to step into its world, try it on your Home, and get a thank-you when you buy.
- The theme library is on the PC too, and Papyrus and Cotton now have their own river on the phone's Home.

**Reach**

- A theme paid for with a slow payment on Google Play now unlocks by itself, without opening Settings.

## 3.2.0 · 2026-12-29

**Capture**

- A bank message now asks for its category with icons and a search, like Add, and Arabic amounts show Arabic digits.
- The phone's import review now says how many rows are ready in Arabic, and "1 needs you" reads correctly.
- Egyptian funds now get their prices from the fund regulator and the fund managers' association, each with its own date, and Lightning asks you when a price does not look right.
- A damaged or password-locked file is now refused with a clear message instead of an error page.
- Bank statements that write dates as 20261201, a dash for no amount, or DR and CR after an amount can be imported.
- Bank messages about a card used abroad, a cancelled payment, an evening time or a shop called Duty Free are read correctly.
- A new profile starts with 45 ready payees, from Carrefour and Uber to Vodafone and Netflix, each with its usual category; rename, change or delete any of them.
- Lists show the five you use most, and Other opens the rest: payees, categories, accounts, banks and what you own. Search still finds everything.
- Voice entry now understands «ألف ونص»، «باكو»، «خمستلاف» and pounds with piastres, and still asks when an amount is unclear.
- Add is a calmer popup with large keys and a search in every list, and its new Invest tab records a buy, sale, dividend, interest or split from what you own.

**Plan**

- Plan now shows this month's budget, your bills come to one total on every page, and Cash ahead starts with its lowest day.
- Your phone budget is now one amount that sets itself, from your usual, a share of your income or a fixed amount, with bills kept apart.
- You can change your budget, or one category, for this month only, and type over any amount in the split Lightning filled for you.
- On the computer, too, you set your budget once and it renews itself, with how it splits, what is left and what moved on one page.
- Target allocation on the phone shows one amount and a bar for each risk level, with a switch for selling or only adding new money.
- A bill in another currency keeps the app working when its exchange rate is old, and a small "!" beside the amount shows the rate and its date.
- A bill whose name is close to a saved payee's can be paid, and so can a broker's fee and interest.

**Understand**

- On the phone, Spending shows your everyday money and your bills apart, so rent no longer hides everything else; one tap opens the bills.
- On the phone, Spending's charts fill their box, and a payee, Compare and the Calendar are shorter and easier to read.
- What changed in your investments is now its own page with three charts: why you gained or lost, which investments did it, and how the start of the month became the end.
- Target allocation's amounts now add up: move what it says between the levels and every level lands on its target.
- A bank payment and the gold, certificate or shares it bought are no longer counted twice: To do asks if they are the same one.
- Saving gold, a certificate or a sale asks "Is this the same payment?" when a bank message already recorded that money, so it is never counted twice.
- On the phone, Spending answers five questions without scrolling: swipe or tap Where, Pace, Days, Who and Months, and press and hold the line to read any day against last month.
- Spending now shows your last six months side by side, with what you spend in a usual month.
- A category shows its last six months, and every category and everyone you paid can be opened in one tap.
- Tapping Stocks, Gold or Funds in Money opens only that kind.
- A category's page now says everything you spent and counts every payment, and its monthly average skips the months before you started.

**Own**

- InstaPay is no longer in the list of banks and wallets, because it moves money and holds none; bank messages about it are still read.
- What changed now measures only what you invested, so its percentage and totals match Investments and Money, and the investment pages are shorter with the answer first.
- Accounts are grouped the way Money groups them, What you owe opens on the same total, and an account shows its last five payments first.
- A purchase, sale or move dated before a stock split you already recorded now changes the units you hold correctly.
- You can move any number of shares to another broker, and record a split, even when the cost does not divide evenly or a payee has a similar name.
- The fund list has 18 more Egyptian funds, and savings funds start as low risk instead of being counted as shares.
- A certificate the bank let you cash in early can be recorded, even if you never typed its earliest withdrawal date.

**Protect**

- On the phone, the fingerprint is asked for by itself when Lightning opens or has locked by itself; the password box and Open stay in reach with the keyboard open.
- Updating prices now asks for every market's prices, every currency and gold, the same for everyone, so no price site can tell what you own. Rates for the Gulf currencies arrive again too.
- Back and Close can no longer be pointed at another website by a crafted link.
- A name with { } in it no longer stops Home from opening.

**Everywhere**

- Moving all your data through Excel now works when an entry is older than its account.

**Feel**

- On the PC, Spending shows everyday money and your bills side by side, Budget shows the same bills total as the phone, and the first Home shows the money you entered.
- The first Home shows the money you just entered, your bank is picked by its logo, and Settings is shorter with a search on top.
- Home on the phone is shorter: what waits for you is grouped, and Safe to spend opens on its answer.
- The list of categories or payees no longer opens off the bottom of the screen.
- The Lightning logo at the top of the phone's pages no longer has a pale light behind it.
- Lightning opens on the river: a boat sails in while the app loads, then login rises over it, blue by day and at sunset in the evening, and Home wears the same sky.
- Messages now sit above the tabs instead of over them, each one has an X, and a small boat sails while the app works.
- On the phone, pressing Home or any other tab opens it in one press from any page, and asks first if you typed something you have not saved.
- On Android from Google Play, trying a night theme now takes you to its Buy button.
- Trying a theme on the phone now shows a small message, with a Buy button that opens Google Play.
- When an exchange rate is missing, Home now takes you straight to where you type it.
- Banks, wallets and shops now show their own current, clearer logos.
- Search now finds every page, action and category by its Arabic name, and answers questions like «المطاعم الشهر اللي فات».
- The Arabic now reads the way people in Egypt speak, with one word for each thing.
- On an Arabic phone the search icon sits on the right side, and the bank message example reads in order.
- Home shows what is in your accounts beside Safe to spend, and your latest payments moved up, with a small mark on each one a bank message recorded.
- On the phone, Until payday and Coming up share one box: swipe or tap a name to change, and press and hold the line to read any day.
- "Can I afford it?" is now a popup: type the amount and read yes or no with what you keep, right beside Safe to spend on Home.
- On the phone, a popup is no longer covered by the cards behind it, and an error on Can I afford it? can be read.

**Build**

- Old finished audit reports, their screenshots and the out-of-date handbook are cleared out of the repository.

## 3.1.0 · 2026-12-24

**Capture**

- The register shows who owns foreign cash, labels conversion amounts correctly and counts fees in the daily total.
- Daily totals cover the full day across pages and account searches only count fees paid there.
- When the microphone mishears a shop or a category, Lightning works out what you probably meant, in English and Arabic.
- The microphone no longer cuts you off at a pause, and it understands days like "December 15th" and "2 days ago", shops like Talabat even when misheard, and corrections like "150, no, 200".
- The microphone in Add is easier to see and shows that it hears you: its bars move with your voice and your words appear as you speak.

**Plan**

- On the phone, Plan now says how much is late, shows your next pay, and lists every coming payment behind one tap.

**Understand**

- Search, the glossary and every page title use the same names as the new menu.

**Own**

- Foreign property stays in net worth without inflating cash on the Currencies page.

**Protect**

- Delete your data in Settings now works: 30 days to change your mind, or gone for good with your password.
- Backups and the copy outside the app open from one row each, with their dates and buttons inside.

**Feel**

- The phone has a new look: one answer at the top of each page, on a sky you can recognise, then sheets of colour with the details.
- The PC has the new look too: Home, Spending, Plan, Money and Investments answer first on their own sky, and the side menu shows every page of a section.
- Messages say what happened in one short line you can close; tap one to see the details.
- A quieter app: no line of explanation under every row and button; press "?" or open the row when you want it.
- The first screens move smoothly on slower phones, and Start fresh shows the short tutorial first, with Skip.
- A currency shows its code only; its full name is in the list you open and search.
- On the PC, choosing Arabic on the first screen now keeps your new profile in Arabic.
- On a narrow phone, the "review this bill's amount" card no longer runs off the edge.
- In a paid theme, forms on the phone no longer show a pale box inside their card, and buttons on the sky are easy to see.
- The X on a To do row, and Dismiss on Budget's cards, now work at once instead of after several seconds.
- Large figures stay inside their tiles on Home, Money and Budget, and choices, calendar days and chart axes no longer spill over their edges.
- Tabs, fields and small buttons are now a clear green instead of gray or pale blue, with the tab you are on in navy.
- Everything you can press now looks like it: links at the end of a page are rows with an icon, and short ones are green buttons.

## 3.0.0 · 2026-12-23

**Capture**

- Importing an older statement no longer changes the balance you typed for today, ready rows save even when one row has a question, and a deleted payment always comes back with Undo.
- Importing reads 12,5 as twelve and a half instead of 125, keeps rows whose names hold quotes or apostrophes in their own columns, and accepts files you opened and saved in Excel.
- You can edit an entry in place in the register even when its category was archived or is one Lightning files itself.
- The Excel import template works again when one of your category names holds a hidden character.
- On the phone, From SMS has a new row, "Something missing?": see the messages that were skipped and why, open one that is already saved, add one by hand, and check which banks Lightning reads. Messages with a code or password are never kept.
- See what you paid and got back by category without matching every refund to a purchase.
- Lightning now handles repeated transfers, split purchases and recurring income more carefully and opens the specific payment or claim you want to review.
- Speak an expense into the microphone beside the amount, review its details and save it with the new Nile at dusk keypad.
- Saying "بمية وعشرين" now records 120 instead of 20, and a new profile is offered food and transport first, with the right category for shops like Talabat and Carrefour.
- Saving a bank message from before you set up an account no longer changes the balance you typed, and a phone with no account yet now shows you how to add one.
- Bank SMS payments that end with "never share your OTP", or from a shop named by its website, are read again.
- The microphone now offers to download Arabic when it is missing, shows one line with what to say, and understands more amounts, like ميت جنيه and تلات تلاف.
- From SMS on the phone is now one short list of payments to check: tap one, pick its category, and Save, next opens the following one. Pasting messages, saving by itself and the history moved behind the ⋯ button.
- The Add screen shows when a microphone tap needs another try and keeps the amount you typed.

**Plan**

- A trip you paid from savings or kept outside the plan no longer pushes the month's spending below zero when someone pays you back for it.
- Editing or paying a bill in Kuwaiti dinars no longer cuts its amount to two decimals.
- Moving a bill's or a loan's day keeps the months you already paid as paid, and changing an expense's category, date, note or split no longer unlinks it from its bill or its savings.
- Moving money between two budget categories for good no longer adds a one-month top-up to every later month.
- What if? no longer adds a salary that is already late a second time, which made every later month look richer.
- The payday proposal now offers the same emergency fund top-up Cash planning asks for, even when you set the fund up before your first month.
- Putting a category outside the budget now takes its limit out of Planned too, and brings it back when you put the category back.
- Your own part of a purchase shared with work or a goal stays in the month's plan, and a bill moved months ahead is due again.
- Due before payday now includes bills that are late or due today, so it matches the list under it.
- On the phone each goal is one row; tap it to add money, say you paid it, change it or delete it. Your payday plan is one list with one button, Share it out.
- A bill you pay from dollars, broker cash or an account you set apart no longer lowers Safe to spend.
- On the phone, a yearly bill shows what you will really pay, with its monthly share beside it.
- Due before payday now shows the same amount on Bills, Home, Plan and the payday plan, and it counts your gam'eya instalments.

**Understand**

- A subcategory you keep outside the budget no longer raises its parent's average limit, and the phone's Where it went chart counts a subcategory with its own limit only once.
- Lowering or voiding money back you had linked now updates the reserve that paid, the claim and the list of what came back.
- Spent on the Spending page and Home no longer counts what work pays you back for, and a day in the Spending calendar lists the money back its figure counts.
- Spending for all time opens about five times faster when you have years of entries, and Home and the phone's pages are quicker too.
- Catch up lists every late bill: tick the ones you paid and save them together, with one Undo for all of them.
- On the PC, money in lists the expenses it can pay back, to tick, and Reimbursements now starts with money that is not linked yet.
- Money you get back later, from work, a friend or a shop, now comes off the month you spent it once you link it, so your spending no longer jumps around. On the phone, choose the same category under Income and tick what it pays back; the Reimbursements page is simpler too.
- On the phone, a small "!" beside Net worth and In your accounts names any account not counted because a rate is missing, and a small "?" on Home explains an account that also holds money for others.
- Spending now has a Calendar tab that shows each day's payments, Compare uses the same month picker as Spending, and Back from a category returns you to the same month and scroll position.

**Own**

- When a certificate's rate changes, payouts you had already matched follow the new rate, so To do stops asking for the old difference.
- Deleting a certificate removes it from your certificates instead of showing it as redeemed.
- A flat, house or land shows as Real estate with its own colour in your portfolio.
- On Prices, tap the date chip to see or enter prices for another day.
- Investment pages are simpler: a holding shows its value and gain since purchase first, Prices has one field per investment, and the Planner and Targets count the same investments.

**Protect**

- A PDF statement made to use up the memory is stopped earlier when you import it.
- Undo now works right after you add an account with money in it, and a loan paid in full no longer shows a leftover instalment after an early payment with an earlier date.
- Money someone owed you for something a goal or your emergency fund paid now goes back to it, as a refund does.
- A date typed with the wrong year or an impossible amount is now refused with a clear message, instead of saving and breaking a page.

**Everywhere**

- A new start page lists your profiles and lets you move each one between phone and PC, or remove it with 30 days to put it back.
- Your phone and PC now keep looking for each other while the page is open, so you type two digits instead of an address.
- In Arabic, a note you typed is never half translated any more, and the messages, chart labels and lines that were still in English now read in Arabic. In both languages a payment shows its category and account by name, never a stored code, and a few confusing words are plain ones.
- On the phone, adding a bill, a loan, gold or a certificate asks only for what it needs. Everything else is one tap away under More options, and anything you already filled in stays in view. Choosing from a list inside a sheet no longer closes the sheet without choosing.

**Feel**

- The first time you open Lightning, a short trip down the Nile shows how it works and why your numbers are safe, then asks one thing at a time. Skip it whenever you like.
- Clearer screens on the PC and the phone: a certificate's page lists your certificates, Home says what is set aside, import leads with the rows that need you, and nothing runs off a narrow window.
- Choosing your bank no longer changes the type of account you picked, and the Add a goal form lines up on the phone.
- Spending, Budget, Home, Money and Reserves open faster, above all with several years of records.
- Every screen is tidier: headings no longer sit on a card's edge, cards never touch, buttons fit their words, bars you compare share one length, and spending is always rose.
- If Lightning cannot start on your phone, it says so plainly and offers Try again.
- The free theme is now called Original.
- When something can't be saved, Lightning now says why in plain words, in English and Arabic.
- Saving an expense works on the first tap, Top up opens the page that tops up, and finishing something from To do brings you back to To do.
- Everything that needs you is now in one list, To do, with the same count on every screen, on the phone and the PC. Go through it one by one, hide what you do not need and bring it back later. Reminders are now switched on in Settings.
- The Christmas theme now hangs its garland across the top of every page, ties its bow clear of the headings, and puts a star and lights on the Nile scene.
- On dark themes, the opened Bills due, Reserves and Kept apart rows on the Overview can be read again.
- Adding a rule on the phone now asks two things, who and which category; the rest is under More options.
- On the phone, checking an imported statement is one short card per row: who it was and its category, with the other fields one tap further.
- Currencies, exchange rates, Ask an AI, Export, Zakat, Bought in instalments, Devices and Profile settings on the phone now say what they do, with icons, described choices and fewer open forms.
- Compare scenarios is now What if?, and Change ownership on the phone is now Whose money is it?
- A form that is refused on the phone says why once, not twice.
- On the phone, choosing a day in the calendar inside a sheet now fills the date instead of closing the sheet.
- On the phone, a payment, a property, Adjust balance, Import statement, and the Budget and Zakat settings are clearer, and Financial assets and Forecast inputs are now called Investment list and Forecast gaps.
- Bills keep working after you archive their category, a hidden investment you still hold can be priced and sold, and lists offer only accounts and investments that can be saved.
- Saving an old entry, bill or certificate without changes no longer drops its category or its type, and adding a certificate or a first transaction on a new phone opens the right form.
- Plain pages such as From SMS, Payees, Add gold, Reimbursements and the emergency fund now show icons, clearer names and one obvious next step.
- Choosing how much Lightning saves from bank messages is now three described choices, saved as you tap.
- Investments and account pages are shorter, a dollar account with no rate shows its dollars instead of 0, and forms open when you press their button.
- On the phone, a page with four tools in its top bar (Investments) now shows its full title on one line.
- A budget or bill sheet opened by its own link now has a title and a Back button, and the phone transaction page names its category without the group.
- Spending and Investments headers now show a landscape of Cairo and the pyramids of Giza, in your theme's colours.
- On the phone, the savings-rate line marks its latest and lowest months, and money held for others shows as a tidy row you can tap.
- Empty lists show a tidy card with one way to start, and "Nothing is due" shows as a green tick line.
- Plan and Budget pages show fewer grey notes: explanations sit behind a ? tip, and empty spots say what to do next.
- A holding's Planning sheet explains Risk level and Horizon in small ? tips, and its gains read as a short list.
- A circle's page shows what is due and your payout as clear rows, with explanations behind ? tips.
- Reserves, Currencies and Change ownership show their explanations behind ? tips and a clear card when no account uses another currency.
- Empty Recurring, Loans, Coming up, Rules, Import and Compare pages show a clear card saying what to add.
- Settings pages and Payees keep explanations behind ? tips, and an empty Payees list or a finished import shows a clear card or tick line.
- A finished list shows a green tick line, and a gold account's money held for others is a row you can tap.
- On the phone, every page now shows its name and a way back at the top, forms no longer show unrelated tabs, and amounts start without .00.

**Reach**

- Settings opens at once in the Google Play version, a theme you bought unlocks without opening Settings, and a refunded purchase no longer keeps Settings from opening. Your name shows with its spaces, the import template downloads from any profile, and a second tap while setup is busy does no harm.

## 2.5.0 · 2026-12-13

**Capture**

- Speak expense now shows when the microphone is ready and lets you retry if voice input stalls.
- Enter phone expenses with a number pad, Smart entry or dictation.
- Tap Stop to finish speaking and review the expense.
- Lightning keeps repeated bank alerts distinct and asks you to correct unclear amounts before saving.

## 2.4.2 · 2026-12-12

**Capture**

- Lightning skips more English and Arabic approval prompts when reading bank alerts.
- Lightning filters verification codes and offers from bank SMS and keeps long merchant names clear of amounts on phones.

## 2.4.1 · 2026-12-11

**Capture**

- A new phone profile is offered to read your bank SMS on its first screen, so payments are recorded without typing.

**Everywhere**

- The phone app no longer closes by itself when the phone is low on memory, the screen is resized or a background sync is cut short; if it ever does, it offers to send us the details next time.
- If something goes wrong on the phone, Lightning goes back to Home instead of closing, and every Play build is now tried on Android 14 and 16 before it is uploaded.
- Lightning 2.4 closed at once on Android 16 phones; it opens again.

**Reach**

- The phone app tells you plainly that bank SMS stay on your own devices, never spins for ever after Back, and helps you allow SMS reading after refusing it twice.

## 2.4.0 · 2026-12-05

**Capture**

- One bank message with an impossible time no longer stops Lightning reading your bank SMS.
- Adding an expense on the phone fits one screen: the keypad sits under the amount, Save is never hidden, and rare fields wait in More options.
- The expense form opens faster with long payee lists and responds faster when you type or dictate a correction.
- Lightning can recognize common Egyptian merchants when you bring in a statement.
- Review suggested categories for your statement and choose which rows to file together.

**Plan**

- On the phone, Fill this month's budget shows every proposed amount again, Compare scenarios and From SMS go back where you came from, and Recurring says what share of your income its bills take.
- On the phone, Budget's pages come back to Budget, show whole pounds, warn in one colour when spending runs ahead, and keep their explanations behind a question mark.
- Plan on the phone now counts your gam'eya instalment in what is due before payday, opens a plain Calendar, and gathers what lies ahead in one card.
- Payday counts money already saved for upcoming bills, and marking a payment unpaid holds across refreshes.
- Decide how to budget changed income directly on your phone and return to the remaining overage after covering spending.
- See the exact gap in your plan on PC and phone, and check whether an extra purchase fits.
- See overdue bills and exact cash shortfalls, and record a checked purchase today or schedule it for later.
- Check how a purchase affects budgeted spending, savings and scheduled payments, and see when the paying account runs short.
- See the same purchase advice when you enter a date in day-first format.
- Bills in Upcoming and the Overview's week now say "Paid 5 Oct" or "Due 20 Oct", and paid ones fade so what is left to pay stands out.
- Budget now says what happens to money you don't spend, answers "Can I afford this?" and covers an overspend in one tap.
- Mark a big purchase as a one-off from Budget, paying it from a reserve or keeping it outside this month's plan, so one fridge doesn't wreck the month.
- When your salary arrives, Budget offers this month's plan and one tap confirms it, no setting to switch on first.
- On the phone, Budget's category list now adds up to the total above it, and each amount says whether it is left or over.
- Budget is shorter: repeated cards are gone, the month picker shows just the month, and untouched categories fold away on the phone.
- Budget now shows what is left in your plan and what is left for everyday side by side, with a "?" that explains both and a button that shows how they add up.
- Paid foreign bills and income keep their recorded value as exchange rates move.
- To do opens the same overspend suggestion as Budget, where you can review both limits before confirming a move.
- Can I afford this shows when your account would run short and how much your plan still needs after a purchase.

**Understand**

- On the PC, Transactions opens on this month's money in and out, notes show in full, and chart months read like Jan 2026.
- Chart months read as words, like Jan 2026, on the phone too, however long the chart.
- Budget no longer shows a negative plan when your bills are more than what you planned.
- On Investments, "See them" under Income collected now lists certificate interest, so its rows add up to the card.
- On the phone, Investments, Financial health, Zakat and the money report are shorter, colour each bar by what it means, and every page they open has a way back.
- Overview shows the correct gain after the last debt repayment, and the rounded breakdown adds up on both screens.
- Overview explains which holdings still count toward a sale, and phone Investments uses the selected currency for the sale estimate.
- The phone report respects your selected days and explains when missing prices affect your figures.
- Investments explains measurable returns, historical performance and benchmark shortfalls.
- Open investment performance below phone holdings to see the return and its coverage.
- Investment transfers, statement imports and month-end returns now reconcile across brokers and currencies.
- Investment return details and dividend validation use the profile language.
- Investment totals and currency attributions reflect the holdings you owned and the valuations available on the date selected.
- Tap any headline figure to see how it adds up in a pop-up, without the page jumping.
- On the phone, lines that only repeated a figure or a heading are gone, so each card says something new.
- Budget plots refund months below zero and opens the transactions behind your biggest spending day.
- Budget compares spending through the same day and opens each named spending category in the selected month.
- An Ask AI button on Summary, Spending, Budget, Cash planning, Holdings and Accounts copies one ready-made message for ChatGPT, Gemini or Claude, with your question, your figures and your own categories, payees and bills; on the phone you can send it straight to an AI app.

**Own**

- Correct an account’s starting balance and see its selected currency while setting it up.

**Protect**

- You can make a separate editable PC profile from the last phone records saved on this computer.
- A phone can resume an interrupted return even when an earlier checkpoint write was cut short.
- Workbooks exported before remembered payment matches still import into a new profile.

**Everywhere**

- The phone's Money tab opens faster: it reads about a fifth less from your data.
- On the phone, Accounts, Goals, Gam'eya and Search open on what you need, every page has a way back, and bank logos are clear.
- On the phone, Settings' pages come back to Settings, and its rows show their figures instead of explanations.
- On the phone, Home's Pay button reads in dark themes, a job started on Home brings you back to it, and the line under Safe to spend says it is your everyday budget.
- On the phone, Money shows Reports and Plans with a figure on every row, keeps you in Money when you open a page from it, and lists the accounts you spend from first.
- On the phone, the status bar now matches the top of each screen, so the clock, battery and notifications are easy to read in every theme.

**Feel**

- On the PC, every page opens on a soft band that leads with its answer in large type, the period is one month button with the other periods inside it, and the Overview greets you by name over a scene of the Nile.
- When something goes wrong, Lightning now shows a calm page with a drifting felucca, a plain sentence, and Go back and Home buttons, in your language.
- A new profile on the PC now starts on a friendly welcome over the Nile, takes three short steps, shows your recovery key as a key tag with Copy and Print, and opens on a first home that greets you by name with three steps to your first answer.
- A Christmas theme with a twinkling garland, a red bow and snow at night, sold on Google Play.
- On the phone, Home greets you with a scene of the Nile at the hour and your name in Lightning's colours, and Budget, Plan and Add are easier to read.
- On the phone, tabs and row icons wear a soft blue tint instead of grey.
- Large imports open sooner, historical valuations take less work, and a second tap while saving a transaction submits it once.
- Register searches open sooner and scrolling through fresh results is smoother on PC.
- On the phone, forms show their fields clearly and every page shows its own title again.
- On the phone, lists, buttons and links that looked unfinished now match the rest of the app.
- Phone pages are shorter: long explanations now sit behind a small "?" you can tap.
- Themes drop their grainy texture, and the animated themes now have a soft glow drifting slowly behind the page.
- Arabic pages spend less time preparing figures on phones and PCs.
- Home prepares budget alerts faster on phones and PCs.
- Pages open with less calendar setup, and long tables do less work when fields update.
- Home and Budget spend less time preparing categories on phones and PCs.
- Investment previews do less work as you type on phone and PC.
- Long bank statements open faster on phone and PC, from reviewing possible matches to reopening the receipt.
- Search opens faster on phone and PC, and moving through command-bar results keeps the highlighted list in place.
- The phone tab bar moves out of the way when the keyboard opens on Search.
- Payees open faster on phone and PC, new-name reviews are quicker, and tag searches reuse the same notes.
- A new profile's empty pages read cleanly, and the phone's plan form fits in Arabic.
- Phone screens no longer spill past the edge, and popups drop empty cards and repeated lines.
- Account, certificate, gam'eya and payee pages now show a chart of their money, and lists line up neatly.
- Long explanations became small step strips, scales and bars, and the payments calendar shows amounts instead of letters.
- Forms read cleaner, and Arabic transaction rows keep the payee and account apart.
- Pages are shorter: small settings and empty states no longer take a whole card, and repeated column names are shown once.
- Overview's sections sit closer together, and the What it is made of legend is one line per kind.
- Small chips and buttons follow the brand, the Investment planner button is readable again, and lines that only repeated a heading are gone.
- Open the everyday budget from Home, read precise investment unit prices, and find PC-only tools from your phone.
- Tables, figures and settings now line up: account columns, investment changes and price totals sit in one column, Watch is no longer coloured as good, and Settings rows are tidier on the computer and the phone.
- The transactions list shows its amounts on smaller computer screens, and on the phone long names, headline figures, choices and page titles no longer wrap or break out of line.

## 2.3.3 · 2026-11-27

**Capture**

- Choose how bank messages save and recognize saved payees in top-up messages.
- SMS recognizes saved payees in longer bank labels and handles small spelling differences.
- Review a bank message on your phone and remember the payee and category for similar purchases.
- Bank statements with repeated categories or missing references open faster for review.

**Plan**

- When a category goes over its plan, cover it for one month by trimming another category, with a preview of both new limits.
- Choose how much of each holding counts in Free cash, keep a fixed amount invested, and see which funds and brokerage balances contribute.
- Cash planning now shows the unpaid part of bills, what savings cover and how far today's money will last through the forecast.
- Financial health now reflects finished bills and reduced loan payments, explains refund months, and distinguishes figures to watch from figures within your limits.
- Budget carries the correct closing balance into the next month and shows how much a category is over even when its allowance is exhausted.
- Skipping one month preserves later carryovers, salary-percentage limits follow the selected months, and cover suggestions use amounts you can move.
- When Fill suggests your average, it now says how many of the last three months had spending, or that the history is still short.
- A loan can take its yearly rate, flat or reducing, and the Loans tab then shows the total interest and what the loan costs in all.
- Merchant refunds reduce what work owes and keep the work share out of personal spending.
- Phone Budget shows what work owed at the end of the month you select.
- Linked refunds reduce the amount available for reimbursement.
- Correcting a refund updates the amount still available to recover.
- Choose when a purchase or its linked repayment counts in spending estimates on desktop and phone.
- Dismissed income reminders stay hidden on both desktop and phone until the figures change.
- Cash planning now opens on this month while you still have a bill to pay, and buying gold or a fund is no longer shown in red like spending.
- The Overview lists the next seven days' payments by name, with a Pay button on each one still to pay.
- Budget opens on what changed this month, a category shows what you paid, got back and still expect back, and a refund of something a reserve paid for goes back to that reserve.
- Mark a purchase Paid for work, track what your employer owes and keep reimbursements out of personal spending.
- Home and Reserves do less repeated work when checking planned payments.
- Home now leads with Safe to spend today, and Expected by payday shows what arrives before payday, with its dates.

**Understand**

- Home charts now explain refunds, overdrafts and missing valuations, and the phone budget meter shows how far spending went over plan.
- Home now shows how cash set apart, investments counted as cash and bill reserves affect free cash, plus the amount still due on each bill.
- The Needs you count on the Overview is now the number of things that need you, not the number of rows.
- Click any headline figure on the PC, like Net worth or Portfolio value, to see how it adds up right under it.
- In Arabic, the warning that more is promised than your free cash now shows its amount with Arabic digit grouping.

**Own**

- A fund you picked from the Thndr list can now get its online price even when Mubasher spells its name differently, once its link has been checked.
- A cost you paid for others can be split in one entry: only your share counts as spending and each person's share shows as owed to you until they pay it back.
- Retrying a lending, repayment or forgiveness form no longer posts the same transaction twice.
- On a person's page you can now record money you lent them, money they paid back, and money you forgive.
- Bought a theme on Google Play? Add the profile to your website account once from Settings, and the website shows the theme as yours.
- A certificate now has its own page showing its rate, the payments the bank makes, interest received so far, the next payment and when it matures.
- A certificate that pays its interest at maturity now grows in value as the interest is earned, marked as an estimate, instead of jumping on the day it is cashed in.
- A variable certificate's new rate can be entered from the date the bank changed it, so earlier payments keep the old rate.

**Protect**

- Every published download is now checked for private files, secrets and extra phone permissions before it is trusted.
- When a restore was cut off, unlocking now always offers Repair, which undoes or finishes it in one step, in English and Arabic.
- On Windows a power cut during restore clean-up can no longer leave a copy with no record that locks the profile.
- A restore cut off before it changed anything is now undone by Repair instead of needing a second restore.
- A restore cut off before it starts changing anything no longer leaves the profile locked.

**Everywhere**

- The phone's Home now calls the cash in your bank, wallet and cash accounts Cash and banks, so In your accounts always means the same figure on phone and PC.
- Phone setup shows the bank SMS explanation in Arabic.
- Transaction search finds Arabic spelling variants and Arabic category names.

**Feel**

- Accounts, Bills, Report and To do on the phone now open on their answer, and To do shows whole pounds like Home.
- On the phone, Budget shows what is left before the payday banner, Plan says "All covered" when nothing is due, and Can I afford this? opens in a sheet.
- On the phone, Pay a bill on Home now opens the bills due right there, so paying one takes two taps.
- Money on the phone now shows what you own, what you owe and your net worth as three steps you can tap, and lists each holding once.
- Paying a bill on the phone now opens with the amount already filled in.
- Home on the phone now shows how your cash becomes Free cash and then Safe to spend, each tap showing its parts, with smaller quick actions.
- Home greets you by name with today's date and how many days until payday, and Settings lets you choose the name.
- Many small fixes: full names in Transactions, readable spending tiles, clearer budget and cash planning cards, and tidier popups.
- The app now says "your records" and "value updates" instead of "ledger" and "reevaluation", in English and Arabic.
- Cash planning has one name everywhere, and "YTD", "The journey" and "Back to the dashboard" now read "This year", "How it went" and "Back to Overview".
- Reserves, the weekly review, Held for others and payday now use plain labels such as "Payments made", "Late or due", "To match" and "History".
- Popups now look like the pages they come from, with cleaner amounts, labels and buttons throughout.
- The field you are typing in is now a light mint instead of yellow.
- Settings is regrouped into two tidy columns: appearance, your data and features on the left; help, each tab's settings and advanced on the right.
- The Safety and Settings pages are now titled as the sidebar names them, and Settings shows the app version once.
- Months in the period control now read like Nov 2026 instead of 2026-11, and clicking one opens the month picker.
- Transactions say Payee in forms and Who in tables, in English and Arabic.
- Setting up Lightning on the phone now explains what it does with four short examples and walks you through your first account, salary, cash wallet, bank messages and fingerprint.

**Reach**

- The developer page's guideline now defines two short animations that show what the code really does.

## 2.3.2 · 2026-11-15

**Capture**

- Cash planning shows the upcoming calendar, refunds no longer give a 7,000% savings rate, and Settings has a Glossary.
- Cash planning has no separate Upcoming tab; its calendar is on the Plan page.

**Plan**

- Refilling the emergency fund or a goal by what the plan asks no longer lowers Safe to spend, and payday no longer offers the same saving twice.
- Lightning can now remember a purchase you want budget averages to leave out.
- Budget averages and Fill can leave out one purchase, with its refunds, while Cash flow and Spent still count it.
- A Leave out of estimates switch on a purchase keeps one big buy from inflating your budget averages.
- Moving budget between categories now asks whether to cover just this month or change your usual plan, so a December move no longer changes January unless you choose it.
- Upcoming compares the same payments each month, Recurring shows the right income share, and bills can get a category when paid.
- A refund can now name the purchase it returns, so budget averages count it in that purchase's month.
- On a refund you can pick the purchase it returns, and a purchase can record its own refund.
- Budget now shows next month as it will start, read only, so you can see your plan, bills and income before the month begins.
- Running-out warnings now follow how you usually spend in a category and leave its bills aside, and say "may" until there are two months of history.
- When your scheduled salary falls from a date, Budget offers to plan on the lower pay from then or keep your average.
- Cash planning links to budget and savings controls and offers payday funding after salary receipt.
- Compare scenarios now gives one answer, shows a late salary on the day it hurts, and a purchase you check can be added to your plan in one tap.
- A side income before your salary now adds to Safe to spend instead of moving payday earlier.
- You can now mark an investment, such as a fixed-income fund you can sell in days, to count in your free cash and safe to spend.
- Fill this month now opens on what actually changed, keeps the limits you set unless you choose otherwise, and says when nothing needs doing.
- See and restore categories outside the budget on PC and phone.
- Categories you leave out of the budget are now called Outside the budget, Budget says their spending still counts in Cash flow, and a limit set for this month only is marked as such.
- Budget suggestions no longer treat one large purchase as a monthly cost, and money paid back counts against the month you spent it, so a refund can no longer make an average negative.
- The Move plan popup now says why a category needs room, instead of always claiming it was over its plan two months running.

**Own**

- Target allocation is now set by risk level (low, medium, high), and you can move any holding to the level you want, so a money market fund counts toward your low-risk share.
- Certificate values stay at their recorded principal and cannot be overridden by ordinary price updates.
- Total investment estimates now cover every account and gold item estimates update their actual value.
- Sales entered by cash received now remove the correct number of investment units.
- Foreign investment purchase returns now match the holding value.
- Investment forms now show the currency you are entering.
- Workbook import now explains problems and shows a clearer review.

**Everywhere**

- Arabic names sort by their letters in recurring plans, held-money reports and name pickers.
- Application dates use one consistent clock.
- Date pickers now start the week on Saturday, matching the other calendars on PC and phone.

**Feel**

- The phone has a new card design on every screen, a Plan tab with what is due before payday, your bills, loans and what you set aside, and Activity now opens from Money.
- Messages after a save now go away by themselves after five seconds, and you can close one at once with its X.
- Built-in categories use consistent sentence case.
- Make English and Arabic wording more consistent.
- Get an optional reminder when expected income is late.
- Edit headings show names and transaction details.
- Papyrus and Dendera scroll smoothly on the phone and no longer keep the phone busy while it rests.
- Scrolling on the phone does less work on every frame.
- Saving on any page now keeps you where you are, without reloading; the transaction registers still reload for now.

**Build**

- The Investments holdings table shows average cost and current price per unit.

## 2.2.0 · 2026-11-12

**Capture**

- Adding a transaction on the phone is calmer: the amount comes first, your usual entries sit in one row, and there is one Save button.
- A card purchase in dollars or another currency is kept in that currency, shown in pounds at the day's rate, and the bank's later pound charge replaces the estimate instead of adding a second expense.
- Search answers a typed question such as "food last month" with the figure, its comparison and the rows.
- Add investment now opens from the phone too, a certificate asks for your bank and opens its portfolio for you, and gold bars and coins sit in the same table as your jewellery.
- On the phone, a payment recorded twice shows up in To review, where one tap deletes the copy or keeps both.
- Search now answers "CIB last month" or "#eid 2026" with the money out, its comparison and the largest payments.
- Bank messages Lightning is sure about now save themselves; From SMS lists them with Undo.
- Paste SMS fills what it can, Add can repeat an entry or save and add another, bank balances are checked, and a cash wallet can be adjusted by any amount.
- the phone Add sheet's date picker no longer closes itself the moment it opens.
- reviewing a long bank statement opens faster.
- Importing a statement now asks one question per group, lets you answer small leftovers in one press or one key at a time, and offers Undo on the result.
- You can save a payment with only its amount and sort it later, more bank and wallet messages are read, and Search answers "food last month" with the figure.
- Reviewing an imported statement starts with the few questions it asks, and the rows Lightning already placed post with one button.

**Plan**

- Fund your payday plan is one short step: a bar of where your cash goes and one Confirm, and the emergency fund gets its monthly top-up instead of all your spare cash.
- Compare scenarios shows your plan and the change as two lines with the lowest point marked, and Forecast inputs lists each account or currency once with one thing to do.
- Changing a category's limit shows what you spent this month, and Fill this month and Carryover tell you what to do when there is nothing to show.
- Recurring lists each bill once, with a bar showing how big it is next to the others.
- Budget is tidier: the AI prompt sits in the page menu, money with no job yet sits under the main figure, and Budget settings lists only your spending categories.
- Upcoming can save your next three months of payments to your phone's or computer's calendar.
- On the phone, Make my plan and Edit your plan open one list where you type a limit beside each everyday category.
- Your payday proposal's lines now add up to the cash it shares out, and its plan line is called To your plan.
- Needs you on the Overview counts the rows you see, once.
- Reports no longer show a rise against a year you never recorded.
- Refill on Reserves now offers this month's emergency top-up first, with Safe to spend after it; larger amounts are under Move more.
- With three or more late bills, Cash planning offers one Catch up that walks through them one at a time, with Undo.
- Home now leads with what is left for everyday, Cash planning leads with Safe to spend on both apps, and Compare scenarios uses the plan's lowest point.
- On the phone's Home, Safe to spend sits beside Left for everyday and opens Cash planning.
- A new Upcoming tab in Cash planning shows on a calendar what you still have to pay this month and on which days, with payday and the day your cash would run short.
- The Overview shows the payments of the next seven days, and the phone's Money screen shows the next two weeks, each day opening the Upcoming calendar.
- Fill this month can use your average of the last three months, and Needs you warns before a category runs out of its limit; What you own, Free cash and Net flow open a page that shows their parts.
- Cash planning shows a late bill once, under Needs you, and Can I afford this? has its own card.
- Cash planning opens on what is safe to spend and what is due; the forecast and what is promised open when you ask.

**Understand**

- The list of investment sales behind a report figure opens on the phone again.
- the Overview and Spending stay fast on a long history.
- The flow chart's last band is now called Kept as cash, so Kept means one thing everywhere.
- Click Safe to spend, Left in plan or Savings rate to see how it adds up, right under the figure.
- On the phone, tap Safe to spend, Net worth or Left for everyday to see how it adds up.
- Screens show dates the way people say them (8 Nov, 1–8 Nov, Today), and Arabic shows ج.م and ٪.
- Arabic screens now speak to everyone in neutral words instead of masculine commands.

**Own**

- The account picker is simpler and now lists Egyptian supermarkets and popular brands with their logos.
- A flat, house or land now shows under Real estate on Investments, with its gain from the price you paid.
- A property's page shows its return and yield, records rent and costs, and pays off-plan instalments that add to what you paid.
- Gold bars and coins now sit in the same table as your jewellery, valued by the day's karat price, and Investments has an Add investment button on the phone.
- One theme purchase now unlocks up to five of your profiles; Settings no longer mentions paying a quarter of the price for another profile.
- Gold holdings use the correct currency when taking a karat price.
- The Investments summary's Cost, Unrealized gain and Valued by you now add up to your Portfolio value.
- London's share list will hold many more UK companies priced in pounds.
- You can add a second gold bar of the same karat, hold money for someone from the Held for others page, and add gold and its purchase in one form.
- Zakat can use the silver nisab or the lower of gold and silver, with the silver price you type.
- You can add a certificate you already owned before you started tracking, payouts are forecast exactly as the bank pays them, and Lightning tells you when a certificate matures or unlocks.

**Protect**

- On Windows, turning reminders on now also reminds you once a day of what is due tomorrow, even when Lightning is closed, without showing any amount or name.
- On Android, reminders that are on now also arrive once a day with Lightning closed, as one notice with no amount or name.
- If a figure stops adding up, Needs you says so and opens Data checks.
- Bring in data from an old Lightning install, restore a backup from a USB stick, and go back to your data from before a restore that could not finish.

**Everywhere**

- On the phone, Net worth opens to show it in US dollars and 21K gold, and an account asks first whether your bank shows the same balance.
- On the phone, Budget shows Plan this month's salary from the day it arrives until you save the month's plan, and This month in detail opens the month's spending.
- On the phone, To review shows one payment at a time with one clear button (Looks right, Track it, Match to deposit), and Activity has search and Out, In and Transfers.
- On the phone, Money's report can show any dates you choose, as the old Overview's Custom did.
- On the phone, Back goes back through the tab you are in, then to Home, and tapping the tab you are on returns to its top.
- The phone loads a smaller stylesheet of its own, so its pages open faster and look the same.
- On the phone, paying a bill, a category's sheet, loans, scenarios, categories and a transaction's page now use the phone's own layout instead of the PC's.
- On the phone, a holding, prices, the planner, targets, trades, recurring items and loans' forms now use the phone's own layout.
- On the phone, Budget, Zakat, Financial health and currency settings, rules and Move your data now use the phone's own layout.
- On the phone, error pages, Add your salary, a figure's explanation, carryover and reserve payments now use the phone's own layout.
- On the phone, Compare periods, a category's twelve months, the spending calendar and Reports now use the phone's own layout.
- On the phone, a group of decisions, Data checks, Import and a tag's totals now use the phone's own layout, with Not now in place of a snooze form.
- On the phone, Counterparties lists one row per name with its edits in a sheet, and a counterparty's page uses the phone's own layout.
- On the phone, Money held for others and a gold-at-home account now use the phone's own layout, each item's purchase, sale and value in its sheet.
- On the phone, adding or editing an account, converting currency, changing ownership and the first statement import steps now use the phone's own layout.
- On the phone, Financial health uses the phone's own layout, each limit opening its numbers in a sheet.
- On the phone, Welcome, Reserves and the import review now use the phone's own layout, so no phone page draws a PC page any more.
- On the phone, a form opened from a sheet (Pay early, Edit, Mark paid) now responds to taps instead of closing.
- On the phone, To do's "See all" now opens its own page with every task, and reminders keep a figure-free schedule ready for when the app is closed.

**Feel**

- Dendera and Papyrus respond more smoothly: a soft gold light on cards, a gentle press on buttons, dialogs that fade out, and PC pages that fade into each other.
- On the phone, Dendera and Papyrus sheets slide up from the bottom and back down, and rows answer a tap with a soft gold wash.
- On the phone, Dendera and Papyrus keep their drawing behind the Home figure only, so lists read cleanly.
- Gains and income figures in green are now easy to read in every dark theme.
- Every PC page now has the same header, with the period, Undo, the page's action and its settings always in the same place.
- On the Overview, a Needs you row that is only a to-do no longer reads in the warning colour.
- Overview now shows your free cash without a click, and Investments opens on its holdings without a long scroll.
- counts now say "1 day left" and "1 category" instead of "1 days" and "1 categories".
- Arabic counts of accounts, categories, rows, bills, rules, items and years now use the right singular, dual and plural.
- counts in messages, headings and confirmation questions now read right in English and Arabic, such as "Delete 1 transaction?".
- Keyboard focus stays clear across the app, including in High Contrast.
- PC forms, focus rings, type and controls now feel consistent across the app.
- a blocked or incomplete request now shows Lightning's own error page, in your language, instead of bare text.
- when something does not save, the page names the problem and gives one Back button instead of "Check your setup".
- the lock-out wait, a ledger row error, the category delete question and the register tooltip are now fully Arabic and no longer show internal codes.
- when a bank CSV cannot be read, Lightning says what to do instead of showing a technical message.
- every message about something that could not be saved, imported or found now has an Arabic version.
- Every PC tab now says its answer in one sentence under its title, and Ask an AI has its own page.
- Spending opens on where your money went; the comparisons, calendar and cash flow open when you ask and stay open next time.
- Papyrus and Dendera now each have a matching banner, frame and name colour, sold together as a set at 80%.
- Every PC tab is titled with its own name, and Spending opens on this month like the other tabs.

**Build**

- the documented install now brings every package the app needs.

## 2.1.2 · 2026-11-09

**Capture**

- Import Excel worksheets and more CSV formats with smarter dates and account defaults, larger pages, and active-entry duplicate checks.
- A statement line for a payment you already captured by SMS is offered as a link to it, so it is not counted twice, and several possible matches are asked about.
- On the PC, typing a known name in quick add now fills the account you used with it last and moves to the next empty field.
- On the PC, a transfer is one row in Every account, the save message is short and plain, and it carries Undo.
- Fill in a starter Excel file with your accounts, categories and entries by name, review it, and get every code back.
- Importing a file with an Account column sends each row to its own account's review, a category you chose for a name in your file is remembered for the next file, and a movement written as two lines is offered once.
- Importing a CSV with month-first dates, times or month names now reads every date correctly.
- Importing a CSV with positive amounts and a DR/CR or Income/Expense column now posts spending as money out.
- Importing a CSV with a Currency column no longer posts a USD amount into an EGP account; those rows wait to be fixed or skipped.
- Importing a CSV that lists several accounts no longer posts another account's rows into the one you are importing.
- Reviewing a long bank statement is faster: the page shows the first rows and loads more on request instead of freezing.
- Importing a statement no longer stops on its totals line, zero-amount rows or pending holds; they open as skipped rows with the reason.
- Importing now opens statements saved by Excel in Arabic or Unicode text, with lines above the header, Arabic column names, or only a balance column.
- Importing another app's file now splits Group:Category paths, uses Subcategory columns and split lines, and names the merchant from a bank's description.
- When a statement has a balance column, the review now warns if the balance does not add up, which means a row is missing or doubled.
- Long statements review faster, and a category chosen for a name in your file applies to every row with that name.
- In a long statement, ticking a name now selects every row of that name, including rows not yet shown.
- Importing another app's CSV now reads its category groups, skips its opening-balance rows, and lets you set each of its category names once.

**Plan**

- After your salary is posted, the payday page shows one proposal (bills, everyday spending, emergency and goals, what is left) with your available cash before and after, and assigns nothing until you confirm.
- When you file the same shop under the same category by hand twice, Lightning offers a rule for it, shows the past entries it would refile, and lets you choose past and future or future only, with undo.
- Paying a bill now shows what it does to the money saved for it and to the category's budget first, and will not record a second expense when a matching payment already exists.
- A work expense now offers Create claim on its page, and a repayment you received offers Match reimbursement; both lead to the same claim and a partial repayment reduces it once.
- Can I afford this? can now check one account on one date, showing whether it fits your plan and whether that account has enough that day, with the basis stated and nothing recorded until you save.
- When your free cash cannot fill the emergency fund at once, Lightning proposes instalments from your next income, each showing the fund and Safe to spend afterwards, and lets you preview your own amount.
- A certificate that is about to mature shows its expected date and amount as a forecast, and only after you record the redemption does Lightning offer what to do with the money that arrived.
- Needs you now groups what waits on you as money at risk, unreconciled events and optional cleanup, the Overview, Needs you and Weekly review lead to the same task, and items you reviewed or snoozed are counted as still open.
- Budget no longer says you are over your plan's pace in a month that is as heavy at the start as your usual months.
- The phone no longer shows three different daily allowances: Home says what is on top of your plan, and Budget shows the same per-day figure as the computer.

**Understand**

- The Investments page now explains each period's result as its parts (price change, exchange rates, sales, income less tax and fees) with the rows behind them, and says when a price is missing or old.
- Several figures that sat beside a contradicting figure now say what they include, such as brokerage cash, whole-pound scenario lows and "No shortfall".

**Own**

- A car or flat's value now follows your latest dated estimate everywhere, and the emergency refill no longer suggests money your plan still needs.

**Protect**

- Delete confirmations in Arabic keep focus on Cancel and clearly label the delete action.
- Phone updates can no longer install as a separate app that leaves your data behind.

**Everywhere**

- Windows startup checks allow the browser to initialize before testing the app window.
- Install this first updater release by hand; later Windows updates can be checked, downloaded and installed from Settings.
- Empty cash planning asks you to add an account instead of repeating zero headlines.
- Cash planning starts with one clear Add an account action on a fresh profile.
- The phone's status bar takes the app bar's colour in every theme, and there is a This is on your PC page for tools made for a computer.
- Home's To do heading reads in Arabic, and the bill lists show whole pounds.
- Money has a Report page that shows how a month, the year or all time went.
- Add returns you to the page you were on, and the Add sheet offers Pay a bill when something is due.
- On a small phone, Save stays visible while the keyboard is open in the Add sheet.
- The Add sheet's category chips lead with what you usually enter at this time of day.
- A phone Activity with a review queue, a Budget that leads with everyday money, and a Money page with your balances (preview pages).
- The phone's tabs are now Home, Budget, Activity and Money, each answering one question.
- Money lists every balance and has a Bills page grouped by late, this week, before payday and after.
- The phone's tabs are now Home, Budget, Activity and Money, each answering one question.
- Lightning for Windows can now check for, download and install updates itself from Settings; this first version is still installed by hand, and later versions update from inside the app.

**Feel**

- In Arabic, page-header date ranges now read start date first, days, months and payments agree with their count, and the investment revaluation label is in Arabic.
- Needs you and the phone's next 14 days now count bills the same way, and late bills no longer hide the coming ones.
- The phone has a new Home screen at /home: your safe-to-spend figure, the three things to do next, your latest transactions and the month so far.
- The phone no longer repeats net worth on past months, names today in the new-transactions line, lower-cases US dollars, or lists late bills under Next 14 days.
- The Arabic bank import review, loans, investments and charts now show Arabic instead of a few English words.
- The selection bar says exactly how many rows each action will touch, and the AI-prompt box no longer sits above your spending answer.
- Investments shows your holdings first on the phone, scenarios ask one question at a time, and a spending list keeps its way back and exports in one click.
- On the phone, payday opens on one clear proposal and the compare dates show in full; on the PC you can replace text in just the rows you selected, after a preview.
- On the phone, Investments shows your holdings before the chart.

## 2.1.1 · 2026-11-09

**Capture**

- Import Excel worksheets and more CSV formats with smarter dates and account defaults, larger pages, and active-entry duplicate checks.
- A statement line for a payment you already captured by SMS is offered as a link to it, so it is not counted twice, and several possible matches are asked about.
- On the PC, typing a known name in quick add now fills the account you used with it last and moves to the next empty field.
- On the PC, a transfer is one row in Every account, the save message is short and plain, and it carries Undo.
- Fill in a starter Excel file with your accounts, categories and entries by name, review it, and get every code back.
- Importing a file with an Account column sends each row to its own account's review, a category you chose for a name in your file is remembered for the next file, and a movement written as two lines is offered once.
- Importing a CSV with month-first dates, times or month names now reads every date correctly.
- Importing a CSV with positive amounts and a DR/CR or Income/Expense column now posts spending as money out.
- Importing a CSV with a Currency column no longer posts a USD amount into an EGP account; those rows wait to be fixed or skipped.
- Importing a CSV that lists several accounts no longer posts another account's rows into the one you are importing.
- Reviewing a long bank statement is faster: the page shows the first rows and loads more on request instead of freezing.
- Importing a statement no longer stops on its totals line, zero-amount rows or pending holds; they open as skipped rows with the reason.
- Importing now opens statements saved by Excel in Arabic or Unicode text, with lines above the header, Arabic column names, or only a balance column.
- Importing another app's file now splits Group:Category paths, uses Subcategory columns and split lines, and names the merchant from a bank's description.
- When a statement has a balance column, the review now warns if the balance does not add up, which means a row is missing or doubled.
- Long statements review faster, and a category chosen for a name in your file applies to every row with that name.
- In a long statement, ticking a name now selects every row of that name, including rows not yet shown.
- Importing another app's CSV now reads its category groups, skips its opening-balance rows, and lets you set each of its category names once.

**Plan**

- After your salary is posted, the payday page shows one proposal (bills, everyday spending, emergency and goals, what is left) with your available cash before and after, and assigns nothing until you confirm.
- When you file the same shop under the same category by hand twice, Lightning offers a rule for it, shows the past entries it would refile, and lets you choose past and future or future only, with undo.
- Paying a bill now shows what it does to the money saved for it and to the category's budget first, and will not record a second expense when a matching payment already exists.
- A work expense now offers Create claim on its page, and a repayment you received offers Match reimbursement; both lead to the same claim and a partial repayment reduces it once.
- Can I afford this? can now check one account on one date, showing whether it fits your plan and whether that account has enough that day, with the basis stated and nothing recorded until you save.
- When your free cash cannot fill the emergency fund at once, Lightning proposes instalments from your next income, each showing the fund and Safe to spend afterwards, and lets you preview your own amount.
- A certificate that is about to mature shows its expected date and amount as a forecast, and only after you record the redemption does Lightning offer what to do with the money that arrived.
- Needs you now groups what waits on you as money at risk, unreconciled events and optional cleanup, the Overview, Needs you and Weekly review lead to the same task, and items you reviewed or snoozed are counted as still open.
- Budget no longer says you are over your plan's pace in a month that is as heavy at the start as your usual months.
- The phone no longer shows three different daily allowances: Home says what is on top of your plan, and Budget shows the same per-day figure as the computer.

**Understand**

- The Investments page now explains each period's result as its parts (price change, exchange rates, sales, income less tax and fees) with the rows behind them, and says when a price is missing or old.
- Several figures that sat beside a contradicting figure now say what they include, such as brokerage cash, whole-pound scenario lows and "No shortfall".

**Own**

- A car or flat's value now follows your latest dated estimate everywhere, and the emergency refill no longer suggests money your plan still needs.

**Protect**

- Delete confirmations in Arabic keep focus on Cancel and clearly label the delete action.
- Phone updates can no longer install as a separate app that leaves your data behind.

**Everywhere**

- Empty cash planning asks you to add an account instead of repeating zero headlines.
- Cash planning starts with one clear Add an account action on a fresh profile.
- The phone's status bar takes the app bar's colour in every theme, and there is a This is on your PC page for tools made for a computer.
- Home's To do heading reads in Arabic, and the bill lists show whole pounds.
- Money has a Report page that shows how a month, the year or all time went.
- Add returns you to the page you were on, and the Add sheet offers Pay a bill when something is due.
- On a small phone, Save stays visible while the keyboard is open in the Add sheet.
- The Add sheet's category chips lead with what you usually enter at this time of day.
- A phone Activity with a review queue, a Budget that leads with everyday money, and a Money page with your balances (preview pages).
- The phone's tabs are now Home, Budget, Activity and Money, each answering one question.
- Money lists every balance and has a Bills page grouped by late, this week, before payday and after.
- The phone's tabs are now Home, Budget, Activity and Money, each answering one question.
- Lightning for Windows can now check for, download and install updates itself from Settings; this first version is still installed by hand, and later versions update from inside the app.

**Feel**

- In Arabic, page-header date ranges now read start date first, days, months and payments agree with their count, and the investment revaluation label is in Arabic.
- Needs you and the phone's next 14 days now count bills the same way, and late bills no longer hide the coming ones.
- The phone has a new Home screen at /home: your safe-to-spend figure, the three things to do next, your latest transactions and the month so far.
- The phone no longer repeats net worth on past months, names today in the new-transactions line, lower-cases US dollars, or lists late bills under Next 14 days.
- The Arabic bank import review, loans, investments and charts now show Arabic instead of a few English words.
- The selection bar says exactly how many rows each action will touch, and the AI-prompt box no longer sits above your spending answer.
- Investments shows your holdings first on the phone, scenarios ask one question at a time, and a spending list keeps its way back and exports in one click.
- On the phone, payday opens on one clear proposal and the compare dates show in full; on the PC you can replace text in just the rows you selected, after a preview.
- On the phone, Investments shows your holdings before the chart.

## 2.1.0 · 2026-11-07

**Capture**

- Fill in a starter Excel file with your accounts, categories and entries by name, review it, and get every code back.
- Importing a file with an Account column sends each row to its own account's review, a category you chose for a name in your file is remembered for the next file, and a movement written as two lines is offered once.
- Importing a CSV with month-first dates, times or month names now reads every date correctly.
- Importing a CSV with positive amounts and a DR/CR or Income/Expense column now posts spending as money out.
- Importing a CSV with a Currency column no longer posts a USD amount into an EGP account; those rows wait to be fixed or skipped.
- Importing a CSV that lists several accounts no longer posts another account's rows into the one you are importing.
- Reviewing a long bank statement is faster: the page shows the first rows and loads more on request instead of freezing.
- Importing a statement no longer stops on its totals line, zero-amount rows or pending holds; they open as skipped rows with the reason.
- Importing now opens statements saved by Excel in Arabic or Unicode text, with lines above the header, Arabic column names, or only a balance column.
- Importing another app's file now splits Group:Category paths, uses Subcategory columns and split lines, and names the merchant from a bank's description.
- When a statement has a balance column, the review now warns if the balance does not add up, which means a row is missing or doubled.
- Long statements review faster, and a category chosen for a name in your file applies to every row with that name.
- In a long statement, ticking a name now selects every row of that name, including rows not yet shown.
- Importing another app's CSV now reads its category groups, skips its opening-balance rows, and lets you set each of its category names once.

**Plan**

- The phone no longer shows three different daily allowances: Home says what is on top of your plan, and Budget shows the same per-day figure as the computer.

**Own**

- A car or flat's value now follows your latest dated estimate everywhere, and the emergency refill no longer suggests money your plan still needs.

**Protect**

- Phone updates can no longer install as a separate app that leaves your data behind.

**Everywhere**

- Lightning for Windows can now check for, download and install updates itself from Settings; this first version is still installed by hand, and later versions update from inside the app.

**Feel**

- In Arabic, page-header date ranges now read start date first, days, months and payments agree with their count, and the investment revaluation label is in Arabic.
- Needs you and the phone's next 14 days now count bills the same way, and late bills no longer hide the coming ones.
- The phone has a new Home screen at /home: your safe-to-spend figure, the three things to do next, your latest transactions and the month so far.
- The phone no longer repeats net worth on past months, names today in the new-transactions line, lower-cases US dollars, or lists late bills under Next 14 days.
- The Arabic bank import review, loans, investments and charts now show Arabic instead of a few English words.
- The selection bar says exactly how many rows each action will touch, and the AI-prompt box no longer sits above your spending answer.
- Investments shows your holdings first on the phone, scenarios ask one question at a time, and a spending list keeps its way back and exports in one click.
- On the phone, payday opens on one clear proposal and the compare dates show in full; on the PC you can replace text in just the rows you selected, after a preview.
- On the phone, Investments shows your holdings before the chart.

## 2.0.3 · 2026-11-05

**Capture**

- The Import statement button sits beside Money actions, and ticked import rows can be edited together.
- A new counterparty typed during import is saved at once, and same-named rows in the group adopt it.
- Same-named categories (Personal and Work Transportation) are never guessed between during import: you choose.
- Merge into… on a counterparty moves its history, rules and plans to the name you keep; the old name becomes an alias.
- On the phone, swipe a transaction to the side to set its category or delete it.
- Find names and confirmed aliases across search, pickers and transaction history, including near spellings.
- Import Excel and text CIB statements, or copy an AI prompt to prepare an image PDF as CSV.
- Record a currency transfer from exact statement amounts and link the other statement to it.
- Search pages, names and transaction history with the same Arabic-aware matching.
- Review Excel and text CIB statements, match currency transfer legs, and prepare unreadable PDFs with a local AI prompt.
- Choose clearly when an account and a counterparty share a name; the selected counterparty stays an expense.
- Searching on the phone no longer shows old results when a slow answer arrives after a newer one.

**Plan**

- Budget now shows how much of your income no plan, goal or emergency top-up has claimed, with a link to assign it.
- When you set up your first budget, the limits Lightning suggests are round numbers (650, not 671), and you can still type any amount.
- Act from where you look: buy more from a holding, give money back to its owner, see a bill or a gam'eya instalment in one sheet, and read the register month by month.
- Give a rule a name and change one category limit without editing the whole budget.
- Compare income delays, purchases and bill changes, and review unusual bill charges in Needs you.
- Name rules, change one category limit, compare scheduled-cash scenarios and review unusual bill charges.
- Review received salary and pay bills from their saved reserves.
- Reserve-funded expenses and extra loan principal stay outside the monthly spending plan, with gross spending still shown.
- Safe to spend breakdowns add up to their displayed total on PC and phone.
- Needs you now shows the remaining financial-health alerts with review and snooze controls.

**Understand**

- Every AI hand-off is a Copy prompt and Edit prompt pair that says why it helps; the text is never open on the page.
- Overview now shows why net worth changed (what you kept, market moves, other changes) and your net worth in US dollars and grams of 21K gold.
- Accounts, the sidebar and More now show the same In your accounts total, and Accounts explains how it adds up to what you own; on the phone, rent and loan payments already paid say Paid for this month instead of Ahead of pace.
- Open any spending category as one sheet from Budget, Spending or Transactions, and type "120 uber" in Ctrl-K to add it.
- KPI cards on Loans, Recurring, Spending and Currencies now say what each figure compares with, including your own limits.
- See which old or pending inputs affect Free cash and the cash forecast.
- See how old the cash you spend is and open spending by calendar date.
- Read FIFO cash age, spending by calendar date and stale or pending inputs behind financial figures.
- Returning income reduces Money in consistently across reports and Budget.
- Donut charts keep four named parts and group the rest as Other.
- The currency chart says when it shows cash only.
- The Planner chart groups smaller allocations into Other while keeping every detail.
- Financial health trends show a zero baseline and leave missing months blank.
- What you own now says which prices and exchange rates behind it are old or missing, and where to update them.
- When two prices exist for one day, one written order decides which value you see: your own price, then a buy or sell, then the market pack, then online quotes.
- Investment pages use shared read models for class and currency figures.

**Own**

- Update prices matches Egyptian fund names in any word order and suggests the nearest names when none match.
- Add silver you hold by the gram and type its price yourself.
- Record what you paid for a flat or a car, see the change since, and link the car to its loan.
- Compare a holding's return with a T-bill or certificate rate you type.
- A brokerage with more than one currency opens on a short summary in your main currency, with a tab for each currency; a single-currency brokerage looks as before.
- Saudi, Gulf and European shares you hold now get their prices automatically, in their own currency.
- A separate dollar brokerage account can be moved into your broker as its dollar pocket, keeping its history and holdings.
- With the USD view on, the allocation, brokerage cash and biggest holdings are shown in dollars too.
- When you add a trade at a broker that trades the Gulf or Europe, you can pick from about 1,700 Saudi, Gulf and European shares and funds.
- Import an Interactive Brokers activity statement: trades, currency conversions, dividends with tax, interest and fees are recorded once, and the open positions are checked against your holdings.
- Download shared prices now brings the latest exchange rates again.
- Investment returns explain when several annualized rates fit, or why a rate is unavailable.
- Record bonus shares, a split or a reverse split without a fake purchase, and see on each holding what every purchase and sold piece has returned, per year too.
- Choose, per brokerage account, whether a sale takes its cost from the average of your purchases or from the oldest purchase first.

**Protect**

- Undo remains available beside a phone success message until you leave the page.
- Starting from source opens password-protected profiles by default.
- Starting from source requires encrypted profiles or explicit sample data and leaves existing legacy files untouched.
- Settings now has Save a copy, so the newest encrypted backup can leave the phone.
- The Checks screen now confirms that every holding's units and sale proceeds agree with the ledger and that nothing was sold that was not held.
- Saves and automatic bill matching now succeed or roll back together across the remaining write screens.

**Everywhere**

- Finding the PC or phone on the network is more reliable: the search announces on every local network, three times.
- Dated Other asset estimates save correctly on a linked device.

**Feel**

- Undo, Redo and every save keep your place on the page and which sections were open.
- Only one action menu is open at a time; scrollbars are thin and themed; import review no longer stalls under heavy themes.
- On a PC, the tabs of a section now sit beside the page title, so the first card starts higher.
- On a laptop screen the Overview now shows your savings rate, safe to spend and plan without scrolling, Accounts lists every group in one column, and Investments and Cash planning open on their answer.
- Payday amounts read cleanly, and a property or car page leads with its value, change since purchase and loan.
- On PC, each page now says what its figures mean under the title, and Certificates shows one line per interest payout.
- On the phone, Spending's analysis reads cleaner, Currencies shows the same total as the PC, and Left in plan says what it is out of.
- Keep your chosen field focused and retain Undo after a popup saves.
- Rule split fields keep their numeric parts on the phone.
- Undo now reverts your last money action instead of switching the language back.
- Loans show what you paid in blue and what you still owe in rose, and Currencies reads as one clean card per currency.
- Posting a bank import now posts the rows you resolved and keeps the rest in review; charts, phone controls and PC actions fit and read better.
- Investment charts and actions use colours that match their meaning.
- Counterparty alias and merge controls fit the phone screen.
- Phone settings and inner pages have a clear way back, and Latest shows money movements.
- Phone picker choices are easier to tap and fit the screen.
- Search closes on Escape and an unplanned month has clearer wording.
- Month arrows on Overview and Transactions are easier to tap.
- Phone entry fields are easier to read and chart dates are less crowded.
- Focused phone fields stay within the active theme.
- Data checks remains available from Settings on the phone.
- Phone loan and reserve actions are easier to tap, with clearer device wording.
- Settings keeps links to rules, categories and counterparties on the phone.
- Review activity shows money out with a minus and inline links read clearly.
- From SMS links back to Accounts.
- Chart number disclosures are easier to tap on a phone.
- Investment Planner choices remain readable on narrow phones.
- Recurring payment due actions are easier to tap.
- Transaction details use a readable heading and plain labels for ledger effects.
- Transaction details show readable recorded and updated times.
- Transaction details name the action while keeping the reference visible.

**Build**

- Lightning is a full release; the phone app is named Lightning and its file is Lightning-<version>-<build>-<commit>.apk.
- Transaction entry and editing share balance checks while keeping their existing money rules.
- Keep the cash-check scaling guard independent of method placement.
- Pull requests now check core financial behavior on the minimum supported Python version.

## 1.5.4 · 2026-10-30

**Capture**

- Skipping a loan payment can no longer drop a part payment, and a resent conversion, certificate purchase or gam'eya instalment saves once.

**Plan**

- Cash planning on the phone names the next payment after payday.

**Own**

- Convert asks once before saving a rate 20% or more from the day's market rate; swapped amounts used to value every dollar at 0.02 EGP.

**Protect**

- Unlocking with Enter and then a click no longer shows "This form expired".

**Everywhere**

- Pairing leads with nearby device discovery; address and code pairing stay as a second option.

**Feel**

- Every PC tab opens on its answer. Transactions, Budget, Overview, Spending, Loans, Investments, Accounts and more lose explanatory sentences and lone cards and gain shared charts; Transactions shows 11 rows on a 1366 x 768 screen.
- The PC shell gives back space: the sidebar's accounts list scrolls on its own, there is one header row, and Review activity moves into the ⋯ menu.
- Settings read as lists, not forms: Counterparties and Categories are one column, Data checks fold passed checks into one line, and the database path sits under Advanced.
- Reserves is titled Safety, Limits reads today's emergency fund the way Safety does, and Budget names its system group by what it holds.
- On the phone, Overview has one Needs you strip, Budget lists each category once, Transactions opens on this month, and More is a flat list.
- Settings opens on Your data first, with Data checks last.

**Reach**

- Version 1.5.4 carries everything prepared for 1.5.2; 1.5.2 and 1.5.3 were never published.

## 1.5.1 · 2026-10-29

**Understand**

- One transaction page shows everything it touched, and counterparties, tags and an account's dependants have pages of their own.
- The net-worth bridge flags incorrect profile-currency cash values instead of hiding them.

**Own**

- Every wallet and fintech logo is linked, and 37 show on account tiles.

**Everywhere**

- Sync and pairing say what went wrong: the last sync error shows on Devices, a removed device learns it and stops, and devices whose clocks differ by 15 minutes can pair.

**Feel**

- New animated banners Felucca and Sand wind; Dendera becomes a premium theme with pointer light, press sheen and gold-leaf tabs at night.
- A paid theme unlocks once per profile and is shared with its other devices; unlock errors say busy or too many tries.
- The PC menu is regrouped by your questions into eight sections, with new Compare periods, Item analysis and Reports pages, and Settings as one card per topic.
- The Windows 11 title bar matches the page, and the phone start screen shows the lockup with a loading bar.
- On the phone, Add opens the last-used account with the amount focused, Paste bank SMS fills the sheet, rows swipe to open or delete with Undo, Today shows payments due today or tomorrow, and Budget flags Ahead of pace.
- In Arabic the budget move preview reads "من … إلى …" and compact figures drop a trailing .0 after rounding.

**Reach**

- Downloads leads with your platform and says real statements are welcome.

## 1.5.0 · 2026-10-26

**Capture**

- Bank CSV imports accept accounting negatives, currency wrappers and Arabic digits.
- Search treats Arabic spelling variants, diacritics, Arabic and Persian digits and Latin case alike.
- A resent add form saves once, and fifteen more write-path, loan, schedule and onboarding mistakes are fixed.

**Plan**

- A confirmed loan repayment is protected from edits that would leave stale debt.

**Understand**

- Needs you items can be reviewed, snoozed or restored, and resurface when the situation changes.

**Own**

- Distributions, withholding and realised gains follow the ledger owner, including changed ownership and closed holdings.

**Everywhere**

- An interrupted pairing can resume, device keys use Windows DPAPI and the Android Keystore, and the PC discovers nearby devices so you pick the home's number from three choices.

**Feel**

- Dendera, an animated theme with day and night, a zodiac ring, a winged disc and a lotus frieze, and the Cotton light theme; Nile Papyrus & Lapis Guilloché is redone. Anyone can try a theme and keep it with a signed licence.
- Settings explains that themes switch immediately and shows a confirmation for saved choices, in English and Arabic.
- On the phone, Overview answers first and review and price tasks lead with the decision.

**Reach**

- All Lightning features are free; optional in-app themes support development.

Earlier versions, and the detail behind every version: [ai/changelog/](ai/changelog/).
