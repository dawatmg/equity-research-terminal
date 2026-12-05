"""XBRL concept maps and derivation rules.

There is no single tag per financial concept: companies tag the same line
item differently and some invent custom extension tags. For each logical
concept we keep a *priority-ordered* candidate list; the resolver walks it
and takes the first tag with usable coverage (see resolve.py).

The lists below are taken verbatim from the project brief. Order matters —
the first entry is the preferred tag, later entries are fallbacks.
"""

from __future__ import annotations

# Duration concepts live on the income statement / cash flow statement.
# Their facts carry both start and end.
DURATION_CONCEPTS: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
    ],
    "cost_of_revenue": [
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
        "CostOfServices",
    ],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "sga": [
        "SellingGeneralAndAdministrativeExpense",
        "GeneralAndAdministrativeExpense",
    ],
    "rnd": ["ResearchAndDevelopmentExpense"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "tax_expense": ["IncomeTaxExpenseBenefit"],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ],
    "interest_expense": [
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestExpenseDebt",
        "InterestIncomeExpenseNet",
    ],
    # Prefer the cash flow statement source for D&A: the income statement
    # usually buries depreciation inside COGS/opex, so its D&A line is
    # incomplete or absent. These tags come off the cash flow statement.
    "dep_amort": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "Depreciation",
    ],
    "cfo": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ],
    "sbc": ["ShareBasedCompensation"],
    "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    "basic_shares": ["WeightedAverageNumberOfSharesOutstandingBasic"],
}

# Instant concepts live on the balance sheet. Their facts carry only end.
INSTANT_CONCEPTS: dict[str, list[str]] = {
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ],
    "short_term_investments": [
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ],
    "total_assets": ["Assets"],
    "current_assets": ["AssetsCurrent"],
    "total_liabilities": ["Liabilities"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "long_term_debt": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "current_debt": ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"],
    "equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ],
    "noncontrolling_interest": ["MinorityInterest"],
    "preferred_stock": ["PreferredStockValue"],
    "inventory": ["InventoryNet"],
    "accounts_receivable": ["AccountsReceivableNetCurrent"],
    "accounts_payable": ["AccountsPayableCurrent"],
}

# Cover-page share count. Taxonomy "dei", unit "shares".
COVER_PAGE_SHARES = ["EntityCommonStockSharesOutstanding"]

# All us-gaap concept names, for reverse lookup (tag -> concept).
US_GAAP_CONCEPTS = {**DURATION_CONCEPTS, **INSTANT_CONCEPTS}


# --------------------------------------------------------------------------
# Derivation rules — used only when a concept has no directly tagged value.
# Each derived value is flagged derived=True so it propagates to Excel.
# --------------------------------------------------------------------------
#
# Expressed as (result_concept, [(operand_concept, sign), ...], note).
# `note` documents the lossiness so the confidence flag can reflect it.
DERIVATIONS: dict[str, tuple[list[tuple[str, int]], str]] = {
    # gross_profit = revenue - cost_of_revenue
    "gross_profit": ([("revenue", +1), ("cost_of_revenue", -1)],
                     "derived: revenue - cost_of_revenue"),
    # operating_income = gross_profit - sga - rnd  (lossy: ignores other opex)
    "operating_income": ([("gross_profit", +1), ("sga", -1), ("rnd", -1)],
                         "derived and LOSSY: gross_profit - sga - rnd (omits other operating lines)"),
    # total_debt = long_term_debt + current_debt
    "total_debt": ([("long_term_debt", +1), ("current_debt", +1)],
                   "derived: long_term_debt + current_debt"),
    # ebitda is ALWAYS derived, never tagged directly.
    # ebitda = operating_income + dep_amort
    "ebitda": ([("operating_income", +1), ("dep_amort", +1)],
               "derived (always): operating_income + D&A (D&A from cash flow statement)"),
}
