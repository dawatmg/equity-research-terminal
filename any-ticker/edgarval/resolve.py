"""Tag resolution: pick which XBRL tag supplies a logical concept.

Walk the priority-ordered candidate list for a concept and return the
first tag that has usable coverage. Record which tag was chosen and a
confidence flag. We never merge two tags into one series — if the
preferred tag is missing and we fall back, that is flagged, not hidden.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Confidence, Fact


@dataclass
class Resolution:
    concept: str
    taxonomy: str
    tag: str | None                 # None => nothing resolved
    facts: list[Fact] = field(default_factory=list)
    confidence: Confidence = Confidence.LOW
    reason: str = ""
    fallback_rank: int = -1         # 0 = preferred tag, >0 = fallback used


# A candidate whose latest fact lags the newest candidate by more than this
# is treated as no-longer-maintained (the company switched tags) and skipped
# in favor of a current lower-priority tag. Real case: NVDA revenue moved
# from RevenueFromContractWithCustomerExcludingAssessedTax (ended 2022) to
# Revenues (current) — the priority order alone would pick the stale one.
_RECENCY_TOL_DAYS = 400


def _has_usable_coverage(facts: list[Fact]) -> bool:
    return any(f.val is not None for f in facts)


def resolve_concept(
    concept: str,
    candidates: list[str],
    facts_by_tag: dict[tuple[str, str], list[Fact]],
    taxonomy: str = "us-gaap",
) -> Resolution:
    """Resolve one concept against its candidate tag list, recency-aware.

    Among the candidate tags actually present, pick the highest-priority one
    whose data is *current* (reaches within _RECENCY_TOL_DAYS of the newest
    candidate). This keeps priority as the primary sort but refuses to return
    a tag the company has stopped maintaining when a fresher one exists.
    """
    # (rank, tag, facts, latest_end) for each present candidate
    present = []
    for rank, tag in enumerate(candidates):
        facts = facts_by_tag.get((taxonomy, tag))
        if facts and _has_usable_coverage(facts):
            present.append((rank, tag, facts, max(f.end for f in facts)))

    if not present:
        return Resolution(
            concept, taxonomy, None, [], Confidence.LOW,
            f"no candidate tag found for {concept!r} (tried {len(candidates)})",
        )

    newest = max(latest for _, _, _, latest in present)
    current = [p for p in present if (newest - p[3]).days <= _RECENCY_TOL_DAYS]
    # `current` always contains at least the newest candidate, so it's non-empty.
    rank, tag, facts, latest = min(current, key=lambda p: p[0])

    if rank == 0:
        return Resolution(concept, taxonomy, tag, facts, Confidence.HIGH,
                          f"preferred tag {tag!r}", 0)

    # A present candidate with a better rank exists but was skipped: either it
    # is stale (recency override) or ranks below and preferred was simply absent.
    stale_higher = [p for p in present if p[0] < rank]
    if stale_higher:
        skipped = ", ".join(f"{p[1]} (ends {p[3]})" for p in stale_higher)
        reason = (f"used current tag {tag!r} (rank {rank}); higher-priority tag(s) "
                  f"present but stale: {skipped}")
    else:
        reason = f"fell back to candidate #{rank} {tag!r} (preferred tag(s) absent)"
    return Resolution(concept, taxonomy, tag, facts, Confidence.MEDIUM, reason, rank)
