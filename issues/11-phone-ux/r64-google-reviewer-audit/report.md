# The Play build read as a Google reviewer would

Date: 2026-12-11 · Author/reviewer: Claude, on the owner's request
Repository: app · Reviewed commit: d989199e (BT-11AE and IV-11AF on top of 2.4.0)
Code: r64 · Pillar: reach · Status: fixed what was safe; IT-11AG, BT-11AH, BT-11AI done; the rest are inbox lines

The owner asked for the code to be read "in the foot of Google": what Google Play checks, then every section against
it, before the one resubmission r63 planned. Read with BT-11AE's crash fix in place; the emulator run of the Play
bundle passed every phase on Android 14 and 16 (run 48777060053).

## Scope and method

Seven areas Google's review and automated checks look at, in four read-only passes over the Java shell, the phone's
Python entry, the phone pages and `docs/google-play.md`: (1) stability, freezes and the reviewer's path; (2)
permissions, sensitive APIs and app security; (3) user data, prominent disclosure and the Data safety form; (4)
payments, the store listing, impersonation, financial services and intellectual property. The Python side was run
offline with every bridge failing (199 pages, 98 kinds, no 5xx, no traceback); Java was compiled against Android 16.
Google's own judgement is inferred, never verified: no Play Console data was available.

## Findings

| ID | Severity | Observation and expected behavior | Evidence | Follow-up |
| --- | --- | --- | --- | --- |
| G1 | high | The SMS disclosure, the declaration ("Where it goes: Nowhere") and both listings said the messages never leave the phone, but a paired PC receives them in the journal (`sms_imports.read` carries the text). Three passes found it; a re-review of the declaration could call the disclosure false | `sync/journal/areas/sms.py`; `partials/sms_permission_text.html` | fixed: "your own devices, this phone and a PC you pair with it, encrypted" in the app (both languages), the declaration and both listings (owner: reword) |
| G2 | high | Back onto a page that answered a form (a new profile's recovery key, a wrong password) fails with ERR_CACHE_MISS; the app showed "starting again" and the bar spun for ever, the server being fine | `MainActivity.onReceivedError`; `profile_screens.py` | BT-11AH, fixed: Home, and Back's history cleared |
| G3 | high | The dataSync foreground service ran for hours while the ledger was lent, and in "needs repair" with nothing to move; its notification needed a permission asked only for reminders. The declaration said "a few minutes" | `lightning_android.background_note`; `SyncService.java` | IT-11AG, fixed: 10 minutes after leaving (an arrived hand-back 30), none in repair, notifications asked when lending or pairing; declaration updated (owner: cap) |
| G4 | medium | Data safety said crash logs are not collected, while the app offers to email a stack trace whose messages may hold the person's values | `CrashLog.java` | fixed: the log keeps error kinds and frames only; the Console answer declares crash logs, optional |
| G5 | medium | Any app could hand Lightning a text that, read as a CIB message with a known card ending, saved itself without review | `sms_imports.read_source`, `_save_sure` | fixed: shared messages always wait for review |
| G6 | medium | Refused twice, Android stops asking for SMS and "Allow reading SMS" did nothing; reviewers of the declaration try refusing | `SmsBridge.request` | BT-11AI, fixed: Lightning's App info opens, with what to tap |
| G7 | medium | Chrome calls the WebView callbacks from its own code, where the safety net cannot catch; file saving copied on the screen's thread; speech and two set-up calls in `onCreate`/`onStop` were unguarded | `MainActivity.java`, `FileBridge.java`, `ExpenseSpeech.java` | BT-11AH, fixed |
| G8 | medium | "Hide in recent apps" on by default used FLAG_SECURE before Android 13: every screenshot and recording black, the pre-launch report's and the owner's SMS video included | `RecentsBridge.java` | fixed: on by default from Android 13 only (owner) |
| G9 | low | A paid theme being tried opened the unlock-code panel in the Play build, and its errors named "your account page" (anti-steering); every unpriced theme repeated "Google Play is not answering"; the bundle carried the Windows self-updater; the Arabic title was 32 characters (limit 30); Console notes wrong on the privacy link's place and on purchase answers marked required | `theme-runtime.js`, `entitlements.py`, `phone/settings/index.html`, `build.gradle.kts`, `docs/google-play.md` | fixed |
| G10 | low | Store screenshots show bank logos (CIB, Vodafone Cash) and about 80 brand logos ship with no "not affiliated" notice; prices are fetched for held tickers when a profile opens, while the Data safety note says only on update | `tools/play_listing.py`; `live_prices.py` | owner, 2026-12-11: no change |

Checked and compliant (one line each in the passes' notes): permissions match `packaging/android-permissions.txt`;
READ_SMS only after the disclosure, people's numbers filtered in the query; microphone on a tap, recognition on the
device; no exported component but the share target and the tile; PendingIntents explicit and immutable; WebView with
no file access, no JavaScript bridge, other origins refused; cleartext only to 127.0.0.1; backups off; no ads,
analytics or crash SDK; no downloaded code; Play Billing the only way to buy in the Play build, no website price or
link; every newer API behind its version check; no network call on page load; the financial-features answer accurate.

## Follow-ups

IT-11AG, BT-11AH and BT-11AI are done in the pull request that adds this report. The other findings are lines in
`issues/INBOX.md` (2026-12-11, r64).
