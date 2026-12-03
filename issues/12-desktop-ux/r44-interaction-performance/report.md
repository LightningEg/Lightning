# Interaction performance on phone and PC

Date: 2026-12-03 · Author/reviewer: Codex
Repository: app · Reviewed commit: e07f83af
Code: r44

## Scope and method

Headless Chromium ran the real local profile server on Linux in a 1366 × 800 PC window and a 390 × 800 touch-enabled phone layout. Each revision started with a fresh copy of the same encrypted sample household. The fixture adds 720 transactions dated across four calendar years, several years of market quotes and a 200-row bank statement across ten payees. Financial data is synthetic. Times below are individual paired observations in milliseconds. Unlock includes password processing and opening Overview. First editable includes clicking “See every row”, expanding the first group, focusing a row field and waiting for a frame.

| Interaction | PC main → PR | Phone main → PR |
| --- | ---: | ---: |
| Open the first editable statement row | 1,730 → 771 | 1,443 → 746 |
| Choose a category on row 101 and paint the change | 102 → 62 | 163 → 136 |
| Open Investments and paint | 680 → 325 | 615 → 283 |
| Open Overview and paint | 689 → 376 | 351 → 284 |
| Unlock the encrypted profile | 3,457 → 2,757 | 2,225 → 1,666 |

## Results for the ten checks

1. **Open a statement.** Rendering up to 60 rows initially brings the first editable row up sooner. “Show more rows” appends the next names. The posting test confirms all 400 rows of a larger import are still processed, including untouched rows on later pages.
2. **Edit midway through review.** Loaded row 101, selected a category with PC arrow keys and Enter or a phone tap, then checked the selected ID, active field and scroll offset. Both layouts retained focus and moved zero pixels. Changing category leaves the statement amount and group sum intact.
3. **Scroll the review and register.** Sampled 45 successive animation frames while scrolling 18 pixels each frame. Phone register's largest interval was 17 ms on both versions. PC register ranged from 67 to 100 ms across the two revisions and still hitched. Picker click, resize and scroll handling now follows the active field instead of dispatching to every initialized picker.
4. **Search and clear.** Typed “Benchmark market” rapidly in the all-time register, waited for the filtered URL and cleared it. PC submits after a pause and phone submits on Enter. Observed totals from first key to results were 1,012 → 1,049 ms on PC and 428 → 456 ms on phone. These observations do not establish a speedup.
5. **Enter a transaction.** With the phone viewport reduced to 450 pixels to simulate a keyboard, typed 12.34, checked the focused amount stayed visible and scrolled the Save control into view. Repeated on PC.
6. **Save and repeat the input.** Two immediate submissions originally sent two transaction POSTs on each layout. Both now send one and show the saved payee. The submit control provided immediate feedback. The budget limit returned HTTP 204. That response now has an empty body, eliminating a reproducible HTTP protocol error after a successful write. A manual unit price returned the saved-price confirmation and the refreshed figure on both layouts.
7. **Navigate and go back.** Opened register, Budget, Investments and Overview. After leaving a filtered register at scroll position 810, Back restored its URL and position 810 on both layouts. Phone navigation tests also exercise links, tab switching and per-tab history.
8. **Use long pickers.** Exercised account and payee fields with 500 additional choices and checked the selected values. The category picker used the profile's real category tree. Payee search now deduplicates in a single pass, preserving suggestion order and distinct IDs for same-named choices.
9. **Work during backup and sync.** While an encrypted backup POST was outstanding, entered text, scrolled and saved a limit. Both layouts kept the text and completed the save. A separate test on a real encrypted home/replica pair issues sync and a second entry save concurrently, synchronizes again and verifies the exact ending balance on both layouts. PC registration of animation frames showed occasional stalls during backup.
10. **Unlock and resume with history.** Both layouts opened the multi-year fixture and answered the visibility-resume health check with HTTP 200. Unlock uses one verified database connection for schema inspection and journal detection. Repeated historical valuations reuse a request-local price history and use an indexed date lookup during writes.

## Validation and limits

The timings describe this machine and sample. The physical Android keyboard, native Android background eviction and Windows WebView2 frame pacing need device measurements. The local sync pair exercises persisted edits and ordering without a real wide-area connection. The cloud carrier's network latency is outside these timings.

## Register follow-up, 2026-12-03

Eight paired Chromium runs per layout compared the previous PR head (5bad6c33) to the follow-up. Each version used a fresh copy of the encrypted fixture described above. The comparison alternated order and brought each page to the foreground. Search measures the first keystroke through two animation frames after visible matching results, including typing, PC debounce and phone Enter. Immediately after search, a synthesized wheel or touch gesture scrolled the result list while the browser sampled animation frames.

| Measurement | PC before → after | Phone before → after |
| --- | ---: | ---: |
| Median search time | 1,044 → 798 ms | 567 → 510 ms |
| Median of each scroll's longest frame interval | 67 → 17 ms | 17 → 17 ms |
| Longest frame interval across all eight scrolls | 133 → 17 ms | 17 → 33 ms |
| Total frame intervals over 25 ms | 24 → 0 | 0 → 3 |

Search now builds full display rows only for the visible matches. Counts, money totals and bulk selection still cover the matching period. The all-accounts phone screen also skips building the desktop entry pickers. On PC the page-jump button observes its position boundary and the document size. Tracing isolated another cost when scrolling immediately after a search: the outgoing register's full-page transition was still animating. Same-register filtering and paging now skip that transition. The earlier isolated 500 ms stall did not recur on either revision in this comparison. Physical Android and Windows WebView2 timings remain unmeasured.
