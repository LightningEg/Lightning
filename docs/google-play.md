# Google Play: what to put in the Console

For the owner. Each answer comes from the code, with the file that proves it, so the Console can be filled from this
page alone. The plan is NF-11B (done); the audit behind it is
[r29](../ai/archive/reports/r29-google-play-readiness/report.md).

## SMS: the Permissions Declaration (READ_SMS)

Owner, 2026-11-09: declare it from the first release. Google rejected the first declaration with version 1344
(2026-12-11, [r63](../issues/11-phone-ux/r63-play-rejection-1344/report.md)): the video did not show the feature
working, and our text called paste and Share an alternative, while the exception holds only where "there's currently
no alternative method". Owner, 2026-12-11: fix it and resubmit with the crash fix (IV-11AF, BT-11AE).

| Console question | Answer |
|---|---|
| Permission | `READ_SMS` only. Lightning never sends SMS and does not ask to be the default SMS app. |
| Core functionality | **SMS-based money management** (track, budget and manage the financial transactions banks confirm by SMS). |
| Why the app needs it | Lightning reads bank and wallet alerts to track spending and income in a budget. Users review unmatched payments and can control or undo automatic posting. |
| Is it the core of the app? | SMS-based money management is featured in the store listing, setup and the Bank SMS shortcut. |
| Why no other method works | SMS Retriever and SMS User Consent cannot import existing bank alert history. Pasting or sharing individual messages requires manual selection. |
| What is read | With permission, the phone queries supported financial sender IDs and short codes only. The main import starts with 30 days and checks again on Home, Catch up and From SMS. The sender list is in `lightning/sms_imports.py`. The importer filters authentication messages and promotions before review and sync. |
| Where it goes | Financial messages are processed in the encrypted local profile. If the user pairs a PC, financial message text can sync to it over an encrypted connection. |
| When it is asked | After the disclosure, when the user taps **Allow reading SMS** in setup or From SMS. |
| Instructions for the reviewer | Open Lightning › *Create a profile* (any name and password). Setup's last step, *Let your phone do the work*: tap **Bank messages**, read what is read and why, then **Allow reading SMS**; if setup is skipped, the welcome page's **Read your bank SMS** opens From SMS (so does long-pressing the app icon › Bank SMS). The disclosure is the first thing shown; tap **Allow reading SMS**, then Allow. Messages from a bank's name or short code then appear in the *to check* list; the reviewer's phone may have none, which is why the video shows real ones. |

The disclosure on screen (English; Arabic in `lightning/ui/i18n*`):

> Lightning reads the SMS your banks send and turns each payment, transfer and salary into a transaction. It checks messages from supported bank and wallet senders, like CIB or NBE, never from people’s numbers. It checks the past 30 days first, then looks for new payments when you open Home or From SMS. The messages stay on your own devices, this phone and a PC you pair with it, encrypted: nothing is sent to Lightning or anyone else. You choose which payments save automatically. You can undo a saved payment.

## SMS: the demo video (60 to 90 seconds)

Owner, 2026-12-11: recorded on the owner's phone, which has real CIB and NBE messages, with **the new build** (the
version code being submitted) in a **new profile**. Blur every amount, balance and card digit before uploading; keep
the bank's name and the message's shape readable. Upload unlisted to YouTube and open the link signed out before
pasting it in the Console. No narration needed; a caption per step helps.

1. **The inbox first (5 s).** Open the SMS app: a CIB or NBE payment message is there (amounts blurred).
2. **Into Lightning.** Open Lightning, create a profile and go through setup to *Let your phone do the work* and tap **Bank messages**. Pause on
   the disclosure (3 s): what is read and why comes before any system question.
3. **Allow.** Tap **Allow reading SMS**; Android's own question appears; tap Allow.
4. **The feature working.** Finish setup, then open From SMS (long-press the app icon › Bank SMS, or Money ›
   Settings › Bank messages). The bank messages appear as one list, *to check*: tap one, choose which account the
   card is and a category, tap **Save, next**, then show that transaction in Activity and in the budget.
5. **A new message (if possible).** Pay a small amount by card, or wait for the next bank SMS; reopen From SMS: it
   appears without any typing.
6. **Saying no.** In Android's settings take the SMS permission away; back in Lightning, From SMS shows the disclosure
   and **Allow** again, and the rest of the app works.

## App content

