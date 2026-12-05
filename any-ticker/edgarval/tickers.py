"""Ticker -> CIK resolution.

Ticker symbols get reused across companies; CIKs (Central Index Key) do
not, so everything downstream keys off the CIK. The company_tickers.json
map is {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "..."}, ...}.
"""

from __future__ import annotations


def cik10(cik: int | str) -> str:
    """Zero-pad a CIK to the 10-digit form the API paths require."""
    return str(int(cik)).zfill(10)


def resolve_ticker(ticker: str, tickers_payload: dict) -> tuple[str, str]:
    """Return (cik10, company_title) for a ticker, case-insensitively.

    Raises KeyError if the ticker is not found."""
    want = ticker.strip().upper()
    for row in tickers_payload.values():
        if str(row.get("ticker", "")).upper() == want:
            return cik10(row["cik_str"]), row.get("title", "")
    raise KeyError(f"ticker {ticker!r} not found in SEC company_tickers map")
