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

Google Play rejected version code 1344 (2.4.0): "The app opens, but it keeps crashing". No stack trace; the suspects,
ranked, are C1 to C6 of [r63](r63-play-rejection-1344/report.md).

## Fix

- **11AE1 (this pull request).** The renderer stopping rebuilds the page (three times a minute at most);
  no WebView shows a plain line; `SyncService` stops by a command after its own start and survives a refused
  `startForeground`; one server however many windows start; the launch link outlives a window that never opened it;
  the window keeps itself on resize, font and language changes; a minute for a slow first start; distinct request
  codes; a crash log the next start offers to send. Tests: `tests/test_android_shell.py`,
  `tests/test_android_probe.py`.
- **11AE2 (owner, before resubmitting).** Play Console › Android vitals › Crashes for 1344 and the pre-launch report:
  if the trace is something else, it is fixed here first. Then the new build on internal testing, where the
  pre-launch report runs Google's robot on real phones; no crash there before production.

**Done when:** the pre-launch report of the new build shows no crash, and Play accepts it.