| Console page | Answer | From |
|---|---|---|
| Privacy policy | `https://lightningeg.com/privacy.html` (section 2, *The Lightning App*; Arabic `/ar/privacy.html`). The app links it from Settings › About and licences › *Read the privacy notice* (opens the browser). | website `privacy.html`, `entitlements.UPDATE_PATHS` |
| Terms of Service (store settings, App-level trader status) | `https://lightningeg.com/terms.html` (Arabic `/ar/terms.html`). Trader status: yes, it applies to this app (themes are sold). | website `terms.html` |
| Ads | No ads. | no ad SDK in `build.gradle.kts` |
| App access | **All or some functionality is restricted.** Give reviewers these steps: open Lightning › *Create a profile*, any name and a password of your choice (write it down) › on the welcome page, under *Or explore a sample*, tap **Mohab · A full year**. Every screen then has a year of dummy data. No login, no account, no code. | `dashboard/welcome.html` |
| Content rating (IARC) | Category: utility/productivity (finance). No violence, sexuality, language, controlled substances, gambling or user-generated content shared with others; no location sharing; digital purchases: **yes** (themes). | the app |
| Target audience | 18 and over only. Not designed for children. | owner, r29 |
| News app | No. | |
| Government app | No. | |
| Health | None. | |
| Financial features | **Personal finance: budgeting, expense tracking, net worth.** Not: loans, credit, payments or transfers, banking, crypto, investment advice or trading. The app records money; it moves none. | AGENTS §4 |
| Data safety | See below. | |
| Foreground service | See below. | |

## Data safety

