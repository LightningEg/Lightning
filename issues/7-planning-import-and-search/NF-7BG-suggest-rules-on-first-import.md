---
title: Suggest a category and rule on a first statement import
type: feature
pillar: capture
size: L
model: opus
status: ready
created: 2026-11-29
by: Codex
github: 809
---

## Report

The owner picked Overview §6 gap 3 on 2026-11-29. FB1 describes the effort of reviewing a 377-row file. In a fresh dummy profile on ed7ac73a, a 320-row bank statement with 20 distinct counterparty names had zero ready rows and zero posted rows.

## Fix

1. Suggest categories offline using the person's rules and filing history first, then English and Arabic Egyptian merchant names, then keywords. Show the reason. Test every dictionary entry, close spellings, ambiguous names, person-to-person transfers and one-time codes.
2. Group suggestions by category in import review. Allow group acceptance and individual changes or rejection. Offer to save a rule using the existing scope choice and undo. Preserve separate decisions for distinct row contexts. Undecided rows stay in review.
3. Measure category decisions on the same dummy statement, extend Mohab's year, check Arabic and A16, compare financial figures before and after, and update the Overview and Glossary.

Read: ai/PROJECT_OVERVIEW.md §§6–7, ai/ARCHITECTURE.md (CSV import and default categories), feedback/2026-11-05-csv-import-and-phone-update.md, lightning/rules/, tests/test_rule_from_corrections.py and tests/test_rules.py.

## 7BG1 Suggest categories with reasons · M
Done when the dictionary, history precedence and ambiguous inputs have passing tests.

## 7BG2 Confirm suggestions in import review · L
Done when group and individual choices, optional scoped rule creation and undo pass through the screens.

## 7BG3 Verify the first statement · M
Done when Mohab, the dummy statement, financial checks and both review languages pass.
