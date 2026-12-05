"""Command-line entry point.

    python -m edgarval fetch AAPL --out aapl.csv

Pulls a company's XBRL facts from EDGAR, normalizes them to LTM / latest
balance-sheet line items, and writes a tidy CSV with the full audit trail.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict

import pandas as pd

from .client import EdgarClient
from .comps import CompsModel, build_peer
from .config import Config, ConfigError, resolve_user_agent
from .dcf import HORIZONS, seed_from_target, value
from .facts import parse_company_facts
from .guards import OutOfScope, check_financial_institution, check_taxonomy
from .marketdata import ManualProvider
from .normalize import normalize
from .threestatement import project_three_statement, seed_three_statement
from .tickers import resolve_ticker
from .workbook import write_comps_workbook


def _load_company(client: EdgarClient, ticker: str):
    """Resolve a ticker, run scope guards, and return (cik10, title, facts, sic).
    Raises KeyError (unknown ticker) or OutOfScope."""
    cik10, title = resolve_ticker(ticker, client.company_tickers())
    subs = client.submissions(cik10)
    check_financial_institution(subs.get("sic"))
    facts_payload = client.company_facts(cik10)
    check_taxonomy(facts_payload)
    return cik10, title, parse_company_facts(facts_payload), subs.get("sic")


def _load_by_cik(client: EdgarClient, cik10: str):
    """Load a candidate by CIK for auto-peer evaluation; returns
    (title, facts) or None if out of scope / unusable."""
    try:
        subs = client.submissions(cik10)
        check_financial_institution(subs.get("sic"))
        payload = client.company_facts(cik10)
        check_taxonomy(payload)
        return subs.get("name", ""), parse_company_facts(payload)
    except Exception:
        # one unusable candidate shouldn't abort the whole scan
        return None


def _auto_select_peers(client, target, target_cik, sic, max_candidates, max_peers, size_band):
    """Propose peers for the target from its SIC via size + margin similarity."""
    from .peers import PeerCandidate, select_peers
    from .comps import build_peer
    from .marketdata import ManualProvider

    target_rev = target.value("revenue")
    target_oi = target.value("operating_income")
    if not target_rev or not target_oi:
        print("auto-peers: target missing revenue/operating income; skipping.", file=sys.stderr)
        return []
    target_margin = target_oi / target_rev

    cik_to_ticker = {str(row["cik_str"]).zfill(10): row["ticker"]
                     for row in client.company_tickers().values()}

    pairs = client.companies_by_sic(sic, count=max(max_candidates * 2, 40))
    print(f"auto-peers: SIC {sic} returned {len(pairs)} filers; evaluating up to "
          f"{max_candidates}...", file=sys.stderr)

    from datetime import date

    def _asof(peer):
        r = peer.rows.get("revenue")
        try:
            return date.fromisoformat(r.period_end) if (r and r.period_end) else None
        except ValueError:
            return None

    target_asof = _asof(target)

    cands, built = [], {}
    for cik, name in pairs:
        if cik == target_cik or len(built) >= max_candidates:
            continue
        loaded = _load_by_cik(client, cik)
        if loaded is None:
            continue
        _name, facts = loaded
        tkr = cik_to_ticker.get(cik, cik)
        peer = build_peer(tkr, name or _name, facts, ManualProvider({}))
        rev, oi = peer.value("revenue"), peer.value("operating_income")
        if not rev or not oi:
            continue
        # skip defunct/stale entities (e.g. an old pre-buyout Dell filing)
        cand_asof = _asof(peer)
        if target_asof and cand_asof and (target_asof - cand_asof).days > 450:
            print(f"    (skipping {tkr} — data ends {cand_asof}, stale)", file=sys.stderr)
            continue
        built[cik] = peer
        cands.append(PeerCandidate(cik10=cik, name=name or _name, ticker=tkr,
                                   revenue=rev, ebit_margin=oi / rev))

    ranked = select_peers(target_rev, target_margin, cands, size_band=size_band,
                          max_peers=max_peers, exclude_ciks={target_cik})
    print(f"auto-peers: proposed {len(ranked)} peers (override anytime with --peers):",
          file=sys.stderr)
    for s in ranked:
        print(f"    {s.candidate.ticker:8s} {s.candidate.name[:34]:34s} {s.reason}", file=sys.stderr)
    return [built[s.candidate.cik10] for s in ranked]


def _cmd_comps(args: argparse.Namespace) -> int:
    try:
        config = Config(user_agent=resolve_user_agent(args.user_agent), prefer=args.prefer,
                        use_cache=not args.no_cache)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    client = EdgarClient(config)
    if args.prices:
        provider = ManualProvider.from_file(args.prices)
    else:
        provider = ManualProvider.from_pairs(args.price or [])

    peers_list = [p.strip() for p in (args.peers or "").split(",") if p.strip()]
    if not peers_list and not args.auto_peers:
        print("error: provide --peers TICKER,TICKER or --auto-peers", file=sys.stderr)
        return 1

    # load the target
    try:
        target_cik, title, facts, sic = _load_company(client, args.target)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr); return 1
    except OutOfScope as exc:
        print(f"out of scope ({args.target}): {exc}", file=sys.stderr); return 3
    target = build_peer(args.target, title, facts, provider, prefer=config.prefer)
    for w in target.warnings:
        print(f"warning ({args.target}): {w}", file=sys.stderr)

    # peers: explicit list, or auto-selected from SIC + size + margin
    peer_objs = []
    if peers_list:
        for ticker in peers_list:
            try:
                _cik, ptitle, pfacts, _sic = _load_company(client, ticker)
            except KeyError as exc:
                print(f"error: {exc}", file=sys.stderr); return 1
            except OutOfScope as exc:
                print(f"out of scope ({ticker}): {exc}", file=sys.stderr); return 3
            peer = build_peer(ticker, ptitle, pfacts, provider, prefer=config.prefer)
            for w in peer.warnings:
                print(f"warning ({ticker}): {w}", file=sys.stderr)
            peer_objs.append(peer)
    else:
        peer_objs = _auto_select_peers(client, target, target_cik, sic,
                                       args.max_candidates, args.max_peers, args.size_band)
        if not peer_objs:
            print("auto-peers found no suitable peers; try --peers or a wider "
                  "--max-candidates.", file=sys.stderr)
            return 1

    model = CompsModel(target=target, peers=peer_objs, subtract_sti=not args.keep_sti)
    dcf = None
    if args.dcf:
        dcf = seed_from_target(target, market_price=target.price, subtract_sti=not args.keep_sti)
        for w in dcf.warnings:
            print(f"warning (DCF): {w}", file=sys.stderr)
    ts = None
    if args.three_statement:
        ts = seed_three_statement(target)
        for w in ts.warnings:
            print(f"warning (3-stmt): {w}", file=sys.stderr)
    write_comps_workbook(model, args.out, dcf=dcf, three_stmt=ts, calendarize=args.calendarize)
    extra = "".join([" + DCF/Sensitivity" if dcf else "", " + Model" if ts else "",
                     " + Calendar" if args.calendarize else ""])
    print(f"wrote comps workbook ({len(peer_objs)} peers){extra} -> {args.out}", file=sys.stderr)
    return 0


def _cmd_dcf(args: argparse.Namespace) -> int:
    try:
        config = Config(user_agent=resolve_user_agent(args.user_agent), prefer=args.prefer,
                        use_cache=not args.no_cache)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    client = EdgarClient(config)
    price = None
    if args.price:
        _, _, val_ = args.price.partition("=")
        price = float(val_) if val_ else float(args.price)

    try:
        _cik, title, facts, _sic = _load_company(client, args.target)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OutOfScope as exc:
        print(f"out of scope: {exc}", file=sys.stderr)
        return 3

    provider = ManualProvider({args.target.upper(): price} if price is not None else {})
    target = build_peer(args.target, title, facts, provider, prefer=config.prefer)
    for w in target.warnings:
        print(f"warning: {w}", file=sys.stderr)

    dcf = seed_from_target(target, market_price=price, exit_multiple=args.exit_multiple,
                           subtract_sti=not args.keep_sti)
    for w in dcf.warnings:
        print(f"warning (DCF): {w}", file=sys.stderr)
    ts = None
    if args.three_statement:
        ts = seed_three_statement(target)
        for w in ts.warnings:
            print(f"warning (3-stmt): {w}", file=sys.stderr)

    model = CompsModel(target=target, peers=[], subtract_sti=not args.keep_sti)
    write_comps_workbook(model, args.out, dcf=dcf, three_stmt=ts)
    print(f"wrote DCF workbook{' + Model' if ts else ''} -> {args.out}", file=sys.stderr)

    # console sanity summary via the Python engine (needs a price for WACC)
    if price is not None and dcf.wacc() is not None:
        print(f"  WACC ≈ {dcf.wacc():.2%}  (edit assumptions on the Inputs sheet)", file=sys.stderr)
        print(f"  {'horizon':>7} {'perpetuity':>12} {'exit-mult':>12}", file=sys.stderr)
        for H in HORIZONS:
            try:
                p = value(dcf, H, "perpetuity").implied_price
                e = value(dcf, H, "exit").implied_price
                print(f"  {H:>7} {p:>11,.2f} {e:>11,.2f}", file=sys.stderr)
            except ValueError as exc:
                print(f"  {H:>7}  n/a ({exc})", file=sys.stderr)
    return 0


def _cmd_fetch(args: argparse.Namespace) -> int:
    try:
        user_agent = resolve_user_agent(args.user_agent)
        config = Config(
            user_agent=user_agent,
            prefer=args.prefer,
            use_cache=not args.no_cache,
        )
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    client = EdgarClient(config)

    # ticker -> CIK
    try:
        cik10, title = resolve_ticker(args.ticker, client.company_tickers())
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"{args.ticker.upper()} -> CIK {cik10} ({title})", file=sys.stderr)

    # scope guard: financial institutions (needs SIC from submissions)
    try:
        subs = client.submissions(cik10)
        check_financial_institution(subs.get("sic"))
        facts_payload = client.company_facts(cik10)
        check_taxonomy(facts_payload)
    except OutOfScope as exc:
        print(f"out of scope: {exc}", file=sys.stderr)
        return 3

    facts = parse_company_facts(facts_payload)
    rows, warnings = normalize(facts, prefer=config.prefer)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)

    df = pd.DataFrame([asdict(r) for r in rows])
    df.to_csv(args.out, index=False)
    print(f"wrote {len(rows)} normalized rows -> {args.out}", file=sys.stderr)

    # quick console echo of the headline LTM figures
    for concept in ("revenue", "ebitda", "operating_income", "net_income"):
        hit = next((r for r in rows if r.concept == concept), None)
        if hit and hit.value is not None:
            print(f"  {concept:18s} {hit.value:>18,.0f}  [{hit.confidence}]", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="edgarval")
    sub = p.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch", help="fetch & normalize one ticker to CSV")
    fetch.add_argument("ticker")
    fetch.add_argument("--out", required=True, help="output CSV path")
    fetch.add_argument("--user-agent", default=None,
                       help='SEC User-Agent "Name <email>" (overrides env/config file)')
    fetch.add_argument("--prefer", choices=["as_reported", "restated"],
                       default="as_reported")
    fetch.add_argument("--no-cache", action="store_true",
                       help="bypass the on-disk response cache")
    fetch.set_defaults(func=_cmd_fetch)

    comps = sub.add_parser("comps", help="build a live-formula comps workbook")
    comps.add_argument("--target", required=True, help="target ticker")
    comps.add_argument("--peers", help="comma-separated peer tickers (or use --auto-peers)")
    comps.add_argument("--out", required=True, help="output .xlsx path")
    comps.add_argument("--auto-peers", action="store_true",
                       help="auto-propose peers from SIC + size band + margin similarity")
    comps.add_argument("--max-candidates", type=int, default=25,
                       help="auto-peers: max SIC filers to evaluate (each is an EDGAR fetch)")
    comps.add_argument("--max-peers", type=int, default=8,
                       help="auto-peers: how many peers to keep")
    comps.add_argument("--size-band", type=float, default=3.0,
                       help="auto-peers: revenue within 1/band..band× target (default 3)")
    comps.add_argument("--price", action="append", metavar="TICKER=PRICE",
                       help="supply a share price (repeatable); else left blank on Inputs")
    comps.add_argument("--prices", help="JSON file of {ticker: price}")
    comps.add_argument("--keep-sti", action="store_true",
                       help="do NOT subtract short-term investments in EV (default: subtract)")
    comps.add_argument("--dcf", action="store_true",
                       help="also add DCF + Sensitivity sheets for the target")
    comps.add_argument("--three-statement", action="store_true",
                       help="also add a linked 3-statement Model sheet for the target")
    comps.add_argument("--calendarize", action="store_true",
                       help="align each peer's LTM to a common reference date (Calendar sheet)")
    comps.add_argument("--user-agent", default=None)
    comps.add_argument("--prefer", choices=["as_reported", "restated"], default="as_reported")
    comps.add_argument("--no-cache", action="store_true")
    comps.set_defaults(func=_cmd_comps)

    dcf = sub.add_parser("dcf", help="build a live-formula DCF workbook for one target")
    dcf.add_argument("--target", required=True)
    dcf.add_argument("--out", required=True, help="output .xlsx path")
    dcf.add_argument("--price", help="current share price (TICKER=PRICE or a bare number); "
                                     "needed to compute WACC weights")
    dcf.add_argument("--exit-multiple", type=float, default=12.0,
                     help="seed exit EV/EBITDA multiple (editable input; default 12)")
    dcf.add_argument("--three-statement", action="store_true",
                     help="also add a linked 3-statement Model sheet")
    dcf.add_argument("--keep-sti", action="store_true")
    dcf.add_argument("--user-agent", default=None)
    dcf.add_argument("--prefer", choices=["as_reported", "restated"], default="as_reported")
    dcf.add_argument("--no-cache", action="store_true")
    dcf.set_defaults(func=_cmd_dcf)

    serve = sub.add_parser("serve", help="launch the web UI (enter a ticker in the browser)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--out-dir", default="web_workbooks")
    serve.set_defaults(func=_cmd_serve)
    return p


def _cmd_serve(args: argparse.Namespace) -> int:
    from .webapp import serve
    try:
        serve(host=args.host, port=args.port, out_dir=args.out_dir)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
