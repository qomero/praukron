"""A fixed day for a test, so a run that crosses midnight cannot fail it.

A test that reads today's date once and later compares it with a date the
product writes breaks when midnight falls between the two reads. These helpers
fix the day instead: while one is active, ``datetime.date.today()`` returns the
same day for the test and for the product it calls, so the comparison stays
exact, and a product that wrote any other date still fails it.

Only code that looks the class up as ``datetime.date`` at call time sees the
fixed day (``import datetime as dt`` then ``dt.date.today()``, which is how the
product reads it); a module that ran ``from datetime import date`` keeps the
real class. A product run in a subprocess sees the real clock.
"""

from __future__ import annotations

import datetime as _dt
from contextlib import contextmanager
from typing import Iterator, Optional
from unittest import mock

_REAL_DATE = _dt.date


def _date_fixed_at(day: _dt.date) -> type:
    ordinal = day.toordinal()

    class FixedDate(_REAL_DATE):
        @classmethod
        def today(cls):
            return cls.fromordinal(ordinal)

    return FixedDate


@contextmanager
def fixed_today(day: Optional[_dt.date] = None) -> Iterator[str]:
    """Fix ``datetime.date.today()`` to ``day`` (default: today, read now) and yield it as ISO text."""
    day = day if day is not None else _dt.date.today()
    with mock.patch("datetime.date", _date_fixed_at(day)):
        yield day.isoformat()


def freeze_today(case, day: Optional[_dt.date] = None) -> str:
    """Fix the day for the rest of a test, undone at its cleanup; return it as ISO text."""
    manager = fixed_today(day)
    iso = manager.__enter__()
    case.addCleanup(manager.__exit__, None, None, None)
    return iso
