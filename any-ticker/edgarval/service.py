"""Service layer: run the full analysis for a ticker and return both
browser-friendly computed numbers and a live-formula Excel workbook.

The Excel model uses formulas (openpyxl can't evaluate them), so for the
web UI we compute the same figures in Python via the existing engines and
return them as plain values to display. The two never diverge because the
Excel formulas mirror these engines (all covered by tests).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from .comps import CompsModel, build_peer
from .dcf import HORIZONS, seed_from_target, value
from .facts import parse_company_facts
from .guards import OutOfScope, check_financial_institution, check_taxonomy
from .marketdata import ChainProvider, LivePriceProvider, ManualProvider
from .threestatement import project_three_statement, seed_three_statement
from .tickers import resolve_ticker
from .workbook import write_comps_workbook


# --------------------------------------------------------------------------
# computed views (plain numbers for the browser)
# --------------------------------------------------------------------------

# key line items surfaced in the UI, in display order
_KEY_ITEMS = [
    ("revenue", "LTM Revenue"), ("ebitda", "LTM EBITDA"),
    ("operating_income", "LTM Operating income"), ("net_income", "LTM Net income"),
    ("cash", "Cash & equivalents"), ("total_debt", "Total debt"),
]


def _financials_view(peer):
    out = []
    for concept, label in _KEY_ITEMS:
        r = peer.rows.get(concept)
        if r is None:
            continue
        out.append({
            "concept": concept, "label": label, "value": r.value,
            "period_end": r.period_end, "confidence": r.confidence,
            "derived": r.derived, "tag": r.tag,
        })
    return out


def _comp_row(peer, subtract_sti):
    rev = peer.value("revenue")
    ebitda = peer.value("ebitda")
    ni = peer.value("net_income")
    shares = peer.value("cover_page_shares")
    row = {"ticker": peer.ticker, "name": peer.name, "price": peer.price,
           "revenue": rev, "ebitda": ebitda, "net_income": ni,
           "ev": None, "ev_revenue": None, "ev_ebitda": None, "pe": None}
    if peer.price and shares and shares > 0:
        equity = peer.price * shares
        sti = (peer.value("short_term_investments") or 0) if subtract_sti else 0
        ev = (equity + (peer.value("total_debt") or 0) + (peer.value("preferred_stock") or 0)
              + (peer.value("noncontrolling_interest") or 0) - (peer.value("cash") or 0) - sti)
        row["ev"] = ev
        row["ev_revenue"] = ev / rev if rev else None
        row["ev_ebitda"] = ev / ebitda if ebitda else None
        row["pe"] = equity / ni if ni else None
    return row


def _comps_view(model: CompsModel):
    subtract = model.subtract_sti
    peers = [_comp_row(p, subtract) for p in model.peers]
    target = _comp_row(model.target, subtract)

    def stat(key, fn):
        vals = [p[key] for p in peers if p.get(key) is not None]
        return fn(vals) if vals else None

    stats = {
        "ev_ebitda": {"median": stat("ev_ebitda", median), "min": stat("ev_ebitda", min),
                      "max": stat("ev_ebitda", max)},
        "ev_revenue": {"median": stat("ev_revenue", median)},
        "pe": {"median": stat("pe", median)},
    }
    # implied target price from peer median EV/EBITDA (reverse the bridge)
    implied = None
    med = stats["ev_ebitda"]["median"]
    tgt_ebitda = model.target.value("ebitda")
    tgt_shares = model.target.value("cover_page_shares")
    if med and tgt_ebitda and tgt_shares:
        sti = (model.target.value("short_term_investments") or 0) if subtract else 0
        implied_ev = med * tgt_ebitda
        implied_equity = (implied_ev - (model.target.value("total_debt") or 0)
                          - (model.target.value("preferred_stock") or 0)
                          - (model.target.value("noncontrolling_interest") or 0)
                          + (model.target.value("cash") or 0) + sti)
        implied = implied_equity / tgt_shares
    return {"target": target, "peers": peers, "stats": stats, "implied_price": implied}


def _dcf_view(target, price, subtract_sti):
    a = seed_from_target(target, market_price=price, subtract_sti=subtract_sti)
    wacc = a.wacc()
    view = {"wacc": wacc, "warnings": a.warnings, "horizons": [], "range": None,
            "assumptions": {"growth": a.growth, "ebit_margin": a.ebit_margin,
                            "tax_rate": a.tax_rate, "terminal_g": a.terminal_g,
                            "cost_of_equity": a.cost_of_equity}}
    if wacc is None:
        return view
    prices = []
    for H in HORIZONS:
        row = {"horizon": H, "perpetuity": None, "exit": None}
        for method in ("perpetuity", "exit"):
            try:
                v = value(a, H, method)
                row[method] = v.implied_price
                prices.append(v.implied_price)
            except ValueError as exc:
                row[f"{method}_error"] = str(exc)
        view["horizons"].append(row)
    if prices:
        view["range"] = {"min": min(prices), "mean": sum(prices) / len(prices), "max": max(prices)}
    return view


def _three_statement_view(target):
    a = seed_three_statement(target)
    rows = project_three_statement(a)
    return {"warnings": a.warnings, "years": [
        {"year": y.year, "revenue": y.revenue, "ebit": y.ebit, "net_income": y.net_income,
         "cfo": y.cfo, "cash": y.cash, "debt": a.term_debt0 + y.revolver, "equity": y.equity,
         "balance_error": y.balance_error}
        for y in rows]}


# --------------------------------------------------------------------------
# orchestration
# --------------------------------------------------------------------------

@dataclass
class AnalysisResult:
    ticker: str
    company: str
    view: dict
    workbook_path: str
    warnings: list[str] = field(default_factory=list)


def _load(client, ticker):
    cik, title = resolve_ticker(ticker, client.company_tickers())
    subs = client.submissions(cik)
    check_financial_institution(subs.get("sic"))
    payload = client.company_facts(cik)
    check_taxonomy(payload)
    return cik, title, parse_company_facts(payload), subs.get("sic")


def run_analysis(client, ticker, *, price=None, peer_specs=None, auto_peers=False,
                 auto_price=False, dcf=True, three_statement=False, calendarize=False,
                 prefer="as_reported", subtract_sti=True, out_dir=".",
                 max_candidates=25, max_peers=8, size_band=3.0) -> AnalysisResult:
    """Full pipeline for one ticker. Raises KeyError / OutOfScope on bad input.

    When ``auto_price`` is set, any price the user didn't supply is fetched
    live (Stooq → Yahoo); user-supplied prices always win."""
    from pathlib import Path

    warnings: list[str] = []
    cik, title, facts, sic = _load(client, ticker)

    # prices: target + any "TICKER=PRICE" peer specs
    prices = {}
    if price is not None:
        prices[ticker.upper()] = price
    peer_tickers = []
    for spec in (peer_specs or []):
        if "=" in spec:
            tk, val_ = spec.split("=", 1)
            peer_tickers.append(tk.strip())
            if val_.strip():
                prices[tk.strip().upper()] = float(val_)
        else:
            peer_tickers.append(spec.strip())
    manual_tickers = set(prices)
    provider = ChainProvider(prices, LivePriceProvider()) if auto_price else ManualProvider(prices)

    target = build_peer(ticker, title, facts, provider, prefer=prefer)
    warnings += [f"{ticker.upper()}: {w}" for w in target.warnings]

    peer_objs = []
    if peer_tickers:
        for tk in peer_tickers:
            try:
                _c, ptitle, pfacts, _s = _load(client, tk)
            except (KeyError, OutOfScope) as exc:
                warnings.append(f"peer {tk} skipped: {exc}")
                continue
            peer_objs.append(build_peer(tk, ptitle, pfacts, provider, prefer=prefer))
    elif auto_peers:
        peer_objs, msgs = auto_select_peers(client, target, cik, sic,
                                            max_candidates, max_peers, size_band, prefer)
        warnings += msgs

    # auto-selected peers are built with no price provider (fast) — fetch
    # their prices now, only for the handful that were actually selected
    if auto_price:
        for p in peer_objs:
            if p.price is None:
                p.price = provider.price(p.ticker)
    fetched = [f"{p.ticker} ${p.price:,.2f}" for p in [target, *peer_objs]
               if auto_price and p.ticker not in manual_tickers and p.price is not None]
    if fetched:
        warnings.append("auto-fetched prices (Stooq/Yahoo): " + ", ".join(fetched))
    if auto_price and target.price is None:
        warnings.append(f"could not auto-fetch a price for {ticker.upper()}; enter it manually for the DCF")

    model = CompsModel(target=target, peers=peer_objs, subtract_sti=subtract_sti)

    # build the workbook
    dcf_seed = seed_from_target(target, market_price=target.price, subtract_sti=subtract_sti) if dcf else None
    ts_seed = seed_three_statement(target) if three_statement else None
    out_path = str(Path(out_dir) / f"{ticker.upper()}_model.xlsx")
    write_comps_workbook(model, out_path, dcf=dcf_seed, three_stmt=ts_seed, calendarize=calendarize)

    # computed views for the browser
    view = {
        "as_of": target.rows["revenue"].period_end if "revenue" in target.rows else None,
        "price": target.price,
        "price_auto": bool(auto_price and ticker.upper() not in manual_tickers and target.price is not None),
        "financials": _financials_view(target),
        "comps": _comps_view(model) if peer_objs else None,
        "dcf": _dcf_view(target, target.price, subtract_sti) if dcf else None,
        "three_statement": _three_statement_view(target) if three_statement else None,
    }
    return AnalysisResult(ticker=ticker.upper(), company=title, view=view,
                          workbook_path=out_path, warnings=warnings)


def auto_select_peers(client, target, target_cik, sic, max_candidates, max_peers,
                      size_band, prefer="as_reported"):
    """Propose peers from SIC + size + margin. Returns (peer_objs, messages)."""
    from datetime import date
    from .peers import PeerCandidate, select_peers

    msgs: list[str] = []
    target_rev = target.value("revenue")
    target_oi = target.value("operating_income")
    if not target_rev or not target_oi:
        return [], ["auto-peers: target missing revenue/operating income"]
    target_margin = target_oi / target_rev

    cik_to_ticker = {str(row["cik_str"]).zfill(10): row["ticker"]
                     for row in client.company_tickers().values()}

    def _asof(peer):
        r = peer.rows.get("revenue")
        try:
            return date.fromisoformat(r.period_end) if (r and r.period_end) else None
        except (ValueError, AttributeError):
            return None

    target_asof = _asof(target)
    pairs = client.companies_by_sic(sic, count=max(max_candidates * 2, 40))
    msgs.append(f"auto-peers: SIC {sic} returned {len(pairs)} filers; evaluating up to {max_candidates}")

    cands, built = [], {}
    for cik, name in pairs:
        if cik == target_cik or len(built) >= max_candidates:
            continue
        try:
            subs = client.submissions(cik)
            check_financial_institution(subs.get("sic"))
            payload = client.company_facts(cik)
            check_taxonomy(payload)
            facts = parse_company_facts(payload)
        except Exception:
            continue
        tkr = cik_to_ticker.get(cik, cik)
        peer = build_peer(tkr, name, facts, ManualProvider({}), prefer=prefer)
        rev, oi = peer.value("revenue"), peer.value("operating_income")
        if not rev or not oi:
            continue
        cand_asof = _asof(peer)
        if target_asof and cand_asof and (target_asof - cand_asof).days > 450:
            continue
        built[cik] = peer
        cands.append(PeerCandidate(cik10=cik, name=name, ticker=tkr,
                                   revenue=rev, ebit_margin=oi / rev))

    # Widen the size band automatically until peers appear — a mega-cap like
    # NVDA/AAPL has almost nothing within 3x, so start there and back off.
    bands = [b for b in sorted({size_band, 6.0, 15.0, 40.0, 100.0}) if b >= size_band]
    ranked = []
    for b in bands:
        ranked = select_peers(target_rev, target_margin, cands, size_band=b,
                              max_peers=max_peers, exclude_ciks={target_cik})
        if ranked:
            if b != size_band:
                msgs.append(f"auto-peers: no peers within {size_band:g}x revenue; "
                            f"widened the size band to {b:g}x")
            break
    if not ranked:
        msgs.append("auto-peers: no comparable peers found even at a wide size band; "
                    "try entering peers manually")
    else:
        msgs.append(f"auto-peers: selected {len(ranked)} peers")
    return [built[s.candidate.cik10] for s in ranked], msgs
