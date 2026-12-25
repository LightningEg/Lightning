"""The pull request check runs the suite in parts side by side: together they are the whole suite, each file once."""
from pathlib import Path
import re

import pytest

from suite_parts import file_weights, measured_seconds, suite_part

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/pr-checks.yml").read_text(encoding="utf-8")


def _weights():
    files = sorted((ROOT / "tests").glob("test_*.py"))
    return file_weights({path: path.read_text(encoding="utf-8").count("\ndef test_") for path in files})


def _parts():
    return re.findall(r"'(\d+)/(\d+)'", re.search(r"part: \[(.*)\]", WORKFLOW).group(1))


def test_the_parts_hold_every_test_file_once_and_share_the_work():
    weights = _weights()
    parts = [suite_part(weights, "/".join(part)) for part in _parts()]
    assert set().union(*parts) == set(weights) and sum(map(len, parts)) == len(weights)
    assert suite_part(dict(reversed(weights.items())), "/".join(_parts()[0])) == parts[0]  # the order files are collected in changes nothing
    loads = [sum(weights[path] for path in part) for part in parts]
    assert max(loads) < 1.1 * min(loads)


def test_a_file_without_a_measured_time_counts_its_tests():
    new, slow = Path("test_brand_new.py"), Path(next(iter(measured_seconds())))
    weights = file_weights({new: 10, slow: 1})
    assert 0 < weights[new] < weights[slow] == measured_seconds()[slow.name]


def test_every_slow_file_still_exists():
    gone = [name for name in measured_seconds() if not (ROOT / "tests" / name).exists()]
    assert not gone, f"renamed or deleted: change or remove their lines in tests/slow_files.txt: {gone}"


@pytest.mark.parametrize("part", ["0/2", "3/2"])
def test_a_part_that_does_not_exist_is_refused(part):
    with pytest.raises(ValueError):
        suite_part({Path("a"): 1}, part)


def test_the_workflow_runs_every_part_and_the_required_check_needs_them_all():
    parts = _parts()
    assert [int(number) for number, _ in parts] == list(range(1, len(parts) + 1))
    assert {int(total) for _, total in parts} == {len(parts)}
    gate = WORKFLOW.split("\n  tests:\n")[1].split("\n  release-notes:\n")[0]
    assert "needs: [lint, suite]" in gate and "if: always()" in gate
    assert 'test "$SUITE" = success && test "$LINT" = success' in gate
