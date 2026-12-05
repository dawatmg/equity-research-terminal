"""Scope guards — fail loudly rather than produce wrong numbers.

v1 covers non-financial US GAAP filers with post-2009 XBRL data. Each guard
here detects an out-of-scope condition described in the brief and refuses,
with a message explaining why the tool won't value this company.
"""

from __future__ import annotations


class OutOfScope(Exception):
    """Raised when a company cannot be validly handled by v1."""


def check_financial_institution(sic: str | int | None) -> None:
    """Banks and insurers (SIC 6000-6799) cannot be valued with EV/EBITDA
    or a standard unlevered DCF — for them debt is raw material, not
    financing. Refuse."""
    if sic is None:
        return  # unknown SIC: warn elsewhere, don't hard-fail here
    try:
        code = int(sic)
    except (TypeError, ValueError):
        return
    if 6000 <= code <= 6799:
        raise OutOfScope(
            f"SIC {code} is a financial institution (banks/insurers, 6000-6799). "
            "EV/EBITDA and unlevered DCF do not apply; this tool refuses to "
            "value it rather than emit misleading numbers."
        )


def check_taxonomy(facts_payload: dict) -> None:
    """v1 is us-gaap only. Foreign private issuers reporting under
    ifrs-full are out of scope — detect and fail loudly."""
    taxonomies = set(facts_payload.get("facts", {}).keys())
    has_us_gaap = "us-gaap" in taxonomies
    has_ifrs = "ifrs-full" in taxonomies
    if has_ifrs and not has_us_gaap:
        raise OutOfScope(
            "Filer reports under ifrs-full, not us-gaap. IFRS mapping is out "
            "of scope for v1; refusing rather than mis-tagging line items."
        )


def warn_pre_2009(warnings: list[str], earliest_year: int | None) -> None:
    """XBRL tagging phased in around 2009; earlier data is unavailable.
    This is advisory, not fatal."""
    if earliest_year is not None and earliest_year < 2009:
        warnings.append(
            f"data requested reaches {earliest_year}; XBRL began ~2009, so "
            "pre-2009 periods will be missing."
        )
