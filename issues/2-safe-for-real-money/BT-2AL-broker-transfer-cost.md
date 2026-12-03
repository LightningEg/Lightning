---
title: Preserve historical native and base lot costs on broker transfers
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

Carry the actual source lots into the receiving account, preserving their dates. Cover FIFO, average, changed FX, full and partial moves and custody. Assess historical repair from original ledger data; total basis must be conserved.

See the [reproductions and expected values](r44-investment-workflows/report.md).
