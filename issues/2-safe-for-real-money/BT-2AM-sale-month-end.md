---
title: Complete and refresh month-end investment checkpoints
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

Process the unsold holdings on the sale date and prevent double counting. Rebuild affected accrued-certificate checkpoints when terms or effective rates change. Reconcile by owner and account before and after backdated sales, voids and replay.

See the [reproductions and expected values](r44-investment-workflows/report.md).
