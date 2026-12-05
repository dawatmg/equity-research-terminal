"""Core data structures shared across the pipeline.

These are deliberately dumb containers. All finance logic lives in the
modules that consume them (periods, dedup, resolve, ltm, ...).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class PeriodKind(str, Enum):
    """Coarse classification of a duration fact by its day count.

    Values are the analyst-facing labels. OTHER means "do not use" —
    an odd window (e.g. a 45-day transition period) we cannot safely
    slot into an LTM build.
    """

    FY = "FY"      # full year        (~365 days)
    NM = "9M"      # nine months      (three quarters year-to-date)
    H1 = "H1"      # half year        (two quarters year-to-date)
    Q = "Q"        # single quarter   (~90 days)
    OTHER = "OTHER"


class Confidence(str, Enum):
    """How much we trust a produced number.

    HIGH  — clean, unambiguous, tag matched at top of priority list.
    MEDIUM— resolved but with a caveat (fallback tag, derived value,
            loose date match).
    LOW   — assembled through several soft steps; eyeball before use.
    """

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class Fact:
    """One XBRL fact as reported in a single filing.

    A concept (e.g. revenue) appears as *many* Facts across filings and
    periods; deduplication and LTM logic operate over collections of these.

    Period boundaries come from ``start``/``end`` only. ``fy``/``fp``/
    ``frame`` describe the *filing the fact appeared in*, not necessarily
    the period the fact covers, so they are never used for period logic.
    """

    tag: str                 # raw XBRL concept name, e.g. "Revenues"
    taxonomy: str            # "us-gaap" | "dei"
    unit: str                # "USD" | "shares" | "USD/shares" | "pure"
    val: float
    end: date                # every fact carries an end
    start: date | None       # None => instant (balance-sheet) fact
    accn: str                # accession number — the audit trail
    form: str                # "10-K" | "10-Q" | "10-K/A" | "8-K" | ...
    filed: date
    fy: int | None = None    # NOT trusted for period math
    fp: str | None = None    # NOT trusted for period math
    frame: str | None = None # optional, inconsistently populated; ignored

    @property
    def is_instant(self) -> bool:
        return self.start is None

    @property
    def day_count(self) -> int | None:
        """Duration length in days, or None for instant facts."""
        if self.start is None:
            return None
        return (self.end - self.start).days


@dataclass(frozen=True)
class LtmResult:
    """Outcome of an LTM computation for one concept.

    ``value is None`` means the LTM could not be built; ``reason`` then
    explains why. We never silently return a partial/approximated number.
    """

    value: float | None
    method: str                       # "ytd_stub" | "discrete_quarters" | "fy_only" | "unresolved"
    confidence: Confidence
    reason: str = ""                  # populated when value is None or confidence < HIGH
    components: dict = field(default_factory=dict)  # named parts for the audit trail
