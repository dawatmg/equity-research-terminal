"""SEC annual fact selection, no interpolation or inferred historical inputs."""
import json,datetime,pathlib
P=pathlib.Path(__import__("os").environ.get("EQUITY_DATA_DIR", str(pathlib.Path(__file__).parent / "cache")))
ASOF='2026-12-04'
MAP={
'revenue':['Revenues','RevenueFromContractWithCustomerExcludingAssessedTax','SalesRevenueNet'],
'cost_of_revenue':['CostOfRevenue','CostOfGoodsAndServicesSold'],
'operating_income':['OperatingIncomeLoss'],
'net_income':['NetIncomeLoss'],
'net_income_consolidated':['ProfitLoss','NetIncomeLossIncludingPortionAttributableToNonredeemableNoncontrollingInterest','NetIncomeLoss'],
'interest_expense':['InterestExpenseNonoperating','InterestExpense','InterestExpenseDebt'],
'income_tax':['IncomeTaxExpenseBenefit'],
'pretax_income':['IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest','IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments'],
'depreciation':['Depreciation'],
'da':['DepreciationDepletionAndAmortization','DepreciationAmortizationAndAccretionNet'],
'amortization':['AmortizationOfIntangibleAssets'],
'diluted_shares':['WeightedAverageNumberOfDilutedSharesOutstanding'],
'eps':['EarningsPerShareDiluted'],
'cash':['CashAndCashEquivalentsAtCarryingValue'],
'short_term_investments':['ShortTermInvestments','OtherShortTermInvestments'],
'finance_lease_current':['FinanceLeaseLiabilityCurrent'],
'finance_lease_noncurrent':['FinanceLeaseLiabilityNoncurrent'],
'mezzanine_equity':['RedeemableNoncontrollingInterestEquityCarryingAmount'],
'cf_cash':['CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents','CashAndCashEquivalentsAtCarryingValue'],
'assets':['Assets'],
'liabilities':['Liabilities'],
'equity':['StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest','StockholdersEquity'],
'parent_equity':['StockholdersEquity'],
'receivables':['AccountsReceivableNetCurrent','AccountsReceivableNet'],
'inventory':['InventoryNet'],
'ppe':['PropertyPlantAndEquipmentNet'],
'payables':['AccountsPayableCurrent','AccountsPayableTradeCurrent'],
'current_assets':['AssetsCurrent'],
'current_liabilities':['LiabilitiesCurrent'],
'debt_current':['LongTermDebtCurrent','LongTermDebtAndCapitalLeaseObligationsCurrent'],
'debt_noncurrent':['LongTermDebtNoncurrent','LongTermDebtAndCapitalLeaseObligations','LongTermDebt'],
'short_term_debt':['ShortTermBorrowings','NotesAndLoansPayable','OtherShortTermBorrowings'],
'operating_lease_noncurrent':['OperatingLeaseLiabilityNoncurrent'],
'deferred_tax_other_liabilities':['DeferredIncomeTaxesAndOtherLiabilitiesNoncurrent'],
'other_liabilities_noncurrent':['OtherLiabilitiesNoncurrent'],
'deferred_tax_liabilities_net':['DeferredIncomeTaxLiabilitiesNet'],
'commercial_paper':['CommercialPaper'],
'cfo':['NetCashProvidedByUsedInOperatingActivities'],
'cfi':['NetCashProvidedByUsedInInvestingActivities'],
'cff':['NetCashProvidedByUsedInFinancingActivities'],
'capex':['PaymentsToAcquirePropertyPlantAndEquipment'],
'fx_cash':['EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents','EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations','EffectOfExchangeRateOnCashAndCashEquivalents'],
'cash_change':['CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect','CashAndCashEquivalentsPeriodIncreaseDecrease'],
'dividends':['PaymentsOfDividendsCommonStock','PaymentsOfDividends'],
'buybacks':['PaymentsForRepurchaseOfCommonStock'],
'stock_compensation':['ShareBasedCompensation','AllocatedShareBasedCompensationExpense'],
}
INSTANT={'cash','cf_cash','assets','liabilities','equity','parent_equity','receivables','inventory','ppe','payables','current_assets','current_liabilities','debt_current','debt_noncurrent','short_term_debt'}
INSTANT.update({'short_term_investments','finance_lease_current','finance_lease_noncurrent','mezzanine_equity','commercial_paper','operating_lease_noncurrent','deferred_tax_other_liabilities','other_liabilities_noncurrent','deferred_tax_liabilities_net'})
def annual(x):
 return x.get('start') and 330 <= (datetime.date.fromisoformat(x['end'])-datetime.date.fromisoformat(x['start'])).days <=380

