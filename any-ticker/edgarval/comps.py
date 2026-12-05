"""Comparable-company analysis: assemble the data; the *math* lives in
Excel formulas (see workbook.py), never as precomputed values.

This module only gathers, per company, the normalized figures the EV build
and multiples need. The Excel writer turns them into live formulas so a
reviewer can change an input and watch the model recalculate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .calendarize import Quarter, latest_quarter
from .concepts import DURATION_CONCEPTS
from .dedup import dedupe
from .facts import index_by_tag
from .marketdata import MarketDataProvider
from .normalize import NormalizedRow, normalize
from .models import Fact
from .resolve import resolve_concept

# concepts for which we grab the latest standalone quarter (for calendarization)
_QUARTER_CONCEPTS = ["revenue", "operating_income", "dep_amort", "net_income"]

# Concepts the comps EV build + multiples reference.
COMPS_CONCEPTS = [
    # LTM flows
    "revenue", "ebitda", "net_income",
    # balance-sheet items for the EV bridge
    "cash", "short_term_investments", "total_debt",
    "preferred_stock", "noncontrolling_interest",
    # share count
    "cover_page_shares",
]


@dataclass
class PeerData:
    ticker: str
    name: str
    price: float | None                       # from the market-data provider
    rows: dict[str, NormalizedRow]            # concept -> normalized row
    warnings: list[str] = field(default_factory=list)
    quarters: dict[str, Quarter | None] = field(default_factory=dict)  # latest quarter per concept

    def row(self, concept: str) -> NormalizedRow | None:
        return self.rows.get(concept)

    def value(self, concept: str) -> float | None:
        r = self.rows.get(concept)
        return r.value if r else None


@dataclass
class CompsModel:
    target: PeerData
    peers: list[PeerData]
    subtract_sti: bool = True                 # EV toggle (Inputs cell, editable)

    @property
    def companies(self) -> list[PeerData]:
        """Every company that gets a Data block, target first."""
        return [self.target, *self.peers]


def build_peer(
    ticker: str,
    name: str,
    facts: list[Fact],
    provider: MarketDataProvider,
    prefer: str = "as_reported",
) -> PeerData:
    rows, warnings = normalize(facts, prefer=prefer)
    row_map = {r.concept: r for r in rows}

    # latest standalone quarter per concept, for calendarization run-rates
    idx = index_by_tag(dedupe(facts, prefer=prefer))
    quarters: dict[str, Quarter | None] = {}
    for concept in _QUARTER_CONCEPTS:
        res = resolve_concept(concept, DURATION_CONCEPTS[concept], idx)
        quarters[concept] = latest_quarter(res.facts) if res.tag else None

    return PeerData(
        ticker=ticker.upper(), name=name, price=provider.price(ticker),
        rows=row_map, warnings=warnings, quarters=quarters,
    )
