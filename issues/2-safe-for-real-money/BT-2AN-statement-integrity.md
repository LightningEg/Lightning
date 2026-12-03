---
title: Reconcile broker import rows, incomplete fees and statement coverage
type: bug
look: technical
severity: high
pillar: protect
size: L
model: opus
status: new
created: 2026-12-03
by: Codex
skills: number-audit
app_version: 2.3.3
commit: 60d0ce7f
repo: app
---

Make fee legs retryable. Scope deduplication to the broker and external event, preserve unmatched withholding, and distinguish omitted sections from explicit zero positions. Reconcile both sides, including native cash.

See the [reproductions and expected values](r44-investment-workflows/report.md).
