---
title: Check whether Mubasher has prices for the Beltone Wafra Fund (BWA) and the AZ Gold Fund (AZG), so those funds update
type: tech
pillar: understand
size: M
model: opus
status: new
created: 2026-11-12
by: owner
---

## Report
Owner, 2026-11-12: the online price update could not update the funds Beltone Wafra Fund and AZ Gold Fund. Not solved in the session that heard this (no way to confirm Mubasher's data from there).

2026-11-22 (NF-6A1, #754): `english.mubasher.info/api/1/funds` answers HTTP 401 to the cloud runner. If a home PC gets the same, every held fund's online price stops: check from a home connection with `python -m tools.market.fund_links`.

## Fix
Check whether Mubasher publishes BWA and AZG; if so add them to the price pack with their codes and a test with a saved sample response; if not, say so on the item and name the nearest source. See `NF-6A-price-packs.md` for how packs are built.
