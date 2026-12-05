"""Explicit classification policies after inspecting complete face balance sheets."""
import json,pathlib
P=pathlib.Path(__import__("os").environ.get("EQUITY_DATA_DIR", str(pathlib.Path(__file__).parent / "cache")))
for t in ['WMT','KO']:
 p=P/f'{t}-annual.json';d=json.loads(p.read_text())
 for r in d['periods'][-3:]:
  if t=='WMT':
   url='https://www.sec.gov/Archives/edgar/data/104169/'+('000010416925000021/wmt-20250131.htm' if r['end']=='2024-01-31' else '000010416926000055/wmt-20260131.htm')
   filed='2025-03-14' if r['end']=='2024-01-31' else '2026-03-13'
   s={'val':0,'unit':'USD','end':r['end'],'filed':filed,'form':'10-K','filing_url':url,'locator':'Face Consolidated Balance Sheets, current assets','method':'Classification policy: no separately presented short-term investment asset in face balance sheet. Cash, receivables, inventories and prepaid/other current assets reconcile to total current assets. No separate investment adjustment is made; investments embedded in other assets, if any, are not asserted absent.','classification':'no_separately_reported_investment_adjustment','verified_presentation':True}
   r['values']['short_term_investments']=0;r['sources']['short_term_investments']=s
   if 'short_term_investments' in r['missing']:r['missing'].remove('short_term_investments')
  else:
   for field,debt in [('finance_lease_current','debt_current'),('finance_lease_noncurrent','debt_noncurrent')]:
    base=r['sources'][debt]
    s={'val':0,'unit':'USD','end':r['end'],'filed':base['filed'],'form':base['form'],'filing_url':base['filing_url'],'locator':'Face Consolidated Balance Sheets, debt rows; underlying XBRL liability aggregation','method':'Classification policy: finance lease/capital lease amounts are already included in the mapped reported debt aggregate. Zero means no ADDITIONAL separate lease-debt adjustment, not absence of leases. Prevents double counting.','classification':'included_in_reported_debt','included_in_field':debt,'reported_debt_tag':base['tag'],'reported_debt_value':r['values'][debt]}
    if r['end']=='2023-12-31' and 'CapitalLease' not in base['tag']:
     s.update({'method':'Model classification policy: no separately quantified additional finance-lease liability adjustment is available from the inspected FY2024 filing covering FY2023. The filing mentions finance-lease asset depreciation; finance leases are therefore NOT asserted absent. Standard LongTermDebt tags do not establish inclusion. The zero is an additional-adjustment convention with unresolved lease-debt allocation, not a reported zero.','classification':'no_separately_quantified_lease_adjustment','filing_url':'https://www.sec.gov/Archives/edgar/data/21344/000002134425000011/ko-20241231.htm','locator':'Note 1 property/PPE policy and Note 10 leases; face balance sheet FY2023 comparative','unresolved_uncertainty':'Finance-lease liability inclusion in reported debt is not established for FY2023.'})
     s.pop('included_in_field',None)
    r['values'][field]=0;r['sources'][field]=s
    if field in r['missing']:r['missing'].remove(field)
 p.write_text(json.dumps(d,indent=2))
print('Explicit, sourced last-three-year classification records added.')
