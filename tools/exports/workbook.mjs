import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {pathToFileURL} from 'node:url';
import {ROWS} from '../../model.mjs';
import {createWorkbook,sheet,value,formula,band,header,saveWorkbook,preview,col,colors,num,money,pct} from './common.mjs';
const {paintCoverStyle,prepareCoverTitles}=await import(pathToFileURL(process.env.SPREADSHEET_COVER_HELPER||path.join(os.homedir(),'.codex/plugins/cache/openai-primary-runtime/spreadsheets/26.1204.11421/skills/spreadsheets/container_tools/paint_cover_style.mjs')).href);

const drivers=[['growth','Revenue growth'],['grossMargin','Gross margin'],['ebitMargin','EBIT margin'],['depreciationRate','Depreciation / revenue'],['amortizationRate','Amortization / revenue'],['capexRate','Capex / revenue'],['taxRate','Tax rate'],['arRate','Receivables / revenue'],['inventoryRate','Inventory / cost of revenue'],['otherCurrentAssetsRate','Other operating current assets / revenue'],['apRate','Payables / cost of revenue'],['otherCurrentLiabilitiesRate','Other operating current liabilities / revenue'],['interestRate','Interest / opening borrowings'],['dividendPayout','Dividend payout / parent net income'],['stockCompRate','Stock compensation / revenue'],['shareChange','Diluted share change'],['debtChange','Planned net borrowings ($M)'],['buybacks','Share repurchases ($M)'],['otherIncome','Other pretax income ($M)'],['otherCfo','Other operating cash ($M)'],['otherCfi','Other investing cash ($M)'],['otherCff','Other financing cash ($M)'],['cashAdjustment','FX / cash adjustment ($M)'],['otherEquity','Other equity ($M)'],['minorityIncomeRate','Noncontrolling share / consolidated income']];
const ar=Object.fromEntries(drivers.map(([k],i)=>[k,9+i]));
const rows=[...ROWS];rows.splice(rows.findIndex(([k])=>k==='cash')+1,0,['investments','Short-term investments']);
if(!rows.some(([k])=>k==='net_income_parent'))rows.splice(rows.findIndex(([k])=>k==='net_income')+1,0,['net_income_parent','Net income attributable to parent']);
rows.splice(rows.findIndex(([k])=>k==='debt_change')+1,0,['revolver','Automatic cash-deficit funding']);
if(!rows.some(([k])=>k==='parent_equity'))rows.push(['parent_equity','Parent company equity']);
const rr=Object.fromEntries(rows.map(([k],i)=>[k,i+9]));
const cashRow=rr.cash;
export const exportMap={forecastRows:rr,assumptionRows:ar,priceCell:'DCF!C27',growthCell:'Assumptions!F9'};
function fmt(k){return k==='eps'?money:k.endsWith('_check')?'0.00;(0.00);0.00':num;}
function dateHeader(s,periods,start=3){header(s,7,['USD millions',...periods.map(p=>`FY:${p.end.slice(2,4)}${p.actual?'A':'E'}`)],2);s.freezePanes.freezeRows(7);s.freezePanes.freezeColumns(2);}
function link(s,address,sheetName,cell,output=false,format=num){formula(s,address,`='${sheetName}'!${cell}`,{output,format});}
function scalar(a,k){return `Assumptions!$C$${k==='wacc'?5:k==='terminalGrowth'?6:7}`;}
function label(s,r,k){value(s,`B${r}`,k);}

