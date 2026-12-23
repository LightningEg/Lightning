---
title: Egyptian Arabic voice entry on phones that do not have it offline
type: feature
pillar: capture
size: M
model: opus
status: new
created: 2026-12-23
by: Claude
github: 948
---

## Report
Owner, 2026-12-23: "I also want to add Arabic and Egyptian Arabic", through Google and not only the offline microphone, in
**the update after the one Google is reviewing**. His pick: **offline whenever the phone has the language; online only where it
does not**, after a one-time yes from the person. English and Arabic phrases are already understood (`tests/voice_corpus.js`);
what is missing on many phones is the offline Arabic pack.

## Fix
Held until Google has approved the current version: nothing below may be in that build.

- `ExpenseSpeech`: when `checkLanguage` answers "not here" (download, downloading, language) and the person has said yes, use
  `SpeechRecognizer.createSpeechRecognizer` for that language, with the same pause, names and stop rules. `tests/test_android_shell.py`
  says today that this call is never made: change that assertion with the feature, to "only after the yes".
- The yes: a short question the first time only, saying that the recording goes to the phone's speech service (usually Google) to
  be turned into words. "Download Arabic" stays the other choice. It can be taken back in Settings. Show the owner a mockup first.
- Check a `<queries>` entry for the speech service in the manifest, and that no internet gives a plain message.

## What must be declared before it is submitted
- **Play data safety** (`docs/google-play.md`): audio (voice recordings) is "Not collected" today. Google's rule is that data sent off
  the phone by code the app calls belongs in the form, even when it is processed and not kept. Read the current form's wording then.
- **Privacy notice** (website, both languages) and any store line that says voice never leaves the phone.
- `RECORD_AUDIO` in `docs/google-play.md`: say when the recording leaves the phone.

**Done when:** a phone without offline Arabic fills the sheet from "دفعت مية وخمسين جنيه بنزين امبارح" after one yes; a phone with
it, or a person who said no, sends nothing; and the three declarations above say so.
