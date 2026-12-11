# Google Play rejected version 1344: the crash and the SMS declaration

Date: 2026-12-11 · Author/reviewer: Claude, on the owner's request
Repository: app · Reviewed commit: 8c9cc0d7 (Release 2.4.0, version code 1344)
Code: r63 · Pillar: reach · Status: owner chose one resubmission; BT-11AE and IV-11AF filed

Google Play's review of version code 1344 (2026-12-11) rejected the update on two counts, both in one email: **Broken
Functionality** ("Crashes for users: the app opens, but it keeps crashing", area *In-app experience*, with a screenshot
we do not have) and **Unable to verify core functionality** for the SMS Permissions Declaration ("The video you
submitted does not demonstrate the functionality necessary", use case *SMS-based money management*). The version
already on Play stays available.

## Scope and method

The Android shell (`android/app/src/main`), the phone's Python entry (`lightning_android.py`) and the Play
declaration text (`docs/google-play.md`), read against Google's SMS and Call Log policy, the User Data policy's
prominent-disclosure rules and the Broken Functionality policy. The Python side was run with the phone app built as
on the phone (`phone=True`), Play billing and the SMS bridge made to throw on every call: a profile, Mohab's year and
400 phone pages including Settings and From SMS. No device, emulator or Play Console data was available: no stack
trace exists for the crash.

## Findings

| ID | Severity | Observation and expected behavior | Evidence | Follow-up |
| --- | --- | --- | --- | --- |
| C1 | high | `MainActivity` has no `onRenderProcessGone`: when Android stops the WebView's renderer (low memory with a full sample year, or a renderer crash) the whole app closes. Only the debug probe handled it | `MainActivity.java` WebViewClient; `ProbeActivity.java:200` | BT-11AE |
| C2 | high | `onStop` starts `SyncService` from a thread while `onStart` calls `stopService` at once: if the stop wins before `startForeground`, Android closes the app. `startForeground` was unguarded (Android 15's data-sync limit throws). Google's own foreground-service demo steps (pair, Home, back) walk this path | `MainActivity.java` onStart/onStop; `SyncService.java` onStartCommand | BT-11AE |
| C3 | medium | `new WebView` and `setWebContentsDebuggingEnabled` unguarded: while Android System WebView updates, the app closes at every start | `MainActivity.java` onCreate, show | BT-11AE |
| C4 | medium | A resize, font-size or language change rebuilt the window and called `start()` again with no lock: two servers, and a window refused for want of the launch link | manifest `configChanges`; `lightning_android.start` | BT-11AE |
| C5 | medium | No crash trace anywhere: no handler, no crash SDK, CI never runs the app (build and static checks only) | `.github/workflows/android-app.yml` | BT-11AE |
| C6 | low | Two request codes were 4: a folder chosen for outside copies went to the file field's callback | `MainActivity.REQUEST_FILES`, `BackupFolderBridge.REQUEST_FOLDER` | BT-11AE |
| S1 | high | Our declaration names an alternative: "Paste and Share are kept as the way in without the permission"; the exception holds only where "there's currently no alternative method" | `docs/google-play.md` › SMS | IV-11AF |
| S2 | high | The video must show the feature working: the disclosure, Allow, Android's question, a real bank SMS in the inbox becoming a transaction, and a refusal. A reviewer's phone has no bank SMS, so the video is the only proof | Google's prominent-disclosure guidance | IV-11AF (owner records) |
| S3 | medium | The listing does not lead with it: the short description never says SMS; in the full description it is the second section | `docs/google-play.md` › Store listing | IV-11AF |
| S4 | medium | In the app it is three taps deep (Transactions › Import › From SMS) and the phone Home offers "Paste a bank SMS instead" | `sections.py`, `phone/home.html` | IV-11AF |

## Owner decisions (2026-12-11)

- **One resubmission:** fix the crash and the SMS declaration, video and listing, then resubmit both together.
- **Start the crash fix now** (BT-11AE).
- **Crashes, asked the same day:** an error on the screen's thread goes back to Home, twice a minute at most; the
  Play bundle runs on emulators before each Play upload (BT-11AE step 11AE3).
- **The video** is recorded on the owner's phone with real CIB and NBE messages, in a new profile so no other money is on screen; amounts and card
  digits are blurred before upload.

## Validation and limits

Source reading and Python runs only; C1 to C3 rest on Android's documented behaviour, not a reproduction. The
Console's Android vitals and pre-launch report for 1344 hold the real stack trace and should confirm or replace them
before resubmitting. Google's policy pages were read through search snippets (support.google.com is not reachable from
the AI's network); quote the Console's own wording to Google.

## Dated follow-ups

**2026-12-11, the crash found.** The owner's phone: 2.4.0 closes at once ("Something went wrong with Lightning",
the same screen as Play's evidence). The emulator run of the Play bundle (`android-app.yml` › smoke, run 48775075066)
reproduced it on Android 16 and passed on Android 14: `FATAL EXCEPTION: main ... Unable to start activity
MainActivity: NullPointerException ... DecorView.getWindowInsetsController()`. BV-11Q (2.4.0) coloured the status bar
in `onCreate` before `setContentView`; Android 16's `Window.getInsetsController()` dereferences the not-yet-made decor.
C0 (high, the cause): fixed in BT-11AE (the bars are coloured after `setContentView`, the decor is made first, and a
styling failure never closes the app; `tests/test_android_shell.py::test_the_bars_are_coloured_only_once_the_window_has_its_view`).
C1 to C6 stay fixed as defences.

