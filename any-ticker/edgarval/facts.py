"""Parse a companyfacts JSON payload into a flat list of Fact objects.

The payload nests taxonomy -> tag -> units -> unit -> [entries]. We flatten
it, tagging each entry with the taxonomy/tag/unit it lived under. Instant
facts (balance sheet) have no ``start`` key; duration facts have both.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from .models import Fact


def _parse_date(s: str | None) -> date | None:
    return None if s is None else date.fromisoformat(s)


def parse_company_facts(payload: dict) -> list[Fact]:
    """Flatten a /api/xbrl/companyfacts response into Fact objects."""
    facts: list[Fact] = []
    all_facts = payload.get("facts", {})
    for taxonomy, tags in all_facts.items():
        for tag, tag_body in tags.items():
            units = tag_body.get("units", {})
            for unit, entries in units.items():
                for e in entries:
                    val = e.get("val")
                    if val is None:
                        continue  # nothing usable
                    facts.append(
                        Fact(
                            tag=tag,
                            taxonomy=taxonomy,
                            unit=unit,
                            val=float(val),
                            end=_parse_date(e["end"]),
                            start=_parse_date(e.get("start")),
                            accn=e.get("accn", ""),
                            form=e.get("form", ""),
                            filed=_parse_date(e.get("filed")) or _parse_date(e["end"]),
                            fy=e.get("fy"),
                            fp=e.get("fp"),
                            frame=e.get("frame"),
                        )
                    )
    return facts


def index_by_tag(facts: list[Fact]) -> dict[tuple[str, str], list[Fact]]:
    """Group facts by (taxonomy, tag) for the resolver."""
    idx: dict[tuple[str, str], list[Fact]] = defaultdict(list)
    for f in facts:
        idx[(f.taxonomy, f.tag)].append(f)
    return idx
