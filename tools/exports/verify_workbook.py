"""Native spreadsheet recalculation and export checks. Uses openpyxl only to read."""
import json,sys,tempfile,subprocess,shutil
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as ET
import openpyxl

S='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
P='{http://schemas.openxmlformats.org/package/2006/relationships}'

def patch_cell(source,destination,sheet_name,address,number):
    with ZipFile(source) as z:
        parts={n:z.read(n) for n in z.namelist()}
    workbook=ET.fromstring(parts['xl/workbook.xml'])
    sheetid=next(i+1 for i,s in enumerate(workbook.find(S+'sheets')) if s.get('name')==sheet_name)
    target=f'xl/worksheets/sheet{sheetid}.xml'
    root=ET.fromstring(parts[target]);cell=root.find(f'.//{S}c[@r="{address}"]')
    if cell is None:raise ValueError(f'Missing {sheet_name}!{address}')
    for child in list(cell):cell.remove(child)
    if number is None:cell.attrib.pop('t',None)
    else:
        cell.set('t','n');ET.SubElement(cell,S+'v').text=str(number)
    parts[target]=ET.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
    # A direct test-input edit must invalidate old formula caches before opening
    # in an independent calculation engine.
    for name,payload in list(parts.items()):
        if name.startswith('xl/worksheets/') and name.endswith('.xml'):
            ws=ET.fromstring(payload)
            for c in ws.iter(S+'c'):
                if c.find(S+'f') is not None:
                    cached=c.find(S+'v')
                    if cached is not None:c.remove(cached)
            parts[name]=ET.tostring(ws,xml_declaration=True,encoding='UTF-8',standalone=True)
    calc=workbook.find(S+'calcPr')
    if calc is not None:
        calc.set('fullCalcOnLoad','1');calc.set('forceFullCalc','1');calc.set('calcCompleted','0')
    parts['xl/workbook.xml']=ET.tostring(workbook,xml_declaration=True,encoding='UTF-8',standalone=True)
    with ZipFile(destination,'w',ZIP_DEFLATED) as out:
        for n,v in parts.items():out.writestr(n,v)

def native_recalc(source,workdir):
    workdir=Path(workdir);out=workdir/'recalculated';out.mkdir(parents=True,exist_ok=True)
    profile=workdir/'lo-profile'
    p=subprocess.run(['soffice',f'-env:UserInstallation={profile.as_uri()}','--headless','--convert-to','xlsx','--outdir',str(out),str(Path(source).resolve())],capture_output=True,text=True,timeout=90)
    destination=out/Path(source).name
    if p.returncode or not destination.exists():raise RuntimeError(p.stdout+p.stderr)
    return destination,p.stdout.strip()

def read(path):return openpyxl.load_workbook(path,data_only=True)

