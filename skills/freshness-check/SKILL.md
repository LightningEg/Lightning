---
name: freshness-check
description: Check in one go everything that goes out of date in the app and the website: screenshots, downloads, prices and exchange rates, icons, yearly rules, links, services and expiries. Use monthly, before a release, after one, or when asked "what is out of date?".
---

# Freshness check

Tool-neutral. This is the one list of things in Lightning that go out of date on their own, because time passes, the app moves on or an outside service changes. **The check reports; it fixes nothing.**

## Run

With `Lightning` and `Lightning_website` checked out side by side, both on a fresh `main` (full history):

    python tools/freshness_check.py

`--offline` skips GitHub and the web. `--other-repos` also opens links to other GitHub repositories (the download files); use it on your own PC, not in an AI session.

**NOT CHECKED is not OK and not broken.** Say which items were not checked and why. Cloud sessions reach only a few hosts, so price sources and many links land there; run again on a home PC to cover them.

## Checked by the tool

| Id | What goes stale | When stale |
|---|---|---|
| `site-release` | The version the website offers for download | skill `website-sync`; `app-release.json`, then `tools/app_release.py sync --write` |
| `site-release-pages` | Pages and "What's new" behind `app-release.json` / `release-notes.json` | same |
| `site-screens` | App screenshots and the figures quoted beside them | skill `site-recapture` |
| `site-screen-files` | A page pointing at a missing or wrongly sized screenshot | `tools/shots.py apply` |
| `site-samples` | The downloadable sample pack against the app's sample CSVs | rebuild `assets/samples/mohab-2026-full-year.zip` |
| `sample-year` | The sample household's dates falling into the past | ask the owner: move the sample to the new year or keep it |
| `site-geeks` | For Geeks' code counts (drifts with every app commit) | `tools/geeks_stats.py ../Lightning` |
| `salary-rules` | Net salary calculator: social insurance limits each January, tax bands when the law changes | `tools/salary_calc.py` and `js/salary-calc.js` together |
| `comparisons` | The home page comparison scorecard (over 90 days) | re-check `comparisons.json` against `ai/COMPETITION.md` |
| `site-pages` | Internal links, structured data, version archive, titles | skill `website-sync` |
| `copyright-year` | The © year in footers | `tools/footer.py` |
| `external-links` | Discord, Play, GitHub, Substack and other outside links | fix or remove the gone ones |
| `price-sources` | TradingView, Yahoo, Mubasher and Banque Misr feeds failing in the collector | fix the source in `lightning/market/sources/` |
| `price-publishing` | Shared exchange rates (the only pack published) not reaching the data repository | owner: `MARKET_PUBLISH`, the token |
| `price-links` | The price, rate and update addresses in the code | fix the address; try the collector with `python -m tools.market collect --root <scratch>` |
| `price-address` | The app's price address under the repository's old owner | point `lightning/market/update.py` at the current one |
| `instrument-lists` | Listed stocks, funds and ETFs in the picker (over 90 days) | Price packs workflow, input `catalogue`; EGX list by hand |
| `fund-links` | Fund to Mubasher number links | `python -m tools.market.fund_links` from a home connection, then review each row |
| `icons` | Banks and wallets with no logo, or one marked missing or flagged | `assets/institutions-logos/` and its source list |
| `repo-hygiene` | Old hand-off notes, dead document links, built proposals, merged branches, version drift | skill `stale-check` |
| `schedules` | Scheduled jobs failing or switched off (GitHub stops them after 60 quiet days) | skill `fix-ci` |
| `dependency-updates` | Python, npm and Actions updates waiting over two weeks | skill `dependency-change` |
| `play-target` | Android `targetSdk` against Google Play's yearly deadline (31 August) | raise it with `packaging/phone_build.py` |
| `competitor-notes` | Competitor facts and prices (over 90 days) | re-check `ai/COMPETITION.md` |

## Checked by a person

No script can judge these. Go through them every quarter, and report each as looked at or not.

| What goes stale | Where to look |
|---|---|
| Bank SMS wording and statement layouts (banks change them without notice) | `lightning/sms_imports.py`, import tests, tester feedback |
| New banks, wallets and vendors people use; rebrands | `lightning/accounts/institutions.csv`, the icon source list |
| Egyptian tax, social insurance and zakat rules behind the app and the site | official announcements; `tools/salary_calc.py`, `lightning/zakat.py` |
| Public holidays with a fixed date, if the law changes them | `lightning/planning/schedule.py` |
| Blog and landing page figures and advice written in EGP | `blog-*.html`, the landing pages, English and Arabic |
| Theme screenshots, marketplace previews and coin prices | `marketplace.html`, `assets/app/themes-*` |
| Privacy and terms against what the app, site and Play build really do | `privacy.html`, `terms.html` |
| Google Play listing, screenshots, data safety and permission answers | `docs/google-play.md`, Play Console |
| Hand-written status pages | `docs/STATUS.md`, `docs/pillars/`, `NOW.md` |

## Only the owner can check (expiries)

Ask the owner once a quarter, as a pick-list, only about the ones that could have lapsed:

- the `lightningeg.com` domain renewal;
- GitHub tokens that expire: `LIGHTNING_MARKET_TOKEN`, the website's `GITHUB_ROADMAP_TOKEN`;
- the Google Play service account key and developer account notices;
- the Android upload key, theme-signing and update keys (backed up and still readable);
- the Apps Script receiver behind the site's forms (send a test and look at the sheet);
- the Supabase project (plan limits, not paused), GoatCounter, the Discord invite.

## Report

Stale items first with what each needs, then NOT CHECKED with why, then the by-hand items covered. Fix only what the person asked you to; each fix follows the skill named above. A visual change needs a mockup and the owner's yes first.

**Adding to the list:** a new check is a method in `tools/freshness_check.py`, a row in `CHECKS` and a row in the table above (`tests/test_freshness_check.py` keeps them the same). Anything that needs a person gets a row in the second or third list.
