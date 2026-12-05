"""Market-data providers: share price and share count.

Comps need a *current* share price and share count, which XBRL filings do
not carry. The brief requires this be pluggable behind an interface so a
live source (a paid feed, a scraper, an API) can drop in later without
touching the comps or Excel code.

v1 ships a ManualProvider: prices are supplied by the user (CLI flag or a
JSON file) and land in blue input cells on the Inputs sheet, where they
remain live — edit the price in Excel and every multiple recalculates.
Share count defaults to the EDGAR cover-page count but is itself an
editable input.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

import requests


class MarketDataProvider(Protocol):
    """Anything that can supply a share price for a ticker.

    ``price`` returns None when the provider has no value — the workbook
    then leaves a blank blue input cell for the user to fill in, rather
    than fabricating a number.
    """

    def price(self, ticker: str) -> float | None: ...


class ManualProvider:
    """User-supplied prices, keyed by ticker (case-insensitive)."""

    def __init__(self, prices: dict[str, float] | None = None):
        self._prices = {k.upper(): float(v) for k, v in (prices or {}).items()}

    @classmethod
    def from_file(cls, path: str | Path) -> "ManualProvider":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)

    @classmethod
    def from_pairs(cls, pairs: list[str]) -> "ManualProvider":
        """Parse ["AAPL=210.5", "MSFT=430"] into a provider."""
        prices: dict[str, float] = {}
        for pair in pairs:
            if "=" not in pair:
                raise ValueError(f"expected TICKER=PRICE, got {pair!r}")
            tkr, val = pair.split("=", 1)
            prices[tkr.strip()] = float(val)
        return cls(prices)

    def price(self, ticker: str) -> float | None:
        return self._prices.get(ticker.upper())


# --------------------------------------------------------------------------
# live provider — fetch the current price from free, keyless endpoints
# --------------------------------------------------------------------------

def parse_stooq_csv(text: str) -> float | None:
    """Stooq CSV: header + one data row 'Symbol,Date,Time,Open,High,Low,Close,Volume'.
    Returns the close, or None if the symbol wasn't found (fields come back 'N/D')."""
    lines = [ln for ln in text.strip().splitlines() if ln]
    if len(lines) < 2:
        return None
    cols = lines[1].split(",")
    if len(cols) < 7:
        return None
    try:
        return float(cols[6])          # Close
    except ValueError:
        return None                    # 'N/D' for an unknown ticker


def parse_yahoo_json(payload: dict) -> float | None:
    """Pull regularMarketPrice from a Yahoo chart response."""
    try:
        return float(payload["chart"]["result"][0]["meta"]["regularMarketPrice"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


class LivePriceProvider:
    """Fetch the latest price from Stooq (primary) then Yahoo Finance
    (fallback). No API key. Failures return None so callers fall back to a
    manual price rather than crashing. Caches within its lifetime."""

    def __init__(self, session=None, timeout: float = 10.0):
        self._session = session or requests.Session()
        self._session.headers.setdefault("User-Agent", "edgarval/0.1 (research tool)")
        self._timeout = timeout
        self._cache: dict[str, float | None] = {}

    def price(self, ticker: str) -> float | None:
        t = ticker.upper()
        if t in self._cache:
            return self._cache[t]
        p = self._stooq(t)
        if p is None:
            p = self._yahoo(t)
        self._cache[t] = p
        return p

    def _stooq(self, t: str) -> float | None:
        try:
            url = f"https://stooq.com/q/l/?s={t.lower()}.us&f=sd2t2ohlcv&h&e=csv"
            r = self._session.get(url, timeout=self._timeout)
            if r.status_code == 200:
                return parse_stooq_csv(r.text)
        except requests.RequestException:
            pass
        return None

    def _yahoo(self, t: str) -> float | None:
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{t}"
            r = self._session.get(url, timeout=self._timeout,
                                  headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200:
                return parse_yahoo_json(r.json())
        except (requests.RequestException, ValueError):
            pass
        return None


class ChainProvider:
    """Manual prices first (user-supplied always win), then a live lookup."""

    def __init__(self, manual: dict[str, float] | None, live: MarketDataProvider):
        self._manual = {k.upper(): float(v) for k, v in (manual or {}).items()}
        self._live = live

    def price(self, ticker: str) -> float | None:
        t = ticker.upper()
        if t in self._manual:
            return self._manual[t]
        return self._live.price(t)
