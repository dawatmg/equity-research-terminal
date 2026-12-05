"""Automatic peer selection — advisory, always user-overridable.

The tool proposes a peer set; the user can accept it or override with an
explicit --peers list. Real comps sets are argued over, not computed, so
this only ever *suggests*.

Selection is three-factor, per the brief:
  * industry   — same SIC code (sourced from EDGAR's SIC listing);
  * size band  — LTM revenue within a multiplicative band of the target;
  * margin     — EBIT margin close to the target's.

Candidates are scored by combined distance (log-size + weighted margin) and
the closest are returned. The scoring is a pure function so it is unit
tested without any network access.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from math import log


@dataclass
class PeerCandidate:
    cik10: str
    name: str
    revenue: float | None = None       # LTM revenue
    ebit_margin: float | None = None   # LTM EBIT margin
    ticker: str | None = None


@dataclass
class ScoredPeer:
    candidate: PeerCandidate
    score: float                       # lower is closer
    size_ratio: float                  # candidate revenue / target revenue
    margin_gap: float                  # candidate margin - target margin
    reason: str


def parse_company_list(atom_text: str) -> list[tuple[str, str]]:
    """Extract (cik10, name) pairs from an EDGAR browse-edgar atom listing.

    Entry titles look like ``Apple Inc. (0000320193) (Filer)``; we pull the
    name and the zero-padded CIK from each. Tolerant of format drift — falls
    back to scanning for ``CIK`` tags.
    """
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    # primary: "<title>NAME (0000000000) (Filer)</title>"
    for m in re.finditer(r"<title>([^<]*?)\((\d{10})\)[^<]*</title>", atom_text):
        name, cik = m.group(1).strip(), m.group(2)
        if cik not in seen:
            seen.add(cik)
            pairs.append((cik, name))
    if pairs:
        return pairs
    # fallback: explicit <CIK> / <cik> tags
    for m in re.finditer(r"<cik>(\d{1,10})</cik>", atom_text, re.IGNORECASE):
        cik = m.group(1).zfill(10)
        if cik not in seen:
            seen.add(cik)
            pairs.append((cik, ""))
    return pairs


def select_peers(
    target_revenue: float,
    target_margin: float,
    candidates: list[PeerCandidate],
    *,
    size_band: float = 3.0,       # accept 1/band .. band × target revenue
    margin_weight: float = 3.0,   # how much a margin gap counts vs. size
    max_peers: int = 8,
    exclude_ciks: set[str] | None = None,
) -> list[ScoredPeer]:
    """Rank candidates by similarity to the target; return the closest."""
    exclude = exclude_ciks or set()
    scored: list[ScoredPeer] = []
    for c in candidates:
        if c.cik10 in exclude:
            continue
        if c.revenue is None or c.ebit_margin is None or c.revenue <= 0 or target_revenue <= 0:
            continue
        ratio = c.revenue / target_revenue
        if ratio > size_band or ratio < 1.0 / size_band:
            continue  # outside the size band
        size_dist = abs(log(ratio))
        margin_gap = c.ebit_margin - target_margin
        score = size_dist + margin_weight * abs(margin_gap)
        reason = (f"{ratio:.2f}x revenue, margin {c.ebit_margin:.1%} "
                  f"({margin_gap:+.1%} vs target)")
        scored.append(ScoredPeer(c, score, ratio, margin_gap, reason))
    scored.sort(key=lambda s: s.score)
    return scored[:max_peers]
