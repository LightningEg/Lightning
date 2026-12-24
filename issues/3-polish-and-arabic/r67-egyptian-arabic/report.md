# Does the Arabic sound like an Egyptian?

Date: 2026-12-24 · Author/reviewer: Claude
Repository: app · Reviewed commit: b36ba72b67bf0c1d9d25cbc0508b89ada46f4c38 (pull request 958, on `main` acd5ed2b)
Code: r67

## Answer

**Mostly yes on the main screens, and not yet in the messages behind them.** The app speaks Egyptian, not textbook Arabic:
«أقدر أشتريه؟»، «إيه اللي اتغيّر»، «الفلوس دي بتاعة مين؟» are what a friend would say. About 1 in 20 of the lines seen on
screen has a fault, and about 1 in 6 of the messages that appear only sometimes (errors, confirmations, sync, import).

Four things give it away as a translation:

1. **Search does not know Arabic.** Typing «الزكاة» or «المطاعم» finds nothing; "Zakat" and "Eating out" work.
2. **A sentence form nobody says.** «لازم اختيار حساب» ("must choosing an account") stands in 223 lines, nearly all of them messages.
3. **English ideas word for word.** Money that needs «شغلانة», «ناحية 6 شهور», «خطّط لـ 500 أقل».
4. **Several names for one thing.** A holding has six names, and one Budget card says both «مرتبك» and «الراتب».

A few lines are plainly wrong, not just stiff: «النقدية في CIB Payroll هتdecreases»، «الكمية المملوكة: ٢٣٣ يوم».
No amount is wrong and no data is lost.

| Area | Lines read | With a fault | How it sounds |
| --- | --- | --- | --- |
| Add | 118 | 3% | The best part, the Invest tab of pull request 958 included. Voice entry's own words are excellent. |
| Home and To do | 595 | 2% | Natural. The afternoon greeting is the reply, not the greeting; "give it a job" is a literal translation. |
| Money, accounts, import | 652 | 4% | Good on the phone. Ownership help and import on the PC are hard to follow. |
| Spending and Budget | 527 | 5% | Good. Pace, sale factors and comparison dates are stiff. |
| Plan | 382 | 5% | The phone is natural; the PC's What if, Forecast, Reserves and Payday are half formal. |
| Investments | 463 | 6% | Understandable to an investor. Too many names, and too much finance jargon for anyone else. |
| Reports, checks, health, zakat | 244 | 8% | Zakat and the phone's checks read well; the PC's Reports and Data checks are formal. |
| Settings and profiles | 218 | 8% | Settings on the phone reads well; the PC's descriptions are formal. |
| Activity, payees, rules, categories | 517 | 11% | The weakest screens: formal category names, "optional" glued to labels, an unclear «اتعلّم:». |
| Messages not seen on a page | 5,239 | 17% | Errors, sync, restore and certificates: 905 lines need a new wording. |

An area's share counts lines holding a wording listed in [on-screen.md](evidence/on-screen.md).

## Scope and method

The question: does the Arabic version match how Egyptians speak, on every part of the app?

- **Every page, drawn in Arabic.** The sample year and a new person's empty app, on the PC and the phone: 1,633 page views (68 of
  them the missing-page screen), 6,351 different lines, all read. The script is [crawl_ar.py](evidence/crawl_ar.py).
- **Every other translation.** The app holds 8,941 Arabic lines; 5,239 never appeared on those pages. Four AI readers read them
  all against one rubric, and every finding was then checked against its English and its Arabic.
- **By eye:** 49 Arabic screens photographed for direction, digits and overflow; the main ones looked at one by one.
- **By use:** search, quick add and "answers" in both languages ([search_ar.py](evidence/search_ar.py)); 42 spoken sentences
  through voice entry ([voice_ar.js](evidence/voice_ar.js)).
- **Also read:** the Android notifications and the Google Play listing.
- **The yardstick:** `guideline/brand-voice.md` › Arabic ("polite Egyptian colloquial, short sentences, no stiff fusha") and
  one test: would an Egyptian friend say it out loud?

## Findings

Severity: **high** is wrong or does not work in Arabic; **medium** sounds foreign or is hard to follow; **low** is a detail.