| Question | Answer | Why, from the code |
|---|---|---|
| Does the app collect or share user data? | **Yes.** | purchase history, the profile id and crash logs, below |
| Encrypted in transit? | **Yes.** Every request is HTTPS; device pairing is pinned TLS. | `entitlements.py`, `market/sources/*`, `sync/journal/discovery.py` |
| Can people ask for deletion? | **Yes.** Uninstall or clear storage deletes everything on the phone; the copy in the person's own Google backup goes when they switch it off or delete it in Google's settings; a purchase record is deleted on request (hello@lightningeg.com). No account exists, so no account-deletion URL is needed. | privacy notice §2 |
| Financial info › Other financial info | **Not collected, not shared.** Since 3.1.0 a price update asks for whole lists, the same for everyone (every market's board, every currency and gold, every Egyptian fund), so no request names a holding (owner, 2026-12-25). Google's form covers every version still distributed: this answer holds once no track serves a build older than 3.1.0. Production serves 3.5.0 since 2026-12-30; check the testing tracks before changing the form. | `lightning/workflows/live_prices.py` |
| Financial info › Purchase history | **Collected, not shared**, optional (only when the person buys a theme), *App functionality*. The store keeps which theme a Google Play order unlocked (order id and the purchase token's hash only). | website `redeem-play`, `play_purchases` table |
| Device or other IDs | **Collected, not shared**, optional (only when the person unlocks a theme), *App functionality*. The profile's random id (a UUID made by the app, not a device id) names the profile a purchase unlocks. | `entitlements.profile_id` |
| Messages › SMS or MMS | **Not declared.** Read and processed on the phone. If the person pairs a PC, message text syncs to it encrypted between those two devices only (Google's end-to-end encryption exemption). | `SmsBridge`, `sms_imports.py` |
| Google's phone backup (3.3) | **Not declared**: Android sends the locked copy only when Google encrypts it with the phone's own screen lock, so neither Google nor Lightning can read it (the same exemption). On by default, off in Settings › Backups. **Before a version with it goes out, the privacy notice must already say so** (section 2, version 8). | `data_extraction_rules.xml`, `GoogleBackupAgent.java` |
| Messages between your devices | **Not declared**: end-to-end encrypted mail through the Cloudflare relay, which cannot read it (Google's end-to-end encryption exemption). | `sync/journal/cloud.py` |
| App info and performance › Crash logs | **Collected, not shared**, optional, *Analytics* (Google lists "diagnose and fix bugs or crashes" there, not under App functionality). Only if, after a crash, the person taps *Send details*: their own email app sends where the app stopped (error kinds and code lines, never messages, amounts or names), the version and the phone model. Nothing is sent by itself; there is no crash SDK. | `CrashLog.java` |
| Audio › Voice or sound recordings | **Not collected, not shared.** Android's on-device recognizer turns speech into text; Lightning gets the words only and keeps no recording. This answer changes if online Arabic voice (NF-7BI) ships. | `ExpenseSpeech.java` |
| Photos and videos › Photos, Videos | **Not collected, not shared.** The app has no camera, photo or video access. | `packaging/android-permissions.txt` |
| Everything else (location, contacts, health, browsing, analytics, personal info) | **Not collected.** No analytics or crash SDK. | `build.gradle.kts` |

## Foreground service (dataSync)

| Question | Answer |
|---|---|
| Type | `dataSync` (`SyncService`, `AndroidManifest.xml`). |
| What it does | Only while the person has lent the ledger to their PC, or a pairing is open (never for reminders: those are a periodic job, `ReminderJobService`), Lightning keeps listening on the local network for **at most 10 minutes after the person leaves the app** so the PC can pair or hand the ledger back; a hand-back that has already arrived keeps it while it is checked, never past 30 minutes. It shows a notification the whole time (asked for when the pairing or the lending starts) and stops itself as soon as nothing needs it, the time is up, or Android's limit ends it. Later hand-backs wait for the next time Lightning is opened (`lightning_android.background_note`, r64). |
| Why it cannot wait | The hand-back is started by the person on the PC; if the phone stopped listening, the PC's changes could not return until the phone app is opened again. |
| What the person sees | A notification saying what it waits for ("Waiting for your PC to pair", or where the ledger is) until it ends. |

### The video (about 45 seconds)

1. On the PC and the phone, open the same profile (paired). On the phone, Devices › lend the ledger to the PC.
2. Press Home on the phone: the notification appears and stays.
3. On the PC, make one change and hand the ledger back. The phone's notification goes away by itself.
4. Open the phone app: the change is there.

## Other permissions

| Permission | Why |
|---|---|
| `POST_NOTIFICATIONS` | Reminders the person turned on, and the foreground service's notification. Asked once, the first time a reminder is turned on, a pairing is open or the ledger is lent; never at first start. |
| `RECORD_AUDIO` | Voice entry; see *Microphone* below. |
| `USE_BIOMETRIC` | Optional fingerprint unlock (Settings › This phone). |
| `com.android.vending.BILLING` | Theme purchases (Play build only). |
| `INTERNET`, `ACCESS_NETWORK_STATE`, `VIBRATE`, `FOREGROUND_SERVICE*` | Normal permissions; no declaration. |

## Microphone (RECORD_AUDIO)

Google's [declaration page](https://support.google.com/googleplay/android-developer/answer/9214102) names no form for the
microphone (read 2026-12-25): the answer is the Data safety row above, plus a line in the privacy notice. If the Console or a
reviewer asks, paste this:

```text
Lightning uses the microphone for one optional feature: speaking an expense instead of typing it. The user opens Add, taps "Speak expense" and says, for example, "150 pounds, fuel, yesterday". Android asks for the microphone permission at that tap, never at first start.

Recording happens only while the app is open and only after that tap. It ends when the user stops speaking, presses stop or cancels. There is no background recording.

Speech is turned into text by Android's on-device speech recognizer (SpeechRecognizer.createOnDeviceSpeechRecognizer). Lightning receives the words only, uses them to fill a draft the user reviews before saving, and does not store, upload or share the audio. On phones without on-device recognition the button is not shown.

If the user refuses the permission, everything else in the app works and expenses can be typed.

To test: open Lightning, create a profile (any name and password), tap Add, tap "Speak expense", allow the microphone and say "150 pounds, fuel, yesterday". Needs Android 12 or later with on-device speech recognition.
```

## Photos and videos

No declaration is due: the build asks for no `READ_MEDIA_IMAGES`, `READ_MEDIA_VIDEO`, `CAMERA` or storage permission, and
`packaging/phone_build.py` fails a build that does. Files (statements, workbooks, backups) come only through Android's file picker, one
the person chooses. If a reviewer asks, paste this:

```text
Lightning does not access the user's photos, videos or camera, and requests no photo, video, camera or storage permission. To import a bank statement (CSV, Excel or PDF), a workbook or a backup, the user picks that file in Android's own file picker, and the app can read only the file chosen. The file is read on the device and is not uploaded.
```

## Store listing

Graphics: `python tools/play_listing.py OUT` makes the eight phone slides (1080 x 1920) and the feature graphic (1024 x 500)
in English and Arabic from Mohab's year, and the 512 px icon (a full square; Play rounds it). Retake them whenever a
phone screen they show changes. Bank SMS leads: the first slide, the feature graphic's line, the short
description and the full description's first section (IV-11AF), as Play wants the permission's feature promoted.
Play's metadata policy: no "free", "best" or other promotional words in the title, icon,
short description or graphics; "free" is said once, in the full description.

| Field | English | Arabic |
|---|---|---|
| App name (30; owner, 2026-12-22) | Lightning: Budget & Expenses | لايتنينج: مصاريف وميزانية |
| Short description (80) | Track expenses and budget from bank SMS. Made for Egypt, private, no account. | مصاريفك وميزانيتك من رسايل البنك، على موبايلك ومن غير حساب. |
| Category | Finance | |
| Contact email | hello@lightningeg.com | |
| Website | https://lightningeg.com | https://lightningeg.com/ar/ |

### What's new (500 characters a language)

For 3.5.0. Play still has 2.5.0 (3.2.0 to 3.4.0 were never sent there), so it speaks to people coming from 2.5.0. Paste it as it is, language tags included.

```text
<en-US>
• A new look: every page opens on its answer, and tabs open faster
• A budget that sets itself, and everyday money apart from bills
• Your usual spending day by day
• Refunds find the purchases they paid back
• Quicker bank SMS checks, better voice entry
• Connect your PC: same number on both, tap Yes
• Forgot your password? Four numbers you pick
• A locked copy in your Google backup
• Ask AI: one Excel file, question inside
• Themes you can try first, and a Christmas look
• More Egyptian funds
</en-US>
<ar>
• شكل جديد: كل صفحة بتبدأ بالإجابة، والصفحات بتفتح أسرع
• ميزانية بتتظبط لوحدها، ومصروف كل يوم بعيد عن الفواتير
• صرفك المعتاد يوم بيوم
• الفلوس اللي رجعتلك بتلاقي مشترياتها لوحدها
• رسايل البنك بتراجعها أسرع، والميكروفون بيفهمك أكتر
• اربط الكمبيوتر: نفس الرقم على الاتنين، ودوس أيوه
• نسيت كلمة السر؟ أربع أرقام إنت اللي بتختارهم
• نسخة مقفولة في نسخة جوجل بتاعة موبايلك
• اسأل الـ AI: ملف Excel واحد وسؤالك جواه
• أشكال تجرّبها الأول، وشكل جديد للكريسماس
• صناديق مصرية أكتر
</ar>
```

### Full description (English)

```text
Lightning is a personal finance app for salaried people in Egypt. Every account, dollar, certificate and gram of gold, in one place, on your phone. Allow it to read the SMS your banks send, and card payments, transfers and salaries become transactions without typing. No account to create, no ads and no server holding your money data.

YOUR BANK SMS, READ FOR YOU
• Lightning reads the messages your banks send (CIB, NBE and others) and turns each payment, transfer and salary into a transaction.
• The ones it is sure about save by themselves and can be undone. You check the rest.
• It reads only senders with a name or a short code, never people's numbers. The messages stay on your own devices: this phone, and a PC you pair with it.

RECORD THE REST IN SECONDS
• Say it: tap the microphone and say "150 pounds, fuel, yesterday", in English or Arabic. Your phone turns it into an entry you check before saving. Lightning keeps no recording. For phones that recognise speech offline.
• Type it: add an expense, income or transfer in a few taps.
• Import it: bank statements in CSV, Excel or PDF.
• Categories and payees are learned once, then suggested.

KNOW WHAT YOU CAN SPEND
• Safe to spend: what is left after the bills due before payday, and about how much a day until the next salary.
• Can I afford it? Type a price and see what it does to your month.
• Budget by category, with a pace line that shows each day whether the month is on plan.
• Every bill, loan payment and subscription ahead, with its date and amount, before payday.

SEE ALL YOU OWN
• Net worth from every account: banks, cash, wallets such as Vodafone Cash, certificates, gold at home and shares.
• Investments: EGX and US shares, funds and more, with what changed this month and why.
• Dollars and other currencies, money you hold for others, gam'eya savings circles, loans and zakat.
• A report for any month: money in, money out, what you kept and your savings rate.

PRIVATE BY DESIGN
• Your records stay in an encrypted profile on your phone. Lightning never receives them.
• Optional fingerprint unlock. Amounts can be hidden in the recent-apps view.
• Pair the Lightning app on your Windows PC over your own Wi-Fi and use the same records on both.
• Automatic backups, and a locked copy in your phone's own Google backup that neither Google nor Lightning can read. You can switch it off.
• Four numbers you pick, for the day you forget your password.

FREE TO USE
Every feature is free: no trial, no subscription, no paid feature. Optional themes change how the app looks and support its development.

In English and Egyptian Arabic. Explore a full sample year before entering your own money.

Lightning records your money. It does not move it, lend it or give investment advice.

Questions or ideas: hello@lightningeg.com
```

### Full description (Arabic)

```text
لايتنينج تطبيق لإدارة فلوسك، معمول للموظفين في مصر. كل حساب ودولار وشهادة وجرام دهب في مكان واحد، على موبايلك. اسمح له يقرا رسايل البنك، ودفعات الكارت والتحويلات والمرتب تبقى معاملات من غير ما تكتب. من غير حساب تعمله، ومن غير إعلانات، ومفيش سيرفر شايل بيانات فلوسك.

رسايل البنك بتتقري لوحدها
• لايتنينج بيقرا الرسايل اللي بنوكك بتبعتها (CIB وNBE وغيرهم)، ويحوّل كل دفعة وتحويل ومرتب لمعاملة.
• اللي متأكد منه بيتحفظ لوحده وتقدر ترجع فيه، والباقي بتراجعه إنت.
• بيقرا بس الرسايل اللي جاية من اسم أو رقم مختصر، وعمره ما بيقرا رسايل الناس. والرسايل بتفضل على أجهزتك إنت: الموبايل ده، والكمبيوتر اللي تربطه بيه.

سجّل الباقي في ثواني
• قولها: دوس على الميكروفون وقول «١٥٠ جنيه بنزين امبارح»، بالعربي أو بالإنجليزي. موبايلك بيحوّل كلامك لمصروف تراجعه قبل ما تحفظه، ولايتنينج مش بيحتفظ بأي تسجيل. للموبايلات اللي بتتعرف على الكلام من غير نت.
• اكتبها: ضيف مصروف أو دخل أو تحويل في كام لمسة.
• استوردها: كشف حساب البنك، CSV أو Excel أو PDF.
• الفئات والأسماء بيتعلمها مرة، وبعد كده بيقترحها.

اعرف تقدر تصرف كام
• المتاح للصرف: اللي فاضل بعد الفواتير المستحقة قبل القبض، وحوالي كام في اليوم لحد المرتب الجاي.
• أقدر أشتريه؟ اكتب السعر وشوف هيعمل إيه في شهرك.
• ميزانية لكل فئة، بخط بيقولك كل يوم الشهر ماشي على الخطة ولا لأ.
• كل فاتورة وقسط واشتراك جاي، بالتاريخ والمبلغ، قبل القبض.

شوف كل اللي تملكه
• صافي ثروتك من كل حساباتك: البنوك والكاش والمحافظ زي فودافون كاش والشهادات والدهب اللي في البيت والأسهم.
• الاستثمارات: أسهم البورصة المصرية والأمريكية والصناديق وغيرها، وإيه اللي اتغير الشهر ده وليه.
• الدولار والعملات التانية، والفلوس اللي معاك أمانة لناس تانية، والجمعيات، والقروض، والزكاة.
• تقرير لأي شهر: الفلوس اللي دخلت، واللي خرجت، واللي فضل معاك، ونسبة الادخار.

خصوصيتك الأول
• بياناتك بتفضل في بروفايل متشفّر على موبايلك، ولايتنينج عمره ما بيستلمها.
• افتح بالبصمة لو حبيت، وتقدر تخبّي المبالغ في شاشة التطبيقات الأخيرة.
• اربط موبايلك بتطبيق لايتنينج على الكمبيوتر (ويندوز) على الواي فاي بتاعك، واستخدم نفس السجل على الاتنين.
• نسخ احتياطية لوحدها، ونسخة مقفولة في نسخة جوجل بتاعة موبايلك، لا جوجل ولا لايتنينج يقدروا يقروها. وتقدر تقفلها.
• أربع أرقام إنت اللي بتختارهم، لو نسيت كلمة السر.

ببلاش
كل المميزات ببلاش: من غير فترة تجربة ولا اشتراك ولا ميزة بفلوس. فيه أشكال اختيارية بفلوس بتغيّر شكل التطبيق وبتدعم تطويره.

بالعربي المصري والإنجليزي. اتفرج على سنة كاملة من بيانات تجريبية قبل ما تدخّل فلوسك.

لايتنينج بيسجّل فلوسك بس: مش بيحوّلها، ولا بيسلّف، ولا بيقدّم نصايح استثمار.

أسئلة أو أفكار: hello@lightningeg.com
```

## In-app products

One managed product per paid theme, its id the theme's id and `01`, as the Console holds them (owner, 2026-12-30); it never renames
one. `PLAY_PRODUCTS` (`lightning/ui/entitlements.py`) and `PRODUCTS` (the store's `redeem-play`, in Lightning_website) both list them,
and the store changes first. On 2026-12-30 the Console held Papyrus, Dendera and Christmas; the Library leaves out Nile and Cotton
until theirs exist. Prices (owner, 2026-11-11): one EGP price on Play and the
website (coins at 5 per EGP), Play's 15% fee absorbed.

| Product id | Name | Tier | Play price | Website |
|---|---|---|---|---|
| `nile01` | Nile | Palette | 60 EGP | 300 coins |
| `cotton01` | Cotton | Textured | 120 EGP | 600 coins |
| `papyrus01` | Papyrus | Animated | 200 EGP | 1,000 coins |
| `dendera01` | Dendera (day and night) | Animated | 200 EGP | 1,000 coins |
| `christmas01` | Christmas (day and night) | Animated | 200 EGP | 1,000 coins |

Christmas is a seasonal theme: activate the product on 2026-12-01 and deactivate it after
2027-01-19. A deactivated product has no price, so the app stops offering it; buyers keep it and every later update.

In the Console: Monetize › In-app products › Create product for each row; set the Egypt price by hand (do not let Play
convert from USD; other countries may follow Play's conversion), then Activate. Check Play's service fee is 15% (the
first USD 1M a year). Lightning keeps 85% of a Play sale, less any VAT Google pays for Egypt out of the price (the Console's tax page says).

**No price in the Library.** The line above the cards ends with a small code, so a screenshot tells the cause:

| Code | What happened | Where to look |
|---|---|---|
| `Q0-3` | Google answered: it knows none of the products asked for | The Console: the ids, and each product and its purchase option **Active** |
| `Q0-4` | Google answered: it knows them, but offers nothing to this person | The Console: Egypt in the product's countries, and its purchase option **Active** |
| `C3`, `Q3` | Google Play cannot sell on this phone | The phone: Play Store out of date, signed out, blocked, or a country without sales |
| `CT`, `QT` | No answer in 10 seconds (connecting, or asking for prices) | The connection; press **Try again** |
| `C` or `Q` and another number | Google's own [response code](https://developer.android.com/google/play/billing/errors) | That page |
| `N`, `A` | The app never asked (a read-only copy, or no window open) | The app |

Themes the person already has are not asked for, so with some active and some not, whoever owns the active ones sees
`Q0-3`.

One purchase per person (owner, 2026-11-09; cap 5 from 2026-11-11): a purchase unlocks every profile opened in the Play
build with the buying Google account, up to 5, and each profile's other devices through sync. A refunded or voided
purchase unlocks no new profile; licences already issued stay.

How a person gets a theme, by build:

| Build | How they buy | How another profile, a reinstall or a new phone gets it |
|---|---|---|
| Play | Settings › Theme, a card, then **Get** opens Google Play's sheet; the theme is on at once. | Opening Settings asks Play what this Google account owns and unlocks the open profile, no payment. |
| PC, GitHub APK | Buy on lightningeg.com, press **Get app code** on the theme, paste it in Settings › Theme › Unlock a theme you bought. | A fresh code from the same button, any time (single use, ten minutes). |
| Play, bought on the website | The Play build's **Unlock code** field (it never names the website), or unlock the profile on the PC: the licence travels with the profile. | As above. |
| PC, bought on Play | Open the profile once in the Play build (or pair it) so it carries its licence. | Link the profile once: the account page's **Link the app** gives a code; paste it in the PC's Settings › Theme › Unlock a theme you bought › *Add this profile to your website account*. The website then shows the theme Owned, wears it and gives codes for other profiles (NF-10H6). A Play refund takes it back off the account. |
