"""Small JSON contract around edgarval's existing SEC-to-Excel service.

Install the MIT-licensed `edgarval` package first. Set EDGARVAL_USER_AGENT to a
real identifying contact (SEC requirement); never put that contact in source.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

from edgarval.client import EdgarClient
from edgarval.config import Config, ConfigError, resolve_user_agent
from edgarval.guards import OutOfScope
from edgarval.service import run_analysis
from edgarval.tickers import resolve_ticker

TICKER = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")


def build(ticker: str, out_dir: str, *, price: float | None = None,
          client=None, auto_price: bool = False) -> dict:
    symbol = ticker.strip().upper()
    if not TICKER.fullmatch(symbol):
        return {"ok": False, "ticker": symbol, "error": "Enter a valid US ticker symbol."}
    if price is not None and (not math.isfinite(price) or price <= 0):
        return {"ok": False, "ticker": symbol, "error": "Price must be positive."}
    try:
        if client is None:
            client = EdgarClient(Config(user_agent=resolve_user_agent()))
        cik, _ = resolve_ticker(symbol, client.company_tickers())
        sic = str(client.submissions(cik).get("sic") or "").strip()
        if not sic.isdigit():
            return {"ok": False, "ticker": symbol,
                    "error": "Industry classification is missing; model withheld."}
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        result = run_analysis(client, symbol, price=price, auto_price=auto_price,
                              dcf=True, three_statement=True, out_dir=str(target))
        statement = result.view.get("three_statement") or {}
        live_price = result.view.get("price")
        if live_price is None or not math.isfinite(live_price) or live_price <= 0:
            Path(result.workbook_path).unlink(missing_ok=True)
            return {"ok": False, "ticker": symbol,
                "error": "A positive market reference is required for valuation. The service does not verify its timestamp."}
        dcf_view = result.view.get("dcf") or {}
        if not math.isfinite(dcf_view.get("wacc") or float("nan")) or not dcf_view.get("range"):
            Path(result.workbook_path).unlink(missing_ok=True)
            return {"ok": False, "ticker": symbol,
                    "error": "DCF inputs are incomplete; model withheld."}
        years = statement.get("years") or []
        if not years or any(abs(y["balance_error"]) > 0.01 for y in years):
            Path(result.workbook_path).unlink(missing_ok=True)
            return {"ok": False, "ticker": symbol,
                    "error": "Three-statement verification failed; model withheld."}
        return {"ok": True, "ticker": result.ticker, "company": result.company,
                "source_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json",
                "view": result.view, "workbook": Path(result.workbook_path).name,
                "warnings": [*result.warnings, "Market reference timestamp not verified by this service."]}
    except (ConfigError, KeyError, OutOfScope, ValueError) as exc:
        return {"ok": False, "ticker": symbol, "error": str(exc)}
    except Exception as exc:
        # Unknown transport or provider failure is a failure, never a blank model.
        return {"ok": False, "ticker": symbol,
                "error": f"Data or model service failed ({type(exc).__name__}). Retry later."}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("Usage: python adapter.py TICKER OUTPUT_DIR [PRICE]")
    p = float(sys.argv[3]) if len(sys.argv) > 3 else None
    answer = build(sys.argv[1], sys.argv[2], price=p, auto_price=p is None)
    print(json.dumps(answer, indent=2))
    raise SystemExit(0 if answer["ok"] else 1)
