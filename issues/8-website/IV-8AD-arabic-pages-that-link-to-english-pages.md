---
title: A guideline rule for an Arabic page that links to an English page - the label says so and it opens in a new tab
type: polish
pillar: reach
size: S
model: opus
status: parked
created: 2026-11-11
by: Claude
skills: none
repo: website
post: no
---

## Report

Owner decision 2026-11-11 (OW-8D): make the For Geeks footer's convention a guideline rule. Today the Arabic footer's For Geeks link is labelled «(بالإنجليزي)» and opens a new tab, but no rule says so. The website's stats-in-CI idea was not chosen: a job that clones the app would turn unrelated site PRs red after any app merge, so `python tools/geeks_stats.py ../Lightning --check` stays a manual check.

## Fix

Add the rule to the website's own guideline (`guideline/website.html` and `website-ar.html` in the website repository, the next free place in its Arabic rules), then make every Arabic page that links to an English-only page follow it.

## Done when

The rule is in the website's guideline and every such link follows it.
