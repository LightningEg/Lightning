"""Everything that goes out of date, checked in one go. Read-only: it changes nothing in either repository.

    python tools/freshness_check.py [--site ../Lightning_website] [--offline] [--other-repos]

Prints STALE (needs work), NOT CHECKED (could not be reached or read; never counted as fine or broken) and OK, and exits 1
when something is stale. The full list, the items only a person can check, and what to do about each are in
skills/freshness-check/SKILL.md; every check here has its row there (tests/test_freshness_check.py).

--offline skips GitHub and the web. --other-repos also opens links to GitHub repositories other than these two
(leave it off in an AI session, whose GitHub access is limited to its own repositories).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_REPO, SITE_REPO = "LightningEg/Lightning", "LightningEg/Lightning_website"
AGENT = "Mozilla/5.0 (compatible; Lightning-freshness-check/1)"
STALE, OK, SKIP = "STALE", "OK", "NOT CHECKED"


class Unchecked(Exception):
    """The check could not look; its message says why."""


def run(args: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.returncode, (done.stdout + done.stderr).strip()


def git_day(repo: Path, path: str) -> date:
    code, out = run(["git", "log", "-1", "--format=%cs", "--", path], repo)
    if code or not out:
        raise Unchecked(f"no git history for {path}")
    return date.fromisoformat(out)


def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text))


class Checks:
    def __init__(self, site: Path, offline: bool, other_repos: bool, today: date | None = None):
        self.site, self.offline, self.other_repos = site, offline, other_repos
        self.today = today or date.today()

    # -- helpers
    def need_site(self) -> None:
        if not (self.site / "index.html").exists():
            raise Unchecked(f"no website checkout at {self.site} (--site)")

    def gh(self, path: str):
        if self.offline:
            raise Unchecked("--offline")
        if not shutil.which("gh"):
            raise Unchecked("the gh command is not installed")
        code, out = run(["gh", "api", path])
        if code:
            raise Unchecked(f"GitHub did not answer {path}: {out.splitlines()[-1][:120] if out else code}")
        return json.loads(out)

    def site_tool(self, *args: str) -> tuple[str, str]:
        self.need_site()
        code, out = run([sys.executable, *args], self.site)
        last = " | ".join(out.splitlines()[-4:])[:400]
        if "Traceback (most recent call last)" in out:
            raise Unchecked(f"{args[0]} crashed: {out.splitlines()[-1][:160]}")
        return (OK if code == 0 else STALE), last

    # -- website
    def site_release(self):
        self.need_site()
        said = json.loads((self.site / "app-release.json").read_text(encoding="utf-8"))["version"]
        latest = self.gh(f"repos/{APP_REPO}/releases/latest")["tag_name"].lstrip("v")
        status = STALE if version_key(said) < version_key(latest) else OK
        return status, f"the site offers {said}; the latest app release is {latest}"

    def site_release_pages(self):
        return self.site_tool("tools/app_release.py")

    def site_screens(self):
        self.need_site()
        readme = (self.site / "README.md").read_text(encoding="utf-8")
        found = re.search(r"\*\*Current set[^\n]*?from the app at `([0-9a-f]{7,40})`", readme)
        if not found:
            raise Unchecked("the site README no longer names the app commit of the current screenshots")
        ref = "origin/main" if run(["git", "rev-parse", "--verify", "-q", "origin/main"])[0] == 0 else "HEAD"
        code, out = run(["git", "log", "--format=%s", f"{found[1]}..{ref}", "--", "lightning/ui"])
        if code:
            raise Unchecked(f"the app checkout does not have commit {found[1]} (fetch full history)")
        changes = out.splitlines()
        if not changes:
            return OK, f"no screen change since the capture at {found[1]}"
        return STALE, f"{len(changes)} app commits touched screens since the capture at {found[1]}, newest: {changes[0][:80]}"

    def site_screen_files(self):
        return self.site_tool("tools/shots.py", "check")

    def site_samples(self):
        self.need_site()
        source = ROOT / "lightning" / "samples" / "mohab_2026"
        with zipfile.ZipFile(self.site / "assets" / "samples" / "mohab-2026-full-year.zip") as pack:
            shipped = {Path(n).name: pack.read(n).replace(b"\r\n", b"\n") for n in pack.namelist() if n.endswith(".csv")}
        app = {p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in source.glob("*.csv")}
        missing = sorted(app.keys() - shipped.keys())
        differ = sorted(n for n in app.keys() & shipped.keys() if app[n] != shipped[n])
        extra = sorted(shipped.keys() - app.keys())
        if not (missing or differ or extra):
            return OK, "the downloadable sample pack matches the app's"
        return STALE, f"sample pack: missing {missing}, different {differ}, extra {extra}"

    def sample_year(self):
        text = (ROOT / "lightning" / "samples" / "mohab_2026" / "cib-payroll.csv").read_text(encoding="utf-8-sig")
        last = max(re.findall(r"20\d\d-\d\d-\d\d", text))
        days = (date.fromisoformat(last) - self.today).days
        return (STALE if days < 45 else OK), f"the sample household ends on {last} ({days} days from today)"

    def site_geeks(self):
        return self.site_tool("tools/geeks_stats.py", str(ROOT), "--check")

    def salary_rules(self):
        status, detail = self.site_tool("tools/salary_calc.py")
        text = (self.site / "tools" / "salary_calc.py").read_text(encoding="utf-8")
        rules = re.search(r"^RULES = \{.*$", text, re.M)
        newest = max(int(year) for year in re.findall(r"(20\d\d): \(", rules[0]))
        wanted = self.today.year + (1 if self.today.month == 12 else 0)
        if newest < wanted:
            return STALE, f"the salary calculator has no insurance limits for {wanted} (newest {newest})"
        return status, f"limits up to {newest}; {detail}"

    def comparisons(self):
        status, detail = self.site_tool("tools/comparisons.py")
        reviewed = date.fromisoformat(json.loads((self.site / "comparisons.json").read_text(encoding="utf-8"))["date"])
        age = (self.today - reviewed).days
        if age > 90:
            return STALE, f"the comparison scorecard was last reviewed {reviewed} ({age} days ago)"
        return status, f"reviewed {reviewed}; {detail}"

    def site_links(self):
        return self.site_tool("tools/site_check.py")

    def copyright_year(self):
        self.need_site()
        old = [p.name for p in [*self.site.glob("*.html"), *self.site.glob("ar/*.html")]
               if (years := re.findall(r"(?:©|&copy;)\s*(20\d\d)", p.read_text(encoding="utf-8"))) and max(map(int, years)) < self.today.year]
        return (STALE, f"{len(old)} pages still show an earlier © year") if old else (OK, "© year is current")

    def external_links(self):
        self.need_site()
        if self.offline:
            raise Unchecked("--offline")
        links: set[str] = set()
        for page in [*self.site.glob("*.html"), *self.site.glob("ar/*.html")]:
            links.update(re.findall(r"""<a\b[^>]*?href=["'](https?://[^"']+)""", page.read_text(encoding="utf-8")))
        return self.probe(sorted(links))

    # -- prices, rates, lists
    def price_sources(self):
        runs = self.gh(f"repos/{APP_REPO}/actions/workflows/market-data.yml/runs?per_page=15")["workflow_runs"]
        if not runs:
            return STALE, "the price collector has never run"
        age = (self.today - date.fromisoformat(runs[0]["created_at"][:10])).days
        if age > 4:
            return STALE, f"the price collector last ran {age} days ago"
        failed = [r for r in runs if r["conclusion"] == "failure"]
        if not failed:
            return OK, f"the last {len(runs)} price runs passed"
        jobs = self.gh(f"repos/{APP_REPO}/actions/runs/{failed[0]['id']}/jobs")["jobs"]
        notes = [a["message"] for j in jobs for a in self.gh(f"repos/{APP_REPO}/check-runs/{j['id']}/annotations")
                 if a.get("annotation_level") == "failure" and not a["message"].startswith("Process completed")]
        return STALE, (f"{len(failed)} of the last {len(runs)} price runs failed; newest {failed[0]['created_at'][:10]}: "
                       f"{'; '.join(dict.fromkeys(notes))[:300] or 'see its log'}")

    def price_publishing(self):
        # Only packs whose sources allow it are published (packs.py), so most runs rightly skip publishing:
        # judge the newest run that actually tried. "Publish" alone can pass after the checkout has failed.
        runs = self.gh(f"repos/{APP_REPO}/actions/workflows/market-data.yml/runs?event=schedule&per_page=20")["workflow_runs"]
        for run_ in runs:
            jobs = self.gh(f"repos/{APP_REPO}/actions/runs/{run_['id']}/jobs")["jobs"]
            steps = {s["name"]: s["conclusion"] for j in jobs for s in j.get("steps", [])}
            if steps.get("Check out the data repository") in (None, "skipped"):
                continue
            day = run_["created_at"][:10]
            if steps["Check out the data repository"] != "success" or steps.get("Publish") != "success":
                return STALE, f"the newest publishing run ({day}) could not publish: check the data repository token"
            if (self.today - date.fromisoformat(day)).days > 4:
                return STALE, f"nothing has been published since {day}"
            return OK, f"last published {day}"
        return STALE, f"none of the last {len(runs)} scheduled price runs tried to publish (MARKET_PUBLISH off or no token)"

    def price_links(self):
        if self.offline:
            raise Unchecked("--offline")
        found: set[str] = set()
        for path in [*(ROOT / "lightning" / "market").rglob("*.py"), ROOT / "lightning" / "workflows" / "live_prices.py",
                     ROOT / "lightning" / "desktop" / "update.py"]:
            found.update(re.findall(r"""["'](https://[^"'\s]+)["']""", path.read_text(encoding="utf-8")))
        # Addresses with a {hole} are templates; the scanner and chart ones answer only real queries (see price-sources).
        return self.probe(sorted(u for u in found if "{" not in u))

    def old_owner(self):
        found = [f"{p.relative_to(ROOT).as_posix()}" for p in (ROOT / "lightning").rglob("*.py")
                 if "githubusercontent.com/elfekimuhammed/" in p.read_text(encoding="utf-8")]
        if found:
            return STALE, f"price address still under the old owner name (works only while GitHub redirects): {found}"
        return OK, "no address under the old owner name"

    def instrument_lists(self):
        ages = {name: (self.today - git_day(ROOT, f"lightning/assets/{name}")).days
                for name in ("egx_instruments.csv", "us_instruments.csv", "abroad_instruments.csv")}
        old = {name: age for name, age in ages.items() if age > 90}
        return (STALE, f"instrument lists not refreshed in over 90 days: {old}") if old else (OK, f"days since refresh: {ages}")

    def fund_links(self):
        rows = (ROOT / "lightning" / "assets" / "fund_links.csv").read_text(encoding="utf-8").strip().splitlines()[1:]
        return (OK, f"{len(rows)} fund links") if rows else (STALE, "fund_links.csv is empty: funds are matched by name only")

    def icons(self):
        with (ROOT / "lightning" / "accounts" / "institutions.csv").open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        folder = ROOT / "lightning" / "ui" / "static" / "institutions"
        missing = [r["code"] for r in rows if not r["logo"] or not (folder / r["logo"]).exists()]
        notes = [f"{len(missing)} of {len(rows)} institutions have no logo" + (f" ({', '.join(missing[:8])}...)" if missing else "")]
        sources = ROOT / "assets" / "institutions-logos" / "icon-sources.csv"
        unsure: list[str] = []
        if sources.exists():
            with sources.open(encoding="utf-8-sig", newline="") as handle:
                unsure = [r["brand_id"] for r in csv.DictReader(handle) if r["status"].startswith(("missing", "flagged"))]
            notes.append(f"{len(unsure)} icons marked missing or flagged in icon-sources.csv")
        else:
            notes.append("no icon source list on this branch")
        return (STALE if missing or unsure else OK), "; ".join(notes)

    # -- repository, builds, services
    def repo_hygiene(self):
        code, out = run([sys.executable, "tools/stale_check.py"])
        lines = out.splitlines()
        return (OK if code == 0 else STALE), (f"tools/stale_check.py, {len(lines)} lines: {' | '.join(lines[:2])[:220]}" if code else "nothing")

    def schedules(self):
        bad, seen = [], 0
        for repo, root in ((APP_REPO, ROOT), (SITE_REPO, self.site)):
            for path in sorted((root / ".github" / "workflows").glob("*.yml")):
                if not re.search(r"^\s*-\s*cron:", path.read_text(encoding="utf-8"), re.M):
                    continue
                flow = self.gh(f"repos/{repo}/actions/workflows/{path.name}")
                runs = self.gh(f"repos/{repo}/actions/workflows/{path.name}/runs?event=schedule&per_page=1")["workflow_runs"]
                seen += 1
                if flow["state"] != "active":
                    bad.append(f"{path.name} is {flow['state']}")
                elif runs and runs[0]["conclusion"] == "failure":
                    bad.append(f"{path.name} failed on {runs[0]['created_at'][:10]}")
        return (STALE, "; ".join(bad)) if bad else (OK, f"{seen} scheduled workflows are on and their last run passed")

    def dependency_updates(self):
        waiting = [p for p in self.gh(f"repos/{APP_REPO}/pulls?state=open&per_page=100") if p["user"]["login"] == "dependabot[bot]"]
        old = [p["number"] for p in waiting if (self.today - date.fromisoformat(p["created_at"][:10])).days > 14]
        return (STALE, f"Dependabot pull requests waiting over two weeks: {old}") if old else (OK, f"{len(waiting)} open, none old")

    def play_target(self):
        gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
        target = int(re.search(r"targetSdk\s*=\s*(\d+)", gradle)[1])
        # Google Play raises the floor by 31 August each year (36 was 2026's); warn from 90 days before.
        expected = 36 + sum(self.today >= date(year, 8, 31) - timedelta(days=90) for year in range(2027, self.today.year + 1))
        if target < expected:
            return STALE, f"targetSdk {target}: Google Play will likely ask for {expected} by 31 August; confirm on its policy page"
        return OK, f"targetSdk {target}"

    def competitor_notes(self):
        age = (self.today - git_day(ROOT, "ai/COMPETITION.md")).days
        return (STALE if age > 90 else OK), f"ai/COMPETITION.md last changed {age} days ago"

    def probe(self, urls: list[str]):
        broken, unchecked, fine = [], [], 0
        for url in urls:
            ours = re.match(r"https://(?:github\.com|api\.github\.com/repos|raw\.githubusercontent\.com)/([^/]+/[^/#?]+)", url)
            if ours and ours[1] not in (APP_REPO, SITE_REPO) and not self.other_repos:
                unchecked.append(url)
                continue
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=15):
                    fine += 1
            except urllib.error.HTTPError as error:
                # Only "gone" is broken; 401/403/429 and the like are walls against scripts or a blocked network.
                (broken if error.code in (404, 410) else unchecked).append(f"{url} ({error.code})")
            except (urllib.error.URLError, OSError, ValueError):
                unchecked.append(url)
        detail = f"{fine} of {len(urls)} answered"
        if unchecked:
            hosts = sorted({re.sub(r"^https?://([^/]+).*", r"\1", u.split(" ")[0]) for u in unchecked})
            detail += f"; {len(unchecked)} could not be checked from here ({', '.join(hosts)})"
        if broken:
            return STALE, f"gone: {', '.join(broken)}; {detail}"
        return (SKIP if urls and not fine else OK), detail