def normalize(t):
 d=json.loads((P/f'{t}-companyfacts.json').read_text()); facts=d['facts']['us-gaap']; cik=str(d['cik'])
 revenue=next(k for k in MAP['revenue'] if k in facts and any(annual(x) and x['end']>='2025-01-01' for x in facts[k]['units'].get('USD',[])))
 ends=sorted({x['end'] for x in facts[revenue]['units']['USD'] if x.get('form')=='10-K' and x.get('filed','9999')<=ASOF and annual(x)})[-4:]
 out={'ticker':t,'name':d['entityName'],'cik':cik,'as_of':ASOF,'raw_source':f'https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json','units':'USD (unscaled); shares unscaled; EPS USD/share','selection':'Latest filed annual 10-K fact on or before as_of for exact period end; annual durations 330–380 days. Latest restatement chosen. No TTM mixing.','periods':[]}
 for end in ends:
  row={'end':end,'values':{},'sources':{},'missing':[]}
  for name,tags in MAP.items():
   if t=='KO' and name in ['debt_current','debt_noncurrent']:
    tags=sorted(tags,key=lambda tag:0 if 'CapitalLease' in tag else 1)
   selected=None
   for tag in tags:
    if tag not in facts:continue
    unit='shares' if name=='diluted_shares' else 'USD/shares' if name=='eps' else 'USD'
    candidates=[x for x in facts[tag]['units'].get(unit,[]) if x.get('form')=='10-K' and x['end']==end and x.get('filed','9999')<=ASOF and ((not x.get('start')) if name in INSTANT else annual(x))]
    if candidates:
     selected=max(candidates,key=lambda x:(x.get('filed',''),x.get('accn',''))); break
   if selected:
    row['values'][name]=selected['val']; row['sources'][name]={'tag':tag,'namespace':'us-gaap','unit':unit,**selected,'filing_url':f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{selected["accn"].replace("-","")}/{selected["accn"]}-index.html'}
   else: row['missing'].append(name)
  v=row['values']; checks={}
  components={'WMT':['current_liabilities','debt_noncurrent','operating_lease_noncurrent','finance_lease_noncurrent','deferred_tax_other_liabilities'],'KO':['current_liabilities','debt_noncurrent','other_liabilities_noncurrent','deferred_tax_liabilities_net']}.get(t,[])
  if components and all(k in v for k in components):
   v['liabilities']=sum(v[k] for k in components)
   row['sources']['liabilities']={'method':'Sum of separately reported liability line items, independent of assets and equity','components':components,'val':v['liabilities'],'unit':'USD','filed':row['sources']['assets']['filed'],'form':'10-K','end':end,'filing_url':row['sources']['assets']['filing_url']}
   if 'liabilities' in row['missing']:row['missing'].remove('liabilities')
  if all(k in v for k in ['assets','liabilities','equity']):checks['balance_sheet_residual']=v['assets']-v['liabilities']-v['equity']-v.get('mezzanine_equity',0)
  if all(k in v for k in ['cfo','cfi','cff','fx_cash','cash_change']):checks['cash_flow_residual']=v['cfo']+v['cfi']+v['cff']+v['fx_cash']-v['cash_change']
  row['checks']=checks;out['periods'].append(row)
 (P/f'{t}-annual.json').write_text(json.dumps(out,indent=2))
 print(t,[(r['end'],r['checks'],r['missing']) for r in out['periods']])
 return out
if __name__=='__main__':
 for ticker in ['MSFT','WMT','KO']:normalize(ticker)
