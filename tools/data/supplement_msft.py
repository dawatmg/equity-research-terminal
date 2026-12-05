import json,pathlib
from bs4 import BeautifulSoup
P=pathlib.Path(__import__("os").environ.get("EQUITY_DATA_DIR", str(pathlib.Path(__file__).parent / "cache")))
p=P/'MSFT-annual.json';d=json.loads(p.read_text())
for year in [2025,2026]:
 s=BeautifulSoup((P/f'MSFT-{year}-10K.html').read_text(),'html.parser')
 url=f'https://www.sec.gov/Archives/edgar/data/789019/'+('000119312526323660' if year==2026 else '000095017025100235')+f'/msft-{year}0630.htm'
 for x in s.find_all(lambda x:x.name.lower()=='ix:nonfraction' and x.get('name')=='us-gaap:FinanceLeaseLiability'):
  c=s.find(id=x['contextref']); ins=c.find(lambda z:z.name.lower()=='xbrli:instant');mem=c.find(lambda z:z.name.lower()=='xbrldi:explicitmember')
  if not ins or not mem:continue
  field={'us-gaap:OtherCurrentLiabilitiesMember':'finance_lease_current','us-gaap:OtherNoncurrentLiabilitiesMember':'finance_lease_noncurrent'}.get(mem.text)
  if not field:continue
  val=int(x.get_text().replace(',',''))*10**int(x.get('scale','0'))
  for row in d['periods']:
   if row['end']==ins.text:
    row['values'][field]=val;row['sources'][field]={'tag':'FinanceLeaseLiability','dimension':mem.text,'end':ins.text,'val':val,'unit':'USD','filing_url':url,'filed':f'{year}-07-'+('29' if year==2026 else '30'),'form':'10-K','context_id':x['contextref'],'method':'Direct inline XBRL from complete 10-K'}
    if field in row['missing']:row['missing'].remove(field)
for r in d['periods']:
 v=r['values'];sources=r['sources']
 for old,new in [('short_investments','short_term_investments'),('redeemable_nci','mezzanine_equity')]:
  if old in v:v[new]=v.pop(old);sources[new]=sources.pop(old)
 if r['end']>='2024-06-30':
  v['short_term_debt']=0;sources['short_term_debt']={'val':0,'unit':'USD','end':r['end'],'filed':sources['assets']['filed'],'form':'10-K','method':'No short-term borrowing line in inspected balance sheet; all reported debt classified current/noncurrent long-term debt. Zero is presentation-based, not a tagged observation.','filing_url':sources['assets']['filing_url']}
  if 'short_term_debt' in r['missing']:r['missing'].remove('short_term_debt')
p.write_text(json.dumps(d,indent=2))
print([(r['end'], {k:v for k,v in r['values'].items() if k in ['finance_lease_current','finance_lease_noncurrent','short_term_investments','short_term_debt']}) for r in d['periods']])