CHECKS = [  # (id, method)
    ("site-release", "site_release"), ("site-release-pages", "site_release_pages"), ("site-screens", "site_screens"),
    ("site-screen-files", "site_screen_files"), ("site-samples", "site_samples"), ("sample-year", "sample_year"),
    ("site-geeks", "site_geeks"), ("salary-rules", "salary_rules"), ("comparisons", "comparisons"),
    ("site-pages", "site_links"), ("copyright-year", "copyright_year"), ("external-links", "external_links"),
    ("price-sources", "price_sources"), ("price-publishing", "price_publishing"), ("price-links", "price_links"),
    ("price-address", "old_owner"), ("instrument-lists", "instrument_lists"), ("fund-links", "fund_links"),
    ("icons", "icons"), ("repo-hygiene", "repo_hygiene"), ("schedules", "schedules"),
    ("dependency-updates", "dependency_updates"), ("play-target", "play_target"), ("competitor-notes", "competitor_notes"),
]


def run_all(checks: Checks) -> list[tuple[str, str, str]]:
    results = []
    for name, method in CHECKS:
        try:
            status, detail = getattr(checks, method)()
        except Unchecked as reason:
            status, detail = SKIP, str(reason)
        except Exception as error:  # one broken check must not hide the others
            status, detail = SKIP, f"the check failed: {type(error).__name__}: {error}"
        results.append((status, name, detail))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", type=Path, default=ROOT.parent / "Lightning_website")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--other-repos", action="store_true")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    results = run_all(Checks(args.site.resolve(), args.offline, args.other_repos))
    for wanted in (STALE, SKIP, OK):
        group = [(name, detail) for status, name, detail in results if status == wanted]
        print(f"\n{wanted} ({len(group)})")
        for name, detail in group:
            print(f"  {name}: {detail}")
    print(f"\nChecked {datetime.now():%Y-%m-%d %H:%M}. Items only a person can check: skills/freshness-check/SKILL.md.")
    return 1 if any(status == STALE for status, _, _ in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
