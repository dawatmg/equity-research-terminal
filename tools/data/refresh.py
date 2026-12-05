"""Reproduce the fixed 2026-12-04 curated SEC snapshot, not a generic live importer."""
import argparse,hashlib,json,os,pathlib,shutil,subprocess,sys,time,urllib.request
HERE=pathlib.Path(__file__).resolve().parent
MANIFEST={
 'MSFT-companyfacts.json':'https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json',
 'WMT-companyfacts.json':'https://data.sec.gov/api/xbrl/companyfacts/CIK0000104169.json',
 'KO-companyfacts.json':'https://data.sec.gov/api/xbrl/companyfacts/CIK0000021344.json',
 'MSFT-2026-10K.html':'https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/msft-20260630.htm',
 'MSFT-2025-10K.html':'https://www.sec.gov/Archives/edgar/data/789019/000095017025100235/msft-20250630.htm',
 'WMT-2026-filing.html':'https://www.sec.gov/Archives/edgar/data/104169/000010416926000055/wmt-20260131.htm',
 'WMT-2025-10K.html':'https://www.sec.gov/Archives/edgar/data/104169/000010416925000021/wmt-20250131.htm',
 'KO-2026-filing.html':'https://www.sec.gov/Archives/edgar/data/21344/000162828026010047/ko-20251231.htm',
}
def main():
 a=argparse.ArgumentParser(description=__doc__)
 a.add_argument('--cache',type=pathlib.Path,default=HERE/'cache')
 a.add_argument('--offline',action='store_true')
 a.add_argument('--seed-from',type=pathlib.Path,help='Copy already downloaded primary files into cache for an offline reproduction')
 a.add_argument('--user-agent',default=os.environ.get('SEC_USER_AGENT'),help='Descriptive application name and actual contact email for SEC fair access')
 args=a.parse_args();cache=args.cache.resolve();cache.mkdir(parents=True,exist_ok=True)
 if args.seed_from:
  for name in MANIFEST:shutil.copyfile(args.seed_from/name,cache/name)
 if not args.offline and not args.user_agent:a.error('Online retrieval requires --user-agent or SEC_USER_AGENT with your actual contact; no API key is needed.')
 manifest={}
 for name,url in MANIFEST.items():
  file=cache/name
  if not args.offline:
   req=urllib.request.Request(url,headers={'User-Agent':args.user_agent,'Accept-Encoding':'identity'})
   with urllib.request.urlopen(req,timeout=60) as response:raw=response.read()
   if name.endswith('.json'):json.loads(raw)
   elif b'<html' not in raw[:10000].lower():raise ValueError(f'{name}: response is not an HTML filing')
   file.write_bytes(raw);time.sleep(.15)
  if not file.is_file():raise FileNotFoundError(f'{name} is required in {cache}')
  manifest[name]={'url':url,'bytes':file.stat().st_size,'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
 (cache/'retrieval-manifest.json').write_text(json.dumps(manifest,indent=2))
 env={**os.environ,'EQUITY_DATA_DIR':str(cache)}
 for script in ['normalize.py','supplement_msft.py','classify_absences.py','refine_assets.py','reconcile_filings.py']:
  subprocess.run([sys.executable,str(HERE/script)],env=env,check=True)
 checks=[]
 for t,last in [('MSFT','2026-06-30'),('WMT','2026-01-31'),('KO','2025-12-31')]:
  d=json.loads((cache/f'{t}-annual.json').read_text())
  if d['periods'][-1]['end']!=last:raise ValueError(f'{t}: period mapping changed; curated review required')
  for row in d['periods'][-3:]:
   for field in ['short_term_investments','short_term_debt','debt_current','debt_noncurrent','finance_lease_current','finance_lease_noncurrent','stock_compensation']:
    value=row['values'].get(field);source=row['sources'].get(field,{})
    ok=isinstance(value,(float,int)) and source.get('val')==value and source.get('end')==row['end'] and bool(source.get('filed')) and source.get('form')=='10-K'
    checks.append({'ticker':t,'end':row['end'],'field':field,'pass':ok})
   if any(abs(value)>.01 for value in row['checks'].values()):raise ValueError(f'{t}: historical accounting reconciliation failed')
 proof={'checks':checks,'passed':sum(x['pass'] for x in checks),'failed':sum(not x['pass'] for x in checks)}
 (cache/'strict-input-checks.json').write_text(json.dumps(proof,indent=2))
 if proof['failed']:raise ValueError('Required input provenance failed; do not replace application data')
 filings=json.loads((cache/'filing-reconciliation.json').read_text())
 if any(r['failed'] for r in filings.values()):raise ValueError('Direct filing reconciliation failed')
 print(f'Reproduced snapshot in {cache}: {proof["passed"]} strict inputs; {sum(r["passed"] for r in filings.values())} direct filing checks. Review before replacing app data.')
if __name__=='__main__':main()
