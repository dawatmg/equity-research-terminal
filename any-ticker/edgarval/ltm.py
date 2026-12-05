"""LTM (last-twelve-months) construction for duration concepts.

LTM is the trailing four quarters of a flow figure (revenue, EBITDA, ...),
regardless of where the fiscal-year boundary falls. Given a company that
last closed its books at fiscal year-end and has since reported a partial
"stub" of the new year, the identity is:

    LTM = full_year + current_stub - prior_year_stub

i.e. add the new partial year, remove the same partial slice of the old
year that the full-year figure already contains.

Two ways the stub shows up in XBRL:

  * as a *year-to-date duration* — a single fact running from the new
    fiscal year's start through the latest quarter end (the common case);
  * as a run of *discrete 3-month quarters* with no cumulative YTD fact.

We handle both, preferring whichever reaches the most recent period end.
If neither resolves cleanly we return ``value=None`` with a reason — never
a silently approximated number.

Callers pass the *deduplicated* duration facts for a single concept+unit.
Instant (balance-sheet) facts do not have an LTM; take their most recent
value elsewhere.
"""

from __future__ import annotations

from datetime import timedelta

from .models import Confidence, Fact, LtmResult, PeriodKind
from .periods import classify

# Tolerances (days).
_STUB_START_TOL = 5     # stub must begin within N days of the new FY's first day
_PRIOR_END_TOL = 20     # a prior-year counterpart's end must land within N days
_YEAR = 365


def _unresolved(reason: str) -> LtmResult:
    return LtmResult(value=None, method="unresolved", confidence=Confidence.LOW, reason=reason)


def compute_ltm(facts: list[Fact]) -> LtmResult:
    """Build the LTM value for one concept from its duration facts."""
    durations = [f for f in facts if not f.is_instant]
    if not durations:
        return _unresolved("no duration facts supplied (LTM is undefined for instant concepts)")

    fy_facts = [f for f in durations if classify(f) == PeriodKind.FY]
    if not fy_facts:
        return _unresolved("no full-year (FY) fact found to anchor the trailing twelve months")

    fy = max(fy_facts, key=lambda f: f.end)
    fy_end = fy.end
    new_fy_start = fy_end + timedelta(days=1)

    # Candidate year-to-date stubs: a partial period of the *new* fiscal
    # year, beginning at (approximately) the new year's first day.
    stubs = [
        f for f in durations
        if classify(f) != PeriodKind.FY
        and f.end > fy_end
        and abs((f.start - new_fy_start).days) <= _STUB_START_TOL
    ]
    # Discrete quarters of the new fiscal year (a Q that begins *after*
    # fy_end but not at the FY start — those are picked up as stubs above).
    quarters_after = [
        f for f in durations
        if classify(f) == PeriodKind.Q and f.start > fy_end
    ]

    latest_stub_end = max((f.end for f in stubs), default=None)
    latest_q_end = max((f.end for f in quarters_after), default=None)

    # Prefer whichever path reaches the most recent reported period end.
    # Discrete quarters win only when they extend past the newest YTD stub
    # (i.e. the company reports standalone quarters with no cumulative YTD).
    if latest_q_end is not None and (latest_stub_end is None or latest_q_end > latest_stub_end):
        return _discrete_quarter_path(fy, quarters_after, durations)
    if latest_stub_end is not None:
        return _ytd_stub_path(fy, stubs, durations)

    # Nothing newer than the fiscal year-end: the annual figure already is
    # the trailing twelve months.
    return LtmResult(
        value=fy.val, method="fy_only", confidence=Confidence.HIGH,
        components={"fy_end": fy.end.isoformat(), "fy_val": fy.val},
    )


def _ytd_stub_path(fy: Fact, stubs: list[Fact], durations: list[Fact]) -> LtmResult:
    stub = max(stubs, key=lambda f: f.end)
    prior = _match_prior(stub, durations, same_kind=True)
    if prior is None:
        return _unresolved(
            f"found current stub ending {stub.end} but no matching prior-year "
            f"stub near {stub.end - timedelta(days=_YEAR)}"
        )
    value = fy.val + stub.val - prior.val
    return LtmResult(
        value=value, method="ytd_stub", confidence=Confidence.HIGH,
        components={
            "fy": {"end": fy.end.isoformat(), "val": fy.val},
            "stub": {"start": stub.start.isoformat(), "end": stub.end.isoformat(), "val": stub.val},
            "prior_stub": {"start": prior.start.isoformat(), "end": prior.end.isoformat(), "val": prior.val},
        },
    )


def _discrete_quarter_path(fy: Fact, quarters_after: list[Fact], durations: list[Fact]) -> LtmResult:
    matched = []
    for q in sorted(quarters_after, key=lambda f: f.end):
        prior = _match_prior(q, durations, same_kind=True)
        if prior is None:
            return _unresolved(
                f"discrete quarter ending {q.end} has no matching prior-year "
                f"quarter near {q.end - timedelta(days=_YEAR)}"
            )
        matched.append((q, prior))

    sum_new = sum(q.val for q, _ in matched)
    sum_prior = sum(p.val for _, p in matched)
    value = fy.val + sum_new - sum_prior
    return LtmResult(
        value=value, method="discrete_quarters", confidence=Confidence.MEDIUM,
        reason="assembled from standalone quarters; verify against filings",
        components={
            "fy": {"end": fy.end.isoformat(), "val": fy.val},
            "new_quarters": [{"end": q.end.isoformat(), "val": q.val} for q, _ in matched],
            "prior_quarters": [{"end": p.end.isoformat(), "val": p.val} for _, p in matched],
        },
    )


def _match_prior(period: Fact, durations: list[Fact], *, same_kind: bool) -> Fact | None:
    """Find the prior-year counterpart of ``period``: same period kind,
    ending ~one year earlier. Returns the closest match, or None."""
    target_end = period.end - timedelta(days=_YEAR)
    kind = classify(period)
    candidates = [
        f for f in durations
        if f is not period
        and f.end != period.end
        and (not same_kind or classify(f) == kind)
        and abs((f.end - target_end).days) <= _PRIOR_END_TOL
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda f: abs((f.end - target_end).days))
