#!/usr/bin/env python3
"""Run one part of the unit suite, so that CI can divide it over parallel jobs.

    python3 scripts/ci_parts.py 1/3           run part 1 of 3
    python3 scripts/ci_parts.py 1/3 --list    print its test ids, run nothing

The parts are made from what `python3 -m unittest discover -s tests` finds, so
together they are that suite: each module is in exactly one part, and a new
module needs no edit here. The division depends only on the modules and the
number of tests in each, so every job of a run works out the same one. A part
that runs no test fails. Standard library only.
"""

import argparse
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# What the slow modules take on the Windows runner, in seconds. Only the balance
# of the parts depends on these, never which tests run. Each part ends with its
# own times: copy them here when the parts have drifted apart.
SECONDS = {
    "test_archive_journal": 730,
    "test_archive_parity": 30,
    "test_archive_plan": 30,
    "test_archive_recovery": 115,
    "test_artifact_history": 20,
    "test_praukron": 60,
    "test_sources": 25,
    "test_symbols_c": 65,
    "test_symbols_rsgo": 55,
    "test_symbols_ts": 95,
    "test_wayfinder_extension": 25,
    "test_write": 30,
}
# Any other module, for each of its tests.
SECONDS_PER_TEST = 0.3


def discover():
    """Every test of the suite, in the order unittest finds them."""
    def flatten(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                yield from flatten(item)
            else:
                yield item
    return list(flatten(unittest.TestLoader().discover(str(ROOT / "tests"))))


def module_of(test) -> str:
    """The module a test belongs to."""
    module = type(test).__module__
    # unittest stands in a test of its own, named for the module, when a module
    # cannot be imported or skips itself.
    return test.id().rsplit(".", 1)[-1] if module == "unittest.loader" else module


def divide(counts, parts: int) -> list:
    """Divide modules, given as {name: number of tests}, into sets of about equal time."""
    def seconds(name):
        return SECONDS.get(name, counts[name] * SECONDS_PER_TEST)
    divided = [set() for _ in range(parts)]
    totals = [0.0] * parts
    # The slowest first, each into the part with the least so far.
    for name in sorted(counts, key=lambda name: (-seconds(name), name)):
        least = totals.index(min(totals))
        divided[least].add(name)
        totals[least] += seconds(name)
    return divided


def select(tests, part: int, parts: int) -> list:
    """The tests of one part, in their own order."""
    counts = {}
    for test in tests:
        counts[module_of(test)] = counts.get(module_of(test), 0) + 1
    chosen = divide(counts, parts)[part - 1]
    return [test for test in tests if module_of(test) in chosen]


class TimedResult(unittest.TextTestResult):
    """Also adds up the time of each module, with the set-up of its classes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seconds = {}
        self.mark = time.monotonic()

    def stopTest(self, test):
        super().stopTest(test)
        now = time.monotonic()
        name = module_of(test)
        self.seconds[name] = self.seconds.get(name, 0.0) + now - self.mark
        self.mark = now


def run(tests) -> int:
    """Run the tests as `python -m unittest` does. 0 only if some ran and none failed."""
    runner = unittest.TextTestRunner(resultclass=TimedResult, warnings=None if sys.warnoptions else "default")
    result = runner.run(unittest.TestSuite(tests))
    for name, seconds in sorted(result.seconds.items(), key=lambda item: (-item[1], item[0])):
        if seconds >= 5:
            print(f"{seconds:7.1f} s  {name}", file=sys.stderr)
    if not result.testsRun:
        print("error: this part ran no test", file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


def part_of(text: str) -> tuple:
    part, _, parts = text.partition("/")
    if not (part.isdecimal() and parts.isdecimal() and 1 <= int(part) <= int(parts)):
        raise argparse.ArgumentTypeError(f"{text!r} is not a part such as 1/3")
    return int(part), int(parts)


def main(argv) -> int:
    parser = argparse.ArgumentParser(description="Run one part of the unit suite.")
    parser.add_argument("part", type=part_of, help="which part of how many, such as 1/3")
    parser.add_argument("--list", action="store_true", help="print the ids of its tests and run nothing")
    args = parser.parse_args(argv)
    found = discover()
    tests = select(found, *args.part)
    if args.list:
        for test in tests:
            print(test.id())
        return 0 if tests else 1
    print(f"Part {args.part[0]} of {args.part[1]}: {len(tests)} of {len(found)} tests, "
          f"{len(set(map(module_of, tests)))} of {len(set(map(module_of, found)))} modules", file=sys.stderr)
    return run(tests)


if __name__ == "__main__":
    sys.path[0] = str(ROOT)  # as `python -m unittest` has it, not scripts/
    sys.exit(main(sys.argv[1:]))