export async function buildWorkbook(report,output,{render=true}={}){
 const wb=createWorkbook(),history=report.history,years=[...history,...report.forecasts],a=report.assumptions;
 const cover=wb.worksheets.add('Cover');cover.showGridLines=false;
 paintCoverStyle(cover,{style:'sharkskin',accent:colors.blue});const anchors=prepareCoverTitles(cover,{style:'sharkskin',titleWidthPx:650});
 [report.company.name,'Integrated financial model',`${report.company.ticker} | ${report.asOf}`].forEach((v,i)=>{value(cover,anchors[i],v);cover.getRange(anchors[i]).format.font={name:'Helvetica Neue',size:i===0?28:i===1?17:10,color:colors.ink,bold:i===0,italic:i===2};});
 const summary=sheet(wb,'Summary','Investment and financial summary','J',50);
 const ass=sheet(wb,'Assumptions','Forecast assumptions','J',48);
 const forecast=sheet(wb,'Forecast','Integrated three-statement model','J',rows.length+20);
 const schedules=sheet(wb,'Schedules','Supporting financial schedules','J',65);
 const dcf=sheet(wb,'DCF','Discounted cash flow valuation','J',42);
 const reverse=sheet(wb,'Reverse DCF','Market-implied revenue growth','AA',80);
 const scenarios=sheet(wb,'Scenarios','Bull, base and bear valuation','AA',20);
 const sensitivity=sheet(wb,'Sensitivity','Valuation sensitivities','AA',42);
 const comps=sheet(wb,'Comparables','Comparable valuation availability','J',24);
 const actuals=sheet(wb,'Actuals','Historical normalized financial statements','E',rows.length+22);
 const sources=sheet(wb,'Sources','Financial source references','K',190);
 const checks=sheet(wb,'Checks','Independent reconciliation checks','J',30);
 // Raw normalized historical inputs retain derivation labels and field-level filing evidence.
 dateHeader(actuals,history);dateHeader(forecast,years);dateHeader(schedules,years);
 rows.forEach(([k,label],i)=>{value(actuals,`B${rr[k]}`,label);value(forecast,`B${rr[k]}`,label);history.forEach((h,j)=>{value(actuals,`${col(j+3)}${rr[k]}`,h[k]??'n.a.',{input:true,format:fmt(k)});link(forecast,`${col(j+3)}${rr[k]}`,'Actuals',`${col(j+3)}${rr[k]}`,false,fmt(k));});});
 value(actuals,'B5','Latest filed annual facts, normalized to USD millions. Derived residuals are labeled in Sources.');actuals.getRange('B5:E5').merge();actuals.getRange('B5').format.font={italic:true,size:10};
 const historicalScope=report.company.ticker==='WMT'?'Walmart reports combined depreciation and amortization. The simplified model allocates that combined amount to the PP&E / finance-ROU pool. Separate amortization is not available as a distinct historical input; zero is an allocation convention, not a claim of zero actual amortization.':'Historical cash-flow residuals retain reported total cash flows. Historical working-capital and net-borrowing detail are unavailable separately; n.a. is not a reported zero.';
 const noteRow=rows.length+11;value(actuals,`B${noteRow}`,historicalScope);actuals.getRange(`B${noteRow}:E${noteRow+4}`).merge();actuals.getRange(`B${noteRow}`).format.wrapText=true;
 // Every forecast driver can be changed independently by fiscal year.
 value(ass,'B5','WACC');value(ass,'C5',a.wacc,{input:true,format:pct});
 value(ass,'B6','Terminal growth');value(ass,'C6',a.terminalGrowth,{input:true,format:pct});
 value(ass,'B7','Market reference ($/share)');value(ass,'C7',a.marketPrice,{input:true,format:money});
 value(ass,'D5','Price date');value(ass,'E5',a.priceDate??'Unavailable',{format:'yyyy-mm-dd hh:mm "UTC"'});
 value(ass,'D6','Valuation date');value(ass,'E6',report.asOf);
 // Restore period header below scalar controls.
 header(ass,8,['USD millions unless a rate',...years.map(p=>`FY:${p.end.slice(2,4)}${p.actual?'A':'E'}`)],2);ass.freezePanes.freezeRows(8);
 drivers.forEach(([k,label])=>{value(ass,`B${ar[k]}`,label);for(let j=0;j<5;j++)value(ass,`${col(j+6)}${ar[k]}`,a[k],{input:true,format:k.endsWith('Rate')||['growth','grossMargin','ebitMargin','dividendPayout','shareChange'].includes(k)?pct:num});});
 value(ass,'B35','Missing inputs');formula(ass,'F35','=COUNTBLANK(F9:J33)',{format:'0'});
 value(ass,'B36','Rate / accounting validity');formula(ass,'F36','=IF(AND(C5>C6,C6>=0,MIN(F9:J9)>-0.95,MAX(F9:J9)<=1,MIN(F10:J11)>=0,MAX(F10:J11)<=1,F10>=F11,G10>=G11,H10>=H11,I10>=I11,J10>=J11,MIN(F12:J23)>=0,MAX(F15:J15)<=1,MAX(F22:J22)<=1,MIN(F24:J24)>-1,MIN(F37:J37)>=-0.01,MAX(F37:J37)<=0.01),"Valid","Check assumptions")',{format:null});
 value(ass,'B37','Unfunded accounting adjustment ($M)');for(let j=0;j<5;j++){const c=col(6+j);formula(ass,`${c}37`,`=SUM(${c}28:${c}31)-${c}32`,{format:'0.00;(0.00);0.00'});}
 value(ass,'B38','Other cash/equity assumptions must satisfy accounting. A nonzero reconciliation residual invalidates the forecast.');ass.getRange('B38:J39').merge();ass.getRange('B38').format.wrapText=true;
 value(ass,'B41',report.company.ticker==='WMT'?historicalScope:'Noncurrent residuals are held flat except amortization. Forecasts exclude acquisitions and new finance leases.');ass.getRange('B41:J43').merge();ass.getRange('B41').format.wrapText=true;
 // Forecast formulas implement the shared model's statement integration directly.
 for(let j=0;j<5;j++){
  const c=col(j+6),p=col(j+5),r=k=>`${c}${rr[k]}`,prev=k=>`${p}${rr[k]}`,d=k=>`Assumptions!${c}${ar[k]}`;
  const f={
   revenue:`${prev('revenue')}*(1+${d('growth')})`,cost_of_revenue:`${r('revenue')}*(1-${d('grossMargin')})`,gross_profit:`${r('revenue')}-${r('cost_of_revenue')}`,opex:`${r('gross_profit')}-${r('operating_income')}`,ebitda:`SUM(${r('operating_income')},${r('depreciation')},${r('amortization')})`,depreciation:`${r('revenue')}*${d('depreciationRate')}`,amortization:`${r('revenue')}*${d('amortizationRate')}`,operating_income:`${r('revenue')}*${d('ebitMargin')}`,interest_expense:`${prev('debt')}*${d('interestRate')}`,other_income:d('otherIncome'),pretax_income:`${r('operating_income')}-${r('interest_expense')}+${r('other_income')}`,income_tax:`MAX(${r('pretax_income')},0)*${d('taxRate')}`,net_income:`${r('pretax_income')}-${r('income_tax')}`,diluted_shares:`${prev('diluted_shares')}*(1+${d('shareChange')})`,eps:`${r('net_income')}/${r('diluted_shares')}`,
   cash:`${r('opening_cash')}+SUM(${r('cfo')},${r('cfi')},${r('cff')},${r('fx_cash')})`,investments:prev('investments'),receivables:`${r('revenue')}*${d('arRate')}`,inventory:`${r('cost_of_revenue')}*${d('inventoryRate')}`,other_current_assets:`${r('revenue')}*${d('otherCurrentAssetsRate')}`,ppe:`${prev('ppe')}+${r('capex')}-${r('depreciation')}`,other_assets:`${prev('other_assets')}-${r('amortization')}`,assets:`SUM(${r('cash')},${r('investments')},${r('receivables')},${r('inventory')},${r('other_current_assets')},${r('ppe')},${r('other_assets')})`,payables:`${r('cost_of_revenue')}*${d('apRate')}`,other_current_liabilities:`${r('revenue')}*${d('otherCurrentLiabilitiesRate')}`,debt:`${prev('debt')}+${r('debt_change')}`,other_liabilities:prev('other_liabilities'),liabilities:`SUM(${r('payables')},${r('other_current_liabilities')},${r('debt')},${r('other_liabilities')})`,equity:`${prev('equity')}+${r('net_income')}-${r('dividends')}-${r('buybacks')}+${r('stock_compensation')}+${d('otherEquity')}`,
   opening_cash:prev('cash'),wc_change:`SUM(${r('receivables')},${r('inventory')},${r('other_current_assets')})-SUM(${r('payables')},${r('other_current_liabilities')})-SUM(${prev('receivables')},${prev('inventory')},${prev('other_current_assets')})+SUM(${prev('payables')},${prev('other_current_liabilities')})`,stock_compensation:`${r('revenue')}*${d('stockCompRate')}`,other_cfo:d('otherCfo'),cfo:`SUM(${r('net_income')},${r('depreciation')},${r('amortization')},${r('stock_compensation')},${r('other_cfo')})-${r('wc_change')}`,capex:`${r('revenue')}*${d('capexRate')}`,other_cfi:d('otherCfi'),cfi:`-${r('capex')}+${r('other_cfi')}`,debt_change:`${d('debtChange')}+${r('revolver')}`,revolver:`MAX(0,-(${r('opening_cash')}+${r('cfo')}+${r('cfi')}+${d('debtChange')}-${r('dividends')}-${r('buybacks')}+${d('otherCff')}+${d('cashAdjustment')}))`,dividends:`MAX(${r('net_income')},0)*${d('dividendPayout')}`,buybacks:d('buybacks'),other_cff:d('otherCff'),cff:`${r('debt_change')}-${r('dividends')}-${r('buybacks')}+${r('other_cff')}`,fx_cash:d('cashAdjustment'),closing_cash:r('cash'),ufcf:`${r('operating_income')}*(1-${d('taxRate')})+${r('depreciation')}+${r('amortization')}-${r('capex')}-${r('wc_change')}`,bs_check:`${r('assets')}-${r('liabilities')}-${r('equity')}`,cash_check:`${r('cash')}-${r('opening_cash')}-${r('cfo')}-${r('cfi')}-${r('cff')}-${r('fx_cash')}`,ppe_check:`${r('ppe')}-${prev('ppe')}-${r('capex')}+${r('depreciation')}`,equity_check:`${r('equity')}-${prev('equity')}-${r('net_income')}+${r('dividends')}+${r('buybacks')}-${r('stock_compensation')}-${d('otherEquity')}`};
  f.net_income_parent=`${r('net_income')}*(1-${d('minorityIncomeRate')})`;
  f.eps=`${r('net_income_parent')}/${r('diluted_shares')}`;
  f.dividends=`MAX(${r('net_income_parent')},0)*${d('dividendPayout')}`;
  f.parent_equity=`${prev('parent_equity')}+${r('net_income_parent')}-${r('dividends')}-${r('buybacks')}+${r('stock_compensation')}+${d('otherEquity')}`;
  for(const [k,expr] of Object.entries(f))formula(forecast,r(k),'='+expr,{format:fmt(k)});
 }
 for(const k of ['gross_profit','ebitda','operating_income','net_income','cash','assets','liabilities','equity','cfo','cfi','cff','closing_cash','ufcf'])forecast.getRange(`B${rr[k]}:J${rr[k]}`).format.font.bold=true;
 for(const k of ['bs_check','cash_check','ppe_check','equity_check']){forecast.getRange(`C${rr[k]}:J${rr[k]}`).format.font.color=colors.ink;forecast.getRange(`F${rr[k]}:J${rr[k]}`).conditionalFormats.add('cellIs',{operator:'notBetween',formula:[-.01,.01],format:{fill:'#FDE5E5',font:{color:'#9B1C1C',bold:true}}});}
 // Supporting schedules show opening balances and linked additions/payments.
 const scheduleRows=[['Opening PP&E',null,'ppe',true],['Capex','capex'],['Depreciation','depreciation'],['Closing PP&E','ppe'],['Opening debt',null,'debt',true],['Planned net borrowing','debtChange','assumption'],['Cash-deficit funding','revolver'],['Closing debt','debt'],['Interest','interest_expense'],['Opening equity',null,'equity',true],['Net income','net_income'],['Dividends','dividends'],['Share repurchases','buybacks'],['Stock compensation','stock_compensation'],['Other equity','otherEquity','assumption'],['Closing equity','equity'],['Diluted shares','diluted_shares'],['Operating working capital','working_capital'],['Change in working capital','wc_change']];
 scheduleRows.forEach(([label,k,mode,opening],i)=>{const r=i+9;value(schedules,`B${r}`,label);years.forEach((y,j)=>{const c=col(j+3);if(opening){if(j)link(schedules,`${c}${r}`,'Forecast',`${col(j+2)}${rr[mode]}`);}else if(mode==='assumption'){if(j>=3)link(schedules,`${c}${r}`,'Assumptions',`${c}${ar[k]}`);}else if(k==='working_capital')formula(schedules,`${c}${r}`,`=SUM(Forecast!${c}${rr.receivables},Forecast!${c}${rr.inventory},Forecast!${c}${rr.other_current_assets})-SUM(Forecast!${c}${rr.payables},Forecast!${c}${rr.other_current_liabilities})`);else if(y[k]!==null&&y[k]!==undefined)link(schedules,`${c}${r}`,'Forecast',`${c}${rr[k]}`);});});
 // DCF uses end-year discounting with a transparent enterprise/equity bridge.
 value(dcf,'B5','WACC');link(dcf,'C5','Assumptions','C5',false,pct);value(dcf,'B6','Terminal growth');link(dcf,'C6','Assumptions','C6',false,pct);value(dcf,'B7','Market reference');link(dcf,'C7','Assumptions','C7',false,money);
 header(dcf,9,['USD millions',...report.forecasts.map(p=>`FY:${p.end.slice(2,4)}E`)],2);
 const dcfRows=[['Revenue','revenue'],['EBIT','operating_income'],['Depreciation','depreciation'],['Amortization','amortization'],['Capital expenditure','capex'],['Change in working capital','wc_change'],['Unlevered free cash flow','ufcf']];
 dcfRows.forEach(([label,k],i)=>{value(dcf,`B${10+i}`,label);for(let j=0;j<5;j++)link(dcf,`${col(j+3)}${10+i}`,'Forecast',`${col(j+6)}${rr[k]}`);});
 value(dcf,'B17','PV of free cash flow');for(let j=0;j<5;j++)formula(dcf,`${col(j+3)}17`,`=${col(j+3)}16/(1+$C$5)^${j+1}`);
 const dl={19:['Terminal value','=G16*(1+$C$6)/($C$5-$C$6)'],20:['PV of terminal value','=C19/(1+$C$5)^5'],21:['Enterprise value','=SUM(C17:G17)+C20'],22:['Cash',`=Forecast!E${rr.cash}`],23:['Short-term investments',`=Forecast!E${rr.investments}`],24:['Debt including finance leases',`=Forecast!E${rr.debt}`],25:['Noncontrolling / mezzanine equity',`=Forecast!E${rr.equity}-Forecast!E${rr.parent_equity}`],26:['Equity value','=SUM(C21:C23)-SUM(C24:C25)'],27:['Value per diluted share',`=IF(AND(Assumptions!F35=0,Assumptions!F36="Valid"),C26/Forecast!E${rr.diluted_shares},"Input needed")`],28:['Diluted shares',`=Forecast!E${rr.diluted_shares}`],29:['PV terminal / enterprise value','=IFERROR(C20/C21,"n.a.")'],30:['Upside / downside','=IF(C7>0,IFERROR(C27/C7-1,"n.a."),"Unavailable")']};
 for(const [r,[label,f]]of Object.entries(dl)){value(dcf,`B${r}`,label);formula(dcf,`C${r}`,f,{format:+r===27?money:+r>=29?pct:num});}
 value(dcf,'B33','End-year convention. Stock compensation remains an expense in unlevered FCF.');dcf.getRange('B33:J34').merge();dcf.getRange('B33').format.wrapText=true;
 value(dcf,'B36','Terminal FCF retains year-five cash reinvestment intensity. Weighted-average diluted shares and book noncontrolling interests are valuation proxies.');dcf.getRange('B36:J38').merge();dcf.getRange('B36').format.wrapText=true;
 // Compact valuation helper used by reverse DCF, operating sensitivities, and cases.
 // Each step exposes revenue, operating WC, UFCF and present value for five years.
 function valuationHelper(s,row,{growthExpr,marginDelta='0',capexDelta='0',waccExpr,priceCol='F',growthIsConstant=false}){
  for(let j=0;j<5;j++){
   const rev=col(8+j),wc=col(13+j),fcf=col(18+j),pv=col(23+j),ac=col(6+j),d=k=>`Assumptions!${ac}${ar[k]}`;
   const gr=growthIsConstant?growthExpr:`(${d('growth')}+${growthExpr})`,prevRev=j?`${col(7+j)}${row}`:`Forecast!$E$${rr.revenue}`;
   formula(s,`${rev}${row}`,`=${prevRev}*(1+${gr})`);
   formula(s,`${wc}${row}`,`=${rev}${row}*(${d('arRate')}+${d('otherCurrentAssetsRate')}-${d('otherCurrentLiabilitiesRate')}+(1-${d('grossMargin')})*(${d('inventoryRate')}-${d('apRate')}))`);
   const prevWC=j?`${col(12+j)}${row}`:`SUM(Forecast!$E$${rr.receivables},Forecast!$E$${rr.inventory},Forecast!$E$${rr.other_current_assets})-SUM(Forecast!$E$${rr.payables},Forecast!$E$${rr.other_current_liabilities})`;
   formula(s,`${fcf}${row}`,`=${rev}${row}*(MAX(0,${d('ebitMargin')}+${marginDelta})*(1-${d('taxRate')})+${d('depreciationRate')}+${d('amortizationRate')}-${d('capexRate')}-${capexDelta})-(${wc}${row}-(${prevWC}))`);
   formula(s,`${pv}${row}`,`=${fcf}${row}/(1+${waccExpr})^${j+1}`);
  }
  formula(s,`${priceCol}${row}`,`=(SUM(W${row}:AA${row})+V${row}*(1+Assumptions!$C$6)/(${waccExpr}-Assumptions!$C$6)/(1+${waccExpr})^5+DCF!$C$22+DCF!$C$23-DCF!$C$24-DCF!$C$25)/DCF!$C$28`,{format:money});
 }
 // The reverse solve is explicit bisection with bracket endpoints and a final price residual.
 value(reverse,'B5','Implied constant revenue growth');formula(reverse,'C5','=IF(D5="Converged",E65,"Unavailable")',{format:pct});value(reverse,'B6','Price residual ($)');link(reverse,'C6','Reverse DCF','G65',false,'0.000000000');
 header(reverse,8,['Iteration','Lower growth','Upper growth','Trial growth','Trial value/share','Price residual',...Array.from({length:5},(_,i)=>`Revenue Y${i+1}`),...Array.from({length:5},(_,i)=>`Op. WC Y${i+1}`),...Array.from({length:5},(_,i)=>`UFCF Y${i+1}`),...Array.from({length:5},(_,i)=>`PV UFCF Y${i+1}`)],2);
 // Rows 9 and 10 establish bracket values; rows 11-65 bisect. No unsupported target is reported.
 for(const [row,g]of [[9,-.15],[10,.60]]){value(reverse,`B${row}`,row===9?'Lower endpoint':'Upper endpoint');value(reverse,`E${row}`,g,{format:pct});valuationHelper(reverse,row,{growthExpr:`E${row}`,waccExpr:'Assumptions!$C$5',growthIsConstant:true});formula(reverse,`G${row}`,`=F${row}-Assumptions!$C$7`,{format:'0.000000000'});}
 for(let row=11;row<=65;row++){
  value(reverse,`B${row}`,row-10);formula(reverse,`C${row}`,row===11?'=E9':`=IF(G${row-1}*$G$9>0,E${row-1},C${row-1})`,{format:pct});formula(reverse,`D${row}`,row===11?'=E10':`=IF(G${row-1}*$G$9>0,D${row-1},E${row-1})`,{format:pct});formula(reverse,`E${row}`,`=(C${row}+D${row})/2`,{format:pct});valuationHelper(reverse,row,{growthExpr:`E${row}`,waccExpr:'Assumptions!$C$5',growthIsConstant:true});formula(reverse,`G${row}`,`=F${row}-Assumptions!$C$7`,{format:'0.0000;(0.0000);0.0000'});
 }
 formula(reverse,'D5','=IF(AND(Assumptions!C7>0,G9*G10<=0,ABS(G65)<0.0000001),"Converged","No valid solution")',{format:null});reverse.freezePanes.freezeRows(8);reverse.freezePanes.freezeColumns(7);
 // Simultaneous live operating scenarios. Helpers remain visible to the right.
 header(scenarios,8,['Scenario','Growth change','Margin change','WACC','Value/share','vs market',...Array.from({length:5},(_,i)=>`Revenue Y${i+1}`),...Array.from({length:5},(_,i)=>`Op. WC Y${i+1}`),...Array.from({length:5},(_,i)=>`UFCF Y${i+1}`),...Array.from({length:5},(_,i)=>`PV UFCF Y${i+1}`)],2);
 [['Bear',-.03,-.025,.01],['Base',0,0,0],['Bull',.03,.025,-.005]].forEach(([name,g,m,w],i)=>{const r=i+9;value(scenarios,`B${r}`,name);value(scenarios,`C${r}`,g,{input:true,format:pct});value(scenarios,`D${r}`,m,{input:true,format:pct});formula(scenarios,`E${r}`,`=Assumptions!$C$5+${w}`,{format:pct});valuationHelper(scenarios,r,{growthExpr:`C${r}`,marginDelta:`D${r}`,waccExpr:`E${r}`});formula(scenarios,`G${r}`,`=IF(Assumptions!$C$7>0,IFERROR(F${r}/Assumptions!$C$7-1,"n.a."),"Unavailable")`,{format:pct});});
 // Direct-formula WACC/g sensitivity uses unchanged base operating cash flows.
 value(sensitivity,'B5','Value per diluted share ($)');
 value(sensitivity,'B7','WACC / terminal growth');value(sensitivity,'D6','Terminal growth');sensitivity.getRange('D6:H6').merge();
 const offsets=[-.01,-.005,0,.005,.01];offsets.forEach((g,j)=>formula(sensitivity,`${col(j+4)}7`,`=Assumptions!$C$6+${g}`,{format:pct}));
 offsets.forEach((w,i)=>{const r=i+8;formula(sensitivity,`C${r}`,`=Assumptions!$C$5+${w}`,{format:pct});offsets.forEach((_,j)=>{const c=col(j+4);formula(sensitivity,`${c}${r}`,`=(DCF!$C$16/(1+$C${r})+DCF!$D$16/(1+$C${r})^2+DCF!$E$16/(1+$C${r})^3+DCF!$F$16/(1+$C${r})^4+DCF!$G$16/(1+$C${r})^5+DCF!$G$16*(1+${c}$7)/($C${r}-${c}$7)/(1+$C${r})^5+DCF!$C$22+DCF!$C$23-DCF!$C$24-DCF!$C$25)/DCF!$C$28`,{format:money});});});sensitivity.getRange('F10').format.fill=colors.pale;
 band(sensitivity,15,'Operating growth sensitivity','G');header(sensitivity,17,['Growth change','Revenue growth Y1','Value per share'],2);
 [-.04,-.02,0,.02,.04].forEach((g,i)=>{const r=18+i;value(sensitivity,`B${r}`,g,{input:true,format:pct});formula(sensitivity,`C${r}`,`=Assumptions!F${ar.growth}+B${r}`,{format:pct});valuationHelper(sensitivity,r,{growthExpr:`B${r}`,waccExpr:'Assumptions!$C$5',priceCol:'D'});});
 band(sensitivity,25,'Operating margin sensitivity','G');header(sensitivity,26,['Margin change','EBIT margin Y1','Value per share'],2);
 [-.01,0,.01].forEach((m,i)=>{const r=27+i;value(sensitivity,`B${r}`,m,{input:true,format:pct});formula(sensitivity,`C${r}`,`=Assumptions!F${ar.ebitMargin}+B${r}`,{format:pct});valuationHelper(sensitivity,r,{growthExpr:'0',marginDelta:`B${r}`,waccExpr:'Assumptions!$C$5',priceCol:'D'});});
 band(sensitivity,32,'Cash capital expenditure sensitivity','G');header(sensitivity,33,['Capex rate change','Capex / revenue Y1','Value per share'],2);
 [-.01,0,.01].forEach((m,i)=>{const r=34+i;value(sensitivity,`B${r}`,m,{input:true,format:pct});formula(sensitivity,`C${r}`,`=Assumptions!F${ar.capexRate}+B${r}`,{format:pct});valuationHelper(sensitivity,r,{growthExpr:'0',capexDelta:`B${r}`,waccExpr:'Assumptions!$C$5',priceCol:'D'});});
 // No unsupported peer estimates are fabricated.
 value(comps,'B5','Trading-comparable valuation unavailable');comps.getRange('B5').format.font.bold=true;
 value(comps,'B7','A same-date, source-verified peer set with comparable EV, debt, lease and forward operating metrics is not available in this annual snapshot.');comps.getRange('B7:J9').merge();comps.getRange('B7').format.wrapText=true;
 value(comps,'B11','No comparable multiple or peer-implied price is included in the investment conclusion.');comps.getRange('B11:J12').merge();comps.getRange('B11').format.wrapText=true;
 // Field-level provenance includes unscaled primary figures, dates, tags, and filing URLs.
 header(sources,7,['Fiscal end','Field','Reported value','Unit','SEC tag','Filed date','Accession','Filing URL','Calculation / note'],2);sources.getRange('C1:C190').format.columnWidth=28;sources.getRange('F1:F190').format.columnWidth=45;sources.getRange('I1:I190').format.columnWidth=55;sources.getRange('J1:J190').format.columnWidth=58;
 let sourceRow=8;for(const h of history){const raw=report.raw.periods.find(p=>p.end===h.end);for(const [k,v]of Object.entries(raw.values)){const src=raw.sources[k]||{};const vals=[h.end,k,v,src.unit??'USD',src.tag??'Derived / supplied',src.filed??'',src.accn??'',src.filing_url??report.raw.raw_source,src.derivation??src.note??''];sources.getRange(`B${sourceRow}:J${sourceRow}`).values=[vals];sourceRow++;}}
 const derivedNotes=[['other_current_assets','Current assets less cash, investments, receivables and inventory.'],['other_assets','Total assets less current assets and net PP&E.'],['other_current_liabilities','Current liabilities less payables, current borrowings and current finance leases.'],['other_liabilities','Total liabilities less current liabilities, noncurrent debt and noncurrent finance leases.'],['other_cfo','Reported CFO less net income, D&A and stock compensation. Historical WC detail unavailable separately.'],['other_cfi','Reported investing cash flow plus capex.'],['other_cff','Reported financing cash flow plus dividends and repurchases. Net debt detail unavailable separately.'],['fx_cash','Cash balance change less reported CFO, CFI and CFF; includes currency/restricted-cash basis adjustment.'],['equity','Reported total equity plus separately tagged mezzanine equity where present.']];
 for(const [k,note]of derivedNotes){value(sources,`B${sourceRow}`,'Normalization');value(sources,`C${sourceRow}`,k);value(sources,`J${sourceRow}`,note);sourceRow++;}
 if(report.quote){const q=report.quote;sources.getRange(`B${sourceRow}:J${sourceRow}`).values=[['Market reference','Reference price',a.marketPrice,'USD/share','Secondary price reference',a.priceDate??'','',q.source_url??'','Dated secondary reference. Not an independently verified official close.']];sourceRow++;}
 sources.getRange(`I8:I${sourceRow}`).format.font={name:'Helvetica Neue',size:10,color:colors.blue,underline:'single'};
 sources.getRange(`B8:J${sourceRow}`).format.rowHeight=14;sources.freezePanes.freezeRows(7);sources.freezePanes.freezeColumns(3);
 // Reconciliations stay terminal and do not feed business calculations.
 dateHeader(checks,years);let cr=9;for(const k of ['bs_check','cash_check','ppe_check','equity_check']){value(checks,`B${cr}`,rows.find(x=>x[0]===k)[1]);years.forEach((y,j)=>{if(y[k]!==null&&y[k]!==undefined)link(checks,`${col(j+3)}${cr}`,'Forecast',`${col(j+3)}${rr[k]}`,true,'0.00;(0.00);0.00');else value(checks,`${col(j+3)}${cr}`,'Unavailable');});cr++;}
 value(checks,'B15','Scenario base less live DCF');formula(checks,'C15','=Scenarios!F10-DCF!C27',{format:'0.000000000'});
 value(checks,'B16','Sensitivity center less live DCF');formula(checks,'C16','=Sensitivity!F10-DCF!C27',{format:'0.000000000'});
 value(checks,'B17','Reverse DCF residual');link(checks,'C17','Reverse DCF','G65',true,'0.000000000');
 value(checks,'B19','Balance / schedule tolerance ($M)');value(checks,'C19',.01,{format:'0.00'});value(checks,'B20','Reverse DCF tolerance ($/share)');value(checks,'C20',1e-7,{format:'0.0000000'});
 checks.getRange('C9:J12').conditionalFormats.add('cellIs',{operator:'notBetween',formula:[-.01,.01],format:{fill:'#FDE5E5',font:{color:'#9B1C1C',bold:true}}});
 // The opening summary links only to completed calculations.
 value(summary,'B5',`${report.company.ticker} | as of ${report.asOf}`);value(summary,'B7','Value per diluted share');link(summary,'C7','DCF','C27',true,money);value(summary,'B8','Market reference');link(summary,'C8','Assumptions','C7',true,money);value(summary,'B9','Price date');link(summary,'C9','Assumptions','E5',true,'yyyy-mm-dd hh:mm "UTC"');summary.getRange('C9:D9').merge();value(summary,'B10','Upside / downside');link(summary,'C10','DCF','C30',true,pct);
 value(summary,'B12','Implied constant revenue growth');link(summary,'C12','Reverse DCF','C5',true,pct);value(summary,'B13','Terminal value / enterprise value');link(summary,'C13','DCF','C29',true,pct);
 header(summary,16,['Scenario','Value/share','vs market'],2);for(let i=0;i<3;i++){link(summary,`B${17+i}`,'Scenarios',`B${9+i}`,true,null);link(summary,`C${17+i}`,'Scenarios',`F${9+i}`,true,money);link(summary,`D${17+i}`,'Scenarios',`G${9+i}`,true,pct);}
 value(summary,'B22','Forecast assumptions');value(summary,'C22','Edit blue values on Assumptions; forecasts and valuation recalculate.');summary.getRange('C22:J23').merge();summary.getRange('C22').format.wrapText=true;
 value(summary,'B25','Methodology');value(summary,'C25','Three annual history years and five forecast years. Cash rolls from the cash flow statement. A revolver finances deficits. No investment recommendation is forced.');summary.getRange('C25:J27').merge();summary.getRange('C25').format.wrapText=true;
 value(summary,'B29','Coverage limitations');value(summary,'C29','Curated nonfinancial companies only. Annual snapshots, dated market reference, no live prices or peer multiple recommendation. Scenario assumptions are analyst inputs.');summary.getRange('C29:J31').merge();summary.getRange('C29').format.wrapText=true;
 dcf.getRange('B27:C27').format.font.bold=true;dcf.getRange('C27').format.font.color=colors.ink;summary.getRange('B7:C7').format.font.bold=true;
 wb.recalculate();
 const base=dcf.getRange('C27').values[0][0];if(Math.abs(base-report.valuation.price)>1e-7)throw Error(`Workbook/application DCF mismatch: ${base} vs ${report.valuation.price}`);
 const scan=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:30},summary:'Export calculation error scan'});
 const evidence={ticker:report.company.ticker,appPrice:report.valuation.price,workbookPrice:base,reversePriceResidual:reverse.getRange('G65').values[0][0],scenarioBaseResidual:checks.getRange('C15').values[0][0],sensitivityCenterResidual:checks.getRange('C16').values[0][0],formulaErrorScan:scan.ndjson,map:exportMap};
 await saveWorkbook(wb,output);await fs.writeFile(output+'.evidence.json',JSON.stringify(evidence,null,2));
 if(render){const pd=path.join(path.dirname(output),'previews',report.company.ticker);await fs.mkdir(pd,{recursive:true});for(const [s,r]of [['Summary','A1:J32'],['Assumptions','A1:J39'],['Forecast',`A1:J${rows.length+9}`],['Schedules','A1:J30'],['DCF','A1:J35'],['Reverse DCF','A1:G16'],['Scenarios','A1:G13'],['Sensitivity','A1:H36'],['Comparables','A1:J14'],['Actuals',`A1:E${rows.length+9}`],['Sources','A1:J18'],['Checks','A1:J22']])await preview(wb,s,r,path.join(pd,s.replaceAll(' ','-')+'.png'));await preview(wb,'Cover','A1:EN100',path.join(pd,'Cover.png'));}
 return evidence;
}
if(process.argv[1]&&import.meta.url===new URL(process.argv[1],'file:').href){const r=JSON.parse(await fs.readFile(process.argv[2],'utf8'));console.log(JSON.stringify(await buildWorkbook(r,process.argv[3]),null,2));}
