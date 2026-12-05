// Deterministic financial calculations shared by Node and the browser.
export const ROWS = [
 ['revenue','Revenue'],['cost_of_revenue','Cost of revenue'],['gross_profit','Gross profit'],['opex','Operating expenses'],['ebitda','EBITDA (EBIT + D&A)'],['depreciation','Depreciation'],['amortization','Amortization'],['operating_income','EBIT'],['interest_expense','Interest expense'],['other_income','Other pretax income'],['pretax_income','Pretax income'],['income_tax','Income tax'],['net_income','Net income'],['diluted_shares','Diluted shares (millions)'],['eps','EPS ($)'],
 ['cash','Cash and equivalents'],['receivables','Receivables'],['inventory','Inventory'],['other_current_assets','Other current assets'],['ppe','Net PP&E'],['other_assets','Other noncurrent assets'],['assets','Total assets'],['payables','Payables'],['other_current_liabilities','Other current liabilities'],['debt','Borrowings'],['other_liabilities','Other noncurrent liabilities'],['liabilities','Total liabilities'],['equity','Total equity / mezzanine'],
 ['opening_cash','Opening cash'],['wc_change','Change in operating working capital'],['stock_compensation','Stock compensation'],['other_cfo','Other operating cash adjustments'],['cfo','Operating cash flow'],['capex','Capital expenditure'],['other_cfi','Other investing cash flow'],['cfi','Investing cash flow'],['debt_change','Net borrowings'],['dividends','Dividends'],['buybacks','Share repurchases'],['other_cff','Other financing cash flow'],['cff','Financing cash flow'],['fx_cash','FX / restricted cash adjustment'],['closing_cash','Closing cash'],['ufcf','Unlevered FCF (SBC expensed)'],['bs_check','Assets less liabilities & equity'],['cash_check','Cash reconciliation'],['ppe_check','PP&E roll-forward residual'],['equity_check','Equity roll-forward residual']
];
ROWS.splice(ROWS.findIndex(([k])=>k==='diluted_shares'),0,['net_income_parent','Net income attributable to parent']);
ROWS.find(([k])=>k==='net_income')[1]='Consolidated net income';
ROWS.find(([k])=>k==='ppe')[1]='Net PP&E / finance ROU pool';
ROWS.find(([k])=>k==='amortization')[1]='Separate amortization (see scope)';
export function normalize(raw) {
 const expectedCik={MSFT:'789019',WMT:'104169',KO:'21344'}[raw.ticker];
 if(!expectedCik)throw Error('Unsupported company: choose MSFT, WMT or KO. Banks, insurers and precommercial biotechnology are outside this model.');
 if(String(Number(raw.cik))!==expectedCik)throw Error('Company ticker and SEC identity do not match.');
 if(!raw.as_of||!Array.isArray(raw.periods)||raw.periods.length<4)throw Error('Four annual periods including opening cash context are required.');
 for(let i=0;i<raw.periods.length;i++){const p=raw.periods[i];if(!p.end||p.end>raw.as_of||(i&&p.end<=raw.periods[i-1].end))throw Error('Historical periods must be chronological, unique and no later than research date.');}
 const all=raw.periods.map((p,i)=>{
  const v={}; for(const [k,n] of Object.entries(p.values)) v[k]=k==='eps'?n:n/1e6;
  const req=['revenue','cost_of_revenue','operating_income','net_income','income_tax','pretax_income','diluted_shares','cash','assets','equity','receivables','inventory','ppe','payables','current_assets','current_liabilities','cfo','cfi','cff','capex'];
  for(const k of req) if(!Number.isFinite(v[k])) throw Error(`${raw.ticker} ${p.end}: required source field ${k} missing`);
  for(const [k,s] of Object.entries(p.sources||{})){if(s.val!==p.values[k]||s.end!==p.end||!s.filed||s.filed>raw.as_of||!s.filing_url)throw Error(`${raw.ticker} ${p.end}: invalid source provenance for ${k}`);}
  if(i>=raw.periods.length-3)for(const k of ['stock_compensation','debt_current','debt_noncurrent','short_term_debt','finance_lease_current','finance_lease_noncurrent','short_term_investments',...req]){
   if(!Number.isFinite(v[k])||!p.sources?.[k])throw Error(`${raw.ticker} ${p.end}: missing verified input ${k}`);
  }
  for(const k of ['debt_current','debt_noncurrent','short_term_debt','finance_lease_current','finance_lease_noncurrent','short_term_investments'])if(v[k]<0)throw Error(`${k} cannot be negative`);
  if(v.diluted_shares<=0)throw Error('Historical diluted shares must be positive.');
  if(Number.isFinite(v.cash_change)&&Number.isFinite(v.fx_cash)&&Math.abs(v.cfo+v.cfi+v.cff+v.fx_cash-v.cash_change)>.01)throw Error(`${raw.ticker} ${p.end}: sourced cash flows disagree with reported cash change`);
  // A missing aggregate liabilities tag is a derived figure, explicitly identified in sources.
  const equity=v.equity+(v.mezzanine_equity||0);
  const liabilities=v.liabilities??v.assets-equity;
  if(Math.abs(v.assets-liabilities-equity)>.01)throw Error(`${raw.ticker} ${p.end}: historical balance sheet does not reconcile`);
  if(p.checks?.cash_flow_residual!==undefined&&Math.abs(p.checks.cash_flow_residual)>10000)throw Error(`${raw.ticker} ${p.end}: historical cash flow does not reconcile`);
  const leaseCurrent=v.finance_lease_current||0,leaseNoncurrent=v.finance_lease_noncurrent||0;
  const debt=(v.debt_current||0)+(v.debt_noncurrent||0)+(v.short_term_debt||0)+leaseCurrent+leaseNoncurrent;
  const investments=v.short_term_investments||0;
  // Retailer D&A is reported as one pool. Finance ROU is included in its depreciable asset base.
  const ppe=v.ppe+(v.finance_rou_asset||0);
  const depreciation=v.depreciation??v.da;
  if(!Number.isFinite(depreciation)) throw Error(`${raw.ticker}: D&A missing`);
  const amortization=v.depreciation===undefined?0:(v.amortization||0);
  const da=depreciation+amortization;
  const net_income_parent=v.net_income,net_income=v.net_income_consolidated??v.net_income;
  const opening_cash=i?raw.periods[i-1].values.cash/1e6:v.cash-v.cash_change;
  const cashAdjustment=v.cash-opening_cash-v.cfo-v.cfi-v.cff;
  return {...v,end:p.end,actual:true,equity,liabilities,debt,investments,ppe,depreciation,amortization,net_income,net_income_parent,
   gross_profit:v.revenue-v.cost_of_revenue,opex:v.revenue-v.cost_of_revenue-v.operating_income,ebitda:v.operating_income+da,
   other_income:v.pretax_income-v.operating_income+(v.interest_expense||0),
   other_current_assets:v.current_assets-v.cash-investments-v.receivables-v.inventory,
   other_assets:v.assets-v.current_assets-ppe,
   other_current_liabilities:v.current_liabilities-v.payables-(v.debt_current||0)-(v.short_term_debt||0)-leaseCurrent,
   other_liabilities:liabilities-v.current_liabilities-(v.debt_noncurrent||0)-leaseNoncurrent,
   opening_cash,closing_cash:v.cash,fx_cash:cashAdjustment,
   wc_change:null,other_cfo:v.cfo-net_income-da-(v.stock_compensation||0),other_cfi:v.cfi+v.capex,
   debt_change:null,other_cff:v.cff+(v.dividends||0)+(v.buybacks||0),
   ufcf:null,bs_check:v.assets-liabilities-equity,cash_check:0,ppe_check:null,equity_check:null,
   sources:p.sources,missing:p.missing,source_checks:p.checks};
 });
 return all.slice(-3);
}
export function defaultAssumptions(h,ticker) {
 const z=h.at(-1), cfg={MSFT:[.14,.46,.29,.12,.195],WMT:[.045,.043,.025,.019,.25],KO:[.045,.30,.05,.025,.23]}[ticker];
 if(!cfg) throw Error('Unsupported company: choose MSFT, WMT or KO. Banks, insurers and precommercial biotechnology are outside this model.');
 return {growth:cfg[0],grossMargin:z.gross_profit/z.revenue,ebitMargin:cfg[1],capexRate:cfg[2],depreciationRate:cfg[3],amortizationRate:z.amortization/z.revenue,taxRate:cfg[4],
 arRate:z.receivables/z.revenue,inventoryRate:z.inventory/z.cost_of_revenue,otherCurrentAssetsRate:z.other_current_assets/z.revenue,apRate:z.payables/z.cost_of_revenue,otherCurrentLiabilitiesRate:z.other_current_liabilities/z.revenue,
 interestRate:z.debt>0?(z.interest_expense||0)/z.debt:0,minorityIncomeRate:z.net_income?(z.net_income-z.net_income_parent)/z.net_income:0,dividendPayout:z.dividends/z.net_income_parent,buybacks:0,stockCompRate:(z.stock_compensation||0)/z.revenue,shareChange:0,debtChange:0,wacc:.085,terminalGrowth:.025,marketPrice:null,priceDate:null,
 cashAdjustment:0,otherIncome:0,otherCfo:0,otherCfi:0,otherCff:0,otherEquity:0};
}
export function validateAssumptions(a) {
 const required=['growth','grossMargin','ebitMargin','capexRate','depreciationRate','amortizationRate','taxRate','arRate','inventoryRate','otherCurrentAssetsRate','apRate','otherCurrentLiabilitiesRate','interestRate','minorityIncomeRate','dividendPayout','buybacks','stockCompRate','shareChange','debtChange','wacc','terminalGrowth','cashAdjustment','otherIncome','otherCfo','otherCfi','otherCff','otherEquity'];
 for(const k of required)if(typeof a[k]!=='number'||!Number.isFinite(a[k]))throw Error(`Missing or invalid numeric assumption ${k}`);
 for(const [k,v] of Object.entries(a)) if(typeof v==='number'&&!Number.isFinite(v)) throw Error(`Invalid ${k}`);
 if(!(a.wacc>a.terminalGrowth&&a.wacc>0&&a.terminalGrowth>=0))throw Error('WACC must exceed nonnegative terminal growth.');
 for(const k of ['taxRate','grossMargin','ebitMargin','dividendPayout']) if(!(a[k]>=0&&a[k]<=1))throw Error(`${k} must be between 0 and 100%.`);
 if(a.minorityIncomeRate<0||a.minorityIncomeRate>1)throw Error('Minority earnings allocation must be between0 and100%.');
 if(a.grossMargin<a.ebitMargin)throw Error('EBIT margin cannot exceed gross margin.');
 if(a.growth<=-.95||a.growth>1)throw Error('Revenue growth must be above -95% and at most 100%.');
 if(a.shareChange<=-1)throw Error('Share change must exceed -100%.');
 if(a.marketPrice!==null&&(!(a.marketPrice>0)||!a.priceDate||Number.isNaN(Date.parse(a.priceDate))))throw Error('Market reference requires a positive price and a valid timestamp.');
 for(const k of ['capexRate','depreciationRate','amortizationRate','arRate','inventoryRate','otherCurrentAssetsRate','apRate','otherCurrentLiabilitiesRate','interestRate','stockCompRate','buybacks'])if(a[k]<0)throw Error(`${k} cannot be negative.`);
}
export function forecast(history,a) {
 validateAssumptions(a); let prev=history.at(-1); const out=[];
 for(let i=1;i<=5;i++){
  const revenue=prev.revenue*(1+a.growth),cost_of_revenue=revenue*(1-a.grossMargin),operating_income=revenue*a.ebitMargin;
  const depreciation=revenue*a.depreciationRate,amortization=revenue*a.amortizationRate,capex=revenue*a.capexRate;
  const receivables=revenue*a.arRate,inventory=cost_of_revenue*a.inventoryRate,other_current_assets=revenue*a.otherCurrentAssetsRate,payables=cost_of_revenue*a.apRate,other_current_liabilities=revenue*a.otherCurrentLiabilitiesRate;
  const wc_change=(receivables+inventory+other_current_assets-payables-other_current_liabilities)-(prev.receivables+prev.inventory+prev.other_current_assets-prev.payables-prev.other_current_liabilities);
  const interest_expense=prev.debt*a.interestRate,pretax_income=operating_income-interest_expense+a.otherIncome,income_tax=Math.max(pretax_income,0)*a.taxRate,net_income=pretax_income-income_tax;
  const stock_compensation=revenue*a.stockCompRate,cfo=net_income+depreciation+amortization+stock_compensation-wc_change+a.otherCfo;
  const net_income_parent=net_income*(1-a.minorityIncomeRate),nci_income=net_income-net_income_parent;
  const cfi=-capex+a.otherCfi,dividends=Math.max(net_income_parent,0)*a.dividendPayout,buybacks=a.buybacks;
  const cashBeforeFunding=prev.cash+cfo+cfi+a.debtChange-dividends-buybacks+a.otherCff+a.cashAdjustment;
  const revolver=Math.max(0,-cashBeforeFunding),debt_change=a.debtChange+revolver,debt=prev.debt+debt_change;
  if(debt<0)throw Error('Debt repayment exceeds outstanding borrowings.');
  const cff=debt_change-dividends-buybacks+a.otherCff,cash=cashBeforeFunding+revolver;
  const ppe=prev.ppe+capex-depreciation,other_assets=prev.other_assets-amortization,other_liabilities=prev.other_liabilities;
  if(ppe<0||other_assets<0)throw Error('Depreciation or amortization exceeds available asset base.');
  const equity=prev.equity+net_income-dividends-buybacks+stock_compensation+a.otherEquity;
  const investments=prev.investments;
  const assets=cash+investments+receivables+inventory+other_current_assets+ppe+other_assets,liabilities=payables+other_current_liabilities+debt+other_liabilities;
  const diluted_shares=prev.diluted_shares*(1+a.shareChange);
  const row={end:String(Number(history.at(-1).end.slice(0,4))+i)+history.at(-1).end.slice(4),actual:false,revenue,cost_of_revenue,gross_profit:revenue-cost_of_revenue,opex:revenue-cost_of_revenue-operating_income,ebitda:operating_income+depreciation+amortization,depreciation,amortization,operating_income,interest_expense,other_income:a.otherIncome,pretax_income,income_tax,net_income,diluted_shares,eps:net_income/diluted_shares,cash,receivables,inventory,other_current_assets,ppe,other_assets,assets,payables,other_current_liabilities,debt,other_liabilities,liabilities,equity,opening_cash:prev.cash,wc_change,stock_compensation,other_cfo:a.otherCfo,cfo,capex,other_cfi:a.otherCfi,cfi,debt_change,revolver,dividends,buybacks,other_cff:a.otherCff,cff,fx_cash:a.cashAdjustment,closing_cash:cash,ufcf:operating_income*(1-a.taxRate)+depreciation+amortization-capex-wc_change,
   investments,net_income_parent,nci_income,parent_equity:(prev.parent_equity??prev.equity)+net_income_parent-dividends-buybacks+stock_compensation+a.otherEquity,eps:net_income_parent/diluted_shares,bs_check:assets-liabilities-equity,cash_check:cash-prev.cash-cfo-cfi-cff-a.cashAdjustment,ppe_check:ppe-prev.ppe-capex+depreciation,equity_check:equity-prev.equity-net_income+dividends+buybacks-stock_compensation-a.otherEquity};
  out.push(row);prev=row;
  for(const [key,val]of Object.entries(row))if(typeof val==='number'&&!Number.isFinite(val))throw Error(`Forecast ${row.end}: nonfinite ${key}`);
  for(const key of ['bs_check','cash_check','ppe_check','equity_check'])if(!Number.isFinite(row[key])||Math.abs(row[key])>.01)throw Error(`Forecast ${row.end}: ${key} failed (${row[key]} million)`);
 }
 return out;
}
export function dcf(history,f,a) {
 validateAssumptions(a);const z=history.at(-1),pv=f.map((r,i)=>r.ufcf/(1+a.wacc)**(i+1)),terminalValue=f.at(-1).ufcf*(1+a.terminalGrowth)/(a.wacc-a.terminalGrowth),pvTerminal=terminalValue/(1+a.wacc)**5,enterpriseValue=pv.reduce((x,y)=>x+y,0)+pvTerminal;
 const minorityInterest=(z.equity-(z.parent_equity??z.equity));
 const equityValue=enterpriseValue+z.cash+z.investments-z.debt-minorityInterest,price=equityValue/z.diluted_shares;
 return {pv,terminalValue,pvTerminal,enterpriseValue,cash:z.cash,investments:z.investments,debt:z.debt,minorityInterest,equityValue,shares:z.diluted_shares,price,terminalShare:pvTerminal/enterpriseValue,upside:a.marketPrice?price/a.marketPrice-1:null};
}
export function reverseDCF(history,a,target=a.marketPrice){
 if(!(target>0))return {converged:false,error:'A positive dated market reference is required.'};
 const value=g=>{const b={...a,growth:g};return dcf(history,forecast(history,b),b).price;};
 let lo=-.15,hi=.60,fl,fh;
 try {fl=value(lo)-target;fh=value(hi)-target;}catch(e){return {converged:false,error:'Growth bracket creates an infeasible asset schedule: '+e.message};}
 if(fl*fh>0)return {converged:false,error:'Target outside growth bracket [-15%, 60%]. No implied growth reported.'};
 let mid,price;for(let n=0;n<120;n++){mid=(lo+hi)/2;price=value(mid);if(Math.abs(price-target)<1e-7)return {converged:true,growth:mid,price,residual:price-target,iterations:n+1,bracket:[-.15,.60]};if((price-target)*fl>0){lo=mid;fl=price-target;}else hi=mid;}
 return {converged:false,error:'Reverse DCF did not converge within price tolerance $0.0000001.'};
}
export function analyze(raw,overrides={}){
 if(overrides.priceDate&&overrides.priceDate.slice(0,10)>raw.as_of)throw Error('Market reference timestamp is after the research date.');
 const history=normalize(raw),assumptions={...defaultAssumptions(history,raw.ticker),...overrides},forecasts=forecast(history,assumptions),valuation=dcf(history,forecasts,assumptions);
 const scenarios=[['Bear',-.03,-.025,.01],['Base',0,0,0],['Bull',.03,.025,-.005]].map(([name,g,m,w])=>{const a={...assumptions,growth:assumptions.growth+g,ebitMargin:Math.max(0,assumptions.ebitMargin+m),wacc:assumptions.wacc+w};return {name,growth:a.growth,ebitMargin:a.ebitMargin,wacc:a.wacc,...dcf(history,forecast(history,a),a)};});
 const sensitivity=[-.01,-.005,0,.005,.01].map(w=>({wacc:assumptions.wacc+w,values:[-.01,-.005,0,.005,.01].map(g=>{const a={...assumptions,wacc:assumptions.wacc+w,terminalGrowth:assumptions.terminalGrowth+g};return a.wacc>a.terminalGrowth&&a.terminalGrowth>=0?dcf(history,forecasts,a).price:null;})}));
 const operatingSensitivity=['growth','ebitMargin','capexRate'].map(driver=>({driver,values:[-.01,0,.01].map(delta=>{const a={...assumptions,[driver]:assumptions[driver]+delta};try{return dcf(history,forecast(history,a),a).price;}catch{return null;}})}));
 return {schemaVersion:1,company:{ticker:raw.ticker,name:raw.name,currency:'USD',units:'USD millions; shares millions; per share USD'},asOf:raw.as_of,history,assumptions,forecasts,valuation,reverse:reverseDCF(history,assumptions),scenarios,sensitivity,operatingSensitivity,raw};
}
