"""How the pull request check shares the suite between machines (LIGHTNING_TEST_PART=1/4 and so on).

A file weighs the seconds it was measured at when it is in slow_files.txt, and its number of tests times the seconds of
an ordinary test when it is not, so a new file needs no entry. A wrong or old number only makes one part finish later
than the others; it can never leave a test out. When the parts drift apart, measure again:

    python -m pytest -o addopts= -q -n auto --dist loadfile --junitxml=/tmp/suite.xml
    python tests/suite_parts.py /tmp/suite.xml
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

SLOW_FILES = Path(__file__).with_name("slow_files.txt")
SLOW = 20  # seconds from which a file gets a line of its own
ORDINARY_TEST = 0.34  # seconds: what a test in every other file took on average


def measured_seconds() -> dict[str, int]:
    lines = (line.split() for line in SLOW_FILES.read_text(encoding="utf-8").splitlines() if line and line[0] != "#")
    return {name: int(seconds) for seconds, name in lines}


def file_weights(tests: dict[Path, int]) -> dict[Path, float]:
    """The seconds each test file is expected to take, from its number of tests."""
    slow = measured_seconds()
    return {path: slow.get(path.name, count * ORDINARY_TEST) for path, count in tests.items()}


def suite_part(weights: dict, part: str) -> set:
    """The files of one part of the suite, "1/4" to "4/4": each file, heaviest first, goes to the lightest part so far.
    Every part works out the same split, so a file is in exactly one of them."""
    number, parts = (int(value) for value in part.split("/"))
    if not 1 <= number <= parts:
        raise ValueError(f"LIGHTNING_TEST_PART={part}: use 1/{parts} to {parts}/{parts}.")
    load, files = [0] * parts, [set() for _ in range(parts)]
    for path in sorted(weights, key=lambda path: (-weights[path], str(path))):
        lightest = load.index(min(load))
        load[lightest] += weights[path]
        files[lightest].add(path)
    return files[number - 1]


def measure(junit: str) -> None:
    """Write slow_files.txt from a run's JUnit report."""
    from xml.etree import ElementTree
    seconds, tests = Counter(), Counter()
    for case in ElementTree.parse(junit).iter("testcase"):
        name = next(part for part in case.get("classname").split(".") if part.startswith("test_")) + ".py"
        seconds[name] += float(case.get("time"))
        tests[name] += 1
    slow = {name: taken for name, taken in seconds.items() if taken >= SLOW}
    rest = sum(tests[name] for name in seconds if name not in slow)
    lines = [f"{taken:.0f} {name}" for name, taken in sorted(slow.items(), key=lambda item: (-item[1], item[0]))]
    SLOW_FILES.write_text("# Seconds, test file: written by tests/suite_parts.py, which says when to measure again.\n"
                          + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(slow)} slow files written; ORDINARY_TEST measured now: {(sum(seconds.values()) - sum(slow.values())) / rest:.2f}")


if __name__ == "__main__":
    measure(sys.argv[1])