| ID | Severity | Observation and expected behavior | Evidence | Follow-up |
| --- | --- | --- | --- | --- |
| F1 | high | **The app-wide search matches English names only.** By their own on-screen names it finds 34 of 34 pages and actions and 42 of 42 categories in English, and none of either in Arabic, though its box says «ابحث في الصفحات والحسابات والإجراءات». The "answers" («المطاعم الشهر اللي فات») and quick add have the same gap: «المواصلات 120» makes a payee called المواصلات, while "transportation 120" picks the category. Search inside Activity does work in Arabic. The investment picker's own gap (بلتون، ذهب) is r66 F4, pull request 959. | [search_ar.py](evidence/search_ar.py), [screenshot](evidence/phone-search-zakat.png); `search_index.py` `matches`, `entry`; `workflows/answers.py` | Inbox |
| F2 | high | **English inside an Arabic sentence on the PC's Add.** Adding from an account shows «النقدية في CIB Payroll هتdecreases بمقدار ٢٥٠ EGP؛ والرصيد مملوك لـ أنت.» Expected: «الرصيد في CIB Payroll هيقل ٢٥٠ ج.م.» The PC's Catch up also says «Nothing متأخر.» | [screenshot](evidence/pc-add-decreases.png); `static/popup.js:207` | Inbox |
| F3 | high | **Lines that say something else.** «الكمية المملوكة ٢٣٣ يوم» ("quantity owned: 233 days"); «اتسلّف 500» after you *lent* 500; «هتندمج فيها المعاملة التانية» on the entry that will be *cancelled*; «اختر ملف CSV الأول» ("choose the first CSV file"); «خصومات للمراجعة» ("discounts") for charges; «تم حذف السعر» ("the price was deleted") for a yearly rate; «استعد نسخة احتياطية» ("get ready"); «حساب الصرف» ("spending account") for where a certificate pays. | [screenshot](evidence/phone-holding-held.png); the "wrong or misleading meaning" rows of [messages.csv](evidence/messages.csv) (136) | Inbox |
| F4 | medium | **«لازم اختيار…» is not Egyptian grammar.** After «لازم» an Egyptian uses a verb: «لازم تختار حساب». The voice rule asks for a verbal noun instead of «اختار», and it was applied even where the sentence breaks. 223 lines hold it and about 90 more use a bare noun as an instruction («اختيار جهة من القائمة.»). Short labels («اختيار الحساب») are fine. | [messages.csv](evidence/messages.csv), "broken grammar" (382) | Decided 2026-12-24 (*Dated follow-ups*); Inbox |
| F5 | medium | **English ideas word for word.** «لسه ملهاش شغلانة» (give it a job), «تانيين يقدروا يستنوا», «ناحية 6 شهور», «خطّط لـ {a} أقل», «فاضل {b} مساحة» (room), «السجل رايح البيت» (going home), «النسخة خلصت بدري». | "translated word for word" rows (158) and [on-screen.md](evidence/on-screen.md) | Inbox |
| F6 | medium | **Formal Arabic, mostly on the PC.** The phone asks «إيه اللي يحصل لو…» and offers «قبضت متأخر»; the PC's same page asks «ماذا تريد أن تتحقق منه؟» and offers «الدخل يتأخر». The same goes for Reports, Reserves, Payday, import and Settings. Often one line mixes both: «لا يُسجَّل شيء قبل ما تحفظه». | [screenshot](evidence/pc-what-if.png); "formal Arabic" and "mixed" rows (123) and [on-screen.md](evidence/on-screen.md) | Inbox |
| F7 | medium | **One thing, many names** (the table below). The app's own Glossary prescribes some of the stiff ones: «حيازة / مركز»، «التعرّض»، «الجهة». | *Words to settle*; `ai/GLOSSARY.md` › العربية | Decided 2026-12-24 (*Dated follow-ups*); Inbox |
| F8 | medium | **Jargon.** «عوامل التسييل»، «معامل البيع»، «معدلات العائد الخالي من المخاطر»، «جسر صافي ثروتك»، «رسملة»، «مانيفست الاستعادة»، «اعتماديات». Some of the English is as technical. | "jargon" rows (97) and [on-screen.md](evidence/on-screen.md) | Inbox |
| F9 | medium | **The noun after a number.** «8 وحدة»، «180 قيود»، «2 قروض»، «36 أسماء». The plural helper knows 12 nouns; 22 wrong pairs appear on the pages read, one of them on pull request 958's Invest tab. Android's reminder has the same fault («2 حاجات مستحقة بكرة»). | [on-screen.md](evidence/on-screen.md) › *A number and its noun*; `_COUNTED` in `ui/i18n.py`; `ClosedReminderJobService.java:107` | Inbox |
| F10 | medium | **From 12:00 to 17:00 the app greets with «مساء النور»,** which is what you answer to «مساء الخير». The evening greeting is right. | [screenshot](evidence/phone-home-greeting.png); `i18n_system.py:2082` | Inbox |
| F11 | medium | **Voice entry misses common ways to say an amount.** It read 28 of 42 everyday sentences as expected. It asks instead of guessing, so nothing wrong is saved. Not read: «ألف ونص»، «تلات تلاف ونص»، «مية وتمانين ونص»، «باكو»، «نص باكو»، «خمستلاف» in one word, «ربع جنيه»، pounds with «قرش». It also leaves «فولت العربية»، «فسحة العيال» and «دليڤري» without a category. | [voice_ar.js](evidence/voice_ar.js) | Inbox |
| F12 | low | **Dates in the machine's form inside a sentence:** «الفلوس اللي خرجت زي 2026-09-01 إلى ٢ سبتمبر.» on Compare spending. | [on-screen.md](evidence/on-screen.md) › Spending | Inbox |
| F13 | low | **Two right-to-left slips on the phone.** The search icon in Activity stays on the left, away from the words, because `html[dir="rtl"] svg { direction: ltr }` turns its position round. The example in *Paste bank messages* shows its second line in the wrong order while the box is empty. Nothing overflows on any of the 49 screens. | `phone-base.css:1636`, `phone.css:1512`; `phone/sms.html:18` | Inbox |
| F14 | medium | **The Arabic test does not draw the real pages.** `tests/test_arabic_no_english.py` never mounts the phone or PC routers, so Home, Money, To do and Add › Invest are not checked. It also looks only for English letters, so stiff or wrong Arabic passes. That is how F2 shipped. | `_client` in the test | Inbox |
| F15 | low | **Add's own lists (pull request 958): categories search well in Arabic, the other two do not.** «مواصلات»، «مطاعم»، «اكل»، «بقاله»، «ايجار» all find their category. A shop saved in Latin letters is not found in Arabic («كارفور»، «أوبر»): the list offers «جديد: كارفور», a second payee for the same shop. That is by design (`core/matching.py`: "no transliteration"), but the comment in `phone-add.js:124` says it "knows a name in the other alphabet". In Invest, «شهادة» and «دهب» do not find the certificate and gold you already hold. | Typed into the running app at 390 px; `phone-add.js` | Inbox |

