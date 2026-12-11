# Google Play: what to put in the Console

For the owner. Each answer comes from the code, with the file that proves it, so the Console can be filled from this
page alone. The plan is NF-11B (done); the audit behind it is
[r29](../issues/11-phone-ux/r29-google-play-readiness/report.md).

## SMS: the Permissions Declaration (READ_SMS)

Owner, 2026-11-09: declare it from the first release. Google rejected the first declaration with version 1344
(2026-12-11, [r63](../issues/11-phone-ux/r63-play-rejection-1344/report.md)): the video did not show the feature
working, and our text called paste and Share an alternative, while the exception holds only where "there's currently
no alternative method". Owner, 2026-12-11: fix it and resubmit with the crash fix (IV-11AF, BT-11AE).

| Console question | Answer |
|---|---|
| Permission | `READ_SMS` only. Lightning never sends SMS and does not ask to be the default SMS app. |
| Core functionality | **SMS-based money management** (track, budget and manage the financial transactions banks confirm by SMS). |
| Why the app needs it | Lightning is a budget for salaried people in Egypt. Egyptian banks confirm every card payment, transfer and salary by SMS, from a name or a short code (CIB, NBE, 19623); for most of them it is the only record sent on the day. Lightning reads those confirmations and turns each into a transaction the person checks before it is saved, so the budget, Safe to spend and the month's report are right without typing. |
| Is it the core of the app? | Yes. A budget is only as good as the spending it records; reading the bank's SMS is how Lightning records it. It is the first feature in the store listing, the first step offered to a new profile, and a shortcut on the app icon. |
| Why no other method works | The SMS User Consent and SMS Retriever APIs only deliver a one-time code addressed to the app; they cannot read a bank's payment confirmations. Egyptian banks offer no API to personal-finance apps. If the person refuses the permission, they can still copy one message at a time into the app by hand (paste, or Share from the SMS app): a fallback, so refusing never breaks the app, not a way to keep a budget. |
| What is read | Messages from senders that are a name or a short code (CIB, NBE, 19623). The query to the SMS provider leaves out every sender that is a phone number, so a person's message never reaches the app (`SmsBridge.java` `NOT_A_PERSON`, tested in `tests/test_sms_imports.py`). Only messages newer than the last read, at most 500 at a time. |
| Where it goes | Only to the person's own devices. Messages are read into the person's encrypted profile on the phone. If the person pairs a PC with the phone (optional), the profile, read messages included, is copied to that PC over an encrypted link; nothing else ever receives them. Lightning has no account, no server for this, and no analytics. |
| When it is asked | Only after the person opens From SMS, where the disclosure is the first thing on the page, and taps **Allow reading SMS**. |
| Instructions for the reviewer | Open Lightning › *Create a profile* (any name and password). Setup's last step, *Make this phone quick*, offers **Allow reading SMS**; if setup is skipped, the welcome page's **Read your bank SMS** opens From SMS (so does long-pressing the app icon › Bank SMS). The disclosure is the first thing shown; tap **Allow reading SMS**, then Allow. Messages from a bank's name or short code then appear under *To check*; the reviewer's phone may have none, which is why the video shows real ones. |

The disclosure on screen (English; Arabic in `lightning/ui/i18n*`):

> Lightning reads the SMS your banks send and turns each payment, transfer and salary into a transaction. It reads
> messages from senders with a name or a short code, like CIB or NBE, never from people's numbers. The messages stay on
> your own devices, this phone and a PC you pair with it, encrypted: nothing is sent to Lightning or anyone else. You choose which payments save automatically. You can undo a saved payment.

## SMS: the demo video (60 to 90 seconds)

Owner, 2026-12-11: recorded on the owner's phone, which has real CIB and NBE messages, with **the new build** (the
version code being submitted) in a **new profile**. Blur every amount, balance and card digit before uploading; keep
the bank's name and the message's shape readable. Upload unlisted to YouTube and open the link signed out before
pasting it in the Console. No narration needed; a caption per step helps.

