---
name: perf-check
description: Measure how long each Lightning page takes and how many database queries it asks, find the repeated or wasteful ones, and fix them without changing any output. Use when pages feel slow, after adding a screen or report, before a release, or when asked to make the app more efficient.
---

# Performance check

Tool-neutral. Lightning ships as a Windows app (WebView2) over local SQLite, encrypted. Mohab's acceptance test sets the bar: pages must feel instant on an ordinary PC,
long periods stay summarised (months, not 365 days), pages stay light. A page is fine under about 150 ms warm and about 400 queries; below that, do not optimise.

## Token rules

Measure first, change the one worst thing, measure again. Never read a service file to "look for slow code": the measurement names the query and the page, then grep for that SQL text.

## Steps

1. **Measure.** `python tools/perf_check.py` builds a temporary profile (the sample household: ten months, about 300 rows; `--demo` for the small one), asks each main page twice (cold, then warm)
   and prints warm milliseconds, query count and the most repeated query. It exits 1 when a page is over `--slow` ms (default 150) or `--queries` (default 400). Nothing real is touched.
2. **Scale it.** The sample is smaller than a real year. For a bigger case, load the sample then add rows in a loop with `container.transactions.record_outflow(...)` before measuring, or look at
   `tests/test_reporting_performance.py` (a 319-transfer fixture). Long periods must still render months, not days.
3. **Pick the worst offender** by queries first (queries scale with data; milliseconds on a fast disk hide them). A query repeated N times with different parameters is a loop to batch; the same text with the same
   parameters is a missing memo.
4. **Fix with the existing tools, smallest first:**
   - **Per-request memo:** decorate a pure read with `@request_cached` from `lightning/core/memo.py`. It is kept until any database write, a new day or locking the profile, across requests too (a tab opened again on a phone); it is off inside a transaction and outside a request.
     Arguments must be hashable. Add `deep=True` if callers might edit the returned object. Settings are already memoised through `raw_setting` in `lightning/database/settings.py`: read settings through it, not with a raw `SELECT`.
   - **Batch the lookup:** replace "one query per row" with one `WHERE id IN (...)` or one join, as `tests/test_reporting_performance.py` shows for asset metadata.
   - **Pure function cache:** `functools.lru_cache` for pure, hashable-in/immutable-out functions (see `parse_month` in `lightning/core/dates.py`).
   - **Index** only if a single query is slow by itself (check with `EXPLAIN QUERY PLAN`), and only through a numbered migration.
   Never keep figures between requests any other way, never cache a read of something outside the database (a file, the network, the hour), and never cache a figure that a write in the same request can change without the memo being cleared.
5. **Prove nothing changed.** The page's text must be identical before and after: fetch it before, change, fetch after, compare (strip session tokens). Add a test that counts queries (copy the pattern in
   `tests/test_reporting_performance.py::test_main_tabs_read_each_figure_once_and_show_the_same_pages_as_without_the_cache`). Run the suite and Mohab.
6. **Record:** one Release-note and Detail trailer with the before and after numbers (queries and milliseconds), one branch per fix, merge.

## Known hotspots (measured 2026-12-22 on the sample year; `python tools/perf_check.py`)

| Page | Warm ms | Queries | Cause | Item |
| --- | --- | --- | --- | --- |
| `/` | 90 | 308 | 25x the planning payments read (360 ms with ten more years, 8,494 rows) | none |
| `/plan/reserves` | 61 | 145 | 25x the planning payments read | none |
| `/todo` (was `/needs-you`) | 62 | 203 | 25x the planning payments read (255 ms with ten more years) | none |

With four years of records (2,570 entries, processor ms before and after IT-1AA): Reserves 174 to 119 (sample year), Spending 154 to 91, all time 350 to 240, Money 176 to 143, Home 154 to 117, PC Overview 175 to 159. A `deep=True` cache on `ReportingService._spending` saved nothing: the copy costs what the read did.

On the phone (`--phone`) Home is 213 queries, Money 302, Investments 185, Activity 210. These are measurements, not ideas: re-measure before acting. On ten years (7,795 entries, 2026-12-23) the slowest are `/birdview/expenses?period=all` 414 ms and 109 queries (was 2,423 and 500: months are read together), `/` 389 ms and the phone's Money 327 ms.

## Report

**Where findings go.** Read `issues/README.md` once. Fix a small finding now (branch, test, release-note trailer) and file **no** item. Anything bigger is one line in `issues/INBOX.md`; wrong money, lost data, or work that starts now gets one item in
the big picture it belongs to, `issues/<n>-<name>/<TAG>-<code>-<what>.md` (code from `python tools/issues.py next <n>`; this skill's name in `skills`, your model in `by`, `app_version`
from `pyproject.toml`, `commit` from `git rev-parse --short HEAD`), then run `python tools/issues.py`. Finishing an item means deleting its file in the same commit and adding its code to the milestone's `done:`. Never leave a finding only in chat.

A table of page, warm ms, queries before and after, and the single change that did it. Say what you did not touch and why (under the limits).