## Words to settle

The number is how many of the 8,941 lines use the word, in any of its forms. **Bold** is what I would keep.

| Thing | In use now | Why |
| --- | --- | --- |
| An investment you hold | **استثمار** 113, أصل/أصول 83, مقتنى/مقتنيات 47, حيازة/حيازات 28, مركز/مراكز 15, ممتلكات 3 | Nobody says «مقتنى» or «حيازة» of their shares. |
| Salary | **مرتب** 50, راتب 7 | Both stand on one Budget card. |
| Gold | **دهب** 11, ذهب 61 | «دهب» is the spoken form; «ذهب» is what a jeweller's price board shows. |
| Cash | **كاش** 56 or **فلوس**, نقدية 211, نقد 71 | «نقدية» is an accountant's word. |
| Interest | **فايدة** 53, فائدة 12; عائد 82 | «عائد» is what banks print on certificates; keep it there only. |
| Payee | الجهة/الجهات 87 | On its own it reads as an authority. «لمين / من مين» is how it is asked. |
| Theme | السمة/السمات 12; **الشكل** 21 (the Play listing says «ثيمات») | «السمة» is a word from phone settings, not speech. |
| Profile | الملف الشخصي 68, **بروفايل** 26, ملف | «ملف» also means a file, so «ملفات الملف ده» appears. |
| Password | **كلمة السر** 14, كلمة المرور 37 | Both appear while signing in. |
| The app's name | Lightning 120, **لايتنينج** 37, لايتننج 12 | The Play listing uses «لايتنينج». |
| Entry in the ledger | **معاملة / حركة**, قيد/قيود 31, عملية | «قيد» is bookkeeping. |
| Money kept for someone | **أمانة لغيرك**, أموال لغيرك, ماسك لغيرك, محفوظة لغيرك, محتفظ بيه لغيرك | One idea, five wordings. |
| Small spellings | **عشان** 147 / علشان 8 · **رسايل** 23 / رسائل 42 · **قايمة** 28 / قائمة 14 · **بره** 19 / برّه 9 / برا 6 · **إنت** 10 / انت 9 / أنت 14 · **دلوقتي** 110 / الآن 5 / حاليًا 11 | The voice rule says "keep one spelling". |

