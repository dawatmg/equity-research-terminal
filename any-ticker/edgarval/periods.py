"""Period classification: map a duration fact's day count to a PeriodKind.

Fiscal calendars drift (52/53-week years, leap years, filings dated a few
days early/late), so each kind is a *tolerance band* around its nominal
length, not an exact match. Anything outside every band is OTHER and is
excluded from LTM construction rather than forced into a bucket.

Bands are inclusive on both ends and, by construction, non-overlapping.
"""

from __future__ import annotations

from .models import Fact, PeriodKind

# (low, high, kind) — inclusive day-count ranges. Order does not matter
# because the bands are disjoint; the first match wins.
_BANDS: list[tuple[int, int, PeriodKind]] = [
    (350, 380, PeriodKind.FY),   # full year
    (260, 285, PeriodKind.NM),   # nine months
    (170, 195, PeriodKind.H1),   # half year
    (80, 100, PeriodKind.Q),     # one quarter
]


def classify_days(days: int) -> PeriodKind:
    """Classify a raw day count into a PeriodKind."""
    for low, high, kind in _BANDS:
        if low <= days <= high:
            return kind
    return PeriodKind.OTHER


def classify(fact: Fact) -> PeriodKind:
    """Classify a duration Fact. Instant facts have no period kind.

    Raises ValueError on an instant fact — callers should filter those
    out first; asking for the period kind of a balance-sheet snapshot is
    a programming error, not a data condition.
    """
    if fact.is_instant:
        raise ValueError(
            f"classify() called on an instant fact: {fact.tag} @ {fact.end}"
        )
    return classify_days(fact.day_count)
