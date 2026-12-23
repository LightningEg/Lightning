---
name: release-check
description: Get Lightning ready to tag a release and publish it safely: version agreement, clean main, full tests, no secrets or private data, release notes, price files, then the tag. Use before any release, or when asked "are we ready to ship".
---

# Release check

Tool-neutral. Follow the steps in order and stop at the first failure; fix it (own branch, test, release-note trailer) and start that step again.
**Pushing a tag publishes to the public downloads repository and cannot be undone** (releases are never replaced). Do steps 1–7 yourself;
**ask the owner before step 8**, and say what the tag will publish.

Background you may need: `ai/ARCHITECTURE.md` › *Desktop app and encrypted profiles* › *Build and release*, `.github/workflows/desktop-probe.yml`
(PC and phone app), `packaging/ci_scope.py` (what each push, daily, manual and tag run does), `packaging/publish_release.sh` (the publishing step).
CI minutes cost money (Windows counts double): do not start a manual workflow run unless the release needs that evidence now.

## Token rules

Read only the sections named here. Run scripts and print findings, not files. Run the full test suite once, near the end, not after every fix.

## Steps

1. **Fresh main.** `git checkout main && git pull`. Work on a branch `claude/release-<version>` for any fix (AGENTS.md §6).
2. **Stale and private check.** Run `python tools/stale_check.py` (skill `stale-check`) and `python tools/release_check.py`. The second prints the version, the tag it implies
   (`2.0.0` becomes `v2.0.0`) and every problem it finds: versions that disagree in `pyproject.toml`, `lightning/__init__.py` and the README; an unclean tree or
   a branch other than `main`; missing `LICENSE` or `CONTRIBUTING.md`; a version with no release notes, or entries still waiting in `ai/changelog/UNRELEASED.md`; tracked files that look like secrets or private data;
   TODO/FIXME markers in `lightning/`. Fix every finding. On a fix branch the "not on main" finding is expected until you merge.
3. **Tests.**
   - `python -m pytest -q -n auto --dist loadfile` (full suite), then `lint-imports` (architecture contracts).
   - `python -m pytest -q tests/test_mohab_year.py` is part of the suite; read its docstring only. An assertion for a gap that is now fixed is changed with the fix (and the Overview's *Today* column in `ai/PROJECT_OVERVIEW.md` updated).
   - Failures from a missing module (for example `sqlcipher3`) mean the environment cannot run the encrypted-profile tests: list them once, and do not release until a machine that can run them is green (the CI workflow does).
4. **Bug sweep.** Run the `bug-hunt` skill's steps 1–4 (crawl, reconcile figures, forms) and, for money code changed since the last tag, the `number-audit` skill. A wrong figure blocks the release.
5. **Look and language.** Run `guideline-audit` (PC and phone) and, if the release has Arabic, `arabic-check`. Fix anything that fails.
6. **Speed.** `python tools/perf_check.py`. A page over its limit that was not slow in the last release blocks it (skill `perf-check`).
7. **Prepare the release commit** on the fix branch:
   - Version: set the new number in `pyproject.toml` (`version = "2.0.1"`), and `lightning/__init__.py` (`__version__` and `DISPLAY_VERSION`). The README names no version. Run `python tools/release_check.py` again.
   - Release notes: `python tools/release_notes.py cut <version>` (date from the `date` command) writes `ai/changelog/<version>.md` and `RELEASES.md` from the commit trailers. Read the notes once; fix a bad sentence in the version file, then run the tool without arguments to rebuild `RELEASES.md`.
   - Price files: `python -m tools.market release --required` must succeed (a tagged release needs `lightning/market/market.zip`; it is generated, never committed).
   - Commit, push the branch and merge it through a pull request (skill `ship-pr`); never push `main`. Wait for the Linux CI run on that commit to pass (use the GitHub tools to read the run; do not poll in a loop).
8. **Tag (owner approves first).** The tag must be the version, sit on `main`, and match: `python packaging/ci_scope.py --check-release-tag` after `git tag v2.0.1`.
   `git push origin v2.0.1` starts the tag run: tests, the Windows ZIP, the signed APK, and publishing to `elfekimuhammed/Lightning-downloads` after the
   `production-release` environment approval. Required environment secrets (names only, never print values): in `android-signing`, `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`,
   `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`; in `production-release`, `UPDATE_SIGNING_KEY` and `LIGHTNING_DOWNLOADS_TOKEN`. If one is missing the run says so; tell the owner, do not work around it.
9. **After publishing.** Download the release's ZIP and APK into an empty scratchpad folder, check them against `SHA256SUMS`, and run `python tools/release_check.py --artifacts <zip> <apk>`: nothing private, no secret, and exactly the APK permissions in `packaging/android-permissions.txt`. A failure is a private advisory and a new version, never a re-pushed tag. Then update the website repo (skill `website-sync`): Downloads page, Version Archive and checksums, English and Arabic, and the `Current app release` line in its README.

## Never

- Never move, delete or re-push a published tag. A bad release gets a new version.
- Never commit signing keys, tokens, real databases or profile data. The repo is public.
- Never skip a failing test, or mark it as expected, to reach green.

## Report

**Where findings go.** Read `issues/README.md` once. Fix a small finding now (branch, test, release-note trailer) and file **no** item. Anything bigger is one line in `issues/INBOX.md`; wrong money, lost data, or work that starts now gets one item in
the big picture it belongs to, `issues/<n>-<name>/<TAG>-<code>-<what>.md` (code from `python tools/issues.py next <n>`; this skill's name in `skills`, your model in `by`, `app_version`
from `pyproject.toml`, `commit` from `git rev-parse --short HEAD`), then run `python tools/issues.py`. Finishing an item means deleting its file in the same commit and adding its code to the milestone's `done:`. Never leave a finding only in chat.

Version and tag; each step passed or failed; what blocked; the one decision you need from the owner (usually: "tag now?").
