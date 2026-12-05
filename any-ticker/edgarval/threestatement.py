"""Linked three-statement model (income statement / balance sheet / cash flow).

The three statements *articulate*: net income flows to retained earnings,
the cash-flow statement's ending cash is the balance-sheet cash, and the
balance sheet balances every year. The correctness test for this whole
module is exactly that — assets = liabilities + equity, always.

The interesting part is the circularity the brief calls out:

    interest expense → debt/cash balances → cash flow → net income → interest

Interest is charged on the *average* of beginning and ending balances, and
the ending balances depend on the year's cash flow, which depends on net
income, which depends on interest. In Excel this is resolved by enabling
iterative calculation; here it's resolved by fixed-point iteration.

Simplifications (documented, so the model stays legible for a learner):
  * one blended "term debt" plus a revolver that plugs to a minimum cash;
  * non-core balance-sheet buckets (other current assets/liabilities, other
    non-current liabilities, short-term investments) are held flat;
  * all non-current assets are rolled as one PP&E-like block
    (begin + capex − D&A).
These never break the balance-sheet identity (see the algebra in the tests).
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_CASH_YIELD = 0.02
DEFAULT_PAYOUT = 0.0
DEFAULT_YEARS = 5
_MAX_ITERS = 200
_TOL = 1e-6


@dataclass
class ThreeStmtAssumptions:
    # income / cash drivers
    base_revenue: float
    growth: float
    ebit_margin: float
    tax_rate: float
    da_pct: float
    capex_pct: float
    # working-capital drivers (% of revenue)
    ar_pct: float
    inv_pct: float
    ap_pct: float
    # financing
    cost_of_debt: float
    cash_yield: float
    payout: float
    min_cash: float
    years: int
    # opening balance sheet (t0)
    cash0: float
    sti0: float
    ar0: float
    inv0: float
    other_ca0: float
    ppe0: float
    ap0: float
    other_cl0: float
    term_debt0: float
    revolver0: float
    other_ncl0: float
    equity0: float
    warnings: list[str] = field(default_factory=list)


@dataclass
class StmtYear:
    year: int
    # income statement
    revenue: float
    ebit: float
    interest_expense: float
    interest_income: float
    pretax: float
    tax: float
    net_income: float
    dividends: float
    # cash flow
    da: float
    capex: float
    change_nwc: float
    cfo: float
    cfi: float
    cff: float
    revolver_draw: float
    # balance sheet (end of year)
    cash: float
    ar: float
    inventory: float
    ppe: float
    ap: float
    revolver: float
    equity: float
    total_assets: float
    total_liab_equity: float

    @property
    def balance_error(self) -> float:
        return self.total_assets - self.total_liab_equity


def project_three_statement(a: ThreeStmtAssumptions) -> list[StmtYear]:
    rows: list[StmtYear] = []
    # opening balances
    rev = a.base_revenue
    cash_b, rev_b = a.cash0, a.base_revenue
    ar_b, inv_b, ap_b = a.ar0, a.inv0, a.ap0
    ppe_b, revolver_b, equity_b = a.ppe0, a.revolver0, a.equity0

    for t in range(1, a.years + 1):
        rev = rev_b * (1 + a.growth)
        ebit = rev * a.ebit_margin
        da = rev * a.da_pct
        capex = rev * a.capex_pct
        ar = rev * a.ar_pct
        inv = rev * a.inv_pct
        ap = rev * a.ap_pct
        d_ar, d_inv, d_ap = ar - ar_b, inv - inv_b, ap - ap_b
        change_nwc = d_ar + d_inv - d_ap            # increase consumes cash
        ppe = ppe_b + capex - da

        # ---- solve the interest/cash circularity by fixed point ----------
        cash_end, revolver_end = cash_b, revolver_b
        for _ in range(_MAX_ITERS):
            debt_b = a.term_debt0 + revolver_b
            debt_e = a.term_debt0 + revolver_end
            interest_expense = a.cost_of_debt * (debt_b + debt_e) / 2
            interest_income = a.cash_yield * (cash_b + cash_end) / 2
            pretax = ebit - interest_expense + interest_income
            tax = a.tax_rate * pretax
            net_income = pretax - tax
            dividends = a.payout * max(net_income, 0.0)
            cfo = net_income + da - change_nwc
            cfi = -capex
            cff_ex_rev = -dividends                 # no scheduled term repayment
            cash_before = cash_b + cfo + cfi + cff_ex_rev
            if cash_before < a.min_cash:
                revolver_draw = a.min_cash - cash_before
            else:
                revolver_draw = -min(revolver_b, cash_before - a.min_cash)
            new_revolver = revolver_b + revolver_draw
            new_cash = cash_before + revolver_draw
            if abs(new_cash - cash_end) < _TOL and abs(new_revolver - revolver_end) < _TOL:
                cash_end, revolver_end = new_cash, new_revolver
                break
            cash_end, revolver_end = new_cash, new_revolver

        equity = equity_b + net_income - dividends
        total_assets = cash_end + a.sti0 + ar + inv + a.other_ca0 + ppe
        total_le = ap + a.other_cl0 + (a.term_debt0 + revolver_end) + a.other_ncl0 + equity
        cff = cff_ex_rev + revolver_draw

        rows.append(StmtYear(
            year=t, revenue=rev, ebit=ebit, interest_expense=interest_expense,
            interest_income=interest_income, pretax=pretax, tax=tax,
            net_income=net_income, dividends=dividends, da=da, capex=capex,
            change_nwc=change_nwc, cfo=cfo, cfi=cfi, cff=cff,
            revolver_draw=revolver_draw, cash=cash_end, ar=ar, inventory=inv,
            ppe=ppe, ap=ap, revolver=revolver_end, equity=equity,
            total_assets=total_assets, total_liab_equity=total_le,
        ))
        # roll forward
        rev_b, cash_b, ar_b, inv_b, ap_b = rev, cash_end, ar, inv, ap
        ppe_b, revolver_b, equity_b = ppe, revolver_end, equity

    return rows


def seed_three_statement(target, *, cash_yield=DEFAULT_CASH_YIELD, payout=DEFAULT_PAYOUT,
                         min_cash=None, years=DEFAULT_YEARS,
                         growth=None, ebit_margin=None) -> ThreeStmtAssumptions:
    """Build 3-statement assumptions from a normalized target (comps.PeerData)."""
    warnings: list[str] = []

    def v(concept, default=0.0):
        r = target.rows.get(concept)
        return r.value if (r is not None and r.value is not None) else default

    rev = v("revenue") or 1.0
    ebit = v("operating_income")
    tax_exp, pretax = v("tax_expense"), v("pretax_income")
    tax_rate = tax_exp / pretax if pretax > 0 else 0.21
    if not (0.0 <= tax_rate <= 0.35):
        tax_rate = min(max(tax_rate, 0.0), 0.35)

    cash0 = v("cash"); sti0 = v("short_term_investments")
    ar0 = v("accounts_receivable"); inv0 = v("inventory"); ap0 = v("accounts_payable")
    ca0 = v("current_assets"); cl0 = v("current_liabilities")
    ta0 = v("total_assets"); tl0 = v("total_liabilities")
    ld0 = v("long_term_debt"); cd0 = v("current_debt")
    total_debt0 = v("total_debt", ld0 + cd0)
    equity0 = v("equity", ta0 - tl0)

    other_ca0 = ca0 - cash0 - sti0 - ar0 - inv0
    other_cl0 = cl0 - ap0 - cd0
    ppe0 = ta0 - ca0
    # force the opening balance sheet to balance: any residual (rounding, tag
    # date mismatch) is absorbed into the flat "other non-current liabilities"
    # bucket, so assets = L+E at t0 by construction.
    other_ncl0 = ta0 - (ap0 + other_cl0 + total_debt0 + equity0)
    if abs(ta0 - (tl0 + equity0)) > 0.01 * max(ta0, 1):
        warnings.append("opening balance sheet did not tie exactly; residual parked in other non-current liabilities")

    return ThreeStmtAssumptions(
        base_revenue=rev, growth=growth if growth is not None else 0.06,
        ebit_margin=ebit_margin if ebit_margin is not None else ebit / rev,
        tax_rate=tax_rate, da_pct=v("dep_amort") / rev, capex_pct=v("capex") / rev,
        ar_pct=ar0 / rev, inv_pct=inv0 / rev, ap_pct=ap0 / rev,
        cost_of_debt=0.05, cash_yield=cash_yield, payout=payout,
        min_cash=min_cash if min_cash is not None else cash0, years=years,
        cash0=cash0, sti0=sti0, ar0=ar0, inv0=inv0, other_ca0=other_ca0, ppe0=ppe0,
        ap0=ap0, other_cl0=other_cl0, term_debt0=total_debt0, revolver0=0.0,
        other_ncl0=other_ncl0, equity0=equity0, warnings=warnings,
    )
