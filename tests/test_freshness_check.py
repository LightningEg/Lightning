"""tools/freshness_check.py: the skill lists every check, and "could not look" is never reported as fine or broken."""
from __future__ import annotations

import re
import urllib.error
from datetime import date
from pathlib import Path

from tools import freshness_check as fresh

ROOT = Path(__file__).resolve().parent.parent


def test_the_skill_lists_exactly_the_tools_checks():
    text = (ROOT / "skills" / "freshness-check" / "SKILL.md").read_text(encoding="utf-8")
    table = text.split("## Checked by the tool")[1].split("## Checked by a person")[0]
    assert re.findall(r"^\| `([a-z-]+)` \|", table, re.M) == [name for name, _ in fresh.CHECKS]


def test_offline_without_a_website_checkout_reports_not_checked(tmp_path):
    results = fresh.run_all(fresh.Checks(tmp_path, offline=True, other_repos=False, today=date(2026, 12, 24)))
    found = {name: status for status, name, _ in results}
    for name in ("site-release", "site-screens", "external-links", "price-sources", "schedules"):
        assert found[name] == fresh.SKIP, name
    assert not [detail for status, _, detail in results if "the check failed" in detail]


def test_a_blocked_link_is_not_called_broken_and_a_missing_one_is(monkeypatch, tmp_path):
    def answer(request, timeout):
        url = request.full_url
        code = 404 if "gone" in url else 403
        raise urllib.error.HTTPError(url, code, "no", {}, None)

    monkeypatch.setattr(fresh.urllib.request, "urlopen", answer)
    checks = fresh.Checks(tmp_path, offline=False, other_repos=False)
    status, detail = checks.probe(["https://example.com/walled"])
    assert status == fresh.SKIP and "could not be checked" in detail
    status, detail = checks.probe(["https://example.com/gone"])
    assert status == fresh.STALE and "gone" in detail


def test_other_repositories_are_left_alone(monkeypatch, tmp_path):
    monkeypatch.setattr(fresh.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    status, _ = fresh.Checks(tmp_path, False, False).probe(["https://github.com/someone/else/releases"])
    assert status == fresh.SKIP


def test_the_play_target_warns_ninety_days_before_the_next_deadline(tmp_path):
    before = fresh.Checks(tmp_path, True, False, today=date(2027, 5, 1)).play_target()
    after = fresh.Checks(tmp_path, True, False, today=date(2027, 7, 1)).play_target()
    assert before[0] == fresh.OK and after[0] == fresh.STALE


def test_publishing_is_judged_on_the_newest_run_that_tried(tmp_path):
    def steps(checkout):
        return {"jobs": [{"steps": [{"name": "Check out the data repository", "conclusion": checkout},
                                    {"name": "Publish", "conclusion": "skipped" if checkout == "skipped" else "success"}]}]}

    def status(*checkouts):
        checks = fresh.Checks(tmp_path, False, False, today=date(2026, 12, 24))
        runs = [{"id": n, "created_at": "2026-12-23T19:00:00Z"} for n in range(len(checkouts))]
        checks.gh = lambda path: {"workflow_runs": runs} if "workflows" in path else steps(checkouts[int(path.split("/")[-2])])
        return checks.price_publishing()[0]

    assert status("skipped", "success") == fresh.OK
    assert status("skipped", "failure", "success") == fresh.STALE
    assert status("skipped") == fresh.STALE


def test_the_skill_names_only_real_tools():
    """test_skills.py skips skills that name website tools, so the two repositories' tools are told apart here."""
    website = {"app_release.py", "shots.py", "geeks_stats.py", "salary_calc.py", "footer.py"}
    text = (ROOT / "skills" / "freshness-check" / "SKILL.md").read_text(encoding="utf-8")
    for tool in set(re.findall(r"\btools/([a-z_]+\.py)\b", text)) - website:
        assert (ROOT / "tools" / tool).is_file(), tool
