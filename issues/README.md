# Issues: the plan and every open item

Everything still to do lives here: bugs, polish, features, under-the-hood work and what only the owner can do. It is grouped
into numbered **big pictures** (folders), each holding the reports that started it and the items that came out of them. The repo is public: no names, emails, real financial data or private links.

**To find what is open, run `python tools/board.py`** (it reads GitHub; [INDEX.md](INDEX.md) says where the links are), then open the one item you
need. `python tools/issues.py` prints the design files in this folder; `--check` verifies they are well formed (a test runs the check).

## Codes

Every item has a code: two letters saying what it is, then an opaque id (a number and letters). **BV-3C** is a visual bug,
with id 3C. The id never changes and does not move with the file: an item that moves to another folder keeps it. A big item is split one step down with a number: **BV-3C1**, **BV-3C2**.

| Tag | What it is | From the front matter |
|---|---|---|
| **BV** | Bug, visual: how a screen looks or reads | `type: bug`, `look: visual` |
| **BT** | Bug, technical: what the app computes, stores or does | `type: bug`, `look: technical` |
| **IV** | Improvement, visual | `type: polish` |
| **IT** | Improvement, technical | `type: tech`, or `type: polish` with `look: technical` |
| **NF** | New feature | `type: feature` |
| **OW** | Owner task | `type: owner` |

The tag comes from the front matter, so the generator writes it; the part after it (`3C`) never changes, names the file and
finds all older history. Write the full code wherever you mention the item: commit messages, release-note trailers, `NOW.md`, pull
requests and GitHub issue titles (`[BV-3C] Charts: two end labels overlap`). `python tools/issues.py tag 3C` prints it.

- A code is never reused. `python tools/issues.py next 3` prints the next free one.
- A moved item keeps its code. Codes are unique across every folder; `python tools/issues.py next <folder number>` prints the next free one for a new item.
- Before finishing, replace incoming links from reports and feedback with a commit-pinned issue snapshot, resolution commit or regression test; keep the code. Sanitized feedback records and audit evidence remain.
- A finished item's file is **deleted in the commit that finishes it**, and its code is added to `done:` in the milestone's
  README. The record is the test, the release note and the commit message (name the code there).

## Where things go

```
issues/
  INDEX.md                                   where the plan lives (GitHub) and what this folder keeps
  REPORTS.md                                 the report catalogue and how to write a report
  12-desktop-ux/                             one big picture
    README.md                                its title, goal, "done when" and finished codes
    r24-desktop-phone-ux/report.md           a report that started it (r<N>, with its evidence/ beside it)
    BT-2AF-asset-value-follows-dated-estimate.md   an item: <TAG>-<code>-<what>
```

An item file is named `<TAG>-<code>-<what>.md` (the tag first, then the id, then a short name: lower case, hyphens); the tag must
agree with the item's front matter. A step inside a big item is a heading in the item's own file: `## 3C1 Move the lower
label down`. A report is a folder `r<N>-<subject>/report.md` inside the big picture whose items it started. A new big
picture is a new numbered folder with a README; the owner picks the order.

A big picture whose items are all finished (and that holds no report) is moved out of this folder: `python tools/archive.py --issues --write` puts it in
[ai/archive/issues](../ai/archive/issues/README.md) with its README (goal and every `done:` code). Its number and codes stay reserved.

Report and feedback formats are in [the template catalogue](../templates/README.md).

## Types

| Type | Use it for |
|---|---|
| `bug` | Something is wrong: a figure, a crash, lost data, a broken layout, Arabic or direction faults |
| `polish` | It works, but could be clearer, shorter or kinder |
| `feature` | Something new to build, often with a design (what used to be a proposal) |
| `tech` | Under the hood: speed, structure, tests, tooling, security; nothing a person sees change |
| `owner` | Needs the owner: a decision, an account, a key, a check on their PC or phone |

**Pillar** is the part of the product an item serves: one fixed list (`PILLARS` in `tools/issues.py`) shared by issues, reports,
feedback, docs and GitHub labels. `capture` (adding, importing, bank SMS, rules, search), `plan` (budget, bills, reserves,
forecast, safe to spend), `understand` (overview, spending, reports, net worth), `own` (accounts, investments, gold, foreign
currency, loans, prices), `protect` (backup, restore, encryption, privacy), `everywhere` (phone, PC, sync, Android, the
desktop app), `feel` (Arabic, themes, layout, words, the store), `build` (tools, tests, docs, contributors) and `reach` (the
website, search, community). Add one only when none fits.

