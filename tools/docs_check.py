"""Check documentation links and catalogues. Run from the repository root.

    python tools/docs_check.py
    python tools/docs_check.py next-report     # the next free report code, e.g. r25

Only public source documents are read; no network calls or private data access.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
HOMES = ("docs", "ai", "feedback", "templates", "guideline", "issues", "skills", "theme-kit")


def check(root: Path) -> list[str]:
    errors = []
    documents = set(root.glob("*.md"))
    for name in HOMES:
        documents.update((root / name).rglob("*.md"))
    for path in sorted(documents):
        # Examples inside fenced code are instructions, not navigable links.
        text = re.sub(r"(?ms)^```.*?^```[^\n]*", "", path.read_text(encoding="utf-8"))
        for link in re.findall(r"\]\(([^)]+)\)", text):
            link = link.strip().strip("<>")
            if re.match(r"[a-zA-Z][\w+.-]*:", link) or link.startswith("#"):
                continue
            target = unquote(link.split("#", 1)[0])
            if target and not (path.parent / target).exists():
                errors.append(f"{path.relative_to(root)}: missing link {target}")
    for name in ("docs", "feedback", "templates", "guideline", "issues"):
        if not (root / name / "README.md").is_file():
            errors.append(f"{name}/README.md: missing entry point")
    if not (root / "ai" / "INDEX.md").is_file():
        errors.append("ai/INDEX.md: missing entry point")
    catalogue = root / "issues" / "REPORTS.md"
    registered = catalogue.read_text(encoding="utf-8") if catalogue.exists() else ""
    if not catalogue.exists():
        errors.append("issues/REPORTS.md: missing report catalogue")
    for report in sorted((root / "issues").rglob("report.md")):
        relative = report.relative_to(root / "issues").as_posix()
        if not re.fullmatch(r"\d+-[a-z0-9-]+/r\d+-[a-z0-9-]+/report\.md", relative):
            errors.append(f"issues/{relative}: a report is issues/<big picture>/r<N>-subject/report.md")
        if f"]({relative})" not in registered:
            errors.append(f"issues/{relative}: absent from catalogue (issues/REPORTS.md)")
    if (root / "reports").exists():
        errors.append("reports/: reports now live beside their items in issues/<big picture>/")
    archive = root / "ai" / "archive" / "reports"
    archived = (archive / "README.md").read_text(encoding="utf-8") if (archive / "README.md").exists() else ""
    for report in sorted(archive.rglob("report.md")):
        relative = report.relative_to(archive).as_posix()
        if f"]({relative})" not in archived:
            errors.append(f"ai/archive/reports/{relative}: absent from the archive catalogue")
    seen = {}
    for report in sorted(list((root / "issues").glob("*/r*/report.md")) + list(archive.glob("*/report.md"))):
        code = report.parent.name.split("-")[0]
        if code in seen:
            errors.append(f"{report.parent.name}: code {code} is also used by {seen[code]}")
        seen[code] = report.parent.name
        if f"Code: {code}" not in "\n".join(report.read_text(encoding="utf-8").splitlines()[:6]):
            errors.append(f"{report.parent.name}/report.md: header needs the line 'Code: {code}'")
    feedback_index = root / "feedback" / "README.md"
    registered = feedback_index.read_text(encoding="utf-8") if feedback_index.exists() else ""
    for record in (root / "feedback").glob("*.md"):
        if record.name == "README.md":
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md", record.name):
            errors.append(f"feedback/{record.name}: expected YYYY-MM-DD-subject.md")
        if f"]({record.name})" not in registered:
            errors.append(f"feedback/{record.name}: absent from catalogue")
    return errors


def next_report_code(root: Path) -> str:
    """The next free report code: one more than the highest r-code in reports/ and ai/archive/reports/."""
    folders = [d for pic in (root / "issues").glob("*/") if pic.is_dir() for d in pic.iterdir()]
    archived = list((root / "ai" / "archive" / "reports").iterdir()) if (root / "ai" / "archive" / "reports").is_dir() else []
    used = [int(m.group(1)) for d in folders + archived if d.is_dir() and (m := re.match(r"r(\d+)-", d.name))]
    now = root / "NOW.md"  # codes another session reserved on NOW.md's `Reserved codes:` line count as used
    line = re.search(r"(?m)^Reserved codes:[ \t]*(.*)$", now.read_text(encoding="utf-8")) if now.exists() else None
    used += [int(n) for n in re.findall(r"(?<![\w-])r(\d+)(?![\w])", line.group(1))] if line else []
    return f"r{max(used, default=0) + 1}"


def main():
    if sys.argv[1:] == ["next-report"]:
        print(next_report_code(ROOT))
        return 0
    argparse.ArgumentParser(description=__doc__).parse_args()
    errors = check(ROOT)
    print("\n".join(errors) if errors else "Documentation links and catalogues pass.")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
