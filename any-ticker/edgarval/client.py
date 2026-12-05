"""EDGAR HTTP client: rate limiting, disk cache, and retry with backoff.

SEC rules we honor here:
  * a descriptive User-Agent is mandatory (enforced in Config);
  * requests are capped at 10/s — we default to 8/s via a token bucket;
  * companyfacts payloads reach tens of MB, so responses are cached to
    disk (keyed by CIK + date) and not refetched during development;
  * 429 and 5xx responses are retried with exponential backoff.

No network calls happen in tests — the client is only exercised live.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .config import Config

BASE = "https://data.sec.gov"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
BROWSE_EDGAR = "https://www.sec.gov/cgi-bin/browse-edgar"


class TokenBucket:
    """Simple monotonic-clock token bucket. acquire() blocks until a token
    is available, capping the sustained request rate."""

    def __init__(self, rate_per_sec: float, capacity: float | None = None):
        self.rate = rate_per_sec
        self.capacity = capacity if capacity is not None else rate_per_sec
        self._tokens = self.capacity
        self._last = time.monotonic()

    def acquire(self) -> None:
        while True:
            now = time.monotonic()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
            self._last = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return
            time.sleep((1.0 - self._tokens) / self.rate)


class EdgarClient:
    def __init__(self, config: Config):
        self.config = config
        self.bucket = TokenBucket(config.rate_limit_per_sec)
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.user_agent,
            "Accept-Encoding": "gzip, deflate",
        })
        config.cache_dir.mkdir(parents=True, exist_ok=True)

    # -- caching ----------------------------------------------------------
    def _cache_path(self, key: str) -> Path:
        # date-stamped so a day-old giant payload is reused, but the cache
        # naturally refreshes across days.
        stamp = time.strftime("%Y%m%d")
        safe = key.replace("/", "_")
        return self.config.cache_dir / f"{safe}_{stamp}.json"

    def _get_json(self, url: str, cache_key: str) -> dict:
        path = self._cache_path(cache_key)
        if self.config.use_cache and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        data = self._fetch_with_retry(url)
        path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def _get_text(self, url: str, cache_key: str, params: dict | None = None) -> str:
        path = self.config.cache_dir / f"{cache_key.replace('/', '_')}_{time.strftime('%Y%m%d')}.txt"
        if self.config.use_cache and path.exists():
            return path.read_text(encoding="utf-8", errors="replace")
        text = self._fetch_text_with_retry(url, params)
        path.write_text(text, encoding="utf-8")
        return text

    def _fetch_text_with_retry(self, url: str, params: dict | None) -> str:
        backoff = 1.0
        for _ in range(self.config.max_retries):
            self.bucket.acquire()
            try:
                resp = self.session.get(url, params=params, timeout=self.config.request_timeout)
            except requests.RequestException:
                time.sleep(backoff); backoff *= 2; continue
            if resp.status_code == 200:
                return resp.text
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                time.sleep(backoff); backoff *= 2; continue
            resp.raise_for_status()
        raise RuntimeError(f"Failed to fetch {url} after {self.config.max_retries} attempts")

    # -- fetching ---------------------------------------------------------
    def _fetch_with_retry(self, url: str) -> dict:
        backoff = 1.0
        last_exc: Exception | None = None
        for attempt in range(self.config.max_retries):
            self.bucket.acquire()
            try:
                resp = self.session.get(url, timeout=self.config.request_timeout)
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(backoff)
                backoff *= 2
                continue
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                # transient — back off and retry
                time.sleep(backoff)
                backoff *= 2
                continue
            resp.raise_for_status()  # 4xx (not 429): permanent, surface it
        raise RuntimeError(
            f"Failed to fetch {url} after {self.config.max_retries} attempts"
            + (f": {last_exc}" if last_exc else " (last status was retryable)")
        )

    # -- endpoints --------------------------------------------------------
    def company_facts(self, cik10: str) -> dict:
        url = f"{BASE}/api/xbrl/companyfacts/CIK{cik10}.json"
        return self._get_json(url, f"companyfacts_{cik10}")

    def submissions(self, cik10: str) -> dict:
        url = f"{BASE}/submissions/CIK{cik10}.json"
        return self._get_json(url, f"submissions_{cik10}")

    def company_tickers(self) -> dict:
        return self._get_json(TICKERS_URL, "company_tickers")

    def companies_by_sic(self, sic: str | int, count: int = 40) -> list[tuple[str, str]]:
        """List (cik10, name) of filers under a SIC code, via browse-edgar."""
        from .peers import parse_company_list
        params = {"action": "getcompany", "SIC": str(sic), "type": "10-K",
                  "dateb": "", "owner": "include", "count": str(count), "output": "atom"}
        text = self._get_text(f"{BROWSE_EDGAR}", f"sic_{sic}_{count}", params=params)
        return parse_company_list(text)
