"""Deduplication of XBRL facts.

EDGAR reports the same figure many times: a 10-K restates quarters the
10-Qs already reported, and every filing re-prints prior-period comparative
columns. Each is a separate entry with the same (tag, unit, start, end) but
a different accession and filing date.

We group by (tag, unit, start, end) and keep exactly one fact per group:

  * prefer="as_reported" (default) -> the *earliest* filed value, for
    historical comparability (what the company said at the time).
  * prefer="restated"            -> the *latest* filed value (the company's
    most up-to-date view, incorporating restatements).

Ties on filing date are broken toward canonical forms (10-K/10-Q) over
amendments (…/A) and 8-Ks.
"""

from __future__ import annotations

from collections import defaultdict

from .models import Fact


def _form_priority(form: str) -> int:
    """Lower is more authoritative for our purposes."""
    if form in ("10-K", "10-Q"):
        return 0
    if form.endswith("/A"):      # amendments
        return 2
    if form.startswith("8-K"):
        return 3
    return 1                      # other forms (10-K405, 20-F, S-1, ...)


def _pick(group: list[Fact], prefer: str) -> Fact:
    if prefer == "restated":
        # latest filed wins; among equal dates prefer canonical form
        # (max on -priority selects the smallest priority number).
        return max(group, key=lambda f: (f.filed, -_form_priority(f.form)))
    # as_reported: earliest filed wins; among equal dates prefer canonical form.
    return min(group, key=lambda f: (f.filed, _form_priority(f.form)))


def dedupe(facts: list[Fact], prefer: str = "as_reported") -> list[Fact]:
    """Collapse duplicate facts, one survivor per (tag, unit, start, end)."""
    groups: dict[tuple, list[Fact]] = defaultdict(list)
    for f in facts:
        groups[(f.tag, f.unit, f.start, f.end)].append(f)
    return [_pick(g, prefer) for g in groups.values()]
