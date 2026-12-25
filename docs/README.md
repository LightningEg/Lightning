# Lightning documentation

Two folders, two readers. **People** read `docs/`: short pages, the big picture. **AI sessions** read `ai/`: depth and
detail. Everything is sorted by the same nine pillars, so a thing is found in the same place whoever looks.

## For people

| Read | To learn |
|---|---|
| [Where Lightning stands](STATUS.md) | Where to see what is open: launch, after launch, someday, and the launch checklist |
| [The app](product.md) | A short page to share: what Lightning is, what it does and what it does not |
| [How it is built](how-it-is-built.md) | A short architecture page to share: the parts, the main ideas and security |
| [Journeys](journeys.md) | A real month, step by step |
| [Change the app theme](themes.md) | Choose, try and unlock a theme |
| [Google Play](google-play.md) | What the owner puts in the Play Console, answer by answer |
| [Release notes](../RELEASES.md) | What changed in each version, in plain words |
| [Competition, honestly](../ai/COMPETITION.md) | Where Lightning wins and where it does not yet |

## The nine pillars

Every plan item, report and page belongs to one. Each page links to its open work on GitHub.

| Pillar | Is about |
|---|---|
| [Capture](pillars/capture.md) | Adding, importing, bank SMS, rules, search |
| [Plan](pillars/plan.md) | Budget, bills, reserves, forecast, safe to spend |
| [Understand](pillars/understand.md) | Overview, spending, reports, net worth |
| [Own](pillars/own.md) | Accounts, investments, gold, foreign currency, loans, prices |
| [Protect](pillars/protect.md) | Backup, restore, encryption, privacy |
| [Everywhere](pillars/everywhere.md) | Phone, PC, sync, Android |
| [Feel](pillars/feel.md) | Arabic, themes, layout, words, the store |
| [Build](pillars/build.md) | Tools, tests, documentation, contributors |
| [Reach](pillars/reach.md) | The website, search, downloads, community |

## Where each kind of thing lives

One fact lives in one file; the rest link to it.

| Kind | Home |
|---|---|
| The plan: bugs, polish, features, owner tasks | [GitHub issues](https://github.com/LightningEg/Lightning/issues); each item's design file is in [issues/](../issues/INDEX.md) (codes like `BV-3C`) |
| Dated audits and reviews | [Reports](../issues/REPORTS.md), filed beside their items in `issues/` |
| What users told us, sanitized | [feedback/](../feedback/README.md) |
| The brand rules | [guideline/](../guideline/README.md) |
| Formats for new documents | [templates/](../templates/README.md) |
| Repeatable procedures | [skills/](../skills/README.md) |
| Who is doing what now | The open pull requests (`python tools/board.py`); messages and next steps in [NOW.md](../NOW.md) |
| How to help | [CONTRIBUTING.md](../CONTRIBUTING.md) |

## For AI sessions

Start at [ai/INDEX.md](../ai/INDEX.md). It lists what each file holds and how to read only the section you need.

## Rules that keep it small

- A person's page is one screen or two. If it needs more, the detail moves to `ai/` and the page links to it.
- Public documentation holds sample data only. Raw user submissions, private attachments and credentials stay out.
- Reports describe a reviewed snapshot, issues describe what remains, Architecture describes what is built.
- The website has its own map: [Lightning_website docs](https://github.com/LightningEg/Lightning_website/blob/main/docs/README.md).
