# The app's brand and design guideline

This folder is the design authority for **the app**, on a PC and on a phone. The website has its own guideline in
[its own repository](https://github.com/LightningEg/Lightning_website/tree/main/guideline) (Parts B and D). The two were
one until 2026-12-23; since then each changes on its own and nothing is copied between them (owner).

Open the HTML documents in a browser; the document title carries the current version.

| Surface / concern | English authority | Arabic companion |
| --- | --- | --- |
| A · PC app | [app.html](app.html) | [app-ar.html](app-ar.html) |
| C · Phone app | [phone.html](phone.html) | [phone-ar.html](phone-ar.html) |
| Writing and tone | [Brand voice](brand-voice.md) | Arabic rules included |
| Theme parts and delivery | [Themes](themes.md) | Shared technical contract |

Part C overrides Part A on a phone. The English documents govern, except for Arabic type, numbers and direction, where
the Arabic copy's A06.2 does. Do not invent a separate layout or style system for Arabic screens.

## Assets and templates

- [Reference logos and banners](../assets/logos/README.md) preserve source assets;
  they do not replace runtime assets automatically.
- [Theme creator kit](https://github.com/LightningEg/Lightning/tree/main/theme-kit)
  contains the brief, AI prompt, manifest template, preview and acceptance roster.
- [Template catalogue](../templates/README.md) covers reports and feedback.

## Changing it

1. The owner approves the change first (AGENTS.md section 4: a mockup before any visual change).
2. Edit the English document and its Arabic companion, add a row to *Versions* in `app.html` and `app-ar.html`, and put
   the new version in the title, the side note and the version line of all four documents, the date in the last two.
3. A16's list is repeated in `AGENTS.md`; `python -m pytest tests/test_docs_structure.py -q` fails if they differ.
4. The CSS that follows from the change ships in the same pull request.

`python tools/guideline.py` lists the sections and `python tools/guideline.py A12` prints one: never open a file whole.
