"""A test whose run crosses midnight still compares the date it expects with the date written."""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import journal  # noqa: E402
from clock import fixed_today, freeze_today  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402

BEFORE_MIDNIGHT = dt.date(2026, 12, 6)
AFTER_MIDNIGHT = dt.date(2026, 12, 7)


class WallClock:
    """A stand-in for the real clock that the test moves across midnight."""

    def __init__(self, day: dt.date) -> None:
        self.day = day
        clock = self

        class WallDate(dt.date):
            @classmethod
            def today(cls):
                return cls.fromordinal(clock.day.toordinal())

        self.date = WallDate


class TestAcrossMidnight(FixtureCase):
    def setUp(self) -> None:
        super().setUp()
        self.wall = WallClock(BEFORE_MIDNIGHT)

    def write(self, title: str) -> str:
        """Append a journal entry with no date, so the product picks today; return the date it wrote."""
        result = journal.append(self.root, {"title": title, "body": ""})
        self.assertTrue(result["ok"], result)
        return result["recordId"].split(" — ")[0]

    def test_the_old_way_breaks_when_midnight_falls_before_the_write(self) -> None:
        with mock.patch("datetime.date", self.wall.date):
            expected = dt.date.today().isoformat()  # read once, as at import
            self.wall.day = AFTER_MIDNIGHT
            written = self.write("Late")
        self.assertEqual(expected, BEFORE_MIDNIGHT.isoformat())
        self.assertEqual(written, AFTER_MIDNIGHT.isoformat())
        self.assertNotEqual(written, expected)

    def test_a_fixed_day_holds_when_midnight_falls_before_the_write(self) -> None:
        with mock.patch("datetime.date", self.wall.date):
            with fixed_today() as expected:  # the way the fixed tests compare
                self.wall.day = AFTER_MIDNIGHT
                written = self.write("Late")
            self.assertEqual(dt.date.today().isoformat(), AFTER_MIDNIGHT.isoformat())
        self.assertEqual(expected, BEFORE_MIDNIGHT.isoformat())
        self.assertEqual(written, expected)

    def test_a_fixed_day_still_catches_a_wrong_date(self) -> None:
        expected = freeze_today(self, BEFORE_MIDNIGHT)
        with mock.patch.object(journal.dt, "date", self.wall.date):
            self.wall.day = AFTER_MIDNIGHT
            written = self.write("Wrong")
        self.assertNotEqual(written, expected)

    def test_freeze_today_is_undone_at_cleanup(self) -> None:
        real = dt.date
        inner = unittest.TestCase()
        self.assertEqual(freeze_today(inner, BEFORE_MIDNIGHT), BEFORE_MIDNIGHT.isoformat())
        self.assertEqual(dt.date.today(), BEFORE_MIDNIGHT)
        inner.doCleanups()
        self.assertIs(dt.date, real)


if __name__ == "__main__":
    unittest.main()