**Size** is the work, and sets the Lightning Coins if the item is posted for contributors: `S` a small self-contained fix (200),
`M` a change across a few files with tests (500), `L` money logic or a feature (800 or more). An `L` item is split into
steps before it is posted. A step is a heading with its size: `## 3C1 Title · M` (`S`, `M`, `L`, or `owner` for what only the
owner can do), then a line or two saying what done looks like; once posted it ends `· #123`. An owner task has no size. An item may carry `coins: 800` (a multiple of 100) to raise its reward above its size's; it never lowers one.

`python tools/issues.py github` is a dry run of what would go on GitHub for contributors: a step, or an item with no steps,
that is `ready`, not an owner task, not marked `post: no` (front matter, for the sensitive or owner-run), and not already
posted; each with a `coins:<n>`, `pillar:*` and `kind:*` label. Nothing is sent until the owner approves the list.

**Severity**, on every bug and only on bugs: `high` (wrong money or lost data), `medium` (wrong on screen, or a task that
cannot be done), `low` (it reads or looks off). INDEX shows it after the kind.

## Status

`new` (found, not looked at) · `ready` (understood; anyone can build it) · `building` (someone has it: an open pull request
that says `Closes #n`, or a `/take` on GitHub) · `blocked` (say what it waits for in `blocked_by`). Finished is never a status: delete the file.

`parked` (kept, not planned: the owner set it aside; its issue is labelled `when:after-launch` or `when:someday`; nobody works on it until the owner sets it back to `ready`).

**The caps (owner, 2026-11-11).** At most 10 items `building` and 20 open (parked ones do not count; the building cap was 3 until 2026-11-11, raised by the owner); `python tools/issues.py --check`
warns above either. A finding is a line in [INBOX.md](INBOX.md), not an item, until work on it starts.

## Front matter (required, between two `---` lines, first in the file)

```
---
title: Short sentence saying what is wrong or wanted
type: bug
look: visual                         # bugs: visual or technical; polish: optional, visual by default
severity: medium                     # bugs only: high, medium or low
pillar: own                          # one of the pillars above
size: M                              # S, M or L; not on an owner task
model: sonnet                        # sonnet or opus (see Model); not on an owner task
status: new
created: 2026-10-19
by: Claude Opus 5.5                  # the AI or "owner"; never a person's name
github: 35                           # optional: its GitHub issue, if people may take it
blocked_by: 3B                       # only when status is blocked
---
```

Bugs found by a skill also keep `skills`, `app_version`, `commit` and `repo` (app, website or both).

## Model

`model` names the smallest model that can finish the work **alone**, from the item's text, without asking: `sonnet` or
`opus` (Claude Sonnet and Opus as the benchmark; any AI picks the line it matches). A step may differ from its item: put
it after the size, `## 3BK1 Guideline: human dates on screens · M · opus`; a step without one takes its item's. INDEX
shows it. Owner tasks have none.

- **sonnet**: the change is named (files, what to write, a done-when that a command proves); copy, CSS, templates,
  translations, tests, a mechanical refactor, a page that follows an existing one.
- **opus**: judgement is part of the work: money logic, data on real profiles (migrations, restore, sync, the journal),
  security and keys, native Windows/Android, design or an audit, a decision between options, a change across both repos,
  or an item not yet split into named steps.

When an `opus` item is split into steps that name their files and their proof, mark the steps that became `sonnet`.

## Body

```
## Report
What was seen or wanted, where (page, file, step), how to reproduce it, what should happen instead. Evidence: numbers,
a command and its output, a screenshot path. A bug's severity is in its front matter; say why here if it is not plain.

## Investigation        (added later; who and with which skill)
What is true, what is not, the cause with file:line, what you ruled out.

## Fix
What will change, the branch, the test that proves it.
```

A `feature` may instead be a full design (as [4A](4-edit-journal-and-devices/NF-4A-edit-journal.md) is). When part of it is
built, move what holds into [Architecture](../ai/ARCHITECTURE.md) and shrink the item to what is left.

## People and GitHub

A small, self-contained item can also be offered as a GitHub *Good first issue* (its template), once the owner approves the list, titled with the code and linking the file,
with `github: n` in the front matter. Never start an item whose GitHub issue has an assignee or the `taken` label: a person
has it. Fixing it closes the issue (`Closes #n`). `tools/stale_check.py` lists `new` bugs older than 30 days, except those
waiting for a person on GitHub.
