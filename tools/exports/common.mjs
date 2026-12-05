import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createRequire} from 'node:module';
const runtimeModules=process.env.ARTIFACT_NODE_MODULES||path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules');
const {Workbook,SpreadsheetFile}=await import(createRequire(path.join(runtimeModules,'package.json')).resolve('@oai/artifact-tool'));

export const colors={ink:'#233B50', blue:'#336B87', pale:'#EAF0F4', input:'#FFF3CE', link:'#008000', source:'#0000FF', line:'#C9D5DD'};
export const num='#,##0.0;(#,##0.0);"-"';
export const money='$0.00;($0.00);"-"';
export const pct='0.0%;(0.0%);0.0%';
export const col=n=>{let s='';for(;n;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;};
export function sheet(wb,name,title,last='J',rows=80){
 const s=wb.worksheets.add(name);s.showGridLines=false;
 s.getRange(`A1:${last}${rows}`).format.font={name:'Helvetica Neue',size:10,color:colors.ink};
 s.getRange(`A1:${last}${rows}`).format.verticalAlignment='center';
 s.getRange(`A1:A${rows}`).format.columnWidth=2.83203125;
 s.getRange(`B1:B${rows}`).format.columnWidth=38;
 s.getRange(`C1:${last}${rows}`).format.columnWidth=14;
 s.getRange(`B5:${last}${rows}`).format.rowHeight=14;
 s.getRange('B2').values=[[title]];s.getRange('B2').format.font={name:'Helvetica Neue',size:14,bold:true,color:colors.ink};
 s.getRange(`B2:${last}2`).format.borders={bottom:{style:'thin',color:colors.line}};
 s.getRange('B3').values=[[name]];
 s.tabColor=colors.blue;
 return s;
}
export function value(s,address,v,{input=false,format=null}={}){
 const r=s.getRange(address);r.values=[[v??null]];r.format.horizontalAlignment=typeof v==='number'?'right':'left';
 if(input){r.format.fill=colors.input;r.format.font.color=colors.source;}
 if(format)r.setNumberFormat(format);
}
export function formula(s,address,f,{output=false,format=num}={}){
 const r=s.getRange(address);r.formulas=[[f]];r.format.font.color=output?colors.ink:(f.includes('!')?colors.link:'#000000');r.format.horizontalAlignment='right';if(format)r.setNumberFormat(format);
}
export function band(s,row,label,last='J'){
 value(s,`A${row}`,'x');s.getRange(`A${row}`).format.font.color='#CDD5DA';
 value(s,`B${row}`,label);s.getRange(`B${row}:${last}${row}`).format.fill=colors.pale;s.getRange(`B${row}:${last}${row}`).format.font.bold=true;
}
export function header(s,row,labels,start=2){
 const end=col(start+labels.length-1);s.getRange(`${col(start)}${row}:${end}${row}`).values=[labels];
 s.getRange(`${col(start)}${row}:${end}${row}`).format={fill:'#F2F2F2',font:{name:'Helvetica Neue',size:10,bold:true,color:colors.ink},horizontalAlignment:'center',verticalAlignment:'center',rowHeight:14};
}
export function createWorkbook(){return Workbook.create();}
export async function saveWorkbook(wb,path){wb.recalculate();await fs.mkdir(path.slice(0,path.lastIndexOf('/')),{recursive:true});const f=await SpreadsheetFile.exportXlsx(wb);await f.save(path);}
export async function preview(wb,sheetName,range,path){const blob=await wb.render({sheetName,range,scale:1.5,format:'png'});await fs.writeFile(path,new Uint8Array(await blob.arrayBuffer()));}