def validate(report_path,workbook_path):
    report=json.loads(Path(report_path).read_text());path=Path(workbook_path).resolve()
    evidence={'ticker':report['company']['ticker'],'engine':'LibreOfficeDev 26.8.0.0.alpha0','tests':[]}
    def check(name,passed,details):
        evidence['tests'].append({'name':name,'passed':bool(passed),'details':details})
        if not passed:raise AssertionError(f'{name}: {details}')
    with tempfile.TemporaryDirectory(prefix='equity-xlsx-') as t:
        root=Path(t);recalc,log=native_recalc(path,root/'baseline');w=read(recalc);f=openpyxl.load_workbook(recalc,data_only=False)
        check('Native workbook open and recalculate',len(w.sheetnames)==13,{'sheets':w.sheetnames,'execution':log})
        errors=[f'{s.title}!{c.coordinate}: {c.value}' for s in w for row in s for c in row if c.data_type=='e']
        check('No formula errors after native recalculation',not errors,errors)
        check('No external workbook links',not f._external_links,len(f._external_links))
        expected_price=report['valuation']['price'];got=w['DCF']['C27'].value
        check('Native DCF matches application',abs(got-expected_price)<1e-7,{'application':expected_price,'spreadsheet':got,'difference':got-expected_price})
        mapping=json.loads(Path(str(path)+'.evidence.json').read_text())['map']['forecastRows']
        differences=[]
        for j,forecast in enumerate(report['forecasts']):
            for key,row in mapping.items():
                expected=forecast.get(key)
                if isinstance(expected,(float,int)):
                    got=w['Forecast'].cell(row,j+6).value
                    if not isinstance(got,(float,int)) or abs(got-expected)>1e-6:differences.append((key,j,got,expected))
        check('All numerical forecast rows match application',not differences,differences)
        residuals={f'{k}{j}':w['Forecast'].cell(mapping[k],j).value for k in ['bs_check','cash_check','ppe_check','equity_check'] for j in range(6,11)}
        check('Forecast accounting identities',all(abs(x)<.01 for x in residuals.values()),residuals)
        reverse=w['Reverse DCF']['G65'].value
        check('Reverse DCF converges',abs(reverse)<1e-7,{'residual':reverse,'growth':w['Reverse DCF']['C5'].value})
        check('Live scenario and sensitivity alignment',abs(w['Checks']['C15'].value)<1e-7 and abs(w['Checks']['C16'].value)<1e-7,{'scenarioBaseResidual':w['Checks']['C15'].value,'sensitivityCenterResidual':w['Checks']['C16'].value})
        history_before=[w['Forecast'].cell(mapping['revenue'],j).value for j in range(3,6)]
        original=w['Assumptions']['F9'].value
        probes=[('first_growth','F9',original+.01),('last_growth','J9',original+.01),('zero_growth','F9',0),('missing_growth','F9',None),('invalid_accounting','F28',100)]
        for name,address,value in probes:
            probe_dir=root/name;probe_dir.mkdir();mut=probe_dir/f'{name}.xlsx';patch_cell(recalc,mut,'Assumptions',address,value)
            changed,_=native_recalc(mut,probe_dir);m=read(changed)
            if name in ['first_growth','last_growth']:
                changes={k:m['Forecast'].cell(mapping[k],6 if name=='first_growth' else 10).value-w['Forecast'].cell(mapping[k],6 if name=='first_growth' else 10).value for k in ['revenue','net_income','assets','cfo','closing_cash']}
                new_price=m['DCF']['C27'].value
                check(name+' propagates through IS, BS, CF and valuation',all(abs(x)>1e-8 for x in changes.values()) and abs(new_price-expected_price)>1e-8,{'changes':changes,'newDCF':new_price,'baseDCF':expected_price,'input':m['Assumptions'][address].value})
                check(name+' preserves historical data',[m['Forecast'].cell(mapping['revenue'],j).value for j in range(3,6)]==history_before,history_before)
                if name=='last_growth':check('Late-year driver preserves earlier forecast periods',m['Forecast']['F9'].value==w['Forecast']['F9'].value and m['Forecast']['I9'].value==w['Forecast']['I9'].value,{'year1':m['Forecast']['F9'].value,'year4':m['Forecast']['I9'].value})
            elif name=='zero_growth':check('Valid zero growth remains usable',isinstance(m['DCF']['C27'].value,(int,float)) and abs(m['Forecast']['F9'].value-w['Forecast']['E9'].value)<1e-6,{'revenue':m['Forecast']['F9'].value,'DCF':m['DCF']['C27'].value})
            else:check(name+' blocks valuation',m['DCF']['C27'].value=='Input needed',{'value':m['DCF']['C27'].value,'missing':m['Assumptions']['F35'].value,'validity':m['Assumptions']['F36'].value})
        shutil.copy2(recalc,path)
    evidence['passed']=all(t['passed'] for t in evidence['tests'])
    output=Path(str(path)+'.native-tests.json');output.write_text(json.dumps(evidence,indent=2))
    print(json.dumps(evidence,indent=2))
    return evidence

if __name__=='__main__':validate(sys.argv[1],sys.argv[2])
