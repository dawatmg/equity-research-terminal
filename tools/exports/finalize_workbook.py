"""Apply saved-file formatting, source relationships, and final lint checks."""
import json,os,sys,subprocess
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as ET
from link_sources import add_links
S='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def finalize(path):
    path=Path(path).resolve()
    root=Path(os.environ.get('SPREADSHEET_SKILL',Path.home()/'.codex/plugins/cache/openai-primary-runtime/spreadsheets/26.1204.11421/skills/spreadsheets'))
    tools=root/'container_tools'
    outputs=['Summary','Forecast','Schedules','DCF']
    inputs=['Assumptions','Actuals','Sources']
    supports=['Reverse DCF','Scenarios','Sensitivity','Comparables','Checks']
    roles=['--print-cover','Cover!A1:EN100']
    for s in outputs:roles.extend(['--print-output',s])
    for s in inputs:roles.extend(['--print-input',s])
    for s in supports:roles.extend(['--print-support',s])
    p=subprocess.run([sys.executable,str(tools/'set_default_font.py'),str(path),'--middle',*roles],text=True,capture_output=True,check=True)
    with ZipFile(path) as z:parts={n:z.read(n) for n in z.namelist()}
    book=ET.fromstring(parts['xl/workbook.xml']);names=book.find(S+'definedNames')
    if names is None:names=ET.SubElement(book,S+'definedNames')
    by_name={s.get('name'):i for i,s in enumerate(book.find(S+'sheets'))}
    for name,area in [('Reverse DCF','$B$2:$G$65'),('Scenarios','$B$2:$G$13'),('Sensitivity','$B$2:$H$36')]:
        i=by_name[name]
        for item in list(names):
            if item.get('localSheetId')==str(i) and item.get('name')=='_xlnm.Print_Area':names.remove(item)
        ET.SubElement(names,S+'definedName',name='_xlnm.Print_Area',localSheetId=str(i)).text=f"'{name}'!{area}"
        target=f'xl/worksheets/sheet{i+1}.xml';ws=ET.fromstring(parts[target]);setup=ws.find(S+'pageSetup')
        if setup is not None:setup.set('orientation','landscape');setup.set('fitToWidth','1');setup.set('fitToHeight','0')
        parts[target]=ET.tostring(ws,encoding='UTF-8',xml_declaration=True)
    # The formatter appends print-title names after area names; stabilize their
    # order so a subsequent semantic style audit does not flag only ordering.
    ordered=sorted(list(names),key=lambda n:(n.get('name')=='_xlnm.Print_Titles',int(n.get('localSheetId','0'))))
    for n in list(names):names.remove(n)
    for n in ordered:names.append(n)
    parts['xl/workbook.xml']=ET.tostring(book,encoding='UTF-8',xml_declaration=True)
    with ZipFile(path,'w',ZIP_DEFLATED) as z:
        for n,v in parts.items():z.writestr(n,v)
    add_links(path)
    formula=subprocess.run([sys.executable,str(tools/'check_formulas.py'),str(path),'--business-rule','DCF!C27','Valuation requires complete forecast drivers and accounting-consistent assumptions'],text=True,capture_output=True)
    print(formula.stdout);assert formula.returncode==0,formula.stdout+formula.stderr
    titles={'Summary':'J','Assumptions':'J','Forecast':'J','Schedules':'J','DCF':'J','Reverse DCF':'AA','Scenarios':'AA','Sensitivity':'AA','Comparables':'J','Actuals':'E','Sources':'K','Checks':'J'}
    args=[sys.executable,str(tools/'check_style.py'),str(path),'--middle',*roles]
    for s,end in titles.items():args.extend(['--title',f'{s}!B2:{end}2','--gutter',f'{s}!A'])
    style=subprocess.run(args,text=True,capture_output=True)
    result=json.loads(style.stdout)
    Path(str(path)+'.style-checks.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({'stylePassed':result['pass'],'violations':result.get('violations'),'printLayout':result.get('printLayout')}))
    assert style.returncode==0,style.stdout+style.stderr
    order=subprocess.run([sys.executable,str(tools/'check_worksheet_order.py'),str(path)],text=True,capture_output=True)
    print(order.stdout);assert order.returncode==0,order.stdout+order.stderr
if __name__=='__main__':finalize(sys.argv[1])
