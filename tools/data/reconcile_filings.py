import json,pathlib
from bs4 import BeautifulSoup
P=pathlib.Path(__import__("os").environ.get("EQUITY_DATA_DIR", str(pathlib.Path(__file__).parent / "cache")))
out={}
for ticker,fn in [('MSFT','MSFT-2026-10K.html'),('WMT','WMT-2026-filing.html'),('KO','KO-2026-filing.html')]:
 d=json.loads((P/f'{ticker}-annual.json').read_text());s=BeautifulSoup((P/fn).read_text(),'html.parser'); contexts={}
 for c in s.find_all(lambda z:z.name.lower()=='xbrli:context'):
  if c.find(lambda z:z.name.lower()=='xbrldi:explicitmember'):continue
  end=c.find(lambda z:z.name.lower() in ['xbrli:instant','xbrli:enddate']);start=c.find(lambda z:z.name.lower()=='xbrli:startdate')
  if end:contexts[c['id']]=(start.text if start else None,end.text)
 facts={}
 for x in s.find_all(lambda z:z.name.lower()=='ix:nonfraction'):
  if x.get('contextref') not in contexts:continue
  try:v=float(x.get_text().replace(',','').replace('—','0').strip())*10**int(x.get('scale','0'))*(-1 if x.get('sign')=='-' else 1)
  except ValueError:continue
  key=(x.get('name','').split(':')[-1],*contexts[x['contextref']]);facts.setdefault(key,[]).append(v)
 checks=[]
 for r in d['periods'][-3:]:
  for k in ['revenue','operating_income','net_income','net_income_consolidated','cfo','cfi','cff','capex','cash','assets','equity','diluted_shares','eps','stock_compensation']:
   z=r['sources'].get(k,{})
   if 'tag' not in z:continue
   vals=facts.get((z['tag'],z.get('start'),r['end']),[])
   if vals: checks.append({'period':r['end'],'field':k,'tag':z['tag'],'normalized':r['values'][k],'filing_values':list(set(vals)),'pass':any(abs(r['values'][k]-v)<.01 for v in vals)})
 out[ticker]={'filing_file':fn,'checks':checks,'passed':sum(x['pass'] for x in checks),'failed':sum(not x['pass'] for x in checks),'note':'Direct inline XBRL values from complete 10-K; annual duration and instant contexts matched exactly; only nondimensional company-wide facts used. Older BS not covered by latest filing are not labeled checked.'}
(P/'filing-reconciliation.json').write_text(json.dumps(out,indent=2))
print({t:{k:v[k] for k in ['passed','failed']} for t,v in out.items()})
