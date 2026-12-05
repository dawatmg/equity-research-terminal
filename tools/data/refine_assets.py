"""Curated asset-schedule source refinements; never invent a reported D&A split."""
import os,pathlib,json
P=pathlib.Path(os.environ.get('EQUITY_DATA_DIR',str(pathlib.Path(__file__).parent / "cache")))
for t in ['WMT','KO']:
 p=P/f'{t}-annual.json';d=json.loads(p.read_text());raw=json.loads((P/f'{t}-companyfacts.json').read_text())
 for r in d['periods']:
  v=r['values'];sources=r['sources']
  if t=='WMT':
   tag='FinanceLeaseRightOfUseAsset'
   a=[x for x in raw['facts']['us-gaap'][tag]['units']['USD'] if x['end']==r['end'] and x.get('form')=='10-K' and x.get('filed','9999')<=d['as_of'] and not x.get('start')]
   if a:
    s=max(a,key=lambda x:(x['filed'],x['accn']));v['finance_rou_asset']=s['val'];sources['finance_rou_asset']={'tag':tag,'namespace':'us-gaap','unit':'USD',**s,'filing_url':f'https://www.sec.gov/Archives/edgar/data/104169/{s["accn"].replace("-","")}/{s["accn"]}-index.html'}
  elif 'amortization' not in v and 'da' in v and 'depreciation' in v:
   value=v['da']-v['depreciation']
   if value<0:raise ValueError('D&A less depreciation; investigate instead of filling')
   v['amortization']=value;sources['amortization']={'val':value,'unit':'USD','end':r['end'],'start':sources['da']['start'],'filed':max(sources['da']['filed'],sources['depreciation']['filed']),'form':'10-K','filing_url':sources['da']['filing_url'],'method':'Calculated reported total depreciation and amortization minus separately reported depreciation. Transparent arithmetic derivation, not an independently observed amortization fact.','components':['da','depreciation']}
   if 'amortization' in r['missing']:r['missing'].remove('amortization')
 if t=='WMT':d['asset_schedule_note']='Reported PPE excludes separately reported finance ROU assets. Reported D&A combines PPE, finance lease assets and intangible amortization; an intangible-only split is not separately available in inspected filing. Any forecast allocation of combined D&A across asset pools is an explicit modeling convention, not a reported historical split.'
 p.write_text(json.dumps(d,indent=2))
 print(t,[(r['end'],r['values'].get('finance_rou_asset'),r['values'].get('amortization')) for r in d['periods'][-3:]])
