"""Orchestration: raw facts -> tidy, audited, normalized line items.

Pipeline per concept:
  1. dedupe facts (as_reported/restated)
  2. resolve which XBRL tag supplies the concept (flag fallbacks)
  3. duration concept  -> compute LTM (trailing twelve months)
     instant concept   -> take the most recent balance-sheet value
  4. fill gaps with derivations (gross_profit, operating_income, total_debt)
     and always-derived EBITDA, each flagged derived=True

Every output row carries its audit trail: the XBRL tag used, the anchoring
accession number and filing date, plus derived and confidence flags.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .concepts import (
    COVER_PAGE_SHARES,
    DERIVATIONS,
    DURATION_CONCEPTS,
    INSTANT_CONCEPTS,
)
from .dedup import dedupe
from .facts import index_by_tag
from .ltm import compute_ltm
from .models import Confidence, Fact
from .resolve import resolve_concept

_CONF_ORDER = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}


def _weaker(a: Confidence, b: Confidence) -> Confidence:
    return a if _CONF_ORDER[a] <= _CONF_ORDER[b] else b


@dataclass
class NormalizedRow:
    concept: str
    period_kind: str          # "LTM" | "instant" | "derived"
    period_end: str           # ISO date, or ""
    value: float | None
    unit: str
    tag: str | None
    taxonomy: str
    accn: str                 # audit: anchoring accession ("derived" for computed)
    filed: str                # audit: filing date of the anchor
    derived: bool
    confidence: str
    method: str               # LTM method / "instant" / derivation formula
    note: str = ""


def _dominant_unit(facts: list[Fact]) -> tuple[str, list[Fact]]:
    """Pick the unit carrying the most facts (e.g. USD for revenue, shares
    for share counts) and return only those facts."""
    by_unit: dict[str, list[Fact]] = {}
    for f in facts:
        by_unit.setdefault(f.unit, []).append(f)
    unit = max(by_unit, key=lambda u: len(by_unit[u]))
    return unit, by_unit[unit]


def normalize(
    facts: list[Fact], prefer: str = "as_reported"
) -> tuple[list[NormalizedRow], list[str]]:
    warnings: list[str] = []
    deduped = dedupe(facts, prefer=prefer)
    idx = index_by_tag(deduped)

    rows: list[NormalizedRow] = []
    values: dict[str, float | None] = {}          # concept -> value (for derivations)
    meta: dict[str, dict] = {}                     # concept -> {unit, period_end}

    # ---- duration concepts: LTM ----------------------------------------
    for concept, candidates in DURATION_CONCEPTS.items():
        res = resolve_concept(concept, candidates, idx)
        if res.tag is None:
            values[concept] = None
            continue
        unit, ufacts = _dominant_unit(res.facts)
        ltm = compute_ltm(ufacts)
        anchor = max(ufacts, key=lambda f: f.end)
        conf = _weaker(res.confidence, ltm.confidence) if ltm.value is not None else Confidence.LOW
        values[concept] = ltm.value
        meta[concept] = {"unit": unit, "period_end": anchor.end.isoformat()}
        rows.append(NormalizedRow(
            concept=concept, period_kind="LTM",
            period_end=anchor.end.isoformat() if ltm.value is not None else "",
            value=ltm.value, unit=unit, tag=res.tag, taxonomy=res.taxonomy,
            accn=anchor.accn, filed=anchor.filed.isoformat(),
            derived=False, confidence=conf.value, method=ltm.method,
            note="; ".join(filter(None, [res.reason if res.fallback_rank > 0 else "", ltm.reason])),
        ))

    # ---- instant concepts: most recent balance-sheet value -------------
    for concept, candidates in INSTANT_CONCEPTS.items():
        res = resolve_concept(concept, candidates, idx)
        if res.tag is None:
            values[concept] = None
            continue
        unit, ufacts = _dominant_unit(res.facts)
        latest = max(ufacts, key=lambda f: f.end)
        values[concept] = latest.val
        meta[concept] = {"unit": unit, "period_end": latest.end.isoformat()}
        rows.append(NormalizedRow(
            concept=concept, period_kind="instant", period_end=latest.end.isoformat(),
            value=latest.val, unit=unit, tag=res.tag, taxonomy=res.taxonomy,
            accn=latest.accn, filed=latest.filed.isoformat(),
            derived=False, confidence=res.confidence.value, method="instant",
            note=res.reason if res.fallback_rank > 0 else "",
        ))

    # ---- cover-page shares (dei) ---------------------------------------
    res = resolve_concept("cover_page_shares", COVER_PAGE_SHARES, idx, taxonomy="dei")
    if res.tag is not None:
        unit, ufacts = _dominant_unit(res.facts)
        latest = max(ufacts, key=lambda f: f.end)
        values["cover_page_shares"] = latest.val
        rows.append(NormalizedRow(
            concept="cover_page_shares", period_kind="instant",
            period_end=latest.end.isoformat(), value=latest.val, unit=unit,
            tag=res.tag, taxonomy="dei", accn=latest.accn,
            filed=latest.filed.isoformat(), derived=False,
            confidence=res.confidence.value, method="instant",
        ))

    # ---- derivations ---------------------------------------------------
    # Only fill a concept by derivation if it wasn't directly reported,
    # EXCEPT ebitda / total_debt which are always assembled.
    always_derive = {"ebitda", "total_debt"}
    for concept, (operands, note) in DERIVATIONS.items():
        if concept not in always_derive and values.get(concept) is not None:
            continue  # a reported value already exists; keep it
        parts = [(values.get(name), sign) for name, sign in operands]
        if any(v is None for v, _ in parts):
            missing = [name for (name, _), (v, _) in zip(operands, parts) if v is None]
            values[concept] = None
            rows.append(NormalizedRow(
                concept=concept, period_kind="derived", period_end="",
                value=None, unit="USD", tag=None, taxonomy="us-gaap",
                accn="derived", filed="", derived=True,
                confidence=Confidence.LOW.value, method=note,
                note=f"cannot derive: missing {', '.join(missing)}",
            ))
            continue
        total = sum(sign * v for v, sign in parts)
        # period_end inherited from the first operand we have metadata for
        pe = next((meta[name]["period_end"] for name, _ in operands if name in meta), "")
        values[concept] = total
        rows.append(NormalizedRow(
            concept=concept, period_kind="derived", period_end=pe, value=total,
            unit="USD", tag=None, taxonomy="us-gaap", accn="derived", filed="",
            derived=True, confidence=Confidence.MEDIUM.value, method=note,
        ))

    _flag_stale_ltm(rows, warnings)
    return rows, warnings


# A trailing-twelve-month figure whose as-of date lags the latest balance
# sheet by more than a quarter usually means the company stopped tagging
# that concept (e.g. AAPL's InterestExpense after FY2023). The number isn't
# wrong, but a HIGH-confidence label on stale data is a trap — flag it.
_STALE_LAG_DAYS = 100


def _flag_stale_ltm(rows: list[NormalizedRow], warnings: list[str]) -> None:
    instant_ends = [
        date.fromisoformat(r.period_end)
        for r in rows
        if r.period_kind == "instant" and r.period_end
    ]
    if not instant_ends:
        return
    latest = max(instant_ends)
    for r in rows:
        if r.period_kind != "LTM" or r.value is None or not r.period_end:
            continue
        lag = (latest - date.fromisoformat(r.period_end)).days
        if lag > _STALE_LAG_DAYS:
            r.note = "; ".join(filter(None, [
                r.note, f"STALE: LTM as-of {r.period_end} lags latest filing {latest.isoformat()} by {lag}d",
            ]))
            # a stale figure can be at most MEDIUM confidence
            if r.confidence == Confidence.HIGH.value:
                r.confidence = Confidence.MEDIUM.value
            warnings.append(
                f"{r.concept}: LTM as-of {r.period_end} lags latest filing "
                f"{latest.isoformat()} by {lag} days (concept likely no longer tagged)"
            )