1. **The inbox first (5 s).** Open the SMS app: a CIB or NBE payment message is there (amounts blurred).
2. **Into Lightning.** Open Lightning, create a profile and go through setup to *Make this phone quick*. Pause on
   the disclosure (3 s): what is read and why comes before any system question.
3. **Allow.** Tap **Allow reading SMS**; Android's own question appears; tap Allow.
4. **The feature working.** Finish setup, then open From SMS (long-press the app icon › Bank SMS, or Money ›
   From SMS). The bank messages appear under *To check*: answer "Which account is each card?", tap
   **Review**, save one, then show that transaction in Activity and in the budget.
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
| Does the app collect or share user data? | **Yes.** | the three rows below |
| Encrypted in transit? | **Yes.** Every request is HTTPS; device pairing is pinned TLS. | `entitlements.py`, `market/sources/*`, `sync/journal/discovery.py` |
| Can people ask for deletion? | **Yes.** Uninstall or clear storage deletes everything on the phone; a purchase record is deleted on request (hello@lightningeg.com). No account exists, so no account-deletion URL is needed. | privacy notice §2 |
| Financial info › Other financial info | **Collected and shared**, optional, *App functionality*. When the person updates prices, the tickers and fund names they hold go to Yahoo Finance, TradingView and Mubasher. No amounts or names. Declaring it is the safer answer (r29). | `lightning/market/sources/` |
| Financial info › Purchase history | **Collected, not shared**, optional (only when the person buys a theme), *App functionality*. The store keeps which theme a Google Play order unlocked (order id and the purchase token's hash only). | website `redeem-play`, `play_purchases` table |
| Device or other IDs | **Collected, not shared**, optional (only when the person unlocks a theme), *App functionality*. The profile's random id (a UUID made by the app, not a device id) names the profile a purchase unlocks. | `entitlements.profile_id` |
| SMS and call log › SMS | **Not collected.** Read and processed only on the phone (Google's on-device exemption). | `SmsBridge`, `sms_imports.py` |
| Messages between your devices | **Not declared**: end-to-end encrypted mail through the Cloudflare relay, which cannot read it (Google's end-to-end encryption exemption). | `sync/journal/cloud.py` |
| App info and performance › Crash logs | **Collected, not shared**, optional, *App functionality*. Only if, after a crash, the person taps *Send details*: their own email app sends where the app stopped (error kinds and code lines, never messages, amounts or names), the version and the phone model. Nothing is sent by itself; there is no crash SDK. | `CrashLog.java` |
| Everything else (location, contacts, photos, audio, health, browsing, analytics, personal info) | **Not collected.** No analytics or crash SDK. | `build.gradle.kts` |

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
| `POST_NOTIFICATIONS` | Reminders the person turned on, and the foreground service's notification. Asked when reminders are turned on, never at first start. |
| `RECORD_AUDIO` | Requested when the person taps Speak expense. On supported phones Android recognizes speech on the device. Lightning receives the text to fill an editable draft. |
| `USE_BIOMETRIC` | Optional fingerprint unlock (Settings › This phone). |
| `com.android.vending.BILLING` | Theme purchases (Play build only). |
| `INTERNET`, `ACCESS_NETWORK_STATE`, `VIBRATE`, `FOREGROUND_SERVICE*` | Normal permissions; no declaration. |

## Store listing

Graphics: `python tools/play_listing.py OUT` makes the eight phone slides (1080 x 1920) and the feature graphic (1024 x 500)
in English and Arabic from Mohab's year, and the 512 px icon (a full square; Play rounds it). Retake them after IV-11E and
IV-11D change the phone screens. Bank SMS leads: the first slide, the feature graphic's line, the short
description and the full description's first section (IV-11AF), as Play wants the permission's feature promoted.
Play's metadata policy: no "free", "best" or other promotional words in the title, icon,
short description or graphics; "free" is said once, in the full description.

| Field | English | Arabic |
|---|---|---|
| App name (30) | Lightning: Budget & Net Worth | لايتنينج: ميزانية وصافي ثروة |
| Short description (80) | Reads your bank SMS into a budget for Egypt, private on your phone. No account. | بيقرا رسائل البنك ويعمل ميزانيتك لمصر، على موبايلك ومن غير حساب. |
| Category | Finance | |
| Contact email | hello@lightningeg.com | |
| Website | https://lightningeg.com | https://lightningeg.com/ar/ |

### Full description (English)

```text
Lightning is a personal finance app for salaried people in Egypt. Every account, dollar, certificate and gram of gold, in one place, on your phone. Allow it to read the SMS your banks send, and every card payment, transfer and salary becomes a transaction to check: no typing. No account to create, no ads and no server holding your money data.

YOUR BANK SMS, READ FOR YOU
• Bank SMS: allow it and Lightning reads the messages your banks send (CIB, NBE and others) and turns each payment, transfer and salary into a transaction you check before it is saved. It reads only senders with a name or short code, never people's numbers, and the messages stay on your own devices (this phone, and a PC you pair with it), never sent to us or anyone else.
• Import bank statement files, or add a transaction in a few taps.
• Categories and payees are learned once, then suggested.

KNOW WHAT YOU CAN SPEND
• Safe to spend: what is left after the bills due before payday, and about how much a day until the next salary.
• Budget by category, with a pace line that shows each day whether the month is on plan.
• Every bill, loan payment and subscription ahead, with its date and amount, before payday.

SEE ALL YOU OWN
• Net worth from every account: banks, cash, wallets such as Vodafone Cash, certificates, gold at home and shares.
• Investments: EGX and US shares, funds and more, with what changed this month and why.
• Dollars and other currencies, money you hold for others, gam'eya circles, loans and zakat.
• A report for any month: money in, money out, what you kept and your savings rate.

PRIVATE BY DESIGN
• Your data stays in an encrypted profile on your phone. Lightning never receives it.
• Optional fingerprint unlock. Amounts can be hidden in the recent-apps view.
• Pair the Lightning app on your Windows PC over your own Wi-Fi and use the same ledger on both.
• Backups you keep, and a recovery key if you forget your password.

FREE TO USE
Every feature is free: no trial, no subscription, no paid feature. Optional themes change how the app looks and support its development.

In English and Egyptian Arabic. Try it on a full sample year before entering your own money.

Questions or ideas: hello@lightningeg.com
```

### Full description (Arabic)

```text
لايتنينج تطبيق لإدارة فلوسك، معمول للموظفين في مصر. كل حساب ودولار وشهادة وجرام دهب في مكان واحد، على موبايلك. اسمحله يقرا رسائل البنك، وكل دفعة بالكارت وتحويل ومرتب يبقى حركة تراجعها، من غير ما تكتب حاجة. من غير حساب تعمله، ومن غير إعلانات، ومفيش سيرفر شايل بيانات فلوسك.

رسائل البنك، بتتقري لوحدها
• رسائل البنك: لو سمحت، لايتنينج بيقرا الرسائل اللي بنوكك بتبعتها (CIB وNBE وغيرهم) ويحوّل كل دفعة وتحويل ومرتب لحركة تراجعها قبل ما تتحفظ. بيقرا بس الرسائل اللي جاية من اسم أو رقم مختصر، عمره ما بيقرا رسائل الناس، والرسائل بتفضل على أجهزتك إنت (الموبايل ده، وكمبيوتر تربطه بيه)، وعمرها ما بتتبعت لينا ولا لأي حد.
• استورد ملفات كشف الحساب من البنك، أو ضيف حركة في كام لمسة.
• الفئات والأسماء بيتعلمها مرة واحدة، وبعد كده بيقترحها.

اعرف تقدر تصرف كام
• المتاح للصرف: اللي فاضل بعد الفواتير المستحقة قبل القبض، وحوالي كام في اليوم لحد المرتب الجاي.
• ميزانية لكل فئة، بخط بيقولك كل يوم الشهر ماشي على الخطة ولا لأ.
• كل فاتورة وقسط واشتراك جاي، بالتاريخ والمبلغ، قبل القبض.

شوف كل اللي تملكه
• صافي ثروتك من كل حساباتك: البنوك والكاش والمحافظ زي فودافون كاش والشهادات والدهب اللي في البيت والأسهم.
• الاستثمارات: أسهم البورصة المصرية والأمريكية والصناديق وغيرها، وإيه اللي اتغير الشهر ده وليه.
• الدولار والعملات التانية، والفلوس اللي معاك لناس تانية، والجمعيات، والقروض، والزكاة.
• تقرير لأي شهر: الفلوس اللي دخلت، واللي خرجت، واللي فضل معاك، ونسبة الادخار.

خصوصيتك الأول
• بياناتك بتفضل في بروفايل متشفّر على موبايلك، ولايتنينج عمره ما بيستلمها.
• فتح بالبصمة لو حبيت، وتقدر تخبّي المبالغ في شاشة التطبيقات الأخيرة.
• اربط موبايلك بتطبيق لايتنينج على الكمبيوتر (ويندوز) على الواي فاي بتاعك، واستخدم نفس السجل على الاتنين.
• نسخ احتياطية معاك إنت، ومفتاح استرجاع لو نسيت كلمة السر.

ببلاش
كل المميزات ببلاش: من غير فترة تجربة ولا اشتراك ولا ميزة بفلوس. فيه ثيمات اختيارية بتغيّر شكل التطبيق وبتدعم تطويره.

بالعربي المصري والإنجليزي. جرّبه على سنة كاملة من بيانات تجريبية قبل ما تدخّل فلوسك.

أسئلة أو أفكار: hello@lightningeg.com
```

## In-app products

One managed product per paid theme, product id = theme id. Prices (owner, 2026-11-11): one EGP price on Play and the
website (coins at 5 per EGP), Play's 15% fee absorbed.

| Product id | Name | Tier | Play price | Website |
|---|---|---|---|---|
| `nile` | Nile | Palette | 60 EGP | 300 coins |
| `cotton` | Cotton | Textured | 120 EGP | 600 coins |
| `papyrus` | Papyrus | Animated | 200 EGP | 1,000 coins |
| `dendera` | Dendera (day and night) | Animated | 200 EGP | 1,000 coins |
| `christmas` | Christmas (day and night) | Animated | 200 EGP | 1,000 coins |

The Christmas theme's product id is `christmas` (owner, 2026-12-05: the id made in the Console), the same as its theme id,
so nothing maps one to the other. It is a seasonal theme: activate the product on 2026-12-01 and deactivate it after
2027-01-19. A deactivated product has no price, so the app stops offering it; buyers keep it and every later update.

In the Console: Monetize › In-app products › Create product for each row; set the Egypt price by hand (do not let Play
convert from USD; other countries may follow Play's conversion), then Activate. Check Play's service fee is 15% (the
first USD 1M a year). Lightning keeps 85% of a Play sale, less any VAT Google pays for Egypt out of the price (the Console's tax page says).

One purchase per person (owner, 2026-11-09; cap 5 from 2026-11-11): a purchase unlocks every profile opened in the Play
build with the buying Google account, up to 5, and each profile's other devices through sync. A refunded or voided
purchase unlocks no new profile; licences already issued stay.

How a person gets a theme, by build:

| Build | How they buy | How another profile, a reinstall or a new phone gets it |
|---|---|---|
| Play | Settings › Appearance › **Buy** opens Google Play's sheet; the theme is on at once. | Opening Settings asks Play what this Google account owns and unlocks the open profile, no payment. |
| PC, GitHub APK | Buy on lightningeg.com, press **Get app code** on the theme, paste it in Settings › Unlock a theme you bought. | A fresh code from the same button, any time (single use, ten minutes). |
| Play, bought on the website | The Play build's **Unlock code** field (it never names the website), or unlock the profile on the PC: the licence travels with the profile. | As above. |
| PC, bought on Play | Open the profile once in the Play build (or pair it) so it carries its licence. | Link the profile once: the account page's **Link the app** gives a code; paste it in the PC's Settings › Unlock a theme you bought › *Add this profile to your website account*. The website then shows the theme Owned, wears it and gives codes for other profiles (NF-10H6). A Play refund takes it back off the account. |
