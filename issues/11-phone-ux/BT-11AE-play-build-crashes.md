---
title: The Play build closes by itself (Play rejected version 1344, Broken Functionality)
type: bug
look: technical
severity: high
pillar: everywhere
size: M
model: opus
status: building
created: 2026-12-11
by: Claude
---

# The Play build closes by itself

## Report

Google Play rejected version code 1344 (2.4.0): "The app opens, but it keeps crashing". **The cause (found
2026-12-11):** on Android 16 the status bar was coloured before the window had a view, so the app closed at every
start (r63 follow-up, C0; reproduced by the emulator run). The other suspects, C1 to C6 of
[r63](r63-play-rejection-1344/report.md), are fixed as defences.

## Fix

- **11AE1 (this pull request).** The renderer stopping rebuilds the page (three times a minute at most);
  no WebView shows a plain line; `SyncService` stops by a command after its own start and survives a refused
  `startForeground`; one server however many windows start; the launch link outlives a window that never opened it;
  the window keeps itself on resize, font and language changes; a minute for a slow first start; distinct request
  codes; a crash log the next start offers to send. Tests: `tests/test_android_shell.py`,
  `tests/test_android_probe.py`.
- **11AE3 (this pull request; owner, 2026-12-11).** A safety net: an error on the screen's thread, or on one of
  Lightning's own background threads, is logged and the window goes back to Home, twice a minute at most (else Android
  closes the app as before; never while Android builds a component, never out of memory). Every phone page is opened in
  Python with the phone's bridges refusing (`tests/test_phone_every_page.py`, about 98 kinds of page). Before each Play
  upload, the Play bundle runs on Android 14 and 16 emulators (`android-app.yml` › smoke, `packaging/phone_smoke.py`):
  the matched builds always, by hand with *smoke* ticked.
- **11AE2 (owner, before resubmitting).** Play Console › Android vitals › Crashes for 1344 and the pre-launch report:
  if the trace is something else, it is fixed here first. Then the new build on internal testing, where the
  pre-launch report runs Google's robot on real phones; no crash there before production.

**Done when:** the emulator run and the pre-launch report of the new build show no crash, and Play accepts it.