## What already sounds right

Keep these; they are the model for the rest: «أقدر أشتريه؟» · «إزاي بتتجمع» · «الفلوس دي بتاعة مين؟» · «حوّش» ·
«إيه اللي يحصل لو…» with «اشتريت حاجة»، «قبضت متأخر»، «فاتورة اتغيّرت» · «الفلوس اللي ما اتصرفتش» · «متسجلة مرتين» ·
«حد هيرجّع لي الفلوس» · the phone's Data checks questions · the gam'eya and zakat pages · voice entry's «دفعت كام؟»
and «سامعك…» · pull request 958's «أنهي استثمار؟»، «كام وحدة؟»، «اختار حصل إيه الأول.» · the whole Google Play listing.

## Why it happens

1. Lines are written in English first and translated one at a time, without seeing the screen.
2. The rule for neutral forms has no example of when *not* to use a verbal noun.
3. No word list is enforced, and the Glossary's own list holds several formal terms.
4. When a line is rewritten in plain Arabic in a newer file, the older line still wins (`setdefault` in `ui/i18n.py`).
5. The tests look for English letters, not for Arabic nobody says.

## Suggested order

Nothing here is started; the plan already holds 20 open items, its limit, so the owner picks what goes first.

1. **Make search understand Arabic, and fix the wrong lines** (F1, F2, F3, F10). Small and the most felt.
2. **Put the owner's word choices** (F4, F7, below) into the voice rule and the Glossary. The rewrite depends on it.
3. **Rewrite the messages** from [messages.csv](evidence/messages.csv) and the screens from [on-screen.md](evidence/on-screen.md):
   first the PC pages the phone already says well, then errors, then sync and restore.
4. **Numbers and guards** (F9, F13, F14): the missing nouns, the real pages in the test, a list of words that must not come back.
5. **Voice amounts** (F11), beside [#948](https://github.com/LightningEg/Lightning/issues/948).

## Validation and limits

- **No Egyptian has read this yet.** The judgement is an AI's, against the brand voice. Before the rewrite ships, one or two
  Egyptians should read the word table and about 50 suggested lines aloud.
- **Checked by running it:** F1, F2, F9, F10, F11, F13 and every line in `on-screen.md`. **Read in the source only:** the lines in
  `messages.csv`, which need an error or a rare state to appear. For 185 of the 905, no exact English match was found in the
  source; some of those may be unused, so check before rewriting (last column).
- **The repository's own Arabic tests pass** on this commit, which is F14's point. Nine browser tests were skipped (no Python
  Playwright here).
- **Not checked:** a physical phone or Windows, a real microphone, paid themes, screen readers, exported Excel headings, the website.
- The voice sentences and the category each should get are mine. Three of the 14 misses are arguable («الف جنيه ونص»،
  «حوالي متين»، an order from Talabat filed under groceries).
- This report takes r67 because r66 is in pull request 959. Until that merges, `test_report_codes_are_sequential…` fails on this
  branch; the other document checks pass.
- Pull request 958 was only read and run; nothing was changed on its branch.

To repeat, with `LIGHTNING_ROOT` set to a checkout of the pull request:
`python evidence/crawl_ar.py phone out.json` · `python evidence/search_ar.py` · `node evidence/voice_ar.js`.

## Dated follow-ups

- **2026-12-24, owner decisions.** *Voice (F4):* natural verbs in full sentences («لازم تختار حساب»، «اختار جهة من القائمة»); short
  labels such as «اختيار الحساب» stay. *Words (F7):* the spoken words, as marked in bold in *Words to settle*, with «عائد» for
  certificates only and «لمين / من مين» for a payee. *Work:* report only; nothing is to be fixed yet.
