"""Calendarization — align companies with different fiscal year-ends.

Peers close their books on different dates, so their LTM figures end on
different days (one as-of March, another as-of June). A multiple that pairs
a *current* enterprise value with an LTM ending nine months ago is stale on
one leg. Calendarization shifts each company's LTM flow to a common
reference date by pro-rating the most recently reported quarter's run-rate:

    calendarized_LTM = LTM + (latest_quarter / quarter_days) × (ref − LTM_end)

A positive gap extends the LTM forward at the latest quarterly run-rate; a
negative gap trims it back. It is a first-order adjustment, not a forecast —
we never invent data beyond the latest reported quarter's pace, and if a
company has no clean standalone quarter we leave its LTM unadjusted and say
so rather than guessing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .models import Fact, PeriodKind
from .periods import classify


@dataclass
class Quarter:
    value: float
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days


def latest_quarter(facts: list[Fact]) -> Quarter | None:
    """Most recent standalone 3-month fact for one concept, or None."""
    quarters = [
        f for f in facts
        if not f.is_instant and classify(f) == PeriodKind.Q
    ]
    if not quarters:
        return None
    f = max(quarters, key=lambda x: x.end)
    return Quarter(value=f.val, start=f.start, end=f.end)


def calendarize_ltm(
    ltm_value: float,
    ltm_end: date,
    quarter: Quarter | None,
    reference_date: date,
) -> tuple[float, str]:
    """Shift an LTM flow to ``reference_date``. Returns (value, note).

    Without a usable quarter run-rate the value is returned unchanged, with
    a note — never silently extrapolated."""
    if quarter is None or quarter.days <= 0:
        return ltm_value, "no standalone quarter available; LTM left unadjusted"
    gap_days = (reference_date - ltm_end).days
    if gap_days == 0:
        return ltm_value, "already as-of reference date"
    daily = quarter.value / quarter.days
    adjusted = ltm_value + daily * gap_days
    direction = "extended" if gap_days > 0 else "trimmed"
    return adjusted, f"{direction} {abs(gap_days)}d at latest-quarter run-rate"


def common_reference_date(ltm_ends: list[date]) -> date | None:
    """The reference date to calendarize toward: the latest LTM end in the
    set, so every company is rolled *forward* to the most current close."""
    return max(ltm_ends) if ltm_ends else None
