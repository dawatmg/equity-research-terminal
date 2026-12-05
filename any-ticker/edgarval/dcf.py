"""Discounted-cash-flow engine.

Two representations of the same model live in this project:

  * this module — a pure-Python engine used to seed assumptions from the
    filings, to sanity-check numbers, and to unit-test the math;
  * workbook.py — the same model as *live Excel formulas*.

Keep them in lockstep. The formulas are the deliverable; this engine is how
we know they're right (openpyxl cannot evaluate formulas).

Model (standard single-stage DCF):
    UFCF = EBIT*(1-tax) + D&A - CapEx - dNWC
Drivers are projected as ratios of revenue held flat from the LTM actuals;
revenue grows at a single assumed rate. Terminal value by both perpetuity
growth and exit multiple. Mid-year discounting by default.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# ---- defaults (all become editable blue Inputs cells) ---------------------
DEFAULT_GROWTH = 0.06          # revenue growth per year
DEFAULT_RF = 0.045             # risk-free rate
DEFAULT_ERP = 0.05             # equity risk premium
DEFAULT_BETA = 1.10
DEFAULT_COST_OF_DEBT = 0.05
DEFAULT_TERMINAL_G = 0.025
DEFAULT_EXIT_MULTIPLE = 12.0
DEFAULT_TAX = 0.21             # fallback if it can't be derived

HORIZONS = [5, 7, 10]
SENSITIVITY_HORIZON = 5
MAX_YEARS = 10


@dataclass
class DcfAssumptions:
    # projection drivers (seeded from LTM, all editable)
    base_revenue: float
    growth: float
    ebit_margin: float
    tax_rate: float
    da_pct: float                 # D&A as % of revenue
    capex_pct: float              # CapEx as % of revenue
    nwc_pct: float                # operating NWC as % of revenue
    # discount-rate inputs
    rf: float
    erp: float
    beta: float
    cost_of_debt: float
    # terminal
    terminal_g: float
    exit_multiple: float
    midyear: bool
    # bridge / market
    shares: float
    market_price: float | None    # current price -> WACC weights & market cap
    total_debt: float
    preferred: float
    nci: float
    cash: float
    sti: float
    subtract_sti: bool
    # provenance
    warnings: list[str] = field(default_factory=list)

    # -- derived -----------------------------------------------------------
    @property
    def cost_of_equity(self) -> float:
        return self.rf + self.beta * self.erp

    @property
    def market_cap(self) -> float | None:
        if self.market_price is None:
            return None
        return self.market_price * self.shares

    def wacc(self) -> float | None:
        e = self.market_cap
        if e is None:
            return None
        d = self.total_debt
        tot = e + d
        if tot <= 0:
            return None
        we, wd = e / tot, d / tot
        return we * self.cost_of_equity + wd * self.cost_of_debt * (1 - self.tax_rate)

    @property
    def net_debt(self) -> float:
        sti = self.sti if self.subtract_sti else 0.0
        return self.total_debt + self.preferred + self.nci - self.cash - sti


@dataclass
class YearProjection:
    year: int
    revenue: float
    ebit: float
    nopat: float
    da: float
    capex: float
    dnwc: float
    ufcf: float
    ebitda: float


def project(a: DcfAssumptions, years: int = MAX_YEARS) -> list[YearProjection]:
    rows: list[YearProjection] = []
    prev_nwc = a.base_revenue * a.nwc_pct       # NWC at t=0
    rev = a.base_revenue
    for t in range(1, years + 1):
        rev = rev * (1 + a.growth)
        ebit = rev * a.ebit_margin
        nopat = ebit * (1 - a.tax_rate)
        da = rev * a.da_pct
        capex = rev * a.capex_pct
        nwc = rev * a.nwc_pct
        dnwc = nwc - prev_nwc                    # increase consumes cash
        prev_nwc = nwc
        ufcf = nopat + da - capex - dnwc
        rows.append(YearProjection(t, rev, ebit, nopat, da, capex, dnwc, ufcf, ebit + da))
    return rows


def _discount_factor(a: DcfAssumptions, wacc: float, t: int) -> float:
    offset = 0.5 if a.midyear else 0.0
    return 1.0 / (1 + wacc) ** (t - offset)


@dataclass
class Valuation:
    horizon: int
    method: str                 # "perpetuity" | "exit"
    wacc: float
    pv_explicit: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    implied_price: float
    cross_check: float          # implied exit multiple (perpetuity) or implied g (exit)


def value(a: DcfAssumptions, horizon: int, method: str, wacc: float | None = None) -> Valuation:
    """Value the target at a given horizon and terminal method.

    ``wacc`` overrides the computed WACC (used by the sensitivity grid).
    """
    w = wacc if wacc is not None else a.wacc()
    if w is None:
        raise ValueError("WACC is undefined (no market price for equity weight)")

    proj = project(a, horizon)
    pv_explicit = sum(p.ufcf * _discount_factor(a, w, p.year) for p in proj)
    last = proj[-1]

    if method == "perpetuity":
        if w <= a.terminal_g:
            raise ValueError(f"WACC ({w:.3%}) must exceed terminal growth ({a.terminal_g:.3%})")
        tv = last.ufcf * (1 + a.terminal_g) / (w - a.terminal_g)
        cross = tv / last.ebitda                        # implied exit multiple
    elif method == "exit":
        tv = last.ebitda * a.exit_multiple
        # implied perpetuity g that would produce this TV
        cross = (w * tv - last.ufcf) / (tv + last.ufcf)
    else:
        raise ValueError(f"unknown method {method!r}")

    pv_tv = tv / (1 + w) ** horizon
    ev = pv_explicit + pv_tv
    equity = ev - a.net_debt
    price = equity / a.shares
    return Valuation(horizon, method, w, pv_explicit, tv, pv_tv, ev, equity, price, cross)


def seed_from_target(target, *, market_price=None, exit_multiple=DEFAULT_EXIT_MULTIPLE,
                     subtract_sti=True) -> DcfAssumptions:
    """Build assumptions from a normalized target company (comps.PeerData).

    Ratios are seeded from LTM actuals; missing pieces fall back with a
    warning rather than silently guessing.
    """
    warnings: list[str] = []

    def v(concept, default=0.0, required=False, label=None):
        r = target.rows.get(concept)
        if r is not None and r.value is not None:
            return r.value
        if required:
            warnings.append(f"{label or concept}: missing — DCF may be unreliable")
        return default

    rev = v("revenue", required=True, label="revenue")
    ebit = v("operating_income", required=True, label="operating income")
    da = v("dep_amort")
    capex = v("capex")
    ebitda = v("ebitda")
    tax_exp = v("tax_expense")
    pretax = v("pretax_income")

    # derive effective tax rate, clamped & flagged
    if pretax and pretax > 0:
        tax_rate = tax_exp / pretax
        if not (0.0 <= tax_rate <= 0.35):
            warnings.append(f"effective tax rate {tax_rate:.1%} outside 0–35%; clamped")
            tax_rate = min(max(tax_rate, 0.0), 0.35)
    else:
        tax_rate = DEFAULT_TAX
        warnings.append(f"could not derive tax rate (pretax income missing/non-positive); using {DEFAULT_TAX:.0%}")

    # operating net working capital = (CA - cash - STI) - (CL - current debt)
    ca = v("current_assets"); cash = v("cash"); sti = v("short_term_investments")
    cl = v("current_liabilities"); cd = v("current_debt")
    nwc = (ca - cash - sti) - (cl - cd)

    shares = v("cover_page_shares", required=True, label="share count")
    rev = rev or 1.0  # avoid divide-by-zero in ratios if missing (already warned)

    return DcfAssumptions(
        base_revenue=rev,
        growth=DEFAULT_GROWTH,
        ebit_margin=ebit / rev,
        tax_rate=tax_rate,
        da_pct=da / rev,
        capex_pct=capex / rev,
        nwc_pct=nwc / rev,
        rf=DEFAULT_RF, erp=DEFAULT_ERP, beta=DEFAULT_BETA,
        cost_of_debt=DEFAULT_COST_OF_DEBT,
        terminal_g=DEFAULT_TERMINAL_G, exit_multiple=exit_multiple,
        midyear=True,
        shares=shares or 1.0, market_price=market_price,
        total_debt=v("total_debt"), preferred=v("preferred_stock"),
        nci=v("noncontrolling_interest"), cash=cash, sti=sti,
        subtract_sti=subtract_sti,
        warnings=warnings,
    )
