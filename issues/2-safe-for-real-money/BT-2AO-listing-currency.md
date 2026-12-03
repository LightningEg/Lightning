---
title: Keep listing edits consistent with pricing and trade currency
type: bug
look: technical
severity: medium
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

Check quote currency when changing venue or linking a different listing. Preserve original trade history and require an explicit listing choice when a venue edit changes currency.

See the [reproductions and expected values](r44-investment-workflows/report.md).
