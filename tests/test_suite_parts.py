"""The pull request check runs the suite in parts side by side: together they are the whole suite, each file once."""
from pathlib import Path
import re

import pytest

from conftest import suite_part

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/pr-checks.yml").read_text(encoding="utf-8")


def test_the_parts_hold_every_test_file_once_and_share_the_work():
    sizes = {path: path.stat().st_size for path in sorted((ROOT / "tests").glob("test_*.py"))}
    one, two = suite_part(sizes, "1/2"), suite_part(sizes, "2/2")
    assert one | two == set(sizes) and not one & two
    assert suite_part(dict(reversed(sizes.items())), "1/2") == one  # the order files are collected in changes nothing
    loads = [sum(sizes[path] for path in part) for part in (one, two)]
    assert max(loads) < 1.1 * min(loads)


@pytest.mark.parametrize("part", ["0/2", "3/2"])
def test_a_part_that_does_not_exist_is_refused(part):
    with pytest.raises(pytest.UsageError):
        suite_part({Path("a"): 1}, part)


def test_the_workflow_runs_every_part_and_the_required_check_needs_them_all():
    parts = re.findall(r"'(\d+)/(\d+)'", re.search(r"part: \[(.*)\]", WORKFLOW).group(1))
    assert [int(number) for number, _ in parts] == list(range(1, len(parts) + 1))
    assert {int(total) for _, total in parts} == {len(parts)}
    gate = WORKFLOW.split("\n  tests:\n")[1].split("\n  release-notes:\n")[0]
    assert "needs: suite" in gate and "if: always()" in gate and 'test "$RESULT" = success' in gate
