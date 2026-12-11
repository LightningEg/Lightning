---
title: Google could not verify SMS reading as Lightning's core feature (Play rejected 1344)
type: polish
look: visual
pillar: capture
size: M
model: opus
status: building
created: 2026-12-11
by: Claude
---

# SMS reading must read as the core feature, to Google and in the app

## Report

Google rejected the SMS Permissions Declaration of 1344: "The video you submitted does not demonstrate the
functionality". Findings S1 to S4 of [r63](r63-play-rejection-1344/report.md): our text names an alternative, the
video did not prove it end to end, the listing and the app do not lead with it.

## Fix

- **11AF1 Declaration (built).** `docs/google-play.md` › SMS: bank SMS reading is the core; paste and Share are a fallback when
  the person refuses, not an alternative. Reviewer instructions give the exact taps.
- **11AF2 Listing (built).** The short description and the first bullet and screenshot say the app reads bank SMS
  (`tools/play_listing.py`), in English and Arabic.
- **11AF3 In the app (built).** Setup's *Make this phone quick* already asks; a profile that skipped setup is offered **Read your
  bank SMS** on its welcome page, and the phone Home's link reads "Read your bank SMS instead"; the disclosure stays the first thing before Android's question.
- **11AF4 Video (owner).** The script in `docs/google-play.md`, on the new build, on the owner's phone with real
  CIB and NBE messages in a new profile (setup shows the SMS step; no other money on screen), amounts and card
  digits blurred; the link checked signed out.

**Done when:** the declaration, listing and in-app offer are merged, the video is uploaded, and Play approves the
declaration with BT-11AE's build.
